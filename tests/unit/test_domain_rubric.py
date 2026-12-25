from __future__ import annotations

import json

import pytest

from book_adalat.domain.entities import (
    EvidenceLine,
    Mode,
    PassageVerdict,
    ReflectionVerdict,
    RubricKind,
)
from book_adalat.domain.errors import OutputContractError
from book_adalat.domain.rubric import validate_judge_output, validate_prosecutor_output


def test_passage_verdict_validation_and_quote_resolution() -> None:
    ev = (
        EvidenceLine(id="L1", text="Walkers recalled more words."),
        EvidenceLine(id="L2", text="Only six volunteers took part."),
    )
    payload = {
        "relevance": 4,
        "evidence": 2,
        "reasoning": 2,
        "strength": "Good focus on scope.",
        "missed_id": "L2",
        "feedback": "Cite the sample size.",
        "next_read": "Check for a larger trial.",
    }
    verdict = validate_judge_output(json.dumps(payload), mode=Mode.NONFICTION, evidence=ev)
    assert isinstance(verdict, PassageVerdict)
    assert verdict.rubric == RubricKind.PASSAGE_V1
    assert verdict.total == 8
    assert verdict.missed_quote == "Only six volunteers took part."


def test_passage_verdict_rejects_bad_contracts() -> None:
    ev = (EvidenceLine(id="L1", text="Claim."), EvidenceLine(id="L2", text="Limit."))
    base = {
        "relevance": 3,
        "evidence": 2,
        "reasoning": 2,
        "strength": "Clear.",
        "missed_id": "L2",
        "feedback": "Note limit.",
        "next_read": "Re-read L2.",
    }
    # Code fence rejected
    with pytest.raises(OutputContractError):
        validate_judge_output(
            f"```json\n{json.dumps(base)}\n```", mode=Mode.NONFICTION, evidence=ev
        )
    # Invalid JSON / non-object rejected
    with pytest.raises(OutputContractError):
        validate_judge_output("not json", mode=Mode.NONFICTION, evidence=ev)
    with pytest.raises(OutputContractError):
        validate_judge_output("[]", mode=Mode.NONFICTION, evidence=ev)
    # String coercion rejected
    with pytest.raises(OutputContractError):
        validate_judge_output({**base, "relevance": "3"}, mode=Mode.NONFICTION, evidence=ev)
    # Boolean rejected as int
    with pytest.raises(OutputContractError):
        validate_judge_output({**base, "reasoning": True}, mode=Mode.NONFICTION, evidence=ev)
    # Wrong rubric key rejected
    with pytest.raises(OutputContractError):
        validate_judge_output({**base, "specificity": 2}, mode=Mode.NONFICTION, evidence=ev)
    # Extra field rejected
    with pytest.raises(OutputContractError):
        validate_judge_output({**base, "total": 7}, mode=Mode.NONFICTION, evidence=ev)
    # Unknown missed_id rejected
    with pytest.raises(OutputContractError):
        validate_judge_output({**base, "missed_id": "L9"}, mode=Mode.NONFICTION, evidence=ev)
    # Subset violation rejected
    with pytest.raises(OutputContractError):
        validate_judge_output(
            base,
            mode=Mode.NONFICTION,
            evidence=ev,
            supplied_evidence_ids=frozenset({"L1"}),
        )
    # Blank prose rejected
    with pytest.raises(OutputContractError):
        validate_judge_output({**base, "feedback": "   "}, mode=Mode.NONFICTION, evidence=ev)


def test_reflection_verdict_validation_and_rejects() -> None:
    payload = {
        "relevance": 4,
        "specificity": 3,
        "reasoning": 2,
        "strength": "Concrete test proposed.",
        "missed_id": None,
        "feedback": "Compare against reading once.",
        "next_read": "Time both methods on tomorrow's chapter.",
    }
    verdict = validate_judge_output(payload, mode=Mode.REFLECTION, evidence=())
    assert isinstance(verdict, ReflectionVerdict)
    assert verdict.rubric == RubricKind.REFLECTION_V1
    assert verdict.total == 9
    assert verdict.missed_id is None
    assert verdict.missed_quote is None

    with pytest.raises(OutputContractError):
        validate_judge_output({**payload, "evidence": 2}, mode=Mode.REFLECTION, evidence=())
    with pytest.raises(OutputContractError):
        validate_judge_output({**payload, "missed_id": "L1"}, mode=Mode.REFLECTION, evidence=())


def test_prosecutor_output_validation() -> None:
    ev = (EvidenceLine(id="L1", text="Six volunteers walked for twenty minutes."),)
    charge, insufficient = validate_prosecutor_output(
        {
            "line_id": "L1",
            "question": "Does this hold for larger groups?",
            "keyterms": ["volunteers", "invented"],
        },
        mode=Mode.NONFICTION,
        evidence=ev,
    )
    assert not insufficient
    assert charge is not None
    assert charge.quote == ev[0].text
    assert charge.keyterms == ("volunteers",)

    none_charge, is_insuff = validate_prosecutor_output(
        {"issue": "insufficient_evidence"}, mode=Mode.NONFICTION, evidence=ev
    )
    assert none_charge is None and is_insuff

    with pytest.raises(OutputContractError):
        validate_prosecutor_output(
            {"issue": "insufficient_evidence"}, mode=Mode.REFLECTION, evidence=()
        )
    with pytest.raises(OutputContractError):
        validate_prosecutor_output({"issue": "bad_code"}, mode=Mode.NONFICTION, evidence=ev)
    with pytest.raises(OutputContractError):
        validate_prosecutor_output(
            {"line_id": "L1", "question": "Valid reflection question?"},
            mode=Mode.REFLECTION,
            evidence=(),
        )
    rcharge, _ = validate_prosecutor_output(
        {"line_id": None, "question": "What single observation would change your mind?"},
        mode=Mode.REFLECTION,
        evidence=(),
    )
    assert rcharge is not None and rcharge.line_id is None and rcharge.quote is None

    with pytest.raises(OutputContractError):
        validate_prosecutor_output(
            {"line_id": None, "question": "Does this need a line ID?"},
            mode=Mode.NONFICTION,
            evidence=ev,
        )
    with pytest.raises(OutputContractError):
        validate_prosecutor_output(
            {"line_id": "L99", "question": "Unknown line question?"},
            mode=Mode.NONFICTION,
            evidence=ev,
        )
    with pytest.raises(OutputContractError):
        validate_prosecutor_output(
            {"line_id": "L1", "question": "short"}, mode=Mode.NONFICTION, evidence=ev
        )
    with pytest.raises(OutputContractError):
        validate_prosecutor_output(
            {"line_id": "L1", "question": "          "}, mode=Mode.NONFICTION, evidence=ev
        )
