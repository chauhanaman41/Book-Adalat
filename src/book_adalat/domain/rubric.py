from __future__ import annotations

import json
import unicodedata
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from book_adalat.domain.entities import (
    Charge,
    EvidenceLine,
    Mode,
    PassageVerdict,
    ReflectionVerdict,
    RubricKind,
    Verdict,
)
from book_adalat.domain.errors import OutputContractError
from book_adalat.domain.evidence import evidence_map, ground_keyterms


class _RawPassageJudgePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    relevance: StrictInt = Field(ge=0, le=4)
    evidence: StrictInt = Field(ge=0, le=3)
    reasoning: StrictInt = Field(ge=0, le=3)
    strength: str = Field(min_length=1, max_length=240)
    missed_id: str | None
    feedback: str = Field(min_length=1, max_length=240)
    next_read: str = Field(min_length=1, max_length=240)


class _RawReflectionJudgePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    relevance: StrictInt = Field(ge=0, le=4)
    specificity: StrictInt = Field(ge=0, le=3)
    reasoning: StrictInt = Field(ge=0, le=3)
    strength: str = Field(min_length=1, max_length=240)
    missed_id: None
    feedback: str = Field(min_length=1, max_length=240)
    next_read: str = Field(min_length=1, max_length=240)


class _RawProsecutorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    line_id: str | None
    question: str = Field(min_length=10, max_length=350)
    keyterms: list[str] = Field(default_factory=list)


class _RawInsufficientEvidencePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    issue: str


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        # Reject markdown code fences? Actually prompt says return one JSON object without commentary;
        # rejecting prevents silently papering over contract violations.
        raise OutputContractError("Model response must be a raw JSON object.", fields=("content",))
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise OutputContractError("Model response is not valid JSON.", fields=("content",)) from exc
    if not isinstance(parsed, dict):
        raise OutputContractError("Model response must be a JSON object.", fields=("content",))
    return parsed


def _error_fields(exc: ValidationError) -> tuple[str, ...]:
    names: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ())) or "payload"
        if loc not in names:
            names.append(loc)
    return tuple(names)


def _check_non_blank_prose(fields: dict[str, str]) -> None:
    bad = [name for name, val in fields.items() if not val.strip()]
    if bad:
        raise OutputContractError("Prose fields must not be blank.", fields=tuple(bad))


def rubric_for_mode(mode: Mode) -> RubricKind:
    return RubricKind.REFLECTION_V1 if mode == Mode.REFLECTION else RubricKind.PASSAGE_V1


# Independent ceilings for each level of demonstrated understanding.
_BASIS_LIMITS = {
    "empty": (0, 0, 0),
    "generic": (1, 0, 1),
    "fabricated": (2, 0, 1),
    "restatement": (2, 2, 1),
    "partial": (3, 2, 2),
    "supported": (4, 3, 3),
}


def validate_calibrated_judge(
    raw_content: str,
    *,
    mode: Mode,
    evidence: Sequence[EvidenceLine],
    supplied_evidence_ids: frozenset[str],
) -> Verdict:
    """Validate the model's internal classification before publishing the stable v1 verdict."""
    data = _parse_json_object(raw_content)
    basis = data.pop("basis", None)
    if (
        not isinstance(basis, str)
        or basis not in _BASIS_LIMITS
        or (mode == Mode.REFLECTION and basis == "fabricated")
    ):
        raise OutputContractError("Invalid grading basis.", fields=("basis",))
    if "support_id" not in data:
        raise OutputContractError("Missing support reference.", fields=("support_id",))
    support = data.pop("support_id")
    if support is not None and (
        mode == Mode.REFLECTION
        or not isinstance(support, str)
        or support not in supplied_evidence_ids
        or support not in evidence_map(evidence)
    ):
        raise OutputContractError("Unknown support reference.", fields=("support_id",))
    # Reject malformed or inflated out-of-range raw fields before applying policy.
    verdict = validate_judge_output(
        data, mode=mode, evidence=evidence, supplied_evidence_ids=supplied_evidence_ids
    )
    rel, detail, reasoning = _BASIS_LIMITS[basis]
    axis = "specificity" if mode == Mode.REFLECTION else "evidence"
    if mode != Mode.REFLECTION and support is None:
        detail = 0
        rel, reasoning = min(rel, 3), min(reasoning, 2)
    data["relevance"] = min(verdict.relevance, rel)
    data[axis] = min(data[axis], detail)
    data["reasoning"] = min(verdict.reasoning, reasoning)
    return validate_judge_output(
        data, mode=mode, evidence=evidence, supplied_evidence_ids=supplied_evidence_ids
    )


