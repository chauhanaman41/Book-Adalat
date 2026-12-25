from __future__ import annotations

import json
import time
import uuid
from datetime import timedelta

from sqlalchemy import select

from book_adalat.config import Settings
from book_adalat.domain.appeals import compute_next_due_at
from book_adalat.domain.clock import Clock
from book_adalat.domain.entities import (
    Charge,
    DispatchState,
    EvidenceLine,
    JobKind,
    JobState,
    Mode,
    ParseJobStatus,
    Phase,
    UsageUnits,
)
from book_adalat.domain.errors import DomainError, OutputContractError, ProviderError
from book_adalat.domain.evidence import segment_evidence
from book_adalat.domain.pricing import estimate_upper_bound_nano_inr
from book_adalat.domain.rubric import rubric_for_mode
from book_adalat.services.ledger import CreditLedger
from book_adalat.services.ports import ProviderBundle
from book_adalat.storage.database import Database
from book_adalat.storage.models import (
    AssetRow,
    AttemptRow,
    BlobRow,
    CaptionRow,
    CaseRow,
    GenerationCacheRow,
    JobRow,
    SeriesRow,
    VerdictRow,
)
from book_adalat.storage.private_files import PrivateFileStore


def _error_json(code: str, message: str, *, retryable: bool = False) -> str:
    return json.dumps(
        {
            "code": code,
            "message": message,
            "retryable": retryable,
            "request_id": "",
            "retry_after_seconds": None,
        }
    )


def _load_evidence(case_row: CaseRow) -> tuple[EvidenceLine, ...]:
    raw = json.loads(case_row.evidence_json or "[]")
    return tuple(EvidenceLine.model_validate(item) for item in raw)


def _load_charge(case_row: CaseRow) -> Charge | None:
    if not case_row.charge_json:
        return None
    return Charge.model_validate_json(case_row.charge_json)


def _latest_attempt_for_job(sess, job: JobRow) -> AttemptRow | None:  # type: ignore[no-untyped-def]
    result: AttemptRow | None = sess.scalars(
        select(AttemptRow)
        .where(AttemptRow.operation_id == job.operation_id, AttemptRow.job_id == job.id)
        .order_by(AttemptRow.attempt_number.desc())
    ).first()
    return result


def _prepare_dispatch_attempt(
    *,
    db: Database,
    ledger: CreditLedger,
    clock: Clock,
    job_id: str,
    lease_token: str,
    feature: str,
    provider: str,
    model: str,
    estimated_upper_nano_inr: int,
    is_paid_call: bool = True,
    allow_extra: bool = False,
) -> tuple[str, str, str, dict[str, object]] | None:
    """Verify lease, find/create PREPARED attempt, rollover midnight, and mark DISPATCHING before I/O."""
    now = clock.now()
    with db.write_transaction() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token or job.state != JobState.LEASED.value:
            return None
        case_row = sess.get(CaseRow, job.case_id)
        if case_row is None:
            job.state = JobState.CANCELLED.value
            return None
        series = sess.get(SeriesRow, case_row.series_id)
        if series is None:
            job.state = JobState.CANCELLED.value
            return None

        attempt = sess.scalars(
            select(AttemptRow)
            .where(
                AttemptRow.operation_id == job.operation_id,
                AttemptRow.dispatch_state == DispatchState.PREPARED.value,
                AttemptRow.feature == feature,
            )
            .order_by(AttemptRow.attempt_number.desc())
        ).first()
        if attempt is None:
            attempt = ledger.reserve_attempt(
                sess,
                operation_id=job.operation_id,
                job_id=job.id,
                owner_id=series.owner_id,
                series_id=series.id,
                feature=feature,
                provider=provider,
                model=model,
                estimated_upper_nano_inr=estimated_upper_nano_inr,
                now=now,
                is_paid_call=is_paid_call,
                allow_third_poll=allow_extra,
            )
        ledger.rollover_and_mark_dispatching(sess, attempt_id=attempt.id, now=now)
        job.attempts = max(job.attempts, attempt.attempt_number)
        payload = json.loads(job.payload_json or "{}")
        return attempt.id, job.operation_id, series.owner_id, payload


def _fail_core_job(
    *,
    db: Database,
    ledger: CreditLedger,
    clock: Clock,
    job_id: str,
    lease_token: str,
    attempt_id: str | None,
    code: str,
    message: str,
    resume_phase: Phase,
    retry_allowed: bool,
    ambiguous: bool = False,
    confirmed_not_accepted: bool = False,
    charged_units: UsageUnits | None = None,
    latency_ms: int = 0,
    is_402: bool = False,
) -> None:
    now = clock.now()
    with db.write_transaction() as sess:
        if attempt_id:
            if ambiguous:
                ledger.mark_uncertain(
                    sess, attempt_id=attempt_id, error_code=code, latency_ms=latency_ms
                )
            elif charged_units is not None and any(v > 0 for v in charged_units.to_dict().values()):
                ledger.settle_attempt(
                    sess,
                    attempt_id=attempt_id,
                    units=charged_units,
                    latency_ms=latency_ms,
                    now=now,
                    charged_failure=True,
                    error_code=code,
                )
            elif confirmed_not_accepted:
                ledger.release_attempt(sess, attempt_id=attempt_id, error_code=code, now=now)
            else:
                ledger.mark_uncertain(
                    sess, attempt_id=attempt_id, error_code=code, latency_ms=latency_ms
                )
        if is_402:
            ledger.stop_daily_dispatch_for_402(sess, now=now)

        job = sess.get(JobRow, job_id)
        if job is not None and job.lease_token == lease_token:
            job.state = (
                JobState.RECONCILIATION_PENDING.value if ambiguous else JobState.FAILED.value
            )
            job.error_code = code
            job.lease_token = None
            job.lease_until = None

            case_row = sess.get(CaseRow, job.case_id)
            if case_row is not None and case_row.input_revision == job.revision:
                case_row.phase = Phase.FAILED.value
                case_row.version += 1
                case_row.error_code = code
                case_row.error_json = _error_json(
                    code, message, retryable=retry_allowed and not ambiguous
                )
                case_row.resume_phase = resume_phase.value
                case_row.retry_allowed = retry_allowed and not ambiguous
                # Drop private cache row on failure so future calls do not stick to failed entry.
                cache_rows = sess.scalars(
                    select(GenerationCacheRow).where(GenerationCacheRow.job_id == job.id)
                ).all()
                for crow in cache_rows:
                    if crow.state == "pending":
                        sess.delete(crow)


