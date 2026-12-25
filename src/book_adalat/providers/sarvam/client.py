from __future__ import annotations

from typing import Any

import httpx
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError
from sarvamai.core.request_options import RequestOptions

from book_adalat.domain.errors import ProviderError

NO_RETRY_OPTIONS: RequestOptions = {"max_retries": 0}


def build_sarvam_client(*, api_key: str, timeout_seconds: float = 45.0) -> SarvamAI:
    if not api_key.strip():
        raise ProviderError(
            "missing_credentials", "SARVAM_API_KEY is not configured.", status_code=503
        )
    http_client = httpx.Client(
        timeout=httpx.Timeout(connect=5.0, read=timeout_seconds, write=timeout_seconds, pool=5.0),
        follow_redirects=False,
    )
    return SarvamAI(api_subscription_key=api_key, httpx_client=http_client)


def map_sarvam_exception(exc: Exception, *, operation: str, is_write: bool = True) -> ProviderError:
    """Convert SDK/HTTP errors into typed ProviderError without exposing provider bodies."""
    if isinstance(exc, ProviderError):
        return exc

    if isinstance(exc, ApiError):
        status = getattr(exc, "status_code", None)
        headers = getattr(exc, "headers", None) or {}
        retry_after = _parse_retry_after(headers)

        if status == 402:
            return ProviderError(
                "credits_unavailable",
                "Sarvam API credits are exhausted.",
                retryable=False,
                confirmed_not_accepted=True,
                status_code=503,
            )
        if status in {401, 403}:
            return ProviderError(
                "provider_auth_failed",
                "Sarvam API authentication failed.",
                retryable=False,
                confirmed_not_accepted=True,
                status_code=503,
            )
        if status == 400:
            return ProviderError(
                "invalid_provider_request",
                f"Sarvam rejected the {operation} request.",
                retryable=False,
                confirmed_not_accepted=True,
                status_code=422,
            )
        if status == 429:
            return ProviderError(
                "rate_limited",
                "Sarvam rate limit reached. Try again shortly.",
                retryable=True,
                confirmed_not_accepted=True,
                status_code=429,
                retry_after_seconds=retry_after or 5,
            )
        if status is not None and 500 <= status <= 599:
            return ProviderError(
                "provider_unavailable",
                f"Sarvam {operation} service returned a server error.",
                retryable=not is_write,
                ambiguous_outcome=is_write,
                status_code=503,
                retry_after_seconds=retry_after,
            )
        return ProviderError(
            "provider_unavailable",
            f"Sarvam {operation} call failed.",
            retryable=False,
            ambiguous_outcome=is_write,
            status_code=503,
        )

    if isinstance(exc, (httpx.ConnectTimeout, httpx.ConnectError)):
        return ProviderError(
            "provider_unavailable",
            f"Could not connect to Sarvam for {operation}.",
            retryable=True,
            confirmed_not_accepted=True,
            status_code=503,
        )

    if isinstance(
        exc, (httpx.ReadTimeout, httpx.WriteTimeout, httpx.RemoteProtocolError, TimeoutError)
    ):
        return ProviderError(
            "reconciliation_pending" if is_write else "provider_timeout",
            f"Sarvam {operation} request timed out.",
            retryable=not is_write,
            ambiguous_outcome=is_write,
            status_code=503,
        )

    return ProviderError(
        "provider_unavailable",
        f"Unexpected error communicating with Sarvam for {operation}.",
        retryable=False,
        ambiguous_outcome=is_write,
        status_code=503,
    )


def _parse_retry_after(headers: Any) -> int | None:
    try:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw is None:
            return None
        value = int(float(str(raw).strip()))
        return max(1, min(value, 120))
    except (ValueError, TypeError, AttributeError):
        return None
