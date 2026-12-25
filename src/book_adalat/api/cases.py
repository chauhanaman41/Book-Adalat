from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from book_adalat.api.deps import (
    AppState,
    client_ip,
    get_state,
    parse_if_match,
    parse_uuid_param,
    require_csrf,
    require_idempotency_key,
    require_session,
)
from book_adalat.api.schemas import (
    AnswerRequest,
    AppealTextRequest,
    CaptionRequest,
    CaseListResponse,
    ChargeEditRequest,
    ConfirmTranscriptRequest,
    CreateTextCaseRequest,
    DefenceTextRequest,
    EmptyBody,
    EvidenceReplaceRequest,
    QuickCaseRequest,
    SampleCaseRequest,
)
from book_adalat.domain.entities import Locale, Mode
from book_adalat.domain.errors import DomainError, ValidationDomainError
from book_adalat.services.media_safety import MAX_IMAGE_BYTES
from book_adalat.storage.models import SessionRow

router = APIRouter(prefix="/api/v1", tags=["cases"])


def _json_snapshot(snapshot: dict[str, Any], status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=snapshot,
        headers={
            "Cache-Control": "no-store",
            "ETag": f'"{snapshot["version"]}"',
        },
    )


def _check_case_creation_limits(request: Request, session_row: SessionRow, state: AppState) -> None:
    state.limiter.check_and_record(
        f"cases_sess:{session_row.id}",
        limit=state.settings.RATE_LIMIT_CASES_PER_SESSION_HOUR,
        window_seconds=3600,
    )
    ip = client_ip(request, state.settings)
    state.limiter.check_and_record(
        f"cases_ip:{ip}",
        limit=state.settings.RATE_LIMIT_CASES_PER_IP_HOUR,
        window_seconds=3600,
    )


def _parse_bool_form(value: Any, *, field_name: str, default: bool = False) -> bool:
    if value is None:
        return default
    raw = str(value).strip().lower()
    if raw in {"true", "1", "yes", "on"}:
        return True
    if raw in {"false", "0", "no", "off", ""}:
        return False
    raise ValidationDomainError(f"Invalid boolean value for {field_name}.", fields=(field_name,))


def _parse_locale_form(value: Any, *, field_name: str, default: Locale = Locale.EN_IN) -> Locale:
    if value is None or str(value).strip() == "":
        return default
    try:
        return Locale(str(value).strip())
    except ValueError as exc:
        raise ValidationDomainError(
            f"Unsupported locale for {field_name}.", fields=(field_name,)
        ) from exc