def execute_job(
    *,
    db: Database,
    files: PrivateFileStore,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
    kind: JobKind,
) -> None:
    if kind == JobKind.PARSE_SUBMIT:
        _run_parse_submit(db, files, ledger, providers, settings, clock, job_id, lease_token)
    elif kind == JobKind.PARSE_POLL:
        _run_parse_poll(db, files, ledger, providers, settings, clock, job_id, lease_token)
    elif kind == JobKind.CHARGE:
        _run_charge(db, ledger, providers, settings, clock, job_id, lease_token)
    elif kind == JobKind.TRANSCRIBE:
        _run_transcribe(db, files, ledger, providers, settings, clock, job_id, lease_token)
    elif kind == JobKind.JUDGE:
        _run_judge(db, ledger, providers, settings, clock, job_id, lease_token)
    elif kind == JobKind.SPEAK:
        _run_speak(db, files, ledger, providers, settings, clock, job_id, lease_token)
    elif kind == JobKind.PRISM:
        _run_prism(db, ledger, providers, settings, clock, job_id, lease_token)
    elif kind == JobKind.CAPTION:
        _run_caption(db, ledger, providers, settings, clock, job_id, lease_token)


def _run_parse_submit(
    db: Database,
    files: PrivateFileStore,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if case_row is None or not case_row.upload_blob_id:
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=None,
                code="unreadable_page",
                message="Uploaded page expired before parsing. Please upload again or paste text.",
                resume_phase=Phase.PARSING,
                retry_allowed=False,
                confirmed_not_accepted=True,
            )
            return
        blob = sess.get(BlobRow, case_row.upload_blob_id)
        if blob is None or blob.expires_at <= clock.now():
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=None,
                code="unreadable_page",
                message="Uploaded page expired before parsing. Please upload again or paste text.",
                resume_phase=Phase.PARSING,
                retry_allowed=False,
                confirmed_not_accepted=True,
            )
            return
        private_path = blob.private_path
        mime = blob.mime
        page_locale = case_row.page_locale or "en-IN"

    try:
        image_bytes = files.read_bytes(private_path)
    except OSError:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="unreadable_page",
            message="Uploaded page could not be read. Please paste text or upload again.",
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return

    est = estimate_upper_bound_nano_inr("parse", rate_card=ledger.rate_card, pages=1)
    try:
        prep = _prepare_dispatch_attempt(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            feature="parse",
            provider=providers.parse.provider_name,
            model=providers.parse.model_name,
            estimated_upper_nano_inr=est,
            is_paid_call=True,
        )
    except DomainError as exc:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code=exc.code,
            message=exc.message,
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return
    if prep is None:
        return
    attempt_id, op_id, _owner_id, _payload = prep

    start = time.monotonic()
    try:
        resp = providers.parse.submit(
            image_bytes=image_bytes,
            filename="page.jpg" if mime == "image/jpeg" else "page.png",
            mime=mime,
            language=page_locale,
            operation_id=op_id,
        )
    except ProviderError as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=attempt_id,
            code=exc.code,
            message=exc.message,
            resume_phase=Phase.PARSING,
            retry_allowed=exc.confirmed_not_accepted and exc.retryable,
            ambiguous=exc.ambiguous_outcome,
            confirmed_not_accepted=exc.confirmed_not_accepted,
            charged_units=UsageUnits(**exc.units) if exc.units else None,
            latency_ms=latency_ms,
            is_402=exc.code == "credits_unavailable",
        )
        return

    latency_ms = int((time.monotonic() - start) * 1000)
    now = clock.now()
    blob_to_delete: str | None = None
    with db.write_transaction() as sess:
        ledger.settle_attempt(
            sess,
            attempt_id=attempt_id,
            units=resp.usage,
            latency_ms=latency_ms,
            now=now,
            external_id=resp.provider_job_id,
        )
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        # Save external ID immediately and transition same job row to parse_poll (no sleep in worker!).
        job.provider_job_id = resp.provider_job_id
        job.kind = JobKind.PARSE_POLL.value
        job.state = JobState.WAITING.value
        job.lease_token = None
        job.lease_until = None
        job.run_after = now
        job.deadline = now + timedelta(seconds=settings.PARSE_TIMEOUT_SECONDS)

        # Remove raw upload promptly after successful handoff to Parse.
        case_row = sess.get(CaseRow, job.case_id)
        if case_row is not None and case_row.upload_blob_id:
            brow = sess.get(BlobRow, case_row.upload_blob_id)
            if brow is not None:
                blob_to_delete = brow.private_path
                sess.delete(brow)
            case_row.upload_blob_id = None

    if blob_to_delete:
        files.delete(blob_to_delete)


