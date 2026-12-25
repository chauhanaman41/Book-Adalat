from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from book_adalat.api.deps import (
    AppState,
    get_state,
    parse_if_match,
    parse_uuid_param,
    require_csrf,
    require_idempotency_key,
    require_session,
)
from book_adalat.api.schemas import EmptyBody
from book_adalat.domain.entities import MediaKind
from book_adalat.storage.models import SessionRow

router = APIRouter(prefix="/api/v1", tags=["media"])


@router.post("/cases/{case_id}/media/{kind}")
def request_media(
    case_id: str,
    kind: MediaKind,
    body: EmptyBody,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    _ = body
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.request_media(
        owner_id=session_row.id,
        case_id=cid,
        kind=kind,
        idempotency_key=idem_key,
        if_match_version=if_match,
    )
    return JSONResponse(
        status_code=result.status_code,
        content=result.snapshot,
        headers={
            "Cache-Control": "no-store",
            "ETag": f'"{result.snapshot["version"]}"',
        },
    )


@router.get("/cases/{case_id}/media/{kind}")
def get_media(
    case_id: str,
    kind: MediaKind,
    session_row: SessionRow = Depends(require_session),
    state: AppState = Depends(get_state),
) -> Response:
    cid = parse_uuid_param(case_id, "case_id")
    wav_bytes = state.trials.read_media_bytes(owner_id=session_row.id, case_id=cid, kind=kind)
    return Response(
        content=wav_bytes,
        media_type="audio/wav",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
