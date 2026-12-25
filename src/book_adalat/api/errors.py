from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from book_adalat.domain.errors import DomainError


def request_id_from(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    retryable: bool = False,
    retry_after_seconds: int | None = None,
    reset_at: str | None = None,
) -> JSONResponse:
    inner: dict[str, Any] = {
        "code": code,
        "message": message,
        "retryable": retryable,
        "request_id": request_id,
        "retry_after_seconds": retry_after_seconds,
    }
    if reset_at is not None:
        inner["reset_at"] = reset_at
    headers: dict[str, str] = {"Cache-Control": "no-store"}
    if retry_after_seconds is not None:
        headers["Retry-After"] = str(max(1, retry_after_seconds))
    return JSONResponse(status_code=status_code, content={"error": inner}, headers=headers)


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    detail = exc.to_detail(request_id_from(request))
    headers: dict[str, str] = {"Cache-Control": "no-store"}
    if exc.retry_after_seconds is not None:
        headers["Retry-After"] = str(max(1, exc.retry_after_seconds))
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": detail.to_dict()},
        headers=headers,
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(p) for p in first.get("loc", ()))
    msg = str(first.get("msg", "Invalid request payload."))
    summary = f"{loc}: {msg}" if loc else msg
    return error_response(
        status_code=422,
        code="invalid_input",
        message=summary[:240],
        request_id=request_id_from(request),
    )


async def unhandled_error_handler(request: Request, _exc: Exception) -> JSONResponse:
    return error_response(
        status_code=500,
        code="internal_error",
        message="An unexpected error occurred.",
        request_id=request_id_from(request),
    )