def _run_parse_poll(
    db: Database,
    files: PrivateFileStore,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    now = clock.now()
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        provider_job_id = job.provider_job_id
        deadline = job.deadline
    if not provider_job_id:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="unreadable_page",
            message="Missing Parse job identifier. Please paste text manually.",
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return
    if deadline is not None and now > deadline:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="provider_timeout",
            message="Page reading timed out. You can paste the text manually.",
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return

    try:
        poll_prep = _prepare_dispatch_attempt(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            feature="parse_poll",
            provider=providers.parse.provider_name,
            model=providers.parse.model_name,
            estimated_upper_nano_inr=0,
            is_paid_call=False,
        )
    except DomainError as exc:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code=exc.code,
            message=exc.message,
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return
    if poll_prep is None:
        return
    poll_attempt_id, _op, _owner, _payload = poll_prep

    start = time.monotonic()
    try:
        status_resp = providers.parse.poll(provider_job_id=provider_job_id)
    except ProviderError as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        with db.write_transaction() as sess:
            ledger.settle_attempt(
                sess,
                attempt_id=poll_attempt_id,
                units=UsageUnits(),
                latency_ms=latency_ms,
                now=clock.now(),
                error_code=exc.code,
            )
            job = sess.get(JobRow, job_id)
            if (
                job is not None
                and job.lease_token == lease_token
                and exc.retryable
                and (job.deadline is None or clock.now() < job.deadline)
            ):
                job.state = JobState.WAITING.value
                job.lease_token = None
                job.lease_until = None
                job.run_after = clock.now() + timedelta(
                    seconds=exc.retry_after_seconds or settings.PARSE_POLL_INTERVAL_SECONDS
                )
                return
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code=exc.code,
            message=exc.message,
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return

    with db.write_transaction() as sess:
        ledger.settle_attempt(
            sess,
            attempt_id=poll_attempt_id,
            units=UsageUnits(),
            latency_ms=int((time.monotonic() - start) * 1000),
            now=clock.now(),
            external_id=provider_job_id,
        )

    if status_resp.status in {ParseJobStatus.PENDING, ParseJobStatus.RUNNING}:
        with db.write_transaction() as sess:
            job = sess.get(JobRow, job_id)
            if job is not None and job.lease_token == lease_token:
                job.state = JobState.WAITING.value
                job.lease_token = None
                job.lease_until = None
                job.run_after = clock.now() + timedelta(
                    seconds=settings.PARSE_POLL_INTERVAL_SECONDS
                )
        return

    if status_resp.status in {ParseJobStatus.FAILED, ParseJobStatus.REJECTED}:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="unreadable_page",
            message="Could not read this page. Please paste the text manually or try a clearer photo.",
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return

    # Completed or partially_completed -> download and segment.
    try:
        read_resp = providers.parse.read(provider_job_id=provider_job_id)
        evidence = segment_evidence(read_resp.markdown, validate_length=True)
    except (ProviderError, DomainError) as exc:
        code = getattr(exc, "code", "unreadable_page")
        msg = getattr(
            exc, "message", "No readable text found in parsed page. Please paste text manually."
        )
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code=code,
            message=msg,
            resume_phase=Phase.PARSING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return

    is_partial = status_resp.status == ParseJobStatus.PARTIALLY_COMPLETED or read_resp.partial
    with db.write_transaction() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if (
            case_row is None
            or case_row.phase != Phase.PARSING.value
            or case_row.input_revision != job.revision
        ):
            job.state = JobState.CANCELLED.value
            return
        case_row.evidence_json = json.dumps([e.model_dump() for e in evidence], ensure_ascii=False)
        case_row.phase = Phase.EVIDENCE_REVIEW.value
        case_row.version += 1
        case_row.error_code = None
        case_row.error_json = None
        case_row.resume_phase = None
        case_row.retry_allowed = False
        warnings: list[str] = json.loads(case_row.warnings_json or "[]")
        if is_partial and "partial_ocr" not in warnings:
            warnings.append("partial_ocr")
        case_row.warnings_json = json.dumps(warnings)
        job.state = JobState.SUCCEEDED.value
        job.lease_token = None
        job.lease_until = None


def _run_charge(
    db: Database,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if case_row is None:
            return
        series = sess.get(SeriesRow, case_row.series_id)
        if series is None:
            return
        mode = Mode(series.mode)
        subject = series.subject
        evidence = _load_evidence(case_row)
        note = case_row.note
        court_locale = case_row.court_locale
        prior_miss = case_row.prior_miss_text
        excluded_questions: list[str] = json.loads(case_row.excluded_questions_json or "[]")
        payload = json.loads(job.payload_json or "{}")
        cache_id = payload.get("cache_id")

    input_chars = len(note or "") + sum(len(e.text) for e in evidence)
    est = estimate_upper_bound_nano_inr(
        "prosecutor",
        rate_card=ledger.rate_card,
        input_chars=input_chars,
        max_output_tokens=settings.PROSECUTOR_MAX_TOKENS,
    )
    repair_fields: tuple[str, ...] = ()
    last_err: Exception | None = None

    for attempt_idx in range(2):
        try:
            prep = _prepare_dispatch_attempt(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                feature="prosecutor",
                provider=providers.prosecutor.provider_name,
                model=providers.prosecutor.model_name,
                estimated_upper_nano_inr=est,
                is_paid_call=True,
            )
        except DomainError as exc:
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=None,
                code=exc.code,
                message=exc.message,
                resume_phase=Phase.CHARGING,
                retry_allowed=False,
                confirmed_not_accepted=True,
            )
            return
        if prep is None:
            return
        attempt_id, op_id, _owner_id, _ = prep

        start = time.monotonic()
        try:
            result = providers.prosecutor.charge(
                mode=mode,
                subject=subject,
                evidence=evidence,
                note=note,
                court_locale=court_locale,
                prior_miss=prior_miss,
                excluded_questions=excluded_questions,
                operation_id=op_id,
                repair_fields=repair_fields,
                max_tokens=settings.PROSECUTOR_MAX_TOKENS,
            )
            latency_ms = int((time.monotonic() - start) * 1000)
            break
        except ProviderError as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            last_err = exc
            if exc.code == "invalid_output" and attempt_idx == 0:
                with db.write_transaction() as sess:
                    ledger.settle_attempt(
                        sess,
                        attempt_id=attempt_id,
                        units=UsageUnits(**exc.units) if exc.units else UsageUnits(),
                        latency_ms=latency_ms,
                        now=clock.now(),
                        charged_failure=True,
                        error_code=exc.code,
                    )
                repair_fields = tuple(getattr(exc, "fields", ("output",)))
                continue
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=attempt_id,
                code=exc.code,
                message=exc.message,
                resume_phase=Phase.CHARGING,
                retry_allowed=exc.confirmed_not_accepted and exc.retryable,
                ambiguous=exc.ambiguous_outcome,
                confirmed_not_accepted=exc.confirmed_not_accepted,
                charged_units=UsageUnits(**exc.units) if exc.units else None,
                latency_ms=latency_ms,
                is_402=exc.code == "credits_unavailable",
            )
            return
        except OutputContractError as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            last_err = exc
            if attempt_idx == 0:
                with db.write_transaction() as sess:
                    ledger.settle_attempt(
                        sess,
                        attempt_id=attempt_id,
                        units=UsageUnits(),
                        latency_ms=latency_ms,
                        now=clock.now(),
                        charged_failure=True,
                        error_code="invalid_output",
                    )
                repair_fields = exc.fields or ("content",)
                continue
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=attempt_id,
                code="invalid_output",
                message="Prosecutor failed to produce a valid question.",
                resume_phase=Phase.CHARGING,
                retry_allowed=False,
                charged_units=UsageUnits(),
                latency_ms=latency_ms,
            )
            return
    else:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="invalid_output",
            message=str(last_err or "Prosecutor failed."),
            resume_phase=Phase.CHARGING,
            retry_allowed=False,
        )
        return

    now = clock.now()
    with db.write_transaction() as sess:
        ledger.settle_attempt(
            sess,
            attempt_id=attempt_id,
            units=result.usage,
            latency_ms=latency_ms,
            now=now,
        )
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if (
            case_row is None
            or case_row.phase != Phase.CHARGING.value
            or case_row.input_revision != job.revision
        ):
            job.state = JobState.CANCELLED.value
            return

        if result.insufficient_evidence:
            warnings: list[str] = json.loads(case_row.warnings_json or "[]")
            if "insufficient_evidence" not in warnings:
                warnings.append("insufficient_evidence")
            case_row.warnings_json = json.dumps(warnings)
            case_row.phase = Phase.EVIDENCE_REVIEW.value
            case_row.charge_json = None
            case_row.version += 1
            job.state = JobState.SUCCEEDED.value
            job.lease_token = None
            job.lease_until = None
            if cache_id:
                crow = sess.get(GenerationCacheRow, cache_id)
                if crow is not None:
                    sess.delete(crow)
            return

        case_row.charge_json = result.charge.model_dump_json()
        case_row.charge_revision += 1
        case_row.phase = Phase.CHARGE_REVIEW.value
        case_row.version += 1
        case_row.error_code = None
        case_row.error_json = None
        case_row.resume_phase = None
        case_row.retry_allowed = False
        job.state = JobState.SUCCEEDED.value
        job.lease_token = None
        job.lease_until = None

        if cache_id:
            crow = sess.get(GenerationCacheRow, cache_id)
            if crow is not None and crow.job_id == job.id:
                crow.state = "ready"
                crow.payload_json = result.charge.model_dump_json()
                crow.job_id = None


