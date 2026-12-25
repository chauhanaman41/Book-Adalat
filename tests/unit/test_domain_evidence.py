from __future__ import annotations

import pytest

from book_adalat.domain.entities import EvidenceLine
from book_adalat.domain.errors import ValidationDomainError
from book_adalat.domain.evidence import (
    MAX_PASSAGE_CHARS,
    MIN_PASSAGE_CHARS,
    ground_keyterms,
    resolve_quote,
    segment_evidence,
    select_evidence_for_prompt,
    strip_markup,
)


def test_strip_markup_and_nfc_normalization() -> None:
    raw = "  # Heading\r\n<script>alert(1)</script> **Bold** [link](https://x.test)  e\u0301  "
    cleaned = strip_markup(raw)
    assert "script" not in cleaned or "<script>" not in cleaned
    assert "<" not in cleaned
    assert "**" not in cleaned
    assert "https://x.test" not in cleaned
    assert "é" in cleaned
    assert "\r" not in cleaned


def test_segment_evidence_english_and_hindi_danda() -> None:
    text = (
        "सोलह लोगों ने एक सप्ताह तक पढ़ाई की। "
        "केवल चार ने अभ्यास किया! "
        "बाकी लोगों ने केवल नोट्स पढ़े? "
        "अंत में नतीजा स्पष्ट नहीं था॥"
    )
    lines = segment_evidence(text, validate_length=True)
    assert len(lines) == 4
    assert [line.id for line in lines] == ["L1", "L2", "L3", "L4"]
    assert all(len(line.text) <= 300 for line in lines)


def test_segment_evidence_splits_long_sentence_without_spaces() -> None:
    huge = "a" * 650
    lines = segment_evidence(huge, validate_length=True)
    assert len(lines) == 3
    assert len(lines[0].text) == 300
    assert len(lines[1].text) == 300
    assert len(lines[2].text) == 50


def test_segment_evidence_splits_long_sentence_on_spaces() -> None:
    words = " ".join(["evidence"] * 80)
    lines = segment_evidence(words, validate_length=True)
    assert len(lines) >= 3
    assert all(len(line.text) <= 300 for line in lines)


def test_segment_evidence_length_boundaries() -> None:
    with pytest.raises(ValidationDomainError):
        segment_evidence("x" * (MIN_PASSAGE_CHARS - 1), validate_length=True)
    exact_min = segment_evidence("x" * MIN_PASSAGE_CHARS, validate_length=True)
    assert len(exact_min) == 1

    with pytest.raises(ValidationDomainError):
        segment_evidence("x" * (MAX_PASSAGE_CHARS + 1), validate_length=True)

    assert segment_evidence("   ", validate_length=False) == ()


def test_resolve_quote_and_invalid_line() -> None:
    ev = (EvidenceLine(id="L1", text="First sentence."),)
    assert resolve_quote(ev, "L1") == "First sentence."
    with pytest.raises(ValidationDomainError):
        resolve_quote(ev, "L9")


def test_ground_keyterms_keeps_only_verbatim_up_to_ten() -> None:
    ev = (
        EvidenceLine(
            id="L1",
            text="alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu.",
        ),
    )
    terms = [
        "alpha",
        "ALPHA",  # duplicate case-insensitive
        "fabricated_term",
        " " * 3,
        "x" * 65,
        "beta",
        "gamma",
        "delta",
        "epsilon",
        "zeta",
        "eta",
        "theta",
        "iota",
        "kappa",
        "lambda",
    ]
    kept = ground_keyterms(terms, ev)
    assert len(kept) == 10
    assert "fabricated_term" not in kept
    assert kept[0] == "alpha"
    assert ground_keyterms([], ev) == ()
    assert ground_keyterms(["alpha"], ()) == ()


def test_select_evidence_for_prompt_keeps_negations_and_final_line() -> None:
    ev = (
        EvidenceLine(
            id="L1",
            text="The study reported a small rise in scores after morning reading sessions.",
        ),
        EvidenceLine(
            id="L2", text="Participants attended class in a quiet room on campus every Tuesday."
        ),
        EvidenceLine(
            id="L3", text="Weather remained mild during the entire spring semester in town."
        ),
        EvidenceLine(
            id="L4", text="However, only six students took part and no control group existed."
        ),
    )
    assert select_evidence_for_prompt((), max_total_chars=100) == ()
    assert select_evidence_for_prompt(ev, max_total_chars=None) == ev
    selected = select_evidence_for_prompt(
        ev, chosen_line_id="L1", defence="scores L1", max_total_chars=240
    )
    ids = {line.id for line in selected}
    assert "L1" in ids
    assert "L4" in ids
    # When even selected lines exceed max_total_chars, fall back to full passage rather than dropping negations.
    fallback = select_evidence_for_prompt(
        ev, chosen_line_id="L1", defence="scores", max_total_chars=10
    )
    assert fallback == ev
