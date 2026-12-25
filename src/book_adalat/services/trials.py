from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from book_adalat.config import Settings
from book_adalat.domain.appeals import (
    MAX_ROUND,
    compute_advance_offset_seconds,
    compute_is_due,
    compute_next_due_at,
)
from book_adalat.domain.cache_keys import (
    build_playback_cache_payload,
    build_question_cache_payload,
    compute_cache_digest,
)
from book_adalat.domain.clock import Clock
from book_adalat.domain.entities import (
    Charge,
    EvidenceLine,
    JobKind,
    JobState,
    Locale,
    MediaKind,
    MediaStatus,
    Mode,
    Phase,
    Source,
)
from book_adalat.domain.errors import (
    AuthError,
    ConflictError,
    DomainError,
    ForbiddenError,
    NotFoundError,
    PreconditionFailedError,
    PreconditionRequiredError,
    ValidationDomainError,
)
from book_adalat.domain.evidence import ground_keyterms, resolve_quote, segment_evidence
from book_adalat.domain.pricing import estimate_upper_bound_nano_inr
from book_adalat.domain.transitions import compute_allowed_actions, ensure_transition_allowed
from book_adalat.services.ledger import CreditLedger
from book_adalat.services.media_safety import (
    find_media_binary,
    normalize_audio_upload,
    validate_and_clean_image,
)
from book_adalat.services.ports import ProviderBundle
from book_adalat.services.starters import (
    choose_starter_card,
    list_public_starter_previews,
    load_sample_fixture,
)
from book_adalat.storage.database import Database
from book_adalat.storage.models import (
    AssetRow,
    BlobRow,
    CaptionRow,
    CaseRow,
    GenerationCacheRow,
    JobRow,
    RequestRow,
    RevokedIdRow,
    SeriesRow,
    SessionRow,
    VerdictRow,
)
from book_adalat.storage.private_files import PrivateFileStore

MAX_NOTE_CHARS = 1500
MAX_DEFENCE_CHARS = 1500
MAX_QUESTION_CHARS = 350
MIN_QUESTION_CHARS = 10
MAX_SUBJECT_CHARS = 80
IDEMPOTENCY_TTL_HOURS = 24
UPLOAD_TTL_HOURS = 1
CACHE_TTL_DAYS = 7
REVOKED_TTL_DAYS = 30
LAUNCH_LOCALES = ("en-IN", "hi-IN")
LAUNCH_MODES = ("nonfiction", "fiction", "reflection")


def _sha256_hex(raw: str | bytes) -> str:
    data = raw.encode("utf-8") if isinstance(raw, str) else raw
    return hashlib.sha256(data).hexdigest()


