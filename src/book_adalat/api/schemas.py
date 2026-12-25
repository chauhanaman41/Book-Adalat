from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from book_adalat.domain.entities import Locale, MediaKind, Mode


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmptyBody(StrictRequest):
    pass


class SampleCaseRequest(StrictRequest):
    demo: bool = False
    speech: bool = False
    scheduled: bool = False


class QuickCaseRequest(StrictRequest):
    starter_id: str | None = Field(None, min_length=1, max_length=80)
    note: str | None = None
    court_locale: Locale = Locale.EN_IN
    speech: bool = False
    scheduled: bool = False


class CreateTextCaseRequest(StrictRequest):
    text: str
    mode: Mode = Mode.NONFICTION
    page_locale: Locale = Locale.EN_IN
    court_locale: Locale = Locale.EN_IN
    subject: str | None = None
    speech: bool = False
    scheduled: bool = False


class EvidenceReplaceRequest(StrictRequest):
    text: str


class ChargeEditRequest(StrictRequest):
    question: str
    line_id: str | None = None


class AnswerRequest(StrictRequest):
    text: str
    reaction_requested: bool = False


class DefenceTextRequest(StrictRequest):
    text: str


class ConfirmTranscriptRequest(StrictRequest):
    text: str
    reaction_requested: bool = False


class CaptionRequest(StrictRequest):
    kind: MediaKind
    target_locale: Locale
    romanize: bool = False


class AppealTextRequest(StrictRequest):
    text: str | None = None
    page_locale: Locale | None = None


class SessionResponse(BaseModel):
    expires_at: str
    csrf_token: str
    capabilities: dict[str, Any]


class CaseSummary(BaseModel):
    id: str
    series_id: str
    round: int
    phase: str
    version: int
    mode: str
    source: str
    next_due_at: str | None
    is_due: bool


class CaseListResponse(BaseModel):
    items: list[CaseSummary]
    next_cursor: str | None


class HealthResponse(BaseModel):
    status: str = Field(default="ok")