def _run_transcribe(
    db: Database,
    files: PrivateFileStore,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if case_row is None:
            return
        payload = json.loads(job.payload_json or "{}")
        blob_id = str(payload.get("audio_blob_id", ""))
        duration_seconds = float(payload.get("duration_seconds", 1.0))
        charge = _load_charge(case_row)
        keyterms = list(charge.keyterms) if charge else []
        blob = sess.get(BlobRow, blob_id) if blob_id else None
        if blob is None:
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=None,
                code="invalid_audio",
                message="Audio upload expired. Please record again or type your defence.",
                resume_phase=Phase.TRANSCRIBING,
                retry_allowed=False,
                confirmed_not_accepted=True,
            )
            return
        private_path = blob.private_path

    try:
        wav_bytes = files.read_bytes(private_path)
    except OSError:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="invalid_audio",
            message="Audio upload could not be read. Please type your defence.",
            resume_phase=Phase.TRANSCRIBING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return

    est = estimate_upper_bound_nano_inr(
        "stt",
        rate_card=ledger.rate_card,
        audio_duration_seconds=duration_seconds,
    )
    try:
        prep = _prepare_dispatch_attempt(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            feature="stt",
            provider=providers.speech.provider_name,
            model=providers.speech.stt_model_name,
            estimated_upper_nano_inr=est,
            is_paid_call=True,
        )
    except DomainError as exc:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code=exc.code,
            message=exc.message,
            resume_phase=Phase.TRANSCRIBING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return
    if prep is None:
        return
    attempt_id, op_id, _owner_id, _payload = prep

    start = time.monotonic()
    try:
        result = providers.speech.listen(
            wav_bytes=wav_bytes,
            duration_seconds=duration_seconds,
            keyterms=keyterms,
            operation_id=op_id,
        )
    except ProviderError as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=attempt_id,
            code=exc.code,
            message=exc.message,
            resume_phase=Phase.TRANSCRIBING,
            retry_allowed=exc.confirmed_not_accepted and exc.retryable,
            ambiguous=exc.ambiguous_outcome,
            confirmed_not_accepted=exc.confirmed_not_accepted,
            charged_units=UsageUnits(**exc.units) if exc.units else None,
            latency_ms=latency_ms,
            is_402=exc.code == "credits_unavailable",
        )
        return

    latency_ms = int((time.monotonic() - start) * 1000)
    now = clock.now()
    blob_to_delete: str | None = None
    with db.write_transaction() as sess:
        ledger.settle_attempt(
            sess,
            attempt_id=attempt_id,
            units=result.usage,
            latency_ms=latency_ms,
            now=now,
        )
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if (
            case_row is None
            or case_row.phase != Phase.TRANSCRIBING.value
            or case_row.input_revision != job.revision
        ):
            job.state = JobState.CANCELLED.value
            return
        case_row.transcript = result.text
        case_row.transcript_source = "audio"
        case_row.phase = Phase.TRANSCRIPT_REVIEW.value
        case_row.version += 1
        case_row.error_code = None
        case_row.error_json = None
        case_row.resume_phase = None
        case_row.retry_allowed = False
        job.state = JobState.SUCCEEDED.value
        job.lease_token = None
        job.lease_until = None
        # Purge raw audio upload after successful handoff.
        brow = sess.get(BlobRow, blob_id) if blob_id else None
        if brow is not None:
            blob_to_delete = brow.private_path
            sess.delete(brow)

    if blob_to_delete:
        files.delete(blob_to_delete)


