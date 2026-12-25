from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response

from book_adalat.api.deps import (
    SESSION_COOKIE_NAME,
    AppState,
    client_ip,
    get_state,
    require_csrf,
    validate_origin_for_bootstrap,
)
from book_adalat.api.schemas import SessionResponse
from book_adalat.storage.models import SessionRow

router = APIRouter(prefix="/api/v1", tags=["session"])


@router.post("/session", response_model=SessionResponse)
def bootstrap_session(
    request: Request,
    response: Response,
    state: AppState = Depends(get_state),
) -> SessionResponse:
    validate_origin_for_bootstrap(request, state.settings)
    ip = client_ip(request, state.settings)
    state.limiter.check_and_record(
        f"session:{ip}",
        limit=state.settings.RATE_LIMIT_SESSIONS_PER_IP_HOUR,
        window_seconds=3600,
    )
    existing = request.cookies.get(SESSION_COOKIE_NAME)
    info = state.trials.create_or_resume_session(existing)
    response.headers["Cache-Control"] = "no-store"
    if info.raw_token:
        samesite: str = (
            "none"
            if state.settings.cookie_secure and len(state.settings.allowed_origins) > 1
            else "lax"
        )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=info.raw_token,
            httponly=True,
            secure=state.settings.cookie_secure,
            samesite=samesite,  # type: ignore[arg-type]
            path="/",
            max_age=state.settings.SESSION_TTL_DAYS * 86400,
        )
    return SessionResponse(
        expires_at=info.expires_at.isoformat().replace("+00:00", "Z"),
        csrf_token=info.csrf_token,
        capabilities=info.capabilities,
    )


@router.delete("/session", status_code=204)
def delete_session(
    response: Response,
    session_row: SessionRow = Depends(require_csrf),
    state: AppState = Depends(get_state),
) -> Response:
    state.trials.delete_session(session_row.id)
    response.status_code = 204
    response.headers["Cache-Control"] = "no-store"
    samesite: str = (
        "none"
        if state.settings.cookie_secure and len(state.settings.allowed_origins) > 1
        else "lax"
    )
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=state.settings.cookie_secure,
        httponly=True,
        samesite=samesite,  # type: ignore[arg-type]
    )
    return response


@router.get("/starters")
def list_starters(
    response: Response,
    locale: str | None = Query(default=None),
    state: AppState = Depends(get_state),
) -> dict[str, Any]:
    """Public starter card previews (never includes offline 'check' worked answers)."""
    response.headers["Cache-Control"] = "public, max-age=300"
    return {"items": state.trials.list_starters(locale=locale)}
