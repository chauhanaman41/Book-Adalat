from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class ErrorDetail:
    code: str
    message: str
    retryable: bool = False
    request_id: str = ""
    retry_after_seconds: int | None = None
    reset_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "request_id": self.request_id,
            "retry_after_seconds": self.retry_after_seconds,
        }
        if self.reset_at is not None:
            payload["reset_at"] = self.reset_at.isoformat().replace("+00:00", "Z")
        return payload


class DomainError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        retryable: bool = False,
        retry_after_seconds: int | None = None,
        reset_at: datetime | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
        self.reset_at = reset_at

    def to_detail(self, request_id: str = "") -> ErrorDetail:
        return ErrorDetail(
            code=self.code,
            message=self.message,
            retryable=self.retryable,
            request_id=request_id,
            retry_after_seconds=self.retry_after_seconds,
            reset_at=self.reset_at,
        )


class ValidationDomainError(DomainError):
    def __init__(
        self, message: str, *, code: str = "invalid_input", fields: tuple[str, ...] = ()
    ) -> None:
        super().__init__(code, message, status_code=422, retryable=False)
        self.fields = fields


class ConflictError(DomainError):
    def __init__(self, message: str, *, code: str = "conflict") -> None:
        super().__init__(code, message, status_code=409, retryable=False)


class PreconditionRequiredError(DomainError):
    def __init__(self, message: str = "If-Match header with quoted version is required.") -> None:
        super().__init__("precondition_required", message, status_code=428, retryable=False)


class PreconditionFailedError(DomainError):
    def __init__(self, message: str = "Resource version is stale.") -> None:
        super().__init__("stale_version", message, status_code=412, retryable=False)


class NotFoundError(DomainError):
    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__("not_found", message, status_code=404, retryable=False)


class AuthError(DomainError):
    def __init__(
        self, message: str = "Session missing or expired.", *, code: str = "session_expired"
    ) -> None:
        super().__init__(code, message, status_code=401, retryable=False)


class ForbiddenError(DomainError):
    def __init__(self, message: str = "Forbidden.", *, code: str = "csrf_invalid") -> None:
        super().__init__(code, message, status_code=403, retryable=False)


class QuotaExceededError(DomainError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retry_after_seconds: int | None = None,
        reset_at: datetime | None = None,
    ) -> None:
        super().__init__(
            code,
            message,
            status_code=429,
            retryable=False,
            retry_after_seconds=retry_after_seconds,
            reset_at=reset_at,
        )


class ProviderError(DomainError):
    """Typed provider failure — never carries raw provider response bodies."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        confirmed_not_accepted: bool = False,
        ambiguous_outcome: bool = False,
        status_code: int = 503,
        retry_after_seconds: int | None = None,
        units: dict[str, int] | None = None,
    ) -> None:
        super().__init__(
            code,
            message,
            status_code=status_code,
            retryable=retryable,
            retry_after_seconds=retry_after_seconds,
        )
        self.confirmed_not_accepted = confirmed_not_accepted
        self.ambiguous_outcome = ambiguous_outcome
        self.units = units or {}


class OutputContractError(DomainError):
    def __init__(self, message: str, *, fields: tuple[str, ...] = ()) -> None:
        super().__init__("invalid_output", message, status_code=502, retryable=True)
        self.fields = fields