def _run_judge(
    db: Database,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if case_row is None:
            return
        series = sess.get(SeriesRow, case_row.series_id)
        if series is None:
            return
        mode = Mode(series.mode)
        subject = series.subject
        evidence = _load_evidence(case_row)
        note = case_row.note
        charge = _load_charge(case_row)
        defence = case_row.transcript or ""
        court_locale = case_row.court_locale

    if charge is None or not defence.strip():
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="invalid_transition",
            message="Charge and defence are required before grading.",
            resume_phase=Phase.JUDGING,
            retry_allowed=False,
            confirmed_not_accepted=True,
        )
        return

    input_chars = (
        len(note or "") + len(defence) + len(charge.question) + sum(len(e.text) for e in evidence)
    )
    est = estimate_upper_bound_nano_inr(
        "judge",
        rate_card=ledger.rate_card,
        input_chars=input_chars,
        max_output_tokens=settings.JUDGE_MAX_TOKENS,
    )
    repair_fields: tuple[str, ...] = ()
    last_err: Exception | None = None

    for attempt_idx in range(2):
        try:
            prep = _prepare_dispatch_attempt(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                feature="judge",
                provider=providers.judge.provider_name,
                model=providers.judge.model_name,
                estimated_upper_nano_inr=est,
                is_paid_call=True,
            )
        except DomainError as exc:
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=None,
                code=exc.code,
                message=exc.message,
                resume_phase=Phase.JUDGING,
                retry_allowed=False,
                confirmed_not_accepted=True,
            )
            return
        if prep is None:
            return
        attempt_id, op_id, _owner_id, _payload = prep

        start = time.monotonic()
        try:
            result = providers.judge.grade(
                mode=mode,
                subject=subject,
                evidence=evidence,
                note=note,
                charge=charge,
                defence=defence,
                court_locale=court_locale,
                operation_id=op_id,
                repair_fields=repair_fields,
                reasoning_effort=settings.JUDGE_REASONING_EFFORT,
                max_tokens=settings.JUDGE_MAX_TOKENS,
            )
            latency_ms = int((time.monotonic() - start) * 1000)
            break
        except ProviderError as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            last_err = exc
            if exc.code == "invalid_output" and attempt_idx == 0:
                with db.write_transaction() as sess:
                    ledger.settle_attempt(
                        sess,
                        attempt_id=attempt_id,
                        units=UsageUnits(**exc.units) if exc.units else UsageUnits(),
                        latency_ms=latency_ms,
                        now=clock.now(),
                        charged_failure=True,
                        error_code=exc.code,
                    )
                repair_fields = tuple(getattr(exc, "fields", ("content",)))
                continue
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=attempt_id,
                code=exc.code,
                message=exc.message,
                resume_phase=Phase.JUDGING,
                retry_allowed=exc.confirmed_not_accepted and exc.retryable,
                ambiguous=exc.ambiguous_outcome,
                confirmed_not_accepted=exc.confirmed_not_accepted,
                charged_units=UsageUnits(**exc.units) if exc.units else None,
                latency_ms=latency_ms,
                is_402=exc.code == "credits_unavailable",
            )
            return
        except OutputContractError as exc:
            latency_ms = int((time.monotonic() - start) * 1000)
            last_err = exc
            if attempt_idx == 0:
                with db.write_transaction() as sess:
                    ledger.settle_attempt(
                        sess,
                        attempt_id=attempt_id,
                        units=UsageUnits(),
                        latency_ms=latency_ms,
                        now=clock.now(),
                        charged_failure=True,
                        error_code="invalid_output",
                    )
                repair_fields = exc.fields or ("content",)
                continue
            _fail_core_job(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                attempt_id=attempt_id,
                code="invalid_output",
                message="Judge failed to return a valid grounded verdict.",
                resume_phase=Phase.JUDGING,
                retry_allowed=False,
                charged_units=UsageUnits(),
                latency_ms=latency_ms,
            )
            return
    else:
        _fail_core_job(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            attempt_id=None,
            code="invalid_output",
            message=str(last_err or "Judge failed."),
            resume_phase=Phase.JUDGING,
            retry_allowed=False,
        )
        return

    now = clock.now()
    with db.write_transaction() as sess:
        ledger.settle_attempt(
            sess,
            attempt_id=attempt_id,
            units=result.usage,
            latency_ms=latency_ms,
            now=now,
        )
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if (
            case_row is None
            or case_row.phase != Phase.JUDGING.value
            or case_row.input_revision != job.revision
        ):
            job.state = JobState.CANCELLED.value
            return
        if sess.get(VerdictRow, case_row.id) is not None:
            job.state = JobState.SUCCEEDED.value
            return

        series = sess.get(SeriesRow, case_row.series_id)
        if series is None:
            job.state = JobState.CANCELLED.value
            return

        graded_at = now
        verdict_row = VerdictRow(
            case_id=case_row.id,
            assessment_json=result.verdict.model_dump_json(),
            total=result.verdict.total,
            missed_id=result.verdict.missed_id,
            model=result.model,
            rubric_version=rubric_for_mode(mode).value,
            prompt_version=settings.PROMPT_VERSION,
            graded_at=graded_at,
        )
        sess.add(verdict_row)

        if series.initial_verdict_at is None:
            series.initial_verdict_at = graded_at
        series.next_due_at = compute_next_due_at(
            initial_verdict_at=series.initial_verdict_at,
            completed_round=case_row.round,
            scheduled=series.scheduled,
            has_open_child=False,
        )

        # No automatic TTS synthesis on verdict commit per docs/CREDIT_POLICY.md!
        case_row.phase = Phase.DECIDED.value
        case_row.version += 1
        case_row.error_code = None
        case_row.error_json = None
        case_row.resume_phase = None
        case_row.retry_allowed = False
        job.state = JobState.SUCCEEDED.value
        job.lease_token = None
        job.lease_until = None