@router.post("/cases/sample")
def create_sample_case(
    body: SampleCaseRequest,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    _check_case_creation_limits(request, session_row, state)
    result = state.trials.create_sample_case(
        owner_id=session_row.id,
        idempotency_key=idem_key,
        demo=body.demo,
        speech=body.speech,
        scheduled=body.scheduled,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/quick")
def create_quick_case(
    body: QuickCaseRequest,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    _check_case_creation_limits(request, session_row, state)
    result = state.trials.create_quick_case(
        owner_id=session_row.id,
        idempotency_key=idem_key,
        note=body.note,
        starter_id=body.starter_id,
        court_locale=body.court_locale,
        speech=body.speech,
        scheduled=body.scheduled,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases")
async def create_case(
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    _check_case_creation_limits(request, session_row, state)
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        allowed_keys = {
            "file",
            "text",
            "parse",
            "mode",
            "page_locale",
            "court_locale",
            "subject",
            "speech",
            "scheduled",
        }
        unknown = set(form.keys()) - allowed_keys
        if unknown:
            raise ValidationDomainError(f"Unknown form field(s): {', '.join(sorted(unknown))}.")
        has_text = "text" in form and str(form.get("text") or "").strip() != ""
        file_obj = form.get("file")
        has_file = file_obj is not None and hasattr(file_obj, "read")
        if has_text and has_file:
            raise ValidationDomainError("Cannot submit both text and photo in one request.")
        if not has_file:
            raise ValidationDomainError(
                "Multipart POST /cases requires a photo file.", code="invalid_input"
            )
        data = await file_obj.read(MAX_IMAGE_BYTES + 1)  # type: ignore[union-attr]
        if len(data) > MAX_IMAGE_BYTES:
            raise DomainError(
                "file_too_large", "Image exceeds maximum upload size (5 MB).", status_code=413
            )
        parse_consent = _parse_bool_form(form.get("parse"), field_name="parse", default=False)
        mode_raw = str(form.get("mode") or "nonfiction").strip()
        try:
            mode = Mode(mode_raw)
        except ValueError as exc:
            raise ValidationDomainError("Unsupported mode.", fields=("mode",)) from exc
        page_locale = _parse_locale_form(form.get("page_locale"), field_name="page_locale")
        court_locale = _parse_locale_form(form.get("court_locale"), field_name="court_locale")
        subject = str(form.get("subject")) if form.get("subject") is not None else None
        speech = _parse_bool_form(form.get("speech"), field_name="speech", default=False)
        scheduled = _parse_bool_form(form.get("scheduled"), field_name="scheduled", default=False)
        result = state.trials.create_photo_case(
            owner_id=session_row.id,
            idempotency_key=idem_key,
            image_bytes=data,
            parse_consent=parse_consent,
            mode=mode,
            page_locale=page_locale,
            court_locale=court_locale,
            subject=subject,
            speech=speech,
            scheduled=scheduled,
        )
        return _json_snapshot(result.snapshot, result.status_code)

    if "application/json" not in content_type:
        raise DomainError(
            "unsupported_media", "Use application/json or multipart/form-data.", status_code=415
        )

    try:
        raw_json = await request.json()
        parsed = CreateTextCaseRequest.model_validate(raw_json)
    except ValidationError as exc:
        errs = exc.errors()
        if errs:
            loc = ".".join(str(p) for p in errs[0]["loc"])
            msg = errs[0]["msg"]
            raise ValidationDomainError(f"{loc}: {msg}") from exc
        raise ValidationDomainError("Invalid payload") from exc
    except Exception as exc:
        raise ValidationDomainError("Invalid JSON request body.") from exc

    result = state.trials.create_text_case(
        owner_id=session_row.id,
        idempotency_key=idem_key,
        text=parsed.text,
        mode=parsed.mode,
        page_locale=parsed.page_locale,
        court_locale=parsed.court_locale,
        subject=parsed.subject,
        speech=parsed.speech,
        scheduled=parsed.scheduled,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.get("/cases", response_model=CaseListResponse)
def list_cases(
    response: Response,
    due: bool = Query(default=False),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    session_row: SessionRow = Depends(require_session),
    state: AppState = Depends(get_state),
) -> CaseListResponse:
    response.headers["Cache-Control"] = "no-store"
    data = state.trials.list_cases(
        owner_id=session_row.id,
        due_only=due,
        cursor=cursor,
        limit=limit,
    )
    return CaseListResponse.model_validate(data)


@router.get("/cases/{case_id}")
def get_case(
    case_id: str,
    session_row: SessionRow = Depends(require_session),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    snap = state.trials.get_case_snapshot(owner_id=session_row.id, case_id=cid)
    return _json_snapshot(snap, 200)


@router.post("/cases/{case_id}/evidence")
def replace_evidence(
    case_id: str,
    body: EvidenceReplaceRequest,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.replace_evidence(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
        text=body.text,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.patch("/cases/{case_id}/charge")
def edit_charge(
    case_id: str,
    body: ChargeEditRequest,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.edit_charge(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
        question=body.question,
        line_id=body.line_id,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/lock")
def lock_charge(
    case_id: str,
    body: EmptyBody,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    _ = body
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.lock_charge(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/answer")
def submit_answer(
    case_id: str,
    body: AnswerRequest,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.submit_answer(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
        text=body.text,
        reaction_requested=body.reaction_requested,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/defences")
async def submit_defence(
    case_id: str,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        unknown = set(form.keys()) - {"file", "text"}
        if unknown:
            raise ValidationDomainError(f"Unknown form field(s): {', '.join(sorted(unknown))}.")
        has_text = "text" in form and str(form.get("text") or "").strip() != ""
        file_obj = form.get("file")
        has_file = file_obj is not None and hasattr(file_obj, "read")
        if has_text and has_file:
            raise ValidationDomainError("Cannot submit both text and audio in one request.")
        if not has_file:
            raise ValidationDomainError("Multipart defences require an audio file.")
        audio_bytes = await file_obj.read(2 * 1024 * 1024 + 1)  # type: ignore[union-attr]
        result = state.trials.submit_audio_defence(
            owner_id=session_row.id,
            case_id=cid,
            idempotency_key=idem_key,
            if_match_version=if_match,
            audio_bytes=audio_bytes,
        )
        return _json_snapshot(result.snapshot, result.status_code)

    if "application/json" not in content_type:
        raise DomainError(
            "unsupported_media", "Use application/json or multipart/form-data.", status_code=415
        )

    try:
        raw_json = await request.json()
        parsed = DefenceTextRequest.model_validate(raw_json)
    except ValidationError as exc:
        errs = exc.errors()
        if errs:
            loc = ".".join(str(p) for p in errs[0]["loc"])
            msg = errs[0]["msg"]
            raise ValidationDomainError(f"{loc}: {msg}") from exc
        raise ValidationDomainError("Invalid payload") from exc
    except Exception as exc:
        raise ValidationDomainError("Invalid JSON request body.") from exc

    result = state.trials.submit_text_defence(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
        text=parsed.text,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/confirm")
def confirm_transcript(
    case_id: str,
    body: ConfirmTranscriptRequest,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.confirm_transcript(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
        text=body.text,
        reaction_requested=body.reaction_requested,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/captions")
def request_captions(
    case_id: str,
    body: CaptionRequest,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.request_captions(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
        kind=body.kind,
        target_locale=body.target_locale,
        romanize=body.romanize,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/retry")
def retry_case(
    case_id: str,
    body: EmptyBody,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    _ = body
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.retry_case(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/appeals")
async def create_appeal(
    case_id: str,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        unknown = set(form.keys()) - {"file", "text", "parse", "page_locale"}
        if unknown:
            raise ValidationDomainError(f"Unknown form field(s): {', '.join(sorted(unknown))}.")
        has_text = "text" in form and str(form.get("text") or "").strip() != ""
        file_obj = form.get("file")
        has_file = file_obj is not None and hasattr(file_obj, "read")
        if has_text and has_file:
            raise ValidationDomainError("Cannot submit both text and photo in one appeal.")
        if not has_file:
            raise ValidationDomainError("Multipart appeal requires a photo file.")
        data = await file_obj.read(MAX_IMAGE_BYTES + 1)  # type: ignore[union-attr]
        if len(data) > MAX_IMAGE_BYTES:
            raise DomainError(
                "file_too_large", "Image exceeds maximum upload size (5 MB).", status_code=413
            )
        parse_consent = _parse_bool_form(form.get("parse"), field_name="parse", default=False)
        page_locale = (
            _parse_locale_form(form.get("page_locale"), field_name="page_locale")
            if form.get("page_locale") is not None
            else None
        )
        result = state.trials.create_appeal(
            owner_id=session_row.id,
            case_id=cid,
            idempotency_key=idem_key,
            if_match_version=if_match,
            new_image_bytes=data,
            parse_consent=parse_consent,
            page_locale=page_locale,
        )
        return _json_snapshot(result.snapshot, result.status_code)

    if "application/json" not in content_type:
        raise DomainError(
            "unsupported_media", "Use application/json or multipart/form-data.", status_code=415
        )

    try:
        raw_json = await request.json()
        parsed = AppealTextRequest.model_validate(raw_json)
    except ValidationError as exc:
        errs = exc.errors()
        if errs:
            loc = ".".join(str(p) for p in errs[0]["loc"])
            msg = errs[0]["msg"]
            raise ValidationDomainError(f"{loc}: {msg}") from exc
        raise ValidationDomainError("Invalid payload") from exc
    except Exception as exc:
        raise ValidationDomainError("Invalid JSON request body.") from exc

    result = state.trials.create_appeal(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
        new_text=parsed.text,
        page_locale=parsed.page_locale,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.post("/cases/{case_id}/advance")
def advance_demo_case(
    case_id: str,
    body: EmptyBody,
    request: Request,
    session_row: SessionRow = Depends(require_csrf),
    idem_key: str = Depends(require_idempotency_key),
    state: AppState = Depends(get_state),
) -> JSONResponse:
    _ = body
    cid = parse_uuid_param(case_id, "case_id")
    if_match = parse_if_match(request)
    result = state.trials.advance_demo_case(
        owner_id=session_row.id,
        case_id=cid,
        idempotency_key=idem_key,
        if_match_version=if_match,
    )
    return _json_snapshot(result.snapshot, result.status_code)


@router.delete("/series/{series_id}", status_code=204)
def delete_series(
    series_id: str,
    session_row: SessionRow = Depends(require_csrf),
    state: AppState = Depends(get_state),
) -> Response:
    sid = parse_uuid_param(series_id, "series_id")
    state.trials.delete_series(owner_id=session_row.id, series_id=sid)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
