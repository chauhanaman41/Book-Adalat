from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from book_adalat.config import Settings
from book_adalat.domain.clock import FixedClock
from book_adalat.domain.entities import DispatchState, JobKind, JobState, Phase
from book_adalat.providers.fake.adapters import FakeFailurePlan, build_fake_providers
from book_adalat.services.ledger import CreditLedger
from book_adalat.services.trials import TrialService
from book_adalat.storage.database import Database
from book_adalat.storage.models import AttemptRow, Base, CaseRow, JobRow
from book_adalat.storage.private_files import PrivateFileStore
from book_adalat.worker.runner import JobWorker


def _make_stack(tmp_path: Path, plan: FakeFailurePlan | None = None):  # type: ignore[no-untyped-def]
    settings = Settings(
        APP_ENV="test",
        PROVIDER_MODE="fake",
        DATA_DIR=tmp_path / f"w_{uuid.uuid4().hex[:6]}",
        DAILY_BUDGET_INR="50",
        SESSION_BUDGET_INR="20",
        VOICE_EN_IN_PROSECUTOR="simran_en_customer",
        VOICE_EN_IN_JUDGE="simran_en_customer",
        CACHE_HMAC_SECRET="secret",
        DISABLE_WORKER=True,
        PARSE_POLL_INTERVAL_SECONDS=1,
    )
    settings.ensure_data_dir()
    db = Database(settings.sqlite_url)
    Base.metadata.create_all(bind=db.engine)
    files = PrivateFileStore(settings.private_files_dir)
    ledger = CreditLedger(settings)
    clock = FixedClock(datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC))
    providers, _rec = build_fake_providers(plan=plan or FakeFailurePlan(), clock=clock)
    trials = TrialService(
        db=db, files=files, ledger=ledger, providers=providers, settings=settings, clock=clock
    )
    worker = JobWorker(
        db=db, files=files, ledger=ledger, providers=providers, settings=settings, clock=clock
    )
    return settings, db, files, ledger, clock, providers, trials, worker


def test_lease_expiry_requeues_unsent_and_quarantines_dispatched_write(tmp_path: Path) -> None:
    _settings, db, _files, _ledger, clock, _providers, trials, worker = _make_stack(tmp_path)
    sess_info = trials.create_or_resume_session(None)
    note_res = trials.create_quick_case(
        owner_id=sess_info.session_id,
        idempotency_key=str(uuid.uuid4()),
        note="I think I recall concepts better when I explain them simply.",
    )
    case_id = note_res.snapshot["id"]

    # Simulate crashed worker holding expired lease BEFORE dispatch (attempt still PREPARED).
    with db.write_transaction() as sess:
        job = sess.query(JobRow).filter(JobRow.case_id == case_id).one()
        job.state = JobState.LEASED.value
        job.lease_token = "dead"
        job.lease_until = clock.now() - timedelta(seconds=1)

    assert worker.reclaim_expired_leases() == 1
    with db.session() as sess:
        job = sess.query(JobRow).filter(JobRow.case_id == case_id).one()
        assert job.state == JobState.QUEUED.value

    # Now simulate crashed worker holding expired lease AFTER dispatch started (DISPATCHING).
    with db.write_transaction() as sess:
        job = sess.query(JobRow).filter(JobRow.case_id == case_id).one()
        job.state = JobState.LEASED.value
        job.lease_token = "dead2"
        job.lease_until = clock.now() - timedelta(seconds=1)
        att = sess.query(AttemptRow).filter(AttemptRow.job_id == job.id).one()
        att.dispatch_state = DispatchState.DISPATCHING.value

    assert worker.reclaim_expired_leases() == 1
    with db.session() as sess:
        job = sess.query(JobRow).filter(JobRow.case_id == case_id).one()
        case_row = sess.get(CaseRow, case_id)
        att = sess.query(AttemptRow).filter(AttemptRow.job_id == job.id).one()
        assert job.state == JobState.RECONCILIATION_PENDING.value
        assert att.dispatch_state == DispatchState.UNCERTAIN.value
        assert case_row is not None and case_row.phase == Phase.FAILED.value
        assert case_row.error_code == "reconciliation_pending"
        assert case_row.retry_allowed is False
    db.dispose()


def test_parse_recovery_across_restart_and_delete_during_tts(tmp_path: Path) -> None:
    import io

    from PIL import Image

    _settings, db, files, _ledger, clock, _providers, trials, worker = _make_stack(tmp_path)
    sess_info = trials.create_or_resume_session(None)
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(240, 240, 240)).save(buf, format="PNG")
    res = trials.create_photo_case(
        owner_id=sess_info.session_id,
        idempotency_key=str(uuid.uuid4()),
        image_bytes=buf.getvalue(),
        parse_consent=True,
    )
    case_id = res.snapshot["id"]
    # First claim submits Parse -> saves provider_job_id and transitions to PARSE_POLL.
    claimed = worker.claim_one()
    assert claimed is not None
    job_id, token, kind = claimed
    assert kind == JobKind.PARSE_SUBMIT
    from book_adalat.worker.handlers import execute_job

    execute_job(
        db=db,
        files=files,
        ledger=_ledger,
        providers=_providers,
        settings=_settings,
        clock=clock,
        job_id=job_id,
        lease_token=token,
        kind=kind,
    )
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        assert job is not None and job.kind == JobKind.PARSE_POLL.value and job.provider_job_id

    # Simulate restart by draining again with fresh JobWorker instance.
    worker2 = JobWorker(
        db=db, files=files, ledger=_ledger, providers=_providers, settings=_settings, clock=clock
    )
    clock.advance(timedelta(seconds=2))
    worker2.drain_once()
    clock.advance(timedelta(seconds=2))
    worker2.drain_once()
    snap = trials.get_case_snapshot(owner_id=sess_info.session_id, case_id=case_id)
    assert snap["phase"] == "evidence_review"

    # Delete during pending TTS -> file must NOT survive on disk!
    sample = trials.create_sample_case(
        owner_id=sess_info.session_id, idempotency_key=str(uuid.uuid4())
    )
    sid = sample.snapshot["series_id"]
    cid = sample.snapshot["id"]
    locked = trials.lock_charge(
        owner_id=sess_info.session_id,
        case_id=cid,
        idempotency_key=str(uuid.uuid4()),
        if_match_version=sample.snapshot["version"],
    )
    from book_adalat.domain.entities import MediaKind

    trials.request_media(
        owner_id=sess_info.session_id,
        case_id=cid,
        kind=MediaKind.CHARGE,
        idempotency_key=str(uuid.uuid4()),
        if_match_version=locked.snapshot["version"],
    )
    trials.delete_series(owner_id=sess_info.session_id, series_id=sid)
    worker2.drain_once()
    assert files.list_filenames() == set()
    db.dispose()
