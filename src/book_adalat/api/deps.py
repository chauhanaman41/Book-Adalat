from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Request

from book_adalat.config import Settings
from book_adalat.domain.errors import (
    ForbiddenError,
    PreconditionRequiredError,
    ValidationDomainError,
)
from book_adalat.services.trials import TrialService
from book_adalat.storage.models import SessionRow
from book_adalat.worker.limits import SlidingWindowLimiter

SESSION_COOKIE_NAME = "ba_session"


@dataclass(frozen=True, slots=True)
class AppState:
    settings: Settings
    trials: TrialService
    limiter: SlidingWindowLimiter


def get_state(request: Request) -> AppState:
    return request.app.state.ba_state  # type: ignore[no-any-return]


def get_trials(state: AppState = Depends(get_state)) -> TrialService:
    return state.trials


def client_ip(request: Request, settings: Settings) -> str:
    direct = request.client.host if request.client else "unknown"
    if settings.trusted_proxies and direct in settings.trusted_proxies:
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or direct
    return direct


def validate_origin_for_bootstrap(request: Request, settings: Settings) -> None:
    origin = request.headers.get("Origin")
    if origin is None:
        # Allow non-browser CLI/loopback tests when Origin is omitted.
        return
    normalized = origin.rstrip("/")
    if normalized not in settings.allowed_origins:
        raise ForbiddenError("Origin not allowed for session bootstrap.", code="origin_forbidden")


def require_session(request: Request, state: AppState = Depends(get_state)) -> SessionRow:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return state.trials.authenticate(token)


def require_csrf(
    request: Request,
    session_row: SessionRow = Depends(require_session),
    state: AppState = Depends(get_state),
) -> SessionRow:
    csrf = request.headers.get("X-CSRF-Token")
    state.trials.verify_csrf(session_row, csrf)
    state.limiter.check_and_record(
        f"writes:{session_row.id}",
        limit=state.settings.RATE_LIMIT_WRITES_PER_SESSION_MIN,
        window_seconds=60,
    )
    return session_row


def require_idempotency_key(request: Request) -> str:
    raw = request.headers.get("Idempotency-Key", "").strip()
    if not raw:
        raise ValidationDomainError(
            "Idempotency-Key UUID header is required.",
            code="idempotency_key_required",
            fields=("Idempotency-Key",),
        )
    try:
        parsed = uuid.UUID(raw)
    except ValueError as exc:
        raise ValidationDomainError(
            "Idempotency-Key must be a valid UUID.",
            code="invalid_idempotency_key",
            fields=("Idempotency-Key",),
        ) from exc
    return str(parsed)


def parse_if_match(request: Request) -> int | None:
    raw = request.headers.get("If-Match")
    if raw is None:
        return None
    stripped = raw.strip()
    if not (len(stripped) >= 3 and stripped.startswith('"') and stripped.endswith('"')):
        raise PreconditionRequiredError('If-Match must be a quoted integer version, e.g. "1".')
    inner = stripped[1:-1]
    if not inner.isdigit():
        raise PreconditionRequiredError('If-Match must be a quoted integer version, e.g. "1".')
    version = int(inner)
    if version < 1:
        raise PreconditionRequiredError(
            'If-Match must be a quoted positive integer version, e.g. "1".'
        )
    return version


def parse_uuid_param(raw: str, name: str = "id") -> str:
    try:
        return str(uuid.UUID(raw))
    except ValueError as exc:
        raise ValidationDomainError(
            f"Invalid UUID for {name}.",
            code="invalid_id",
            fields=(name,),
        ) from exc