def _run_speak(
    db: Database,
    files: PrivateFileStore,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        payload = json.loads(job.payload_json or "{}")
        asset_id = str(payload.get("asset_id", ""))
        cache_id = payload.get("cache_id")
        scope = str(payload.get("scope", ""))
        text = str(payload.get("text", ""))
        language_code = str(payload.get("language_code", "en-IN"))
        speaker = str(payload.get("speaker", "simran_en_customer"))
        dict_id = payload.get("dict_id")

    est = estimate_upper_bound_nano_inr("tts", rate_card=ledger.rate_card, input_chars=len(text))
    try:
        prep = _prepare_dispatch_attempt(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            feature="tts",
            provider=providers.speech.provider_name,
            model=providers.speech.tts_model_name,
            estimated_upper_nano_inr=est,
            is_paid_call=True,
        )
    except DomainError as exc:
        _fail_aux_asset(
            db,
            ledger,
            clock,
            job_id,
            lease_token,
            asset_id,
            cache_id,
            None,
            exc.code,
            exc.message,
            False,
            True,
        )
        return
    if prep is None:
        return
    attempt_id, op_id, _owner_id, _ = prep

    start = time.monotonic()
    try:
        result = providers.speech.speak(
            text=text,
            language_code=language_code,
            speaker=speaker,
            dict_id=str(dict_id) if dict_id else None,
            operation_id=op_id,
        )
    except ProviderError as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        _fail_aux_asset(
            db,
            ledger,
            clock,
            job_id,
            lease_token,
            asset_id,
            cache_id,
            attempt_id,
            exc.code,
            exc.message,
            exc.ambiguous_outcome,
            exc.confirmed_not_accepted,
            charged_units=UsageUnits(**exc.units) if exc.units else None,
            latency_ms=latency_ms,
            is_402=exc.code == "credits_unavailable",
        )
        return

    latency_ms = int((time.monotonic() - start) * 1000)
    now = clock.now()
    saved_name = files.save_bytes(result.wav_bytes, extension="wav")
    keep_file = False

    with db.write_transaction() as sess:
        ledger.settle_attempt(
            sess,
            attempt_id=attempt_id,
            units=result.usage,
            latency_ms=latency_ms,
            now=now,
        )
        job = sess.get(JobRow, job_id)
        asset = sess.get(AssetRow, asset_id)
        if job is None or job.lease_token != lease_token or asset is None:
            if job is not None:
                job.state = JobState.CANCELLED.value
        else:
            # Verify owning case still exists (may have been deleted mid-TTS!).
            case_row = sess.get(CaseRow, asset.case_id)
            if case_row is None:
                job.state = JobState.CANCELLED.value
            else:
                expires = now + timedelta(hours=24)
                blob = BlobRow(
                    id=str(uuid.uuid4()),
                    scope=scope or f"private:{case_row.series_id}",
                    private_path=saved_name,
                    mime="audio/wav",
                    size_bytes=len(result.wav_bytes),
                    expires_at=expires,
                )
                sess.add(blob)
                sess.flush()
                asset.blob_id = blob.id
                asset.status = "ready"
                asset.error_json = None
                keep_file = True
                waiter_ids = payload.get("waiter_asset_ids")
                if isinstance(waiter_ids, list):
                    for wid in waiter_ids:
                        wasset = sess.get(AssetRow, str(wid))
                        if wasset is not None and sess.get(CaseRow, wasset.case_id) is not None:
                            wasset.blob_id = blob.id
                            wasset.status = "ready"
                            wasset.error_json = None
                if cache_id:
                    crow = sess.get(GenerationCacheRow, str(cache_id))
                    if crow is not None and crow.job_id == job.id:
                        crow.state = "ready"
                        crow.blob_id = blob.id
                        crow.expires_at = expires
                        crow.job_id = None
                # Also update any sibling assets waiting on this cache entry.
                job.state = JobState.SUCCEEDED.value
                job.lease_token = None
                job.lease_until = None

    if not keep_file:
        files.delete(saved_name)


def _fail_aux_asset(
    db: Database,
    ledger: CreditLedger,
    clock: Clock,
    job_id: str,
    lease_token: str,
    asset_id: str,
    cache_id: object,
    attempt_id: str | None,
    code: str,
    message: str,
    ambiguous: bool,
    confirmed_not_accepted: bool,
    *,
    charged_units: UsageUnits | None = None,
    latency_ms: int = 0,
    is_402: bool = False,
) -> None:
    now = clock.now()
    with db.write_transaction() as sess:
        if attempt_id:
            if ambiguous:
                ledger.mark_uncertain(
                    sess, attempt_id=attempt_id, error_code=code, latency_ms=latency_ms
                )
            elif charged_units is not None and any(v > 0 for v in charged_units.to_dict().values()):
                ledger.settle_attempt(
                    sess,
                    attempt_id=attempt_id,
                    units=charged_units,
                    latency_ms=latency_ms,
                    now=now,
                    charged_failure=True,
                    error_code=code,
                )
            elif confirmed_not_accepted:
                ledger.release_attempt(sess, attempt_id=attempt_id, error_code=code, now=now)
        if is_402:
            ledger.stop_daily_dispatch_for_402(sess, now=now)
        asset = sess.get(AssetRow, asset_id)
        if asset is not None:
            asset.status = "unavailable"
            asset.error_json = _error_json(code, message, retryable=False)
        job = sess.get(JobRow, job_id)
        if job is not None:
            wpayload = json.loads(job.payload_json or "{}")
            waiter_ids = wpayload.get("waiter_asset_ids")
            if isinstance(waiter_ids, list):
                for wid in waiter_ids:
                    wasset = sess.get(AssetRow, str(wid))
                    if wasset is not None:
                        wasset.status = "unavailable"
                        wasset.error_json = _error_json(code, message, retryable=False)
        if job is not None and job.lease_token == lease_token:
            job.state = (
                JobState.RECONCILIATION_PENDING.value if ambiguous else JobState.FAILED.value
            )
            job.error_code = code
            job.lease_token = None
            job.lease_until = None
        if cache_id:
            crow = sess.get(GenerationCacheRow, str(cache_id))
            if crow is not None and crow.state == "pending":
                sess.delete(crow)


def _run_prism(
    db: Database,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        if case_row is None or case_row.phase == Phase.DECIDED.value:
            with db.write_transaction() as ws:
                j = ws.get(JobRow, job_id)
                if j is not None:
                    j.state = JobState.CANCELLED.value
            return
        charge = _load_charge(case_row)
        question = charge.question if charge else ""
        transcript = case_row.transcript or ""

    est = estimate_upper_bound_nano_inr(
        "prism",
        rate_card=ledger.rate_card,
        input_chars=len(question) + len(transcript),
    )
    try:
        prep = _prepare_dispatch_attempt(
            db=db,
            ledger=ledger,
            clock=clock,
            job_id=job_id,
            lease_token=lease_token,
            feature="prism",
            provider=providers.reaction.provider_name,
            model=providers.reaction.model_name,
            estimated_upper_nano_inr=est,
            is_paid_call=True,
        )
    except DomainError as exc:
        with db.write_transaction() as sess:
            job = sess.get(JobRow, job_id)
            if job is not None:
                job.state = JobState.FAILED.value
                job.error_code = exc.code
                case_row = sess.get(CaseRow, job.case_id)
                if case_row is not None:
                    case_row.reaction_error_json = _error_json(exc.code, exc.message)
        return
    if prep is None:
        return
    attempt_id, op_id, _owner_id, _ = prep

    start = time.monotonic()
    try:
        result = providers.reaction.check(
            question=question,
            transcript=transcript,
            operation_id=op_id,
            timeout_seconds=settings.PRISM_DEADLINE_SECONDS,
        )
    except ProviderError as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        with db.write_transaction() as sess:
            if exc.ambiguous_outcome:
                ledger.mark_uncertain(
                    sess, attempt_id=attempt_id, error_code=exc.code, latency_ms=latency_ms
                )
            elif exc.confirmed_not_accepted:
                ledger.release_attempt(
                    sess, attempt_id=attempt_id, error_code=exc.code, now=clock.now()
                )
            else:
                ledger.settle_attempt(
                    sess,
                    attempt_id=attempt_id,
                    units=UsageUnits(**exc.units) if exc.units else UsageUnits(),
                    latency_ms=latency_ms,
                    now=clock.now(),
                    charged_failure=True,
                    error_code=exc.code,
                )
            job = sess.get(JobRow, job_id)
            if job is not None and job.lease_token == lease_token:
                job.state = JobState.FAILED.value
                job.error_code = exc.code
                case_row = sess.get(CaseRow, job.case_id)
                if case_row is not None:
                    case_row.reaction_error_json = _error_json(exc.code, exc.message)
        return

    latency_ms = int((time.monotonic() - start) * 1000)
    with db.write_transaction() as sess:
        ledger.settle_attempt(
            sess,
            attempt_id=attempt_id,
            units=result.usage,
            latency_ms=latency_ms,
            now=clock.now(),
        )
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        case_row = sess.get(CaseRow, job.case_id)
        # Never overwrite verdict or mutate command version; drop reaction if elapsed past deadline or already decided.
        if (
            case_row is not None
            and case_row.reaction is None
            and (time.monotonic() - start) <= settings.PRISM_DEADLINE_SECONDS
        ):
            case_row.reaction = result.reaction.value
            case_row.reaction_error_json = None
        job.state = JobState.SUCCEEDED.value
        job.lease_token = None
        job.lease_until = None


def _run_caption(
    db: Database,
    ledger: CreditLedger,
    providers: ProviderBundle,
    settings: Settings,
    clock: Clock,
    job_id: str,
    lease_token: str,
) -> None:
    with db.session() as sess:
        job = sess.get(JobRow, job_id)
        if job is None or job.lease_token != lease_token:
            return
        payload = json.loads(job.payload_json or "{}")
        caption_id = str(payload.get("caption_id", ""))
        source_text = str(payload.get("source_text", ""))
        source_locale = str(payload.get("source_locale", "en-IN"))
        target_locale = str(payload.get("target_locale", "en-IN"))
        romanize = bool(payload.get("romanize", False))
        caption = sess.get(CaptionRow, caption_id)
        if caption is None:
            return
        existing_translated = caption.translated_text

    working_text = existing_translated or source_text

    # Step 1: Translate only if target_locale != source_locale and not already translated.
    if target_locale != source_locale and existing_translated is None:
        est = estimate_upper_bound_nano_inr(
            "translate", rate_card=ledger.rate_card, input_chars=len(source_text)
        )
        try:
            prep = _prepare_dispatch_attempt(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                feature="translate",
                provider=providers.language.provider_name,
                model=providers.language.translate_model_name,
                estimated_upper_nano_inr=est,
                is_paid_call=True,
            )
        except DomainError as exc:
            _fail_caption(
                db,
                ledger,
                clock,
                job_id,
                lease_token,
                caption_id,
                None,
                exc.code,
                exc.message,
                False,
                True,
            )
            return
        if prep is None:
            return
        t_attempt_id, t_op_id, _owner, _ = prep
        t_start = time.monotonic()
        try:
            t_res = providers.language.translate(
                text=source_text,
                source_locale=source_locale,
                target_locale=target_locale,
                operation_id=t_op_id,
            )
        except ProviderError as exc:
            t_lat = int((time.monotonic() - t_start) * 1000)
            _fail_caption(
                db,
                ledger,
                clock,
                job_id,
                lease_token,
                caption_id,
                t_attempt_id,
                exc.code,
                exc.message,
                exc.ambiguous_outcome,
                exc.confirmed_not_accepted,
                latency_ms=t_lat,
            )
            return
        t_lat = int((time.monotonic() - t_start) * 1000)
        working_text = t_res.text
        with db.write_transaction() as sess:
            ledger.settle_attempt(
                sess, attempt_id=t_attempt_id, units=t_res.usage, latency_ms=t_lat, now=clock.now()
            )
            cap = sess.get(CaptionRow, caption_id)
            if cap is not None:
                cap.translated_text = working_text

    # Step 2: Romanize only when requested and target is Indic (non-en-IN).
    if romanize and target_locale != "en-IN":
        est = estimate_upper_bound_nano_inr(
            "transliterate", rate_card=ledger.rate_card, input_chars=len(working_text)
        )
        try:
            prep = _prepare_dispatch_attempt(
                db=db,
                ledger=ledger,
                clock=clock,
                job_id=job_id,
                lease_token=lease_token,
                feature="transliterate",
                provider=providers.language.provider_name,
                model=providers.language.translate_model_name,
                estimated_upper_nano_inr=est,
                is_paid_call=True,
                allow_extra=True,  # Separate second logical operation after translation.
            )
        except DomainError as exc:
            _fail_caption(
                db,
                ledger,
                clock,
                job_id,
                lease_token,
                caption_id,
                None,
                exc.code,
                exc.message,
                False,
                True,
            )
            return
        if prep is None:
            return
        r_attempt_id, r_op_id, _owner, _ = prep
        r_start = time.monotonic()
        try:
            r_res = providers.language.romanize(
                text=working_text,
                source_locale=target_locale,
                operation_id=r_op_id,
            )
        except ProviderError as exc:
            r_lat = int((time.monotonic() - r_start) * 1000)
            # Retain successful translation even if romanization fails!
            _fail_caption(
                db,
                ledger,
                clock,
                job_id,
                lease_token,
                caption_id,
                r_attempt_id,
                exc.code,
                exc.message,
                exc.ambiguous_outcome,
                exc.confirmed_not_accepted,
                latency_ms=r_lat,
            )
            return
        r_lat = int((time.monotonic() - r_start) * 1000)
        final_text = r_res.text
        with db.write_transaction() as sess:
            ledger.settle_attempt(
                sess, attempt_id=r_attempt_id, units=r_res.usage, latency_ms=r_lat, now=clock.now()
            )
            cap = sess.get(CaptionRow, caption_id)
            if cap is not None:
                cap.status = "ready"
                cap.text = final_text
                cap.error_json = None
            job = sess.get(JobRow, job_id)
            if job is not None and job.lease_token == lease_token:
                job.state = JobState.SUCCEEDED.value
                job.lease_token = None
                job.lease_until = None
        return

    with db.write_transaction() as sess:
        cap = sess.get(CaptionRow, caption_id)
        if cap is not None:
            cap.status = "ready"
            cap.text = working_text
            cap.error_json = None
        job = sess.get(JobRow, job_id)
        if job is not None and job.lease_token == lease_token:
            job.state = JobState.SUCCEEDED.value
            job.lease_token = None
            job.lease_until = None


def _fail_caption(
    db: Database,
    ledger: CreditLedger,
    clock: Clock,
    job_id: str,
    lease_token: str,
    caption_id: str,
    attempt_id: str | None,
    code: str,
    message: str,
    ambiguous: bool,
    confirmed_not_accepted: bool,
    *,
    latency_ms: int = 0,
) -> None:
    now = clock.now()
    with db.write_transaction() as sess:
        if attempt_id:
            if ambiguous:
                ledger.mark_uncertain(
                    sess, attempt_id=attempt_id, error_code=code, latency_ms=latency_ms
                )
            elif confirmed_not_accepted:
                ledger.release_attempt(sess, attempt_id=attempt_id, error_code=code, now=now)
        cap = sess.get(CaptionRow, caption_id)
        if cap is not None:
            cap.status = "unavailable"
            cap.error_json = _error_json(code, message)
        job = sess.get(JobRow, job_id)
        if job is not None and job.lease_token == lease_token:
            job.state = (
                JobState.RECONCILIATION_PENDING.value if ambiguous else JobState.FAILED.value
            )
            job.error_code = code
            job.lease_token = None
            job.lease_until = None
