from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select

from book_adalat.config import Settings
from book_adalat.domain.clock import Clock
from book_adalat.domain.entities import DispatchState, JobKind, JobState, Phase
from book_adalat.services.housekeeping import sweep_expired
from book_adalat.services.ledger import CreditLedger
from book_adalat.services.ports import ProviderBundle
from book_adalat.storage.database import Database
from book_adalat.storage.models import AttemptRow, CaseRow, JobRow
from book_adalat.storage.private_files import PrivateFileStore
from book_adalat.worker.handlers import execute_job

logger = logging.getLogger(__name__)


class JobWorker:
    """In-process SQLite job runner with leases, heartbeats, expired-lease recovery, and bounded pool."""

    def __init__(
        self,
        *,
        db: Database,
        files: PrivateFileStore,
        ledger: CreditLedger,
        providers: ProviderBundle,
        settings: Settings,
        clock: Clock,
    ) -> None:
        self.db = db
        self.files = files
        self.ledger = ledger
        self.providers = providers
        self.settings = settings
        self.clock = clock
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._pool = ThreadPoolExecutor(
            max_workers=settings.MAX_ACTIVE_JOBS,
            thread_name_prefix="book-adalat-worker",
        )
        self._active: dict[str, Future[None]] = {}
        self._active_lock = threading.Lock()
        self._last_heartbeat_at = clock.now()
        self._last_sweep_at = clock.now()
        self._started = False

    @property
    def is_healthy(self) -> bool:
        if not self._started:
            return True
        if self._thread is None or not self._thread.is_alive():
            return False
        age = (self.clock.now() - self._last_heartbeat_at).total_seconds()
        return age < max(30.0, self.settings.WORKER_LEASE_SECONDS)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._stop_event.clear()
        self.reclaim_expired_leases()
        sweep_expired(db=self.db, files=self.files, ledger=self.ledger, clock=self.clock)
        self._last_heartbeat_at = self.clock.now()
        self._last_sweep_at = self.clock.now()
        self._thread = threading.Thread(
            target=self._loop, name="book-adalat-scheduler", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
        self._pool.shutdown(wait=True, cancel_futures=False)
        self._started = False

    def reclaim_expired_leases(self) -> int:
        """Recover expired leases: requeue unsent/safe reads; quarantine dispatched writes."""
        now = self.clock.now()
        reclaimed = 0
        with self.db.write_transaction() as sess:
            expired = sess.scalars(
                select(JobRow).where(
                    JobRow.state == JobState.LEASED.value,
                    JobRow.lease_until <= now,
                )
            ).all()
            for job in expired:
                dispatched_write = sess.scalars(
                    select(AttemptRow).where(
                        AttemptRow.job_id == job.id,
                        AttemptRow.dispatch_state.in_(
                            [DispatchState.DISPATCHING.value, DispatchState.UNCERTAIN.value]
                        ),
                        AttemptRow.feature != "parse_poll",
                    )
                ).first()
                if dispatched_write is not None and job.kind != JobKind.PARSE_POLL.value:
                    dispatched_write.dispatch_state = DispatchState.UNCERTAIN.value
                    dispatched_write.error_code = "reconciliation_pending"
                    job.state = JobState.RECONCILIATION_PENDING.value
                    job.error_code = "reconciliation_pending"
                    job.lease_token = None
                    job.lease_until = None
                    if job.kind in {
                        JobKind.PARSE_SUBMIT.value,
                        JobKind.CHARGE.value,
                        JobKind.TRANSCRIBE.value,
                        JobKind.JUDGE.value,
                    }:
                        case_row = sess.get(CaseRow, job.case_id)
                        if case_row is not None and case_row.input_revision == job.revision:
                            case_row.phase = Phase.FAILED.value
                            case_row.version += 1
                            case_row.error_code = "reconciliation_pending"
                            case_row.retry_allowed = False
                            case_row.resume_phase = job.kind
                else:
                    job.state = (
                        JobState.WAITING.value
                        if job.kind == JobKind.PARSE_POLL.value
                        else JobState.QUEUED.value
                    )
                    job.lease_token = None
                    job.lease_until = None
                    job.run_after = now
                reclaimed += 1
        return reclaimed

    def claim_one(self) -> tuple[str, str, JobKind] | None:
        now = self.clock.now()
        lease_token = uuid.uuid4().hex
        lease_until = now + timedelta(seconds=self.settings.WORKER_LEASE_SECONDS)
        with self.db.write_transaction() as sess:
            candidate = sess.scalars(
                select(JobRow)
                .where(
                    JobRow.state.in_([JobState.QUEUED.value, JobState.WAITING.value]),
                    JobRow.run_after <= now,
                )
                .order_by(JobRow.run_after.asc(), JobRow.created_at.asc())
                .limit(1)
            ).first()
            if candidate is None:
                return None
            # Conditional claim avoids double execution across threads/processes.
            if candidate.state not in {JobState.QUEUED.value, JobState.WAITING.value}:
                return None
            candidate.state = JobState.LEASED.value
            candidate.lease_token = lease_token
            candidate.lease_until = lease_until
            return candidate.id, lease_token, JobKind(candidate.kind)

    def drain_once(self) -> int:
        """Synchronously execute currently due jobs (useful in deterministic tests)."""
        self.reclaim_expired_leases()
        processed = 0
        while True:
            claimed = self.claim_one()
            if claimed is None:
                break
            job_id, lease_token, kind = claimed
            execute_job(
                db=self.db,
                files=self.files,
                ledger=self.ledger,
                providers=self.providers,
                settings=self.settings,
                clock=self.clock,
                job_id=job_id,
                lease_token=lease_token,
                kind=kind,
            )
            processed += 1
        return processed

    def _run_with_heartbeat(self, job_id: str, lease_token: str, kind: JobKind) -> None:
        done = threading.Event()

        def _beat() -> None:
            interval = max(1.0, float(self.settings.WORKER_HEARTBEAT_SECONDS))
            while not done.wait(interval):
                now = self.clock.now()
                with self.db.write_transaction() as sess:
                    row = sess.get(JobRow, job_id)
                    if (
                        row is None
                        or row.lease_token != lease_token
                        or row.state != JobState.LEASED.value
                    ):
                        return
                    row.lease_until = now + timedelta(seconds=self.settings.WORKER_LEASE_SECONDS)

        hb = threading.Thread(target=_beat, daemon=True)
        hb.start()
        try:
            execute_job(
                db=self.db,
                files=self.files,
                ledger=self.ledger,
                providers=self.providers,
                settings=self.settings,
                clock=self.clock,
                job_id=job_id,
                lease_token=lease_token,
                kind=kind,
            )
        except Exception:
            logger.exception("Unhandled error in worker job %s", job_id)
        finally:
            done.set()
            hb.join(timeout=1.0)
            with self._active_lock:
                self._active.pop(job_id, None)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            self._last_heartbeat_at = self.clock.now()
            try:
                self.reclaim_expired_leases()
                if (self.clock.now() - self._last_sweep_at).total_seconds() >= 900:
                    sweep_expired(
                        db=self.db, files=self.files, ledger=self.ledger, clock=self.clock
                    )
                    self._last_sweep_at = self.clock.now()

                while not self._stop_event.is_set():
                    with self._active_lock:
                        if len(self._active) >= self.settings.MAX_ACTIVE_JOBS:
                            break
                    claimed = self.claim_one()
                    if claimed is None:
                        break
                    job_id, lease_token, kind = claimed
                    fut = self._pool.submit(self._run_with_heartbeat, job_id, lease_token, kind)
                    with self._active_lock:
                        self._active[job_id] = fut
            except Exception:
                logger.exception("Worker scheduler loop error")
            self._stop_event.wait(self.settings.WORKER_POLL_INTERVAL_SECONDS)
