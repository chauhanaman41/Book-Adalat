from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, Literal

from sarvamai import SarvamAI

from book_adalat.domain.clock import Clock
from book_adalat.domain.entities import (
    Charge,
    EvidenceLine,
    JudgeResult,
    Mode,
    ProsecutorResult,
    UsageUnits,
)
from book_adalat.domain.errors import OutputContractError, ProviderError
from book_adalat.domain.rubric import validate_calibrated_judge, validate_prosecutor_output
from book_adalat.providers.sarvam.client import map_sarvam_exception
from book_adalat.services.prompts import judge_system_prompt, prosecutor_system_prompt


def _extract_usage(response: Any) -> UsageUnits:
    usage = getattr(response, "usage", None)
    if usage is None:
        return UsageUnits()
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    cached = 0
    prompt_details = getattr(usage, "prompt_tokens_details", None)
    if prompt_details is not None:
        cached = int(getattr(prompt_details, "cached_tokens", 0) or 0)
    reasoning = 0
    comp_details = getattr(usage, "completion_tokens_details", None)
    if comp_details is not None:
        reasoning = int(getattr(comp_details, "reasoning_tokens", 0) or 0)
    return UsageUnits(
        input_tokens=prompt_tokens,
        cached_input_tokens=min(cached, prompt_tokens),
        output_tokens=completion_tokens,
        reasoning_tokens=min(reasoning, completion_tokens),
    )


def _extract_content_only(response: Any) -> tuple[str, UsageUnits]:
    usage = _extract_usage(response)
    choices = getattr(response, "choices", None) or []
    if not choices:
        raise OutputContractError("Model returned no choices.", fields=("choices",))
    choice = choices[0]
    finish_reason = getattr(choice, "finish_reason", None)
    if finish_reason == "length":
        raise OutputContractError("Model output was truncated.", fields=("finish_reason",))
    message = getattr(choice, "message", None)
    if message is None:
        raise OutputContractError("Model returned no message.", fields=("message",))
    content = getattr(message, "content", None)
    # Discard reasoning_content explicitly per docs/SARVAM.md.
    if not isinstance(content, str) or not content.strip():
        raise OutputContractError(
            "Model returned empty content (reasoning-only reply rejected).", fields=("content",)
        )
    return content, usage


class SarvamProsecutorAdapter:
    provider_name = "sarvam"

    def __init__(self, client: SarvamAI, *, model_name: str = "sarvam-105b-conversations") -> None:
        self._client = client
        self.model_name = model_name

    def charge(
        self,
        *,
        mode: Mode,
        subject: str | None,
        evidence: Sequence[EvidenceLine],
        note: str | None,
        court_locale: str,
        prior_miss: str | None,
        excluded_questions: Sequence[str],
        operation_id: str,
        repair_fields: Sequence[str] = (),
        max_tokens: int = 320,
    ) -> ProsecutorResult:
        user_payload: dict[str, Any] = {
            "mode": mode.value,
            "court_locale": court_locale,
            "prior_miss": prior_miss,
            "excluded_questions": list(excluded_questions),
        }
        if mode == Mode.REFLECTION:
            user_payload["note"] = note or ""
        else:
            user_payload["subject"] = subject
            user_payload["evidence"] = [{"id": line.id, "text": line.text} for line in evidence]
        if repair_fields:
            user_payload["validation_errors_fields"] = list(repair_fields)

        try:
            response = self._client.chat.completions_v2(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": prosecutor_system_prompt(mode)},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
                max_tokens=max_tokens,
                stream=False,
                request_options={"max_retries": 0, "timeout_in_seconds": 45},
            )
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="prosecutor", is_write=True) from exc

        try:
            content, usage = _extract_content_only(response)
        except OutputContractError as exc:
            raise _attach_usage(exc, _extract_usage(response)) from exc
        try:
            charge, insufficient = validate_prosecutor_output(content, mode=mode, evidence=evidence)
        except OutputContractError as exc:
            exc.args = (exc.message,)
            raise _attach_usage(exc, usage) from exc

        if insufficient or charge is None:
            return ProsecutorResult(
                charge=Charge(
                    line_id=None,
                    quote=None,
                    question="Please provide a passage with clearer support for a challenge.",
                    keyterms=(),
                ),
                model=self.model_name,
                usage=usage,
                insufficient_evidence=True,
            )
        return ProsecutorResult(charge=charge, model=self.model_name, usage=usage)


class SarvamJudgeAdapter:
    provider_name = "sarvam"

    def __init__(self, client: SarvamAI, *, clock: Clock, model_name: str = "sarvam-105b") -> None:
        self._client = client
        self._clock = clock
        self.model_name = model_name

    def grade(
        self,
        *,
        mode: Mode,
        subject: str | None,
        evidence: Sequence[EvidenceLine],
        note: str | None,
        charge: Charge,
        defence: str,
        court_locale: str,
        operation_id: str,
        repair_fields: Sequence[str] = (),
        reasoning_effort: Literal["low", "medium", "high", "none"] = "low",
        max_tokens: int = 2048,
    ) -> JudgeResult:
        user_payload: dict[str, Any] = {
            "mode": mode.value,
            "court_locale": court_locale,
            "charge": charge.public_dict(),
            "defence": defence,
        }
        if mode == Mode.REFLECTION:
            user_payload["note"] = note or ""
        else:
            user_payload["subject"] = subject
            user_payload["evidence"] = [{"id": line.id, "text": line.text} for line in evidence]
        if repair_fields:
            user_payload["validation_errors_fields"] = list(repair_fields)

        kwargs: dict[str, Any] = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": judge_system_prompt(mode)},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            "max_tokens": max_tokens,
            "stream": False,
            "reasoning_effort": "none" if reasoning_effort == "none" else reasoning_effort,
            "request_options": {"max_retries": 0, "timeout_in_seconds": 45},
        }
        try:
            response = self._client.chat.completions_v2(**kwargs)
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="judge", is_write=True) from exc

        try:
            content, usage = _extract_content_only(response)
        except OutputContractError as exc:
            raise _attach_usage(exc, _extract_usage(response)) from exc
        supplied_ids = frozenset(line.id for line in evidence)
        try:
            verdict = validate_calibrated_judge(
                content,
                mode=mode,
                evidence=evidence,
                supplied_evidence_ids=supplied_ids,
            )
        except OutputContractError as exc:
            raise _attach_usage(exc, usage) from exc

        return JudgeResult(
            verdict=verdict,
            model=self.model_name,
            usage=usage,
            graded_at=self._clock.now(),
        )


def _attach_usage(exc: OutputContractError, usage: UsageUnits) -> ProviderError:
    err = ProviderError(
        "invalid_output",
        exc.message,
        retryable=True,
        confirmed_not_accepted=False,
        status_code=502,
        units=usage.to_dict(),
    )
    err.fields = exc.fields  # type: ignore[attr-defined]
    return err