def validate_judge_output(
    raw_content: str | dict[str, Any],
    *,
    mode: Mode,
    evidence: Sequence[EvidenceLine],
    supplied_evidence_ids: frozenset[str] | None = None,
) -> Verdict:
    """Strictly validate Judge JSON output, reject coercion/extra fields, sum total and resolve quote server-side."""
    data = _parse_json_object(raw_content) if isinstance(raw_content, str) else dict(raw_content)
    rubric = rubric_for_mode(mode)

    if rubric == RubricKind.REFLECTION_V1:
        if "evidence" in data:
            raise OutputContractError(
                "Reflection verdict must not contain 'evidence'.",
                fields=("evidence",),
            )
        try:
            payload = _RawReflectionJudgePayload.model_validate(data)
        except ValidationError as exc:
            raise OutputContractError(
                "Reflection verdict failed schema validation.",
                fields=_error_fields(exc),
            ) from exc
        _check_non_blank_prose(
            {
                "strength": payload.strength,
                "feedback": payload.feedback,
                "next_read": payload.next_read,
            }
        )
        total = payload.relevance + payload.specificity + payload.reasoning
        return ReflectionVerdict(
            relevance=payload.relevance,
            specificity=payload.specificity,
            reasoning=payload.reasoning,
            total=total,
            strength=unicodedata.normalize("NFC", payload.strength.strip()),
            missed_id=None,
            missed_quote=None,
            feedback=unicodedata.normalize("NFC", payload.feedback.strip()),
            next_read=unicodedata.normalize("NFC", payload.next_read.strip()),
        )

    if "specificity" in data:
        raise OutputContractError(
            "Passage verdict must not contain 'specificity'.",
            fields=("specificity",),
        )
    try:
        passage_payload = _RawPassageJudgePayload.model_validate(data)
    except ValidationError as exc:
        raise OutputContractError(
            "Passage verdict failed schema validation.",
            fields=_error_fields(exc),
        ) from exc
    _check_non_blank_prose(
        {
            "strength": passage_payload.strength,
            "feedback": passage_payload.feedback,
            "next_read": passage_payload.next_read,
        }
    )

    lines = evidence_map(evidence)
    missed_quote: str | None = None
    if passage_payload.missed_id is not None:
        if passage_payload.missed_id not in lines:
            raise OutputContractError(
                "Judge cited an unknown evidence line ID.",
                fields=("missed_id",),
            )
        if (
            supplied_evidence_ids is not None
            and passage_payload.missed_id not in supplied_evidence_ids
        ):
            raise OutputContractError(
                "Judge cited a line ID outside the supplied subset.",
                fields=("missed_id",),
            )
        missed_quote = lines[passage_payload.missed_id]

    total = passage_payload.relevance + passage_payload.evidence + passage_payload.reasoning
    return PassageVerdict(
        relevance=passage_payload.relevance,
        evidence=passage_payload.evidence,
        reasoning=passage_payload.reasoning,
        total=total,
        strength=unicodedata.normalize("NFC", passage_payload.strength.strip()),
        missed_id=passage_payload.missed_id,
        missed_quote=missed_quote,
        feedback=unicodedata.normalize("NFC", passage_payload.feedback.strip()),
        next_read=unicodedata.normalize("NFC", passage_payload.next_read.strip()),
    )


def validate_prosecutor_output(
    raw_content: str | dict[str, Any],
    *,
    mode: Mode,
    evidence: Sequence[EvidenceLine],
) -> tuple[Charge | None, bool]:
    """Validate Prosecutor JSON output. Returns (Charge, False) or (None, True) for insufficient_evidence."""
    data = _parse_json_object(raw_content) if isinstance(raw_content, str) else dict(raw_content)

    if "issue" in data:
        try:
            insufficient = _RawInsufficientEvidencePayload.model_validate(data)
        except ValidationError as exc:
            raise OutputContractError(
                "Invalid insufficient_evidence payload.",
                fields=_error_fields(exc),
            ) from exc
        if insufficient.issue != "insufficient_evidence":
            raise OutputContractError("Unsupported issue code from Prosecutor.", fields=("issue",))
        if mode == Mode.REFLECTION:
            raise OutputContractError(
                "Reflection mode cannot report insufficient_evidence.",
                fields=("issue",),
            )
        return None, True

    try:
        payload = _RawProsecutorPayload.model_validate(data)
    except ValidationError as exc:
        raise OutputContractError(
            "Prosecutor charge failed schema validation.",
            fields=_error_fields(exc),
        ) from exc

    question = unicodedata.normalize("NFC", payload.question.strip())
    if len(question) < 10 or len(question) > 350:
        raise OutputContractError(
            "Charge question must be 10-350 characters.", fields=("question",)
        )

    if mode == Mode.REFLECTION:
        if payload.line_id is not None:
            raise OutputContractError(
                "Reflection charge must have null line_id.",
                fields=("line_id",),
            )
        return Charge(line_id=None, quote=None, question=question, keyterms=()), False

    if payload.line_id is None:
        raise OutputContractError("Passage charge requires line_id.", fields=("line_id",))

    lines = evidence_map(evidence)
    if payload.line_id not in lines:
        raise OutputContractError("Prosecutor cited an unknown line_id.", fields=("line_id",))

    grounded = ground_keyterms(payload.keyterms, evidence)
    return (
        Charge(
            line_id=payload.line_id,
            quote=lines[payload.line_id],
            question=question,
            keyterms=grounded,
        ),
        False,
    )
