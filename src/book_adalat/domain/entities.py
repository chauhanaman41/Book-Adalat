from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


class Phase(StrEnum):
    PARSING = "parsing"
    EVIDENCE_REVIEW = "evidence_review"
    CHARGING = "charging"
    CHARGE_REVIEW = "charge_review"
    AWAITING_DEFENCE = "awaiting_defence"
    TRANSCRIBING = "transcribing"
    TRANSCRIPT_REVIEW = "transcript_review"
    JUDGING = "judging"
    DECIDED = "decided"
    FAILED = "failed"


class Mode(StrEnum):
    NONFICTION = "nonfiction"
    FICTION = "fiction"
    REFLECTION = "reflection"


class Source(StrEnum):
    SAMPLE = "sample"
    STARTER = "starter"
    NOTE = "note"
    PHOTO = "photo"
    TEXT = "text"


class Locale(StrEnum):
    EN_IN = "en-IN"
    HI_IN = "hi-IN"


class MediaKind(StrEnum):
    CHARGE = "charge"
    VERDICT = "verdict"


class MediaStatus(StrEnum):
    ABSENT = "absent"
    PENDING = "pending"
    READY = "ready"
    UNAVAILABLE = "unavailable"
    EXPIRED = "expired"


class CaptionStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    UNAVAILABLE = "unavailable"


class Reaction(StrEnum):
    ADDRESSED = "addressed"
    UNCERTAIN = "uncertain"


class RubricKind(StrEnum):
    PASSAGE_V1 = "passage_v1"
    REFLECTION_V1 = "reflection_v1"


class JobKind(StrEnum):
    PARSE_SUBMIT = "parse_submit"
    PARSE_POLL = "parse_poll"
    CHARGE = "charge"
    TRANSCRIBE = "transcribe"
    JUDGE = "judge"
    SPEAK = "speak"
    PRISM = "prism"
    CAPTION = "caption"


class JobState(StrEnum):
    QUEUED = "queued"
    LEASED = "leased"
    WAITING = "waiting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RECONCILIATION_PENDING = "reconciliation_pending"


class DispatchState(StrEnum):
    PREPARED = "prepared"
    DISPATCHING = "dispatching"
    SETTLED = "settled"
    RELEASED = "released"
    UNCERTAIN = "uncertain"
    FAILED_CHARGED = "failed_charged"


class ParseJobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    REJECTED = "rejected"


class EvidenceLine(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=2, pattern=r"^L[1-9][0-9]*$")
    text: str = Field(min_length=1, max_length=300)


class Charge(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    line_id: str | None = None
    quote: str | None = None
    question: str = Field(min_length=10, max_length=350)
    keyterms: tuple[str, ...] = ()

    def public_dict(self) -> dict[str, str | None]:
        return {
            "line_id": self.line_id,
            "quote": self.quote,
            "question": self.question,
        }


class PassageVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rubric: Literal[RubricKind.PASSAGE_V1] = RubricKind.PASSAGE_V1
    relevance: StrictInt = Field(ge=0, le=4)
    evidence: StrictInt = Field(ge=0, le=3)
    reasoning: StrictInt = Field(ge=0, le=3)
    total: StrictInt = Field(ge=0, le=10)
    strength: str = Field(min_length=1, max_length=240)
    missed_id: str | None = None
    missed_quote: str | None = None
    feedback: str = Field(min_length=1, max_length=240)
    next_read: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def _check_sum_and_quote(self) -> PassageVerdict:
        if self.relevance + self.evidence + self.reasoning != self.total:
            raise ValueError("total must equal relevance + evidence + reasoning")
        if (self.missed_id is None) != (self.missed_quote is None):
            raise ValueError("missed_id and missed_quote must both be set or both be null")
        return self


class ReflectionVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rubric: Literal[RubricKind.REFLECTION_V1] = RubricKind.REFLECTION_V1
    relevance: StrictInt = Field(ge=0, le=4)
    specificity: StrictInt = Field(ge=0, le=3)
    reasoning: StrictInt = Field(ge=0, le=3)
    total: StrictInt = Field(ge=0, le=10)
    strength: str = Field(min_length=1, max_length=240)
    missed_id: None = None
    missed_quote: None = None
    feedback: str = Field(min_length=1, max_length=240)
    next_read: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def _check_sum(self) -> ReflectionVerdict:
        if self.relevance + self.specificity + self.reasoning != self.total:
            raise ValueError("total must equal relevance + specificity + reasoning")
        return self


Verdict = Annotated[PassageVerdict | ReflectionVerdict, Field(discriminator="rubric")]


class UsageUnits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: int = Field(default=0, ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    reasoning_tokens: int = Field(default=0, ge=0)
    characters: int = Field(default=0, ge=0)
    audio_seconds_billed: int = Field(default=0, ge=0)
    pages: int = Field(default=0, ge=0)

    def to_dict(self) -> dict[str, int]:
        return self.model_dump()


class ProsecutorResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    charge: Charge
    model: str
    usage: UsageUnits = Field(default_factory=UsageUnits)
    insufficient_evidence: bool = False


class JudgeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Verdict
    model: str
    usage: UsageUnits = Field(default_factory=UsageUnits)
    graded_at: datetime


class TranscriptResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    detected_locale: str | None = None
    audio_duration_seconds: float = Field(ge=0.0)
    model: str
    usage: UsageUnits = Field(default_factory=UsageUnits)


class SpeechResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    wav_bytes: bytes
    duration_seconds: float = Field(ge=0.0)
    model: str
    speaker: str
    usage: UsageUnits = Field(default_factory=UsageUnits)


class CaptionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    model: str
    usage: UsageUnits = Field(default_factory=UsageUnits)


class ReactionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reaction: Reaction
    score: float = Field(ge=0.0, le=1.0)
    model: str
    usage: UsageUnits = Field(default_factory=UsageUnits)


class StarterCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    text: str = Field(min_length=40)
    question: str = Field(min_length=10, max_length=350)
    check: str = Field(min_length=1)
    locale: Locale
    mode: Literal[Mode.NONFICTION, Mode.FICTION]
    line_id: str = Field(pattern=r"^L[1-9][0-9]*$")
    subject: str | None = None
