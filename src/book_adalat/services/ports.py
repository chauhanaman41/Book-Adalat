from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from book_adalat.domain.entities import (
    CaptionResult,
    Charge,
    EvidenceLine,
    JudgeResult,
    Mode,
    ParseJobStatus,
    ProsecutorResult,
    ReactionResult,
    SpeechResult,
    TranscriptResult,
    UsageUnits,
)


@dataclass(frozen=True, slots=True)
class ParseSubmitResponse:
    provider_job_id: str
    usage: UsageUnits


@dataclass(frozen=True, slots=True)
class ParsePollResponse:
    status: ParseJobStatus
    error_code: str | None = None
    pages: int = 1


@dataclass(frozen=True, slots=True)
class ParseReadResponse:
    markdown: str
    partial: bool = False
    usage: UsageUnits = field(default_factory=UsageUnits)


class ParsePort(Protocol):
    provider_name: str
    model_name: str

    def submit(
        self,
        *,
        image_bytes: bytes,
        filename: str,
        mime: str,
        language: str,
        operation_id: str,
    ) -> ParseSubmitResponse: ...

    def poll(self, *, provider_job_id: str) -> ParsePollResponse: ...

    def read(self, *, provider_job_id: str) -> ParseReadResponse: ...


class ProsecutorPort(Protocol):
    provider_name: str
    model_name: str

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
    ) -> ProsecutorResult: ...


class JudgePort(Protocol):
    provider_name: str
    model_name: str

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
    ) -> JudgeResult: ...


class SpeechPort(Protocol):
    provider_name: str
    stt_model_name: str
    tts_model_name: str

    def listen(
        self,
        *,
        wav_bytes: bytes,
        duration_seconds: float,
        keyterms: Sequence[str],
        operation_id: str,
    ) -> TranscriptResult: ...

    def speak(
        self,
        *,
        text: str,
        language_code: str,
        speaker: str,
        dict_id: str | None,
        operation_id: str,
    ) -> SpeechResult: ...


class ReactionPort(Protocol):
    provider_name: str
    model_name: str

    def check(
        self,
        *,
        question: str,
        transcript: str,
        operation_id: str,
        timeout_seconds: float = 2.0,
    ) -> ReactionResult: ...


class LanguagePort(Protocol):
    provider_name: str
    translate_model_name: str

    def translate(
        self,
        *,
        text: str,
        source_locale: str,
        target_locale: str,
        operation_id: str,
    ) -> CaptionResult: ...

    def romanize(
        self,
        *,
        text: str,
        source_locale: str,
        operation_id: str,
    ) -> CaptionResult: ...


@dataclass(frozen=True, slots=True)
class ProviderBundle:
    parse: ParsePort
    prosecutor: ProsecutorPort
    judge: JudgePort
    speech: SpeechPort
    reaction: ReactionPort
    language: LanguagePort