def _format_rfc3339(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat().replace("+00:00", "Z")


def _normalize_text(raw: str) -> str:
    return unicodedata.normalize("NFC", raw.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _validate_note(raw: str) -> str:
    cleaned = _normalize_text(raw)
    if not cleaned:
        raise ValidationDomainError("Note cannot be blank.", code="invalid_note", fields=("note",))
    if len(cleaned) > MAX_NOTE_CHARS:
        raise ValidationDomainError(
            f"Note must be at most {MAX_NOTE_CHARS} characters.",
            code="invalid_note",
            fields=("note",),
        )
    return cleaned


def _validate_defence(raw: str) -> str:
    cleaned = _normalize_text(raw)
    if not cleaned:
        raise ValidationDomainError(
            "Defence cannot be blank.", code="invalid_defence", fields=("text",)
        )
    if len(cleaned) > MAX_DEFENCE_CHARS:
        raise ValidationDomainError(
            f"Defence must be at most {MAX_DEFENCE_CHARS} characters.",
            code="invalid_defence",
            fields=("text",),
        )
    return cleaned


def _validate_subject(mode: Mode, raw: str | None) -> str | None:
    if mode == Mode.FICTION:
        if raw is None:
            raise ValidationDomainError(
                "Fiction cases require a subject (1-80 characters).",
                code="invalid_subject",
                fields=("subject",),
            )
        cleaned = _normalize_text(raw)
        if not cleaned or len(cleaned) > MAX_SUBJECT_CHARS:
            raise ValidationDomainError(
                f"Fiction subject must be 1-{MAX_SUBJECT_CHARS} characters.",
                code="invalid_subject",
                fields=("subject",),
            )
        return cleaned
    if raw is None:
        return None
    cleaned = _normalize_text(raw)
    if not cleaned:
        return None
    if len(cleaned) > MAX_SUBJECT_CHARS:
        raise ValidationDomainError(
            f"Subject must be at most {MAX_SUBJECT_CHARS} characters.",
            code="invalid_subject",
            fields=("subject",),
        )
    return cleaned


def _validate_question(raw: str) -> str:
    cleaned = _normalize_text(raw)
    if len(cleaned) < MIN_QUESTION_CHARS or len(cleaned) > MAX_QUESTION_CHARS:
        raise ValidationDomainError(
            f"Question must be {MIN_QUESTION_CHARS}-{MAX_QUESTION_CHARS} characters.",
            code="invalid_question",
            fields=("question",),
        )
    return cleaned


def _compute_request_digest(
    *,
    method: str,
    path: str,
    fields: dict[str, Any],
    if_match_version: int | None,
    file_sha256: str | None = None,
) -> str:
    canonical = json.dumps(
        {
            "method": method.upper(),
            "path": path,
            "fields": fields,
            "if_match": if_match_version,
            "file_sha256": file_sha256,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return _sha256_hex(canonical)


def _derive_csrf_token(session_token: str, secret: bytes) -> str:
    return hmac.new(secret, f"csrf:{session_token}".encode(), hashlib.sha256).hexdigest()


@dataclass(frozen=True, slots=True)
class SessionInfo:
    session_id: str
    raw_token: str | None
    csrf_token: str
    expires_at: datetime
    capabilities: dict[str, Any]
    is_new: bool


@dataclass(frozen=True, slots=True)
class CommandResult:
    status_code: int
    snapshot: dict[str, Any]
    replayed: bool = False


class TrialService:
    """Application command and query service keeping domain logic free of HTTP/SQLite/SDK details."""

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

    # ------------------------------------------------------------------
    # Capabilities & Starters
    # ------------------------------------------------------------------

    def capabilities_for(
        self, sess: Session, owner_id: str | None, now: datetime
    ) -> dict[str, Any]:
        paid_available = False
        if owner_id is not None:
            paid_available = self.ledger.has_paid_capacity(sess, owner_id=owner_id, now=now)
        else:
            paid_available = (
                not self.ledger.rate_card.is_expired(now)
                and self.settings.daily_budget_nano_inr > 0
                and self.settings.session_budget_nano_inr > 0
            )
        sample_available = True
        try:
            load_sample_fixture()
        except OSError:
            sample_available = False

        return {
            "modes": list(LAUNCH_MODES),
            "locales": list(LAUNCH_LOCALES),
            "sample_available": sample_available,
            "local_practice_available": sample_available,
            "paid_available": paid_available,
            "budgets_configured": self.settings.daily_budget_nano_inr > 0
            and self.settings.session_budget_nano_inr > 0,
            "rate_card_expired": self.ledger.rate_card.is_expired(now),
            "rate_card_expires_at": self.ledger.rate_card.expires_at.isoformat(),
            "recording_available": bool(
                find_media_binary("ffmpeg") and find_media_binary("ffprobe")
            ),
            "provider_mode": self.settings.PROVIDER_MODE,
            "demo_clock_enabled": self.settings.DEMO_CLOCK_ENABLED,
            "prism_enabled": self.settings.PRISM_ENABLED,
            "captions_enabled": self.settings.CAPTIONS_ENABLED,
            "speech_voices_configured": {
                "en-IN": {
                    "prosecutor": bool(self.settings.speaker_for("en-IN", "prosecutor")),
                    "judge": bool(self.settings.speaker_for("en-IN", "judge")),
                },
                "hi-IN": {
                    "prosecutor": bool(self.settings.speaker_for("hi-IN", "prosecutor")),
                    "judge": bool(self.settings.speaker_for("hi-IN", "judge")),
                },
            },
            "gemini_enabled": False,
        }

    def list_starters(self, *, locale: str | None = None) -> list[dict[str, Any]]:
        if locale is not None and locale not in LAUNCH_LOCALES:
            raise ValidationDomainError(
                "Unsupported locale.", code="invalid_locale", fields=("locale",)
            )
        return list_public_starter_previews(locale=locale)

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    def create_or_resume_session(self, existing_cookie_token: str | None) -> SessionInfo:
        now = self.clock.now()
        ttl = timedelta(days=self.settings.SESSION_TTL_DAYS)
        with self.db.write_transaction() as sess:
            if existing_cookie_token:
                digest = _sha256_hex(existing_cookie_token)
                row = sess.scalars(
                    select(SessionRow).where(SessionRow.token_digest == digest)
                ).first()
                if row is not None and row.expires_at > now:
                    row.expires_at = now + ttl
                    csrf = _derive_csrf_token(
                        existing_cookie_token, self.settings.effective_cache_hmac_secret
                    )
                    return SessionInfo(
                        session_id=row.id,
                        raw_token=existing_cookie_token,
                        csrf_token=csrf,
                        expires_at=row.expires_at,
                        capabilities=self.capabilities_for(sess, row.id, now),
                        is_new=False,
                    )

            raw_token = secrets.token_urlsafe(32)
            csrf = _derive_csrf_token(raw_token, self.settings.effective_cache_hmac_secret)
            row = SessionRow(
                id=str(uuid.uuid4()),
                token_digest=_sha256_hex(raw_token),
                csrf_digest=_sha256_hex(csrf),
                expires_at=now + ttl,
            )
            sess.add(row)
            sess.flush()
            return SessionInfo(
                session_id=row.id,
                raw_token=raw_token,
                csrf_token=csrf,
                expires_at=row.expires_at,
                capabilities=self.capabilities_for(sess, row.id, now),
                is_new=True,
            )

    def authenticate(self, cookie_token: str | None) -> SessionRow:
        if not cookie_token:
            raise AuthError("Session cookie missing.")
        now = self.clock.now()
        digest = _sha256_hex(cookie_token)
        with self.db.session() as sess:
            row = sess.scalars(select(SessionRow).where(SessionRow.token_digest == digest)).first()
            if row is None or row.expires_at <= now:
                raise AuthError("Session expired or invalid.")
            return row

    def verify_csrf(self, session_row: SessionRow, csrf_header: str | None) -> None:
        if not csrf_header:
            raise ForbiddenError("X-CSRF-Token header is required.", code="csrf_invalid")
        supplied = _sha256_hex(csrf_header)
        if not hmac.compare_digest(supplied, session_row.csrf_digest):
            raise ForbiddenError("Invalid CSRF token.", code="csrf_invalid")

    def delete_session(self, owner_id: str) -> None:
        now = self.clock.now()
        paths_to_delete: list[str] = []
        with self.db.write_transaction() as sess:
            srow = sess.get(SessionRow, owner_id)
            if srow is None:
                return
            self.ledger.detach_scope_for_deletion(sess, owner_id=owner_id, now=now)
            series_ids = sess.scalars(
                select(SeriesRow.id).where(SeriesRow.owner_id == owner_id)
            ).all()
            revoked_exp = now + timedelta(days=REVOKED_TTL_DAYS)
            sess.merge(
                RevokedIdRow(id=owner_id, kind="session", revoked_at=now, expires_at=revoked_exp)
            )
            for sid in series_ids:
                sess.merge(
                    RevokedIdRow(id=sid, kind="series", revoked_at=now, expires_at=revoked_exp)
                )
                scope = f"private:{sid}"
                for crow in sess.scalars(
                    select(GenerationCacheRow).where(GenerationCacheRow.scope == scope)
                ).all():
                    sess.delete(crow)
                for brow in sess.scalars(select(BlobRow).where(BlobRow.scope == scope)).all():
                    paths_to_delete.append(brow.private_path)
                    sess.delete(brow)
            sess.delete(srow)
        for path in paths_to_delete:
            self.files.delete(path)

    # ------------------------------------------------------------------
    # Internal Helpers: Idempotency, Ownership, Snapshot
    # ------------------------------------------------------------------

    def _lookup_idempotency(
        self,
        sess: Session,
        *,
        owner_id: str,
        key: str,
        digest: str,
        expected_target_case_id: str | None = None,
    ) -> CommandResult | None:
        now = self.clock.now()
        req = sess.get(RequestRow, (owner_id, key))
        if req is None:
            return None
        if req.expires_at <= now:
            sess.delete(req)
            sess.flush()
            return None
        if expected_target_case_id is not None and req.target_case_id != expected_target_case_id:
            raise ConflictError(
                "Idempotency-Key already used with a different request.",
                code="idempotency_conflict",
            )
        if not hmac.compare_digest(req.request_digest, digest):
            raise ConflictError(
                "Idempotency-Key already used with a different request.",
                code="idempotency_conflict",
            )
        case_row = sess.get(CaseRow, req.result_case_id)
        if case_row is None:
            raise NotFoundError("Referenced case no longer exists.")
        series = sess.get(SeriesRow, case_row.series_id)
        if series is None or series.owner_id != owner_id:
            raise NotFoundError("Referenced case no longer exists.")
        return CommandResult(
            status_code=req.status_code,
            snapshot=self._build_snapshot(sess, case_row, series, now),
            replayed=True,
        )

    def _record_idempotency(
        self,
        sess: Session,
        *,
        owner_id: str,
        key: str,
        digest: str,
        target_case_id: str | None,
        result_case_id: str,
        status_code: int,
        result_version: int,
    ) -> None:
        now = self.clock.now()
        sess.add(
            RequestRow(
                owner_id=owner_id,
                key=key,
                request_digest=digest,
                target_case_id=target_case_id,
                result_case_id=result_case_id,
                status_code=status_code,
                result_version=result_version,
                expires_at=now + timedelta(hours=IDEMPOTENCY_TTL_HOURS),
            )
        )

    def _get_owned_case(
        self, sess: Session, *, owner_id: str, case_id: str
    ) -> tuple[CaseRow, SeriesRow]:
        case_row = sess.get(CaseRow, case_id)
        if case_row is None:
            raise NotFoundError("Case not found.")
        series = sess.get(SeriesRow, case_row.series_id)
        if series is None or series.owner_id != owner_id:
            raise NotFoundError("Case not found.")
        return case_row, series

    def _check_if_match(self, case_row: CaseRow, if_match_version: int | None) -> None:
        if if_match_version is None:
            raise PreconditionRequiredError()
        if case_row.version != if_match_version:
            raise PreconditionFailedError(
                f"Expected version {case_row.version}, received {if_match_version}."
            )

    def _is_latest_round(self, sess: Session, case_row: CaseRow) -> bool:
        max_round = sess.scalar(
            select(func.max(CaseRow.round)).where(CaseRow.series_id == case_row.series_id)
        )
        return max_round is None or case_row.round == int(max_round)

    def _active_media_status(
        self,
        sess: Session,
        case_row: CaseRow,
        kind: MediaKind,
        now: datetime,
    ) -> tuple[str, dict[str, Any] | None]:
        rev = case_row.charge_revision if kind == MediaKind.CHARGE else 1
        asset = sess.scalars(
            select(AssetRow)
            .where(
                AssetRow.case_id == case_row.id,
                AssetRow.kind == kind.value,
                AssetRow.revision == rev,
            )
            .order_by(AssetRow.generation.desc())
        ).first()
        if asset is None:
            return MediaStatus.ABSENT.value, None
        if asset.status == MediaStatus.READY.value:
            if not asset.blob_id:
                return MediaStatus.EXPIRED.value, None
            blob = sess.get(BlobRow, asset.blob_id)
            if blob is None or blob.expires_at <= now:
                return MediaStatus.EXPIRED.value, None
        err = json.loads(asset.error_json) if asset.error_json else None
        return asset.status, err

    def _build_snapshot(
        self,
        sess: Session,
        case_row: CaseRow,
        series: SeriesRow,
        now: datetime,
    ) -> dict[str, Any]:
        evidence = json.loads(case_row.evidence_json or "[]")
        charge_raw = json.loads(case_row.charge_json) if case_row.charge_json else None
        charge_out: dict[str, str | None] | None = None
        if charge_raw is not None:
            charge_out = {
                "line_id": charge_raw.get("line_id"),
                "quote": charge_raw.get("quote"),
                "question": charge_raw.get("question"),
            }

        verdict_row = sess.get(VerdictRow, case_row.id)
        verdict_out: dict[str, Any] | None = None
        if verdict_row is not None:
            verdict_out = json.loads(verdict_row.assessment_json)

        aux_errors: dict[str, Any] = {}
        media_out: dict[str, str] = {}
        for mkind in (MediaKind.CHARGE, MediaKind.VERDICT):
            mstatus, merr = self._active_media_status(sess, case_row, mkind, now)
            media_out[mkind.value] = mstatus
            if merr is not None and mstatus == MediaStatus.UNAVAILABLE.value:
                aux_errors[mkind.value] = merr

        if case_row.reaction_error_json:
            aux_errors["reaction"] = json.loads(case_row.reaction_error_json)

        caption_rows = sess.scalars(
            select(CaptionRow)
            .where(CaptionRow.case_id == case_row.id)
            .order_by(CaptionRow.created_at.asc())
        ).all()
        captions_out: list[dict[str, Any]] = []
        for crow in caption_rows:
            captions_out.append(
                {
                    "kind": crow.kind,
                    "target_locale": crow.target_locale,
                    "romanize": crow.romanize,
                    "status": crow.status,
                    "text": crow.text,
                }
            )
            if crow.error_json and crow.status == "unavailable":
                script_tag = "roman" if crow.romanize else "native"
                aux_errors[f"caption:{crow.kind}:{crow.target_locale}:{script_tag}"] = json.loads(
                    crow.error_json
                )

        is_latest = self._is_latest_round(sess, case_row)
        next_due_at = series.next_due_at if is_latest else None
        is_due = compute_is_due(
            now=now,
            next_due_at=next_due_at,
            demo=series.demo,
            demo_offset_seconds=series.demo_offset_seconds,
            is_latest_round=is_latest,
        )
        has_future_due = bool(next_due_at is not None and not is_due)
        resume_phase = Phase(case_row.resume_phase) if case_row.resume_phase else None
        allowed = compute_allowed_actions(
            phase=Phase(case_row.phase),
            mode=Mode(series.mode),
            source=Source(case_row.source),
            round_number=case_row.round,
            is_latest_round=is_latest,
            demo=series.demo,
            demo_clock_enabled=self.settings.DEMO_CLOCK_ENABLED,
            has_future_due=has_future_due,
            error_code=case_row.error_code,
            resume_phase=resume_phase,
            retry_allowed=case_row.retry_allowed,
        )

        return {
            "id": case_row.id,
            "series_id": series.id,
            "round": case_row.round,
            "version": case_row.version,
            "phase": case_row.phase,
            "mode": series.mode,
            "subject": series.subject,
            "speech": series.speech,
            "scheduled": series.scheduled,
            "note": case_row.note,
            "source": case_row.source,
            "demo": series.demo,
            "page_locale": case_row.page_locale,
            "court_locale": case_row.court_locale,
            "evidence": evidence,
            "charge": charge_out,
            "transcript": case_row.transcript,
            "reaction": case_row.reaction,
            "warnings": json.loads(case_row.warnings_json or "[]"),
            "auxiliary_errors": aux_errors,
            "verdict": verdict_out,
            "media": media_out,
            "captions": captions_out,
            "next_due_at": _format_rfc3339(next_due_at),
            "is_due": is_due,
            "error": json.loads(case_row.error_json) if case_row.error_json else None,
            "allowed_actions": allowed,
        }

    def _enqueue_charge_with_cache(
        self,
        sess: Session,
        *,
        case_row: CaseRow,
        series: SeriesRow,
        owner_id: str,
        evidence: list[dict[str, str]],
        note: str | None,
        prior_miss: str | None,
        excluded_questions: list[str],
        appeal_intent: bool,
        now: datetime,
    ) -> tuple[bool, str | None]:
        """Try scoped question cache; otherwise reserve budget and enqueue CHARGE job.

        Returns (cache_hit_ready, job_id).
        """
        is_public = bool(
            case_row.public_cache_eligible
            and self.settings.ALLOW_PUBLIC_SAMPLE_CACHE
            and not appeal_intent
        )
        scope = "public" if is_public else f"private:{series.id}"
        payload_spec = build_question_cache_payload(
            provider=self.providers.prosecutor.provider_name,
            model=self.providers.prosecutor.model_name,
            mode=series.mode,
            subject=series.subject,
            court_locale=case_row.court_locale,
            page_locale=case_row.page_locale,
            prompt_version=self.settings.PROMPT_VERSION,
            schema_version=self.settings.SCHEMA_VERSION,
            max_tokens=self.settings.PROSECUTOR_MAX_TOKENS,
            evidence=evidence,
            note=note,
            prior_miss=prior_miss,
            excluded_questions=excluded_questions,
            appeal_intent=appeal_intent,
        )
        digest = compute_cache_digest(
            is_public=is_public,
            payload=payload_spec,
            series_id=None if is_public else series.id,
            hmac_secret=None if is_public else self.settings.effective_cache_hmac_secret,
            hmac_version=self.settings.CACHE_HMAC_VERSION,
        )
        existing = sess.scalars(
            select(GenerationCacheRow).where(
                GenerationCacheRow.scope == scope,
                GenerationCacheRow.feature == "prosecutor",
                GenerationCacheRow.digest == digest,
            )
        ).first()
        if existing is not None and existing.expires_at <= now:
            sess.delete(existing)
            sess.flush()
            existing = None
        if existing is not None and existing.state == "ready" and existing.payload_json:
            cached_charge = Charge.model_validate_json(existing.payload_json)
            case_row.charge_json = cached_charge.model_dump_json()
            case_row.charge_revision += 1
            case_row.phase = Phase.CHARGE_REVIEW.value
            self.ledger.record_cache_hit(
                sess,
                provider=self.providers.prosecutor.provider_name,
                feature="prosecutor",
                model=self.providers.prosecutor.model_name,
                now=now,
            )
            return True, None

        input_chars = len(note or "") + sum(len(item["text"]) for item in evidence)
        est = estimate_upper_bound_nano_inr(
            "prosecutor",
            rate_card=self.ledger.rate_card,
            input_chars=input_chars,
            max_output_tokens=self.settings.PROSECUTOR_MAX_TOKENS,
        )
        job_id = str(uuid.uuid4())
        op_id = str(uuid.uuid4())
        cache_id: str | None = None
        if existing is None:
            crow = GenerationCacheRow(
                id=str(uuid.uuid4()),
                scope=scope,
                feature="prosecutor",
                digest=digest,
                state="pending",
                job_id=job_id,
                revision=case_row.input_revision,
                expires_at=now + timedelta(days=CACHE_TTL_DAYS),
            )
            sess.add(crow)
            sess.flush()
            cache_id = crow.id

        # Check and reserve paid budget BEFORE accepting (no queued retry on 429!).
        self.ledger.reserve_attempt(
            sess,
            operation_id=op_id,
            job_id=None,
            owner_id=owner_id,
            series_id=series.id,
            feature="prosecutor",
            provider=self.providers.prosecutor.provider_name,
            model=self.providers.prosecutor.model_name,
            estimated_upper_nano_inr=est,
            now=now,
            is_paid_call=True,
        )
        job = JobRow(
            id=job_id,
            case_id=case_row.id,
            kind=JobKind.CHARGE.value,
            variant="default",
            revision=case_row.input_revision,
            operation_id=op_id,
            state=JobState.QUEUED.value,
            run_after=now,
            payload_json=json.dumps({"cache_id": cache_id}),
        )
        sess.add(job)
        sess.flush()
        # Attach job_id to prepared attempt.
        from book_adalat.storage.models import AttemptRow

        attempt = sess.scalars(select(AttemptRow).where(AttemptRow.operation_id == op_id)).first()
        if attempt is not None:
            attempt.job_id = job.id
        return False, job_id

    def _enqueue_judge_and_optional_prism(
        self,
        sess: Session,
        *,
        case_row: CaseRow,
        series: SeriesRow,
        owner_id: str,
        reaction_requested: bool,
        now: datetime,
    ) -> None:
        evidence = json.loads(case_row.evidence_json or "[]")
        charge = Charge.model_validate_json(case_row.charge_json) if case_row.charge_json else None
        defence = case_row.transcript or ""
        input_chars = (
            len(case_row.note or "")
            + len(defence)
            + (len(charge.question) if charge else 0)
            + sum(len(item["text"]) for item in evidence)
        )
        est = estimate_upper_bound_nano_inr(
            "judge",
            rate_card=self.ledger.rate_card,
            input_chars=input_chars,
            max_output_tokens=self.settings.JUDGE_MAX_TOKENS,
        )
        judge_op_id = str(uuid.uuid4())
        judge_job_id = str(uuid.uuid4())

        self.ledger.reserve_attempt(
            sess,
            operation_id=judge_op_id,
            job_id=None,
            owner_id=owner_id,
            series_id=series.id,
            feature="judge",
            provider=self.providers.judge.provider_name,
            model=self.providers.judge.model_name,
            estimated_upper_nano_inr=est,
            now=now,
            is_paid_call=True,
        )
        judge_job = JobRow(
            id=judge_job_id,
            case_id=case_row.id,
            kind=JobKind.JUDGE.value,
            variant="default",
            revision=case_row.input_revision,
            operation_id=judge_op_id,
            state=JobState.QUEUED.value,
            run_after=now,
            payload_json="{}",
        )
        sess.add(judge_job)
        sess.flush()

        from book_adalat.storage.models import AttemptRow

        j_attempt = sess.scalars(
            select(AttemptRow).where(AttemptRow.operation_id == judge_op_id)
        ).first()
        if j_attempt is not None:
            j_attempt.job_id = judge_job.id

        # Optional Prism: requires BOTH operator enablement AND explicit request consent AND affordable budget.
        case_row.reaction_requested = bool(reaction_requested)
        if reaction_requested and self.settings.PRISM_ENABLED:
            p_est = estimate_upper_bound_nano_inr(
                "prism",
                rate_card=self.ledger.rate_card,
                input_chars=(len(charge.question) if charge else 0) + len(defence),
            )
            prism_op_id = str(uuid.uuid4())
            prism_job_id = str(uuid.uuid4())
            try:
                self.ledger.reserve_attempt(
                    sess,
                    operation_id=prism_op_id,
                    job_id=None,
                    owner_id=owner_id,
                    series_id=series.id,
                    feature="prism",
                    provider=self.providers.reaction.provider_name,
                    model=self.providers.reaction.model_name,
                    estimated_upper_nano_inr=p_est,
                    now=now,
                    is_paid_call=True,
                )
            except Exception:
                # Skip Prism cleanly when unaffordable; never block Judge!
                return
            prism_job = JobRow(
                id=prism_job_id,
                case_id=case_row.id,
                kind=JobKind.PRISM.value,
                variant="default",
                revision=case_row.input_revision,
                operation_id=prism_op_id,
                state=JobState.QUEUED.value,
                run_after=now - timedelta(milliseconds=1),
                payload_json="{}",
            )
            sess.add(prism_job)
            sess.flush()
            p_attempt = sess.scalars(
                select(AttemptRow).where(AttemptRow.operation_id == prism_op_id)
            ).first()
            if p_attempt is not None:
                p_attempt.job_id = prism_job.id

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_case_snapshot(self, *, owner_id: str, case_id: str) -> dict[str, Any]:
        now = self.clock.now()
        with self.db.session() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            return self._build_snapshot(sess, case_row, series, now)

    def list_cases(
        self,
        *,
        owner_id: str,
        due_only: bool = False,
        cursor: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        now = self.clock.now()
        if limit < 1 or limit > 50:
            raise ValidationDomainError(
                "limit must be between 1 and 50.", code="invalid_limit", fields=("limit",)
            )

        offset = 0
        if cursor:
            try:
                offset = int(cursor)
                if offset < 0:
                    raise ValueError
            except ValueError as exc:
                raise ValidationDomainError(
                    "Invalid pagination cursor.", code="invalid_cursor"
                ) from exc

        with self.db.session() as sess:
            # Latest round per series owned by this session, newest first.
            subq = (
                select(
                    CaseRow.series_id,
                    func.max(CaseRow.round).label("max_round"),
                )
                .join(SeriesRow, SeriesRow.id == CaseRow.series_id)
                .where(SeriesRow.owner_id == owner_id)
                .group_by(CaseRow.series_id)
                .subquery()
            )
            rows = sess.execute(
                select(CaseRow, SeriesRow)
                .join(SeriesRow, SeriesRow.id == CaseRow.series_id)
                .join(
                    subq,
                    (CaseRow.series_id == subq.c.series_id) & (CaseRow.round == subq.c.max_round),
                )
                .order_by(CaseRow.created_at.desc(), CaseRow.id.desc())
            ).all()

            items: list[dict[str, Any]] = []
            for case_row, series in rows:
                is_due = compute_is_due(
                    now=now,
                    next_due_at=series.next_due_at,
                    demo=series.demo,
                    demo_offset_seconds=series.demo_offset_seconds,
                    is_latest_round=True,
                )
                if due_only and not is_due:
                    continue
                items.append(
                    {
                        "id": case_row.id,
                        "series_id": series.id,
                        "round": case_row.round,
                        "phase": case_row.phase,
                        "version": case_row.version,
                        "mode": series.mode,
                        "source": case_row.source,
                        "next_due_at": _format_rfc3339(series.next_due_at),
                        "is_due": is_due,
                    }
                )

            page = items[offset : offset + limit]
            next_cursor = str(offset + limit) if offset + limit < len(items) else None
            return {"items": page, "next_cursor": next_cursor}

    # ------------------------------------------------------------------
    # Creation Commands
    # ------------------------------------------------------------------

    def create_sample_case(
        self,
        *,
        owner_id: str,
        idempotency_key: str,
        demo: bool = False,
        speech: bool = False,
        scheduled: bool = False,
    ) -> CommandResult:
        if demo:
            if not self.settings.DEMO_CLOCK_ENABLED:
                raise ForbiddenError("Demo clock is disabled.", code="demo_disabled")
            if not scheduled:
                raise ValidationDomainError(
                    "demo=true requires scheduled=true.",
                    code="invalid_input",
                    fields=("scheduled",),
                )
        digest = _compute_request_digest(
            method="POST",
            path="/api/v1/cases/sample",
            fields={"demo": demo, "speech": speech, "scheduled": scheduled},
            if_match_version=None,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            replay = self._lookup_idempotency(
                sess, owner_id=owner_id, key=idempotency_key, digest=digest
            )
            if replay is not None:
                return replay

            mode_str, page_locale, court_locale, evidence, charge = load_sample_fixture()
            series = SeriesRow(
                id=str(uuid.uuid4()),
                owner_id=owner_id,
                mode=mode_str,
                subject=None,
                scheduled=scheduled,
                speech=speech,
                demo=demo,
                demo_offset_seconds=0,
            )
            sess.add(series)
            sess.flush()

            case_row = CaseRow(
                id=str(uuid.uuid4()),
                series_id=series.id,
                round=0,
                version=1,
                phase=Phase.CHARGE_REVIEW.value,
                source=Source.SAMPLE.value,
                page_locale=page_locale,
                court_locale=court_locale,
                evidence_json=json.dumps(
                    [line.model_dump() for line in evidence], ensure_ascii=False
                ),
                charge_json=charge.model_dump_json(),
                charge_revision=1,
                public_cache_eligible=self.settings.ALLOW_PUBLIC_SAMPLE_CACHE,
            )
            sess.add(case_row)
            sess.flush()

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=None,
                result_case_id=case_row.id,
                status_code=201,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=201, snapshot=self._build_snapshot(sess, case_row, series, now)
            )

    def create_quick_case(
        self,
        *,
        owner_id: str,
        idempotency_key: str,
        note: str | None = None,
        starter_id: str | None = None,
        court_locale: Locale = Locale.EN_IN,
        speech: bool = False,
        scheduled: bool = False,
    ) -> CommandResult:
        if starter_id is not None and note is not None:
            raise ValidationDomainError("Choose a starter or submit a note, not both.")
        cleaned_note = _validate_note(note) if note is not None else None
        digest = _compute_request_digest(
            method="POST",
            path="/api/v1/cases/quick",
            fields={
                "note": cleaned_note,
                "note_supplied": note is not None,
                **({"starter_id": starter_id} if starter_id is not None else {}),
                "court_locale": court_locale.value,
                "speech": speech,
                "scheduled": scheduled,
            },
            if_match_version=None,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            # Check replay FIRST so starter rotation never advances on replay!
            replay = self._lookup_idempotency(
                sess, owner_id=owner_id, key=idempotency_key, digest=digest
            )
            if replay is not None:
                return replay

            if cleaned_note is None:
                served = list(
                    sess.scalars(
                        select(CaseRow.starter_id)
                        .join(SeriesRow, SeriesRow.id == CaseRow.series_id)
                        .where(
                            SeriesRow.owner_id == owner_id,
                            CaseRow.source == Source.STARTER.value,
                            CaseRow.court_locale == court_locale.value,
                            CaseRow.starter_id.is_not(None),
                        )
                        .order_by(CaseRow.created_at.asc(), CaseRow.id.asc())
                    ).all()
                )
                card = choose_starter_card(
                    court_locale=court_locale,
                    starter_id=starter_id,
                    served_starter_ids_in_order=[sid for sid in served if sid],
                )
                evidence = segment_evidence(card.text, validate_length=True)
                quote = resolve_quote(evidence, card.line_id)
                charge = Charge(
                    line_id=card.line_id, quote=quote, question=card.question, keyterms=()
                )

                series = SeriesRow(
                    id=str(uuid.uuid4()),
                    owner_id=owner_id,
                    mode=card.mode.value,
                    subject=card.subject,
                    scheduled=scheduled,
                    speech=speech,
                    demo=False,
                )
                sess.add(series)
                sess.flush()

                case_row = CaseRow(
                    id=str(uuid.uuid4()),
                    series_id=series.id,
                    round=0,
                    version=1,
                    phase=Phase.CHARGE_REVIEW.value,
                    source=Source.STARTER.value,
                    starter_id=card.id,
                    page_locale=card.locale.value,
                    court_locale=court_locale.value,
                    evidence_json=json.dumps(
                        [line.model_dump() for line in evidence], ensure_ascii=False
                    ),
                    charge_json=charge.model_dump_json(),
                    charge_revision=1,
                    public_cache_eligible=self.settings.ALLOW_PUBLIC_SAMPLE_CACHE,
                )
                sess.add(case_row)
                sess.flush()
                self._record_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    target_case_id=None,
                    result_case_id=case_row.id,
                    status_code=201,
                    result_version=case_row.version,
                )
                return CommandResult(
                    status_code=201,
                    snapshot=self._build_snapshot(sess, case_row, series, now),
                )

            # Personal reflection note -> zero evidence, mode=reflection, queue Prosecutor.
            series = SeriesRow(
                id=str(uuid.uuid4()),
                owner_id=owner_id,
                mode=Mode.REFLECTION.value,
                subject=None,
                scheduled=scheduled,
                speech=speech,
                demo=False,
            )
            sess.add(series)
            sess.flush()

            case_row = CaseRow(
                id=str(uuid.uuid4()),
                series_id=series.id,
                round=0,
                version=1,
                phase=Phase.CHARGING.value,
                source=Source.NOTE.value,
                note=cleaned_note,
                page_locale=None,
                court_locale=court_locale.value,
                evidence_json="[]",
                charge_json=None,
                charge_revision=0,
                public_cache_eligible=False,
            )
            sess.add(case_row)
            sess.flush()

            cache_hit, _job_id = self._enqueue_charge_with_cache(
                sess,
                case_row=case_row,
                series=series,
                owner_id=owner_id,
                evidence=[],
                note=cleaned_note,
                prior_miss=None,
                excluded_questions=[],
                appeal_intent=False,
                now=now,
            )
            status_code = 201 if cache_hit else 202
            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=None,
                result_case_id=case_row.id,
                status_code=status_code,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=status_code,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def create_text_case(
        self,
        *,
        owner_id: str,
        idempotency_key: str,
        text: str,
        mode: Mode = Mode.NONFICTION,
        page_locale: Locale = Locale.EN_IN,
        court_locale: Locale = Locale.EN_IN,
        subject: str | None = None,
        speech: bool = False,
        scheduled: bool = False,
    ) -> CommandResult:
        if mode == Mode.REFLECTION:
            raise ValidationDomainError(
                "Use POST /cases/quick with note for reflection cases.",
                code="invalid_mode",
                fields=("mode",),
            )
        checked_subject = _validate_subject(mode, subject)
        digest = _compute_request_digest(
            method="POST",
            path="/api/v1/cases",
            fields={
                "kind": "text",
                "text": _normalize_text(text),
                "mode": mode.value,
                "page_locale": page_locale.value,
                "court_locale": court_locale.value,
                "subject": checked_subject,
                "speech": speech,
                "scheduled": scheduled,
            },
            if_match_version=None,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            replay = self._lookup_idempotency(
                sess, owner_id=owner_id, key=idempotency_key, digest=digest
            )
            if replay is not None:
                return replay

            evidence = segment_evidence(text, validate_length=True)
            series = SeriesRow(
                id=str(uuid.uuid4()),
                owner_id=owner_id,
                mode=mode.value,
                subject=checked_subject,
                scheduled=scheduled,
                speech=speech,
                demo=False,
            )
            sess.add(series)
            sess.flush()

            case_row = CaseRow(
                id=str(uuid.uuid4()),
                series_id=series.id,
                round=0,
                version=1,
                phase=Phase.EVIDENCE_REVIEW.value,
                source=Source.TEXT.value,
                page_locale=page_locale.value,
                court_locale=court_locale.value,
                evidence_json=json.dumps(
                    [line.model_dump() for line in evidence], ensure_ascii=False
                ),
                charge_json=None,
                public_cache_eligible=False,
            )
            sess.add(case_row)
            sess.flush()
            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=None,
                result_case_id=case_row.id,
                status_code=201,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=201,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def create_photo_case(
        self,
        *,
        owner_id: str,
        idempotency_key: str,
        image_bytes: bytes,
        parse_consent: bool,
        mode: Mode = Mode.NONFICTION,
        page_locale: Locale = Locale.EN_IN,
        court_locale: Locale = Locale.EN_IN,
        subject: str | None = None,
        speech: bool = False,
        scheduled: bool = False,
    ) -> CommandResult:
        if not parse_consent:
            raise ValidationDomainError(
                "Photo uploads require explicit parse=true consent.",
                code="parse_consent_required",
                fields=("parse",),
            )
        if mode == Mode.REFLECTION:
            raise ValidationDomainError(
                "Reflection cases do not accept photo uploads.",
                code="invalid_mode",
                fields=("mode",),
            )
        checked_subject = _validate_subject(mode, subject)
        file_hash = _sha256_hex(image_bytes)
        digest = _compute_request_digest(
            method="POST",
            path="/api/v1/cases",
            fields={
                "kind": "photo",
                "parse": parse_consent,
                "mode": mode.value,
                "page_locale": page_locale.value,
                "court_locale": court_locale.value,
                "subject": checked_subject,
                "speech": speech,
                "scheduled": scheduled,
            },
            if_match_version=None,
            file_sha256=file_hash,
        )
        now = self.clock.now()
        with self.db.session() as sess:
            replay = self._lookup_idempotency(
                sess, owner_id=owner_id, key=idempotency_key, digest=digest
            )
            if replay is not None:
                return replay

        cleaned = validate_and_clean_image(image_bytes)
        cleaned_bytes = cleaned.data
        mime = cleaned.mime
        ext = cleaned.extension
        saved_name = self.files.save_bytes(cleaned_bytes, extension=ext)
        committed = False
        try:
            with self.db.write_transaction() as sess:
                replay = self._lookup_idempotency(
                    sess, owner_id=owner_id, key=idempotency_key, digest=digest
                )
                if replay is not None:
                    return replay

                est = estimate_upper_bound_nano_inr(
                    "parse", rate_card=self.ledger.rate_card, pages=1
                )
                op_id = str(uuid.uuid4())
                self.ledger.reserve_attempt(
                    sess,
                    operation_id=op_id,
                    job_id=None,
                    owner_id=owner_id,
                    series_id=None,
                    feature="parse",
                    provider=self.providers.parse.provider_name,
                    model=self.providers.parse.model_name,
                    estimated_upper_nano_inr=est,
                    now=now,
                    is_paid_call=True,
                )

                series = SeriesRow(
                    id=str(uuid.uuid4()),
                    owner_id=owner_id,
                    mode=mode.value,
                    subject=checked_subject,
                    scheduled=scheduled,
                    speech=speech,
                    demo=False,
                )
                sess.add(series)
                sess.flush()

                blob = BlobRow(
                    id=str(uuid.uuid4()),
                    scope=f"private:{series.id}",
                    private_path=saved_name,
                    mime=mime,
                    size_bytes=len(cleaned_bytes),
                    expires_at=now + timedelta(hours=UPLOAD_TTL_HOURS),
                )
                sess.add(blob)
                sess.flush()

                case_row = CaseRow(
                    id=str(uuid.uuid4()),
                    series_id=series.id,
                    round=0,
                    version=1,
                    phase=Phase.PARSING.value,
                    source=Source.PHOTO.value,
                    page_locale=page_locale.value,
                    court_locale=court_locale.value,
                    evidence_json="[]",
                    upload_blob_id=blob.id,
                    public_cache_eligible=False,
                )
                sess.add(case_row)
                sess.flush()

                job = JobRow(
                    id=str(uuid.uuid4()),
                    case_id=case_row.id,
                    kind=JobKind.PARSE_SUBMIT.value,
                    variant="default",
                    revision=case_row.input_revision,
                    operation_id=op_id,
                    state=JobState.QUEUED.value,
                    run_after=now,
                    payload_json="{}",
                )
                sess.add(job)
                sess.flush()

                from book_adalat.storage.models import AttemptRow

                att = sess.scalars(
                    select(AttemptRow).where(AttemptRow.operation_id == op_id)
                ).first()
                if att is not None:
                    att.series_id = series.id
                    att.job_id = job.id

                self._record_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    target_case_id=None,
                    result_case_id=case_row.id,
                    status_code=202,
                    result_version=case_row.version,
                )
                committed = True
                return CommandResult(
                    status_code=202,
                    snapshot=self._build_snapshot(sess, case_row, series, now),
                )
        finally:
            if not committed:
                self.files.delete(saved_name)

    # ------------------------------------------------------------------
    # Workflow Commands (Strict Order: Auth -> Idempotency -> If-Match -> Phase)
    # ------------------------------------------------------------------

    def replace_evidence(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        text: str,
    ) -> CommandResult:
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/evidence",
            fields={"text": _normalize_text(text)},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            ensure_transition_allowed(
                "evidence",
                Phase(case_row.phase),
                mode=Mode(series.mode),
                resume_phase=Phase(case_row.resume_phase) if case_row.resume_phase else None,
                error_code=case_row.error_code,
                retry_allowed=case_row.retry_allowed,
            )

            evidence = segment_evidence(text, validate_length=True)
            ev_dicts = [line.model_dump() for line in evidence]
            case_row.evidence_json = json.dumps(ev_dicts, ensure_ascii=False)
            case_row.charge_json = None
            case_row.input_revision += 1
            case_row.error_code = None
            case_row.error_json = None
            case_row.resume_phase = None
            case_row.retry_allowed = False
            case_row.public_cache_eligible = False
            # Replacing sample or starter switches source to text; OCR corrections keep photo.
            if case_row.source in {Source.SAMPLE.value, Source.STARTER.value}:
                case_row.source = Source.TEXT.value
            case_row.phase = Phase.CHARGING.value
            case_row.version += 1

            cache_hit, _ = self._enqueue_charge_with_cache(
                sess,
                case_row=case_row,
                series=series,
                owner_id=owner_id,
                evidence=ev_dicts,
                note=None,
                prior_miss=case_row.prior_miss_text,
                excluded_questions=json.loads(case_row.excluded_questions_json or "[]"),
                appeal_intent=case_row.round > 0,
                now=now,
            )
            status_code = 200 if cache_hit else 202
            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=status_code,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=status_code,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def edit_charge(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        question: str,
        line_id: str | None,
    ) -> CommandResult:
        cleaned_question = _validate_question(question)
        digest = _compute_request_digest(
            method="PATCH",
            path=f"/api/v1/cases/{case_id}/charge",
            fields={"question": cleaned_question, "line_id": line_id},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            mode = Mode(series.mode)
            ensure_transition_allowed("charge_edit", Phase(case_row.phase), mode=mode)

            if mode == Mode.REFLECTION:
                if line_id is not None:
                    raise ValidationDomainError(
                        "Reflection charges require line_id to be null.",
                        code="invalid_line_id",
                        fields=("line_id",),
                    )
                updated = Charge(line_id=None, quote=None, question=cleaned_question, keyterms=())
            else:
                if line_id is None:
                    raise ValidationDomainError(
                        "Passage charges require a valid line_id.",
                        code="invalid_line_id",
                        fields=("line_id",),
                    )
                ev_raw = json.loads(case_row.evidence_json or "[]")
                evidence = tuple(EvidenceLine.model_validate(item) for item in ev_raw)
                quote = resolve_quote(evidence, line_id)
                prior_charge = (
                    Charge.model_validate_json(case_row.charge_json)
                    if case_row.charge_json
                    else None
                )
                kept_terms = ground_keyterms(
                    prior_charge.keyterms if prior_charge else (),
                    evidence,
                )
                updated = Charge(
                    line_id=line_id, quote=quote, question=cleaned_question, keyterms=kept_terms
                )

            case_row.charge_json = updated.model_dump_json()
            case_row.charge_revision += 1
            case_row.public_cache_eligible = False
            case_row.version += 1

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=200,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=200,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def lock_charge(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
    ) -> CommandResult:
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/lock",
            fields={},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            ensure_transition_allowed("lock", Phase(case_row.phase), mode=Mode(series.mode))
            if not case_row.charge_json:
                raise ConflictError("No charge is available to lock.", code="invalid_transition")

            # NO synthesis on lock per docs/CREDIT_POLICY.md!
            case_row.phase = Phase.AWAITING_DEFENCE.value
            case_row.version += 1

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=200,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=200,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def submit_answer(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        text: str,
        reaction_requested: bool = False,
    ) -> CommandResult:
        cleaned = _validate_defence(text)
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/answer",
            fields={"text": cleaned, "reaction_requested": reaction_requested},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            ensure_transition_allowed("answer", Phase(case_row.phase), mode=Mode(series.mode))
            if not case_row.charge_json:
                raise ConflictError("No charge is ready to answer.", code="invalid_transition")

            case_row.transcript = cleaned
            case_row.transcript_source = "typed"
            case_row.phase = Phase.JUDGING.value
            case_row.version += 1

            self._enqueue_judge_and_optional_prism(
                sess,
                case_row=case_row,
                series=series,
                owner_id=owner_id,
                reaction_requested=reaction_requested,
                now=now,
            )
            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=202,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=202,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def submit_text_defence(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        text: str,
    ) -> CommandResult:
        cleaned = _validate_defence(text)
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/defences",
            fields={"kind": "text", "text": cleaned},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            ensure_transition_allowed(
                "defences_text",
                Phase(case_row.phase),
                mode=Mode(series.mode),
                resume_phase=Phase(case_row.resume_phase) if case_row.resume_phase else None,
                error_code=case_row.error_code,
                retry_allowed=case_row.retry_allowed,
            )

            case_row.transcript = cleaned
            case_row.transcript_source = "typed"
            case_row.input_revision += 1
            case_row.phase = Phase.TRANSCRIPT_REVIEW.value
            case_row.error_code = None
            case_row.error_json = None
            case_row.resume_phase = None
            case_row.retry_allowed = False
            case_row.version += 1

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=200,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=200,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def submit_audio_defence(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        audio_bytes: bytes,
    ) -> CommandResult:
        file_hash = _sha256_hex(audio_bytes)
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/defences",
            fields={"kind": "audio"},
            if_match_version=if_match_version,
            file_sha256=file_hash,
        )
        now = self.clock.now()
        # Check idempotency/version/phase before running FFmpeg on replay or stale requests!
        with self.db.session() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            ensure_transition_allowed(
                "defences_audio",
                Phase(case_row.phase),
                mode=Mode(series.mode),
                resume_phase=Phase(case_row.resume_phase) if case_row.resume_phase else None,
                error_code=case_row.error_code,
                retry_allowed=case_row.retry_allowed,
            )

        normalized_audio = normalize_audio_upload(audio_bytes)
        wav_bytes = normalized_audio.wav_bytes
        duration_seconds = normalized_audio.duration_seconds
        saved_name = self.files.save_bytes(wav_bytes, extension="wav")
        committed = False
        try:
            with self.db.write_transaction() as sess:
                case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
                replay = self._lookup_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    expected_target_case_id=case_id,
                )
                if replay is not None:
                    return replay
                self._check_if_match(case_row, if_match_version)
                ensure_transition_allowed(
                    "defences_audio",
                    Phase(case_row.phase),
                    mode=Mode(series.mode),
                    resume_phase=Phase(case_row.resume_phase) if case_row.resume_phase else None,
                    error_code=case_row.error_code,
                    retry_allowed=case_row.retry_allowed,
                )

                est = estimate_upper_bound_nano_inr(
                    "stt",
                    rate_card=self.ledger.rate_card,
                    audio_duration_seconds=duration_seconds,
                )
                op_id = str(uuid.uuid4())
                self.ledger.reserve_attempt(
                    sess,
                    operation_id=op_id,
                    job_id=None,
                    owner_id=owner_id,
                    series_id=series.id,
                    feature="stt",
                    provider=self.providers.speech.provider_name,
                    model=self.providers.speech.stt_model_name,
                    estimated_upper_nano_inr=est,
                    now=now,
                    is_paid_call=True,
                )

                blob = BlobRow(
                    id=str(uuid.uuid4()),
                    scope=f"private:{series.id}",
                    private_path=saved_name,
                    mime="audio/wav",
                    size_bytes=len(wav_bytes),
                    expires_at=now + timedelta(hours=UPLOAD_TTL_HOURS),
                )
                sess.add(blob)
                sess.flush()

                case_row.input_revision += 1
                case_row.phase = Phase.TRANSCRIBING.value
                case_row.error_code = None
                case_row.error_json = None
                case_row.resume_phase = None
                case_row.retry_allowed = False
                case_row.version += 1

                job = JobRow(
                    id=str(uuid.uuid4()),
                    case_id=case_row.id,
                    kind=JobKind.TRANSCRIBE.value,
                    variant="default",
                    revision=case_row.input_revision,
                    operation_id=op_id,
                    state=JobState.QUEUED.value,
                    run_after=now,
                    payload_json=json.dumps(
                        {"audio_blob_id": blob.id, "duration_seconds": duration_seconds}
                    ),
                )
                sess.add(job)
                sess.flush()

                from book_adalat.storage.models import AttemptRow

                att = sess.scalars(
                    select(AttemptRow).where(AttemptRow.operation_id == op_id)
                ).first()
                if att is not None:
                    att.job_id = job.id

                self._record_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    target_case_id=case_id,
                    result_case_id=case_row.id,
                    status_code=202,
                    result_version=case_row.version,
                )
                committed = True
                return CommandResult(
                    status_code=202,
                    snapshot=self._build_snapshot(sess, case_row, series, now),
                )
        finally:
            if not committed:
                self.files.delete(saved_name)

    def confirm_transcript(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        text: str,
        reaction_requested: bool = False,
    ) -> CommandResult:
        cleaned = _validate_defence(text)
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/confirm",
            fields={"text": cleaned, "reaction_requested": reaction_requested},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            ensure_transition_allowed("confirm", Phase(case_row.phase), mode=Mode(series.mode))

            case_row.transcript = cleaned
            case_row.phase = Phase.JUDGING.value
            case_row.version += 1

            self._enqueue_judge_and_optional_prism(
                sess,
                case_row=case_row,
                series=series,
                owner_id=owner_id,
                reaction_requested=reaction_requested,
                now=now,
            )
            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=202,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=202,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    # ------------------------------------------------------------------
    # Media & Captions (Explicit Consent, No Version Bump)
    # ------------------------------------------------------------------

    def request_media(
        self,
        *,
        owner_id: str,
        case_id: str,
        kind: MediaKind,
        idempotency_key: str,
        if_match_version: int | None,
    ) -> CommandResult:
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/media/{kind.value}",
            fields={},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)

            phase = Phase(case_row.phase)
            if kind == MediaKind.CHARGE:
                if phase not in {
                    Phase.AWAITING_DEFENCE,
                    Phase.TRANSCRIBING,
                    Phase.TRANSCRIPT_REVIEW,
                    Phase.JUDGING,
                    Phase.DECIDED,
                }:
                    raise ConflictError(
                        "Charge audio is only available after the charge is locked.",
                        code="invalid_transition",
                    )
                if not case_row.charge_json:
                    raise ConflictError("No charge exists.", code="invalid_transition")
                charge = Charge.model_validate_json(case_row.charge_json)
                text = charge.question
                role = "prosecutor"
                revision = case_row.charge_revision
            else:
                if phase != Phase.DECIDED:
                    raise ConflictError(
                        "Verdict audio is only available after a verdict is decided.",
                        code="invalid_transition",
                    )
                verdict_row = sess.get(VerdictRow, case_row.id)
                if verdict_row is None:
                    raise ConflictError("No verdict exists.", code="invalid_transition")
                verdict_data = json.loads(verdict_row.assessment_json)
                text = f"{verdict_data['strength']} {verdict_data['feedback']} {verdict_data['next_read']}"
                role = "judge"
                revision = 1

            speaker = self.settings.speaker_for(case_row.court_locale, role)  # type: ignore[arg-type]
            if not speaker:
                raise ConflictError(
                    f"No verified speaker is configured for {case_row.court_locale} {role}.",
                    code="voice_unavailable",
                )

            existing_asset = sess.scalars(
                select(AssetRow).where(
                    AssetRow.case_id == case_row.id,
                    AssetRow.kind == kind.value,
                    AssetRow.revision == revision,
                )
            ).first()
            if existing_asset is not None:
                if existing_asset.status == MediaStatus.READY.value and existing_asset.blob_id:
                    brow = sess.get(BlobRow, existing_asset.blob_id)
                    if brow is not None and brow.expires_at > now:
                        self._record_idempotency(
                            sess,
                            owner_id=owner_id,
                            key=idempotency_key,
                            digest=digest,
                            target_case_id=case_id,
                            result_case_id=case_row.id,
                            status_code=200,
                            result_version=case_row.version,
                        )
                        return CommandResult(
                            status_code=200,
                            snapshot=self._build_snapshot(sess, case_row, series, now),
                        )
                    existing_asset.status = MediaStatus.EXPIRED.value
                    existing_asset.blob_id = None
                elif existing_asset.status == MediaStatus.PENDING.value:
                    self._record_idempotency(
                        sess,
                        owner_id=owner_id,
                        key=idempotency_key,
                        digest=digest,
                        target_case_id=case_id,
                        result_case_id=case_row.id,
                        status_code=202,
                        result_version=case_row.version,
                    )
                    return CommandResult(
                        status_code=202,
                        snapshot=self._build_snapshot(sess, case_row, series, now),
                    )

            next_gen = (existing_asset.generation + 1) if existing_asset is not None else 1

            is_public = bool(
                kind == MediaKind.CHARGE
                and case_row.public_cache_eligible
                and self.settings.ALLOW_PUBLIC_SAMPLE_CACHE
            )
            scope = "public" if is_public else f"private:{series.id}"
            dict_id = self.settings.PRONUNCIATION_DICT_ID.strip() or None
            cache_payload = build_playback_cache_payload(
                provider=self.providers.speech.provider_name,
                model=self.providers.speech.tts_model_name,
                role=role,
                speaker=speaker,
                language_code=case_row.court_locale,
                text=text,
                dictionary_revision=dict_id or "none",
            )
            digest_key = compute_cache_digest(
                is_public=is_public,
                payload=cache_payload,
                series_id=None if is_public else series.id,
                hmac_secret=None if is_public else self.settings.effective_cache_hmac_secret,
                hmac_version=self.settings.CACHE_HMAC_VERSION,
            )
            cached = sess.scalars(
                select(GenerationCacheRow).where(
                    GenerationCacheRow.scope == scope,
                    GenerationCacheRow.feature == "tts",
                    GenerationCacheRow.digest == digest_key,
                )
            ).first()
            if cached is not None and cached.expires_at <= now:
                sess.delete(cached)
                sess.flush()
                cached = None
            if cached is not None and cached.state == "ready" and cached.blob_id:
                cblob = sess.get(BlobRow, cached.blob_id)
                if cblob is not None and cblob.expires_at > now:
                    if existing_asset is None:
                        sess.add(
                            AssetRow(
                                id=str(uuid.uuid4()),
                                case_id=case_row.id,
                                kind=kind.value,
                                revision=revision,
                                generation=next_gen,
                                blob_id=cblob.id,
                                status=MediaStatus.READY.value,
                            )
                        )
                    else:
                        existing_asset.generation = next_gen
                        existing_asset.blob_id = cblob.id
                        existing_asset.status = MediaStatus.READY.value
                        existing_asset.error_json = None
                    self.ledger.record_cache_hit(
                        sess,
                        provider=self.providers.speech.provider_name,
                        feature="tts",
                        model=self.providers.speech.tts_model_name,
                        now=now,
                    )
                    self._record_idempotency(
                        sess,
                        owner_id=owner_id,
                        key=idempotency_key,
                        digest=digest,
                        target_case_id=case_id,
                        result_case_id=case_row.id,
                        status_code=200,
                        result_version=case_row.version,
                    )
                    return CommandResult(
                        status_code=200,
                        snapshot=self._build_snapshot(sess, case_row, series, now),
                    )
                sess.delete(cached)
                sess.flush()
                cached = None

            if cached is not None and cached.state == "pending" and cached.job_id:
                pjob = sess.get(JobRow, cached.job_id)
                if pjob is not None and pjob.state in {
                    JobState.QUEUED.value,
                    JobState.LEASED.value,
                    JobState.WAITING.value,
                }:
                    if existing_asset is None:
                        join_asset = AssetRow(
                            id=str(uuid.uuid4()),
                            case_id=case_row.id,
                            kind=kind.value,
                            revision=revision,
                            generation=next_gen,
                            status=MediaStatus.PENDING.value,
                        )
                        sess.add(join_asset)
                        sess.flush()
                    else:
                        join_asset = existing_asset
                        join_asset.generation = next_gen
                        join_asset.blob_id = None
                        join_asset.status = MediaStatus.PENDING.value
                        join_asset.error_json = None
                        sess.flush()
                    jp = json.loads(pjob.payload_json or "{}")
                    waiters = list(jp.get("waiter_asset_ids", []))
                    waiters.append(join_asset.id)
                    jp["waiter_asset_ids"] = waiters
                    pjob.payload_json = json.dumps(jp)
                    self._record_idempotency(
                        sess,
                        owner_id=owner_id,
                        key=idempotency_key,
                        digest=digest,
                        target_case_id=case_id,
                        result_case_id=case_row.id,
                        status_code=202,
                        result_version=case_row.version,
                    )
                    return CommandResult(
                        status_code=202,
                        snapshot=self._build_snapshot(sess, case_row, series, now),
                    )
                sess.delete(cached)
                cached = None

            est = estimate_upper_bound_nano_inr(
                "tts", rate_card=self.ledger.rate_card, input_chars=len(text)
            )
            op_id = str(uuid.uuid4())
            self.ledger.reserve_attempt(
                sess,
                operation_id=op_id,
                job_id=None,
                owner_id=owner_id,
                series_id=series.id,
                feature="tts",
                provider=self.providers.speech.provider_name,
                model=self.providers.speech.tts_model_name,
                estimated_upper_nano_inr=est,
                now=now,
                is_paid_call=True,
            )

            if existing_asset is None:
                asset = AssetRow(
                    id=str(uuid.uuid4()),
                    case_id=case_row.id,
                    kind=kind.value,
                    revision=revision,
                    generation=next_gen,
                    status=MediaStatus.PENDING.value,
                )
                sess.add(asset)
                sess.flush()
            else:
                asset = existing_asset
                asset.generation = next_gen
                asset.blob_id = None
                asset.status = MediaStatus.PENDING.value
                asset.error_json = None
                sess.flush()

            job_id = str(uuid.uuid4())
            crow = GenerationCacheRow(
                id=str(uuid.uuid4()),
                scope=scope,
                feature="tts",
                digest=digest_key,
                state="pending",
                job_id=job_id,
                revision=revision,
                expires_at=now + timedelta(hours=24),
            )
            sess.add(crow)
            sess.flush()

            job = JobRow(
                id=job_id,
                case_id=case_row.id,
                kind=JobKind.SPEAK.value,
                variant=f"{kind.value}:g{next_gen}",
                revision=revision,
                operation_id=op_id,
                state=JobState.QUEUED.value,
                run_after=now,
                payload_json=json.dumps(
                    {
                        "asset_id": asset.id,
                        "cache_id": crow.id,
                        "scope": scope,
                        "text": text,
                        "language_code": case_row.court_locale,
                        "speaker": speaker,
                        "dict_id": dict_id,
                    }
                ),
            )
            sess.add(job)
            sess.flush()

            from book_adalat.storage.models import AttemptRow

            att = sess.scalars(select(AttemptRow).where(AttemptRow.operation_id == op_id)).first()
            if att is not None:
                att.job_id = job.id

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=202,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=202,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def read_media_bytes(self, *, owner_id: str, case_id: str, kind: MediaKind) -> bytes:
        now = self.clock.now()
        with self.db.session() as sess:
            case_row, _series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            rev = case_row.charge_revision if kind == MediaKind.CHARGE else 1
            asset = sess.scalars(
                select(AssetRow)
                .where(
                    AssetRow.case_id == case_row.id,
                    AssetRow.kind == kind.value,
                    AssetRow.revision == rev,
                )
                .order_by(AssetRow.generation.desc())
            ).first()
            if asset is None or asset.status in {
                MediaStatus.ABSENT.value,
                MediaStatus.UNAVAILABLE.value,
            }:
                raise NotFoundError("Media asset not found.")
            if asset.status == MediaStatus.PENDING.value:
                raise ConflictError("Media is still being synthesized.", code="media_pending")
            if asset.status == MediaStatus.EXPIRED.value or not asset.blob_id:
                raise DomainError("media_expired", "Media asset has expired.", status_code=410)
            blob = sess.get(BlobRow, asset.blob_id)
            if blob is None or blob.expires_at <= now:
                raise DomainError("media_expired", "Media asset has expired.", status_code=410)
            private_path = blob.private_path
        try:
            return self.files.read_bytes(private_path)
        except OSError as exc:
            raise DomainError("media_expired", "Media asset has expired.", status_code=410) from exc

    def request_captions(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        kind: MediaKind,
        target_locale: Locale,
        romanize: bool,
    ) -> CommandResult:
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/captions",
            fields={
                "kind": kind.value,
                "target_locale": target_locale.value,
                "romanize": romanize,
            },
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)

            phase = Phase(case_row.phase)
            if kind == MediaKind.CHARGE:
                if (
                    phase
                    not in {
                        Phase.AWAITING_DEFENCE,
                        Phase.TRANSCRIBING,
                        Phase.TRANSCRIPT_REVIEW,
                        Phase.JUDGING,
                        Phase.DECIDED,
                    }
                    or not case_row.charge_json
                ):
                    raise ConflictError(
                        "Captions for charge require a locked charge.",
                        code="invalid_transition",
                    )
                charge = Charge.model_validate_json(case_row.charge_json)
                source_text = charge.question
                revision = case_row.charge_revision
            else:
                if phase != Phase.DECIDED:
                    raise ConflictError(
                        "Captions for verdict require a decided verdict.",
                        code="invalid_transition",
                    )
                vrow = sess.get(VerdictRow, case_row.id)
                if vrow is None:
                    raise ConflictError("No verdict exists.", code="invalid_transition")
                vd = json.loads(vrow.assessment_json)
                source_text = f"{vd['strength']} {vd['feedback']} {vd['next_read']}"
                revision = 1

            source_locale = case_row.court_locale
            existing = sess.scalars(
                select(CaptionRow).where(
                    CaptionRow.case_id == case_row.id,
                    CaptionRow.kind == kind.value,
                    CaptionRow.revision == revision,
                    CaptionRow.target_locale == target_locale.value,
                    CaptionRow.romanize == romanize,
                )
            ).first()
            if existing is not None and existing.status == "ready":
                self._record_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    target_case_id=case_id,
                    result_case_id=case_row.id,
                    status_code=200,
                    result_version=case_row.version,
                )
                return CommandResult(
                    status_code=200,
                    snapshot=self._build_snapshot(sess, case_row, series, now),
                )

            # Same locale without romanization -> zero paid calls, return original immediately!
            if target_locale.value == source_locale and (
                not romanize or target_locale == Locale.EN_IN
            ):
                if existing is None:
                    existing = CaptionRow(
                        id=str(uuid.uuid4()),
                        case_id=case_row.id,
                        kind=kind.value,
                        revision=revision,
                        target_locale=target_locale.value,
                        romanize=romanize,
                        status="ready",
                        translated_text=source_text,
                        text=source_text,
                    )
                    sess.add(existing)
                    sess.flush()
                else:
                    existing.status = "ready"
                    existing.translated_text = source_text
                    existing.text = source_text
                    existing.error_json = None
                    sess.flush()
                self._record_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    target_case_id=case_id,
                    result_case_id=case_row.id,
                    status_code=200,
                    result_version=case_row.version,
                )
                return CommandResult(
                    status_code=200,
                    snapshot=self._build_snapshot(sess, case_row, series, now),
                )

            if not self.settings.CAPTIONS_ENABLED:
                raise ConflictError("Captions translation is disabled.", code="captions_disabled")

            if existing is not None and existing.status == "pending":
                self._record_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    target_case_id=case_id,
                    result_case_id=case_row.id,
                    status_code=202,
                    result_version=case_row.version,
                )
                return CommandResult(
                    status_code=202,
                    snapshot=self._build_snapshot(sess, case_row, series, now),
                )

            # Pre-check budget for first required step (translate or transliterate).
            first_feature = (
                "translate"
                if (
                    target_locale.value != source_locale
                    and not (existing and existing.translated_text)
                )
                else "transliterate"
            )
            est = estimate_upper_bound_nano_inr(
                first_feature,
                rate_card=self.ledger.rate_card,
                input_chars=len(source_text),
            )
            op_id = str(uuid.uuid4())
            self.ledger.reserve_attempt(
                sess,
                operation_id=op_id,
                job_id=None,
                owner_id=owner_id,
                series_id=series.id,
                feature=first_feature,
                provider=self.providers.language.provider_name,
                model=self.providers.language.translate_model_name,
                estimated_upper_nano_inr=est,
                now=now,
                is_paid_call=True,
            )

            if existing is None:
                cap = CaptionRow(
                    id=str(uuid.uuid4()),
                    case_id=case_row.id,
                    kind=kind.value,
                    revision=revision,
                    target_locale=target_locale.value,
                    romanize=romanize,
                    status="pending",
                )
                sess.add(cap)
                sess.flush()
            else:
                cap = existing
                cap.status = "pending"
                cap.error_json = None

            variant = f"{kind.value}:{target_locale.value}:{'roman' if romanize else 'native'}:{cap.id[:8]}"
            job = JobRow(
                id=str(uuid.uuid4()),
                case_id=case_row.id,
                kind=JobKind.CAPTION.value,
                variant=variant,
                revision=revision,
                operation_id=op_id,
                state=JobState.QUEUED.value,
                run_after=now,
                payload_json=json.dumps(
                    {
                        "caption_id": cap.id,
                        "source_text": source_text,
                        "source_locale": source_locale,
                        "target_locale": target_locale.value,
                        "romanize": romanize,
                    }
                ),
            )
            sess.add(job)
            sess.flush()

            from book_adalat.storage.models import AttemptRow

            att = sess.scalars(select(AttemptRow).where(AttemptRow.operation_id == op_id)).first()
            if att is not None:
                att.job_id = job.id

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=202,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=202,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    # ------------------------------------------------------------------
    # Recovery, Appeals, Demo Advance, Delete
    # ------------------------------------------------------------------

    def retry_case(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
    ) -> CommandResult:
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/retry",
            fields={},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            resume_phase = Phase(case_row.resume_phase) if case_row.resume_phase else None
            target = ensure_transition_allowed(
                "retry",
                Phase(case_row.phase),
                mode=Mode(series.mode),
                resume_phase=resume_phase,
                error_code=case_row.error_code,
                retry_allowed=case_row.retry_allowed,
            )

            kind_map = {
                Phase.PARSING: JobKind.PARSE_SUBMIT,
                Phase.CHARGING: JobKind.CHARGE,
                Phase.TRANSCRIBING: JobKind.TRANSCRIBE,
                Phase.JUDGING: JobKind.JUDGE,
            }
            job_kind = kind_map[target]
            failed_job = sess.scalars(
                select(JobRow)
                .where(
                    JobRow.case_id == case_row.id,
                    JobRow.kind == job_kind.value,
                    JobRow.revision == case_row.input_revision,
                )
                .order_by(JobRow.created_at.desc())
            ).first()
            if failed_job is None:
                raise ConflictError(
                    "No retryable job found for this case.", code="retry_not_allowed"
                )
            if failed_job.state == JobState.RECONCILIATION_PENDING.value:
                raise ConflictError(
                    "Remote outcome is uncertain; wait for reconciliation before retrying.",
                    code="reconciliation_pending",
                )

            # Reuse same operation_id so attempt allowance stays bounded across retries!
            if failed_job.attempts >= 2:
                raise ConflictError(
                    "Maximum retry allowance reached for this operation.",
                    code="retry_not_allowed",
                )
            failed_job.state = JobState.QUEUED.value
            failed_job.error_code = None
            failed_job.run_after = now
            failed_job.lease_token = None
            failed_job.lease_until = None

            case_row.phase = target.value
            case_row.error_code = None
            case_row.error_json = None
            case_row.resume_phase = None
            case_row.retry_allowed = False
            case_row.version += 1

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=202,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=202,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def create_appeal(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
        new_text: str | None = None,
        new_image_bytes: bytes | None = None,
        parse_consent: bool = False,
        page_locale: Locale | None = None,
    ) -> CommandResult:
        if new_text is not None and new_image_bytes is not None:
            raise ValidationDomainError(
                "Cannot submit both text and photo in one appeal.", code="invalid_input"
            )
        file_hash = _sha256_hex(new_image_bytes) if new_image_bytes is not None else None
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/appeals",
            fields={
                "new_text": _normalize_text(new_text) if new_text is not None else None,
                "parse": parse_consent,
                "page_locale": page_locale.value if page_locale else None,
            },
            if_match_version=if_match_version,
            file_sha256=file_hash,
        )
        now = self.clock.now()

        # Check replay/preconditions before saving any image.
        with self.db.session() as sess:
            parent_check, _s = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(parent_check, if_match_version)

        saved_name: str | None = None
        cleaned_mime = "image/jpeg"
        cleaned_size = 0
        if new_image_bytes is not None:
            if not parse_consent:
                raise ValidationDomainError(
                    "Photo appeals require explicit parse=true consent.",
                    code="parse_consent_required",
                    fields=("parse",),
                )
            cleaned_img = validate_and_clean_image(new_image_bytes)
            cleaned_bytes = cleaned_img.data
            cleaned_mime = cleaned_img.mime
            cleaned_size = len(cleaned_bytes)
            saved_name = self.files.save_bytes(
                cleaned_bytes,
                extension=cleaned_img.extension,
            )

        committed = False
        try:
            with self.db.write_transaction() as sess:
                parent, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
                replay = self._lookup_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    expected_target_case_id=case_id,
                )
                if replay is not None:
                    return replay
                self._check_if_match(parent, if_match_version)
                ensure_transition_allowed("appeals", Phase(parent.phase), mode=Mode(series.mode))
                if not self._is_latest_round(sess, parent):
                    raise ConflictError(
                        "An appeal already exists for this round.", code="duplicate_appeal"
                    )
                if parent.round >= MAX_ROUND:
                    raise ConflictError(
                        "Maximum of 3 appeals reached for this series.", code="max_appeals_reached"
                    )

                mode = Mode(series.mode)
                if mode == Mode.REFLECTION and (
                    new_text is not None or new_image_bytes is not None
                ):
                    raise ValidationDomainError(
                        "Reflection appeals reuse the original note and do not accept new text or photos.",
                        code="invalid_input",
                    )

                next_round = parent.round + 1
                parent_verdict = sess.get(VerdictRow, parent.id)
                prior_miss_text: str | None = None
                if parent_verdict is not None:
                    vdata = json.loads(parent_verdict.assessment_json)
                    prior_miss_text = vdata.get("missed_quote") or vdata.get("feedback")

                prior_questions = list(json.loads(parent.excluded_questions_json or "[]"))
                if parent.charge_json:
                    p_charge = Charge.model_validate_json(parent.charge_json)
                    if p_charge.question not in prior_questions:
                        prior_questions.append(p_charge.question)

                if new_text is None and new_image_bytes is None:
                    # Reuse frozen material -> CHARGING.
                    child = CaseRow(
                        id=str(uuid.uuid4()),
                        series_id=series.id,
                        round=next_round,
                        version=1,
                        phase=Phase.CHARGING.value,
                        source=parent.source,
                        starter_id=parent.starter_id,
                        note=parent.note,
                        page_locale=parent.page_locale,
                        court_locale=parent.court_locale,
                        evidence_json=parent.evidence_json,
                        prior_miss_text=prior_miss_text,
                        excluded_questions_json=json.dumps(prior_questions, ensure_ascii=False),
                        public_cache_eligible=False,
                    )
                    sess.add(child)
                    sess.flush()
                    ev_dicts = json.loads(child.evidence_json or "[]")
                    cache_hit, _ = self._enqueue_charge_with_cache(
                        sess,
                        case_row=child,
                        series=series,
                        owner_id=owner_id,
                        evidence=ev_dicts,
                        note=child.note,
                        prior_miss=prior_miss_text,
                        excluded_questions=prior_questions,
                        appeal_intent=True,
                        now=now,
                    )
                    status_code = 201 if cache_hit else 202
                elif new_text is not None:
                    evidence = segment_evidence(new_text, validate_length=True)
                    child = CaseRow(
                        id=str(uuid.uuid4()),
                        series_id=series.id,
                        round=next_round,
                        version=1,
                        phase=Phase.EVIDENCE_REVIEW.value,
                        source=Source.TEXT.value,
                        page_locale=(page_locale or Locale(parent.court_locale)).value,
                        court_locale=parent.court_locale,
                        evidence_json=json.dumps(
                            [line.model_dump() for line in evidence], ensure_ascii=False
                        ),
                        prior_miss_text=prior_miss_text,
                        excluded_questions_json=json.dumps(prior_questions, ensure_ascii=False),
                        public_cache_eligible=False,
                    )
                    sess.add(child)
                    sess.flush()
                    status_code = 201
                else:
                    assert saved_name is not None
                    est = estimate_upper_bound_nano_inr(
                        "parse", rate_card=self.ledger.rate_card, pages=1
                    )
                    op_id = str(uuid.uuid4())
                    self.ledger.reserve_attempt(
                        sess,
                        operation_id=op_id,
                        job_id=None,
                        owner_id=owner_id,
                        series_id=series.id,
                        feature="parse",
                        provider=self.providers.parse.provider_name,
                        model=self.providers.parse.model_name,
                        estimated_upper_nano_inr=est,
                        now=now,
                        is_paid_call=True,
                    )
                    blob = BlobRow(
                        id=str(uuid.uuid4()),
                        scope=f"private:{series.id}",
                        private_path=saved_name,
                        mime=cleaned_mime,
                        size_bytes=cleaned_size,
                        expires_at=now + timedelta(hours=UPLOAD_TTL_HOURS),
                    )
                    sess.add(blob)
                    sess.flush()
                    child = CaseRow(
                        id=str(uuid.uuid4()),
                        series_id=series.id,
                        round=next_round,
                        version=1,
                        phase=Phase.PARSING.value,
                        source=Source.PHOTO.value,
                        page_locale=(page_locale or Locale(parent.court_locale)).value,
                        court_locale=parent.court_locale,
                        evidence_json="[]",
                        upload_blob_id=blob.id,
                        prior_miss_text=prior_miss_text,
                        excluded_questions_json=json.dumps(prior_questions, ensure_ascii=False),
                        public_cache_eligible=False,
                    )
                    sess.add(child)
                    sess.flush()
                    job = JobRow(
                        id=str(uuid.uuid4()),
                        case_id=child.id,
                        kind=JobKind.PARSE_SUBMIT.value,
                        variant="default",
                        revision=child.input_revision,
                        operation_id=op_id,
                        state=JobState.QUEUED.value,
                        run_after=now,
                        payload_json="{}",
                    )
                    sess.add(job)
                    sess.flush()
                    from book_adalat.storage.models import AttemptRow

                    att = sess.scalars(
                        select(AttemptRow).where(AttemptRow.operation_id == op_id)
                    ).first()
                    if att is not None:
                        att.job_id = job.id
                    status_code = 202

                # Bump parent version & clear parent due date atomically!
                parent.version += 1
                series.next_due_at = compute_next_due_at(
                    initial_verdict_at=series.initial_verdict_at,
                    completed_round=parent.round,
                    scheduled=series.scheduled,
                    has_open_child=True,
                )

                self._record_idempotency(
                    sess,
                    owner_id=owner_id,
                    key=idempotency_key,
                    digest=digest,
                    target_case_id=case_id,
                    result_case_id=child.id,
                    status_code=status_code,
                    result_version=child.version,
                )
                committed = True
                return CommandResult(
                    status_code=status_code,
                    snapshot=self._build_snapshot(sess, child, series, now),
                )
        finally:
            if saved_name and not committed:
                self.files.delete(saved_name)

    def advance_demo_case(
        self,
        *,
        owner_id: str,
        case_id: str,
        idempotency_key: str,
        if_match_version: int | None,
    ) -> CommandResult:
        if not self.settings.DEMO_CLOCK_ENABLED:
            raise ForbiddenError("Demo clock is disabled.", code="demo_disabled")
        digest = _compute_request_digest(
            method="POST",
            path=f"/api/v1/cases/{case_id}/advance",
            fields={},
            if_match_version=if_match_version,
        )
        now = self.clock.now()
        with self.db.write_transaction() as sess:
            case_row, series = self._get_owned_case(sess, owner_id=owner_id, case_id=case_id)
            replay = self._lookup_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                expected_target_case_id=case_id,
            )
            if replay is not None:
                return replay
            self._check_if_match(case_row, if_match_version)
            ensure_transition_allowed("advance", Phase(case_row.phase), mode=Mode(series.mode))
            if not series.demo:
                raise ForbiddenError("Only demo sample series can advance time.", code="demo_only")
            if not self._is_latest_round(sess, case_row):
                raise ConflictError("Only the latest round can advance.", code="invalid_transition")
            if series.next_due_at is None:
                raise ConflictError(
                    "This series has no scheduled due instant.", code="invalid_transition"
                )
            already_due = compute_is_due(
                now=now,
                next_due_at=series.next_due_at,
                demo=series.demo,
                demo_offset_seconds=series.demo_offset_seconds,
                is_latest_round=True,
            )
            if already_due:
                raise ConflictError("This series is already due.", code="invalid_transition")

            series.demo_offset_seconds = compute_advance_offset_seconds(
                real_now=now,
                next_due_at=series.next_due_at,
                current_offset_seconds=series.demo_offset_seconds,
            )
            case_row.version += 1

            self._record_idempotency(
                sess,
                owner_id=owner_id,
                key=idempotency_key,
                digest=digest,
                target_case_id=case_id,
                result_case_id=case_row.id,
                status_code=200,
                result_version=case_row.version,
            )
            return CommandResult(
                status_code=200,
                snapshot=self._build_snapshot(sess, case_row, series, now),
            )

    def delete_series(self, *, owner_id: str, series_id: str) -> None:
        now = self.clock.now()
        paths_to_delete: list[str] = []
        with self.db.write_transaction() as sess:
            series = sess.get(SeriesRow, series_id)
            if series is None or series.owner_id != owner_id:
                raise NotFoundError("Series not found.")
            self.ledger.detach_scope_for_deletion(sess, series_id=series_id, now=now)
            revoked_exp = now + timedelta(days=REVOKED_TTL_DAYS)
            sess.merge(
                RevokedIdRow(id=series_id, kind="series", revoked_at=now, expires_at=revoked_exp)
            )
            scope = f"private:{series_id}"
            for crow in sess.scalars(
                select(GenerationCacheRow).where(GenerationCacheRow.scope == scope)
            ).all():
                sess.delete(crow)
            for brow in sess.scalars(select(BlobRow).where(BlobRow.scope == scope)).all():
                paths_to_delete.append(brow.private_path)
                sess.delete(brow)
            sess.delete(series)
        for path in paths_to_delete:
            self.files.delete(path)
