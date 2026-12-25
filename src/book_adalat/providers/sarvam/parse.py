from __future__ import annotations

import io
from typing import Any

import httpx
from sarvamai import SarvamAI

from book_adalat.domain.entities import ParseJobStatus, UsageUnits
from book_adalat.domain.errors import ProviderError
from book_adalat.providers.sarvam.client import map_sarvam_exception
from book_adalat.services.media_safety import (
    MAX_ZIP_BYTES,
    extract_markdown_from_zip,
    validate_provider_download_url,
)
from book_adalat.services.ports import ParsePollResponse, ParseReadResponse, ParseSubmitResponse


class SarvamParseAdapter:
    provider_name = "sarvam"

    def __init__(self, client: SarvamAI, *, model_name: str = "sarvam-vision-v1") -> None:
        self._client = client
        self.model_name = model_name

    def submit(
        self,
        *,
        image_bytes: bytes,
        filename: str,
        mime: str,
        language: str,
        operation_id: str,
    ) -> ParseSubmitResponse:
        try:
            stream = io.BytesIO(image_bytes)
            response = self._client.doc_ai.parse(
                idempotency_key=operation_id,
                file=[(filename, stream, mime)],
                language=language,
                output_format="md",
                model=self.model_name,
                request_options={"max_retries": 0, "timeout_in_seconds": 20},
            )
            job_id = str(getattr(response, "job_id", "")).strip()
            if not job_id:
                raise ProviderError(
                    "reconciliation_pending",
                    "Parse submission did not return a job ID.",
                    ambiguous_outcome=True,
                )
            return ParseSubmitResponse(provider_job_id=job_id, usage=UsageUnits(pages=1))
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="parse_submit", is_write=True) from exc

    def poll(self, *, provider_job_id: str) -> ParsePollResponse:
        try:
            response = self._client.doc_ai.get_status(
                job_id=provider_job_id,
                request_options={"max_retries": 0, "timeout_in_seconds": 20},
            )
            raw_status = str(
                getattr(response, "status", "") or getattr(response, "state", "")
            ).lower()
            if raw_status == "completed":
                status = ParseJobStatus.COMPLETED
            elif raw_status == "partially_completed":
                status = ParseJobStatus.PARTIALLY_COMPLETED
            elif raw_status in {"failed", "error"}:
                status = ParseJobStatus.FAILED
            elif raw_status == "rejected":
                status = ParseJobStatus.REJECTED
            elif raw_status in {"running", "processing", "in_progress"}:
                status = ParseJobStatus.RUNNING
            else:
                status = ParseJobStatus.PENDING
            return ParsePollResponse(status=status, pages=1)
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="parse_poll", is_write=False) from exc

    def read(self, *, provider_job_id: str) -> ParseReadResponse:
        try:
            dl_resp = self._client.doc_ai.get_download_url(
                job_id=provider_job_id,
                request_options={"max_retries": 0, "timeout_in_seconds": 20},
            )
            url = _extract_url(dl_resp)
            validate_provider_download_url(url)

            # Never forward Sarvam auth headers to signed download URLs; reject unvalidated redirects.
            with (
                httpx.Client(
                    timeout=httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0),
                    follow_redirects=False,
                ) as http,
                http.stream("GET", url) as resp,
            ):
                if 300 <= resp.status_code < 400:
                    raise ProviderError(
                        "provider_unavailable",
                        "Refusing redirect on signed parse download.",
                        status_code=503,
                    )
                if resp.status_code != 200:
                    raise ProviderError(
                        "provider_unavailable",
                        "Failed to download parsed page archive.",
                        status_code=503,
                    )
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > MAX_ZIP_BYTES:
                        raise ProviderError(
                            "unreadable_page",
                            "Parse archive exceeded 10 MiB limit.",
                            status_code=422,
                        )
                    chunks.append(chunk)
            markdown = extract_markdown_from_zip(b"".join(chunks))
            return ParseReadResponse(markdown=markdown, partial=False, usage=UsageUnits(pages=1))
        except Exception as exc:
            if isinstance(exc, ProviderError):
                raise
            raise map_sarvam_exception(exc, operation="parse_read", is_write=False) from exc


def _extract_url(obj: Any) -> str:
    for attr in ("download_url", "url", "signed_url"):
        val = getattr(obj, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    raise ProviderError("provider_unavailable", "Missing signed download URL.", status_code=503)
