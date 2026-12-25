from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from book_adalat.domain.appeals import (
    compute_advance_offset_seconds,
    compute_is_due,
    compute_next_due_at,
    effective_now,
)
from book_adalat.domain.entities import Mode, Phase, Source
from book_adalat.domain.errors import ConflictError
from book_adalat.domain.transitions import compute_allowed_actions, ensure_transition_allowed


def test_transitions_core_happy_and_invalid_edges() -> None:
    assert (
        ensure_transition_allowed("evidence", Phase.EVIDENCE_REVIEW, mode=Mode.NONFICTION)
        == Phase.CHARGING
    )
    assert (
        ensure_transition_allowed("charge_edit", Phase.CHARGE_REVIEW, mode=Mode.NONFICTION)
        == Phase.CHARGE_REVIEW
    )
    assert (
        ensure_transition_allowed("lock", Phase.CHARGE_REVIEW, mode=Mode.NONFICTION)
        == Phase.AWAITING_DEFENCE
    )
    assert (
        ensure_transition_allowed("answer", Phase.CHARGE_REVIEW, mode=Mode.REFLECTION)
        == Phase.JUDGING
    )
    assert (
        ensure_transition_allowed("answer", Phase.AWAITING_DEFENCE, mode=Mode.NONFICTION)
        == Phase.JUDGING
    )
    assert (
        ensure_transition_allowed("defences_text", Phase.AWAITING_DEFENCE, mode=Mode.NONFICTION)
        == Phase.TRANSCRIPT_REVIEW
    )
    assert (
        ensure_transition_allowed("defences_audio", Phase.AWAITING_DEFENCE, mode=Mode.NONFICTION)
        == Phase.TRANSCRIBING
    )
    assert (
        ensure_transition_allowed("confirm", Phase.TRANSCRIPT_REVIEW, mode=Mode.NONFICTION)
        == Phase.JUDGING
    )
    assert (
        ensure_transition_allowed("appeals", Phase.DECIDED, mode=Mode.NONFICTION) == Phase.DECIDED
    )
    assert (
        ensure_transition_allowed("advance", Phase.DECIDED, mode=Mode.NONFICTION) == Phase.DECIDED
    )

    with pytest.raises(ConflictError):
        ensure_transition_allowed("evidence", Phase.CHARGE_REVIEW, mode=Mode.REFLECTION)
    with pytest.raises(ConflictError):
        ensure_transition_allowed("unknown_cmd", Phase.CHARGE_REVIEW)
    with pytest.raises(ConflictError):
        ensure_transition_allowed("answer", Phase.DECIDED)


def test_transitions_recovery_rules() -> None:
    assert (
        ensure_transition_allowed(
            "evidence", Phase.FAILED, mode=Mode.NONFICTION, resume_phase=Phase.PARSING
        )
        == Phase.CHARGING
    )
    with pytest.raises(ConflictError):
        ensure_transition_allowed(
            "evidence", Phase.FAILED, mode=Mode.NONFICTION, resume_phase=Phase.JUDGING
        )

    assert (
        ensure_transition_allowed(
            "defences_text", Phase.FAILED, mode=Mode.NONFICTION, resume_phase=Phase.TRANSCRIBING
        )
        == Phase.TRANSCRIPT_REVIEW
    )
    with pytest.raises(ConflictError):
        ensure_transition_allowed(
            "defences_audio", Phase.FAILED, mode=Mode.NONFICTION, resume_phase=Phase.JUDGING
        )

    assert (
        ensure_transition_allowed(
            "retry", Phase.FAILED, resume_phase=Phase.CHARGING, retry_allowed=True
        )
        == Phase.CHARGING
    )
    with pytest.raises(ConflictError) as exc_rec:
        ensure_transition_allowed(
            "retry",
            Phase.FAILED,
            resume_phase=Phase.CHARGING,
            error_code="reconciliation_pending",
            retry_allowed=True,
        )
    assert exc_rec.value.code == "reconciliation_pending"

    with pytest.raises(ConflictError) as exc_no:
        ensure_transition_allowed(
            "retry", Phase.FAILED, resume_phase=Phase.CHARGING, retry_allowed=False
        )
    assert exc_no.value.code == "retry_not_allowed"


def test_compute_allowed_actions_matrix() -> None:
    assert compute_allowed_actions(
        phase=Phase.EVIDENCE_REVIEW,
        mode=Mode.NONFICTION,
        source=Source.TEXT,
        round_number=0,
        is_latest_round=True,
        demo=False,
        demo_clock_enabled=False,
        has_future_due=False,
    ) == ["evidence"]

    assert compute_allowed_actions(
        phase=Phase.CHARGE_REVIEW,
        mode=Mode.REFLECTION,
        source=Source.NOTE,
        round_number=0,
        is_latest_round=True,
        demo=False,
        demo_clock_enabled=False,
        has_future_due=False,
    ) == ["charge", "lock", "answer"]

    assert compute_allowed_actions(
        phase=Phase.CHARGE_REVIEW,
        mode=Mode.NONFICTION,
        source=Source.TEXT,
        round_number=0,
        is_latest_round=True,
        demo=False,
        demo_clock_enabled=False,
        has_future_due=False,
    ) == ["evidence", "charge", "lock", "answer"]

    assert compute_allowed_actions(
        phase=Phase.AWAITING_DEFENCE,
        mode=Mode.NONFICTION,
        source=Source.TEXT,
        round_number=0,
        is_latest_round=True,
        demo=False,
        demo_clock_enabled=False,
        has_future_due=False,
    ) == ["defences", "answer"]

    assert compute_allowed_actions(
        phase=Phase.TRANSCRIPT_REVIEW,
        mode=Mode.NONFICTION,
        source=Source.TEXT,
        round_number=0,
        is_latest_round=True,
        demo=False,
        demo_clock_enabled=False,
        has_future_due=False,
    ) == ["defences", "confirm"]

    assert compute_allowed_actions(
        phase=Phase.DECIDED,
        mode=Mode.NONFICTION,
        source=Source.SAMPLE,
        round_number=0,
        is_latest_round=True,
        demo=True,
        demo_clock_enabled=True,
        has_future_due=True,
    ) == ["appeals", "advance"]

    assert (
        compute_allowed_actions(
            phase=Phase.DECIDED,
            mode=Mode.NONFICTION,
            source=Source.SAMPLE,
            round_number=3,
            is_latest_round=True,
            demo=False,
            demo_clock_enabled=False,
            has_future_due=False,
        )
        == []
    )

    assert compute_allowed_actions(
        phase=Phase.FAILED,
        mode=Mode.NONFICTION,
        source=Source.PHOTO,
        round_number=0,
        is_latest_round=True,
        demo=False,
        demo_clock_enabled=False,
        has_future_due=False,
        error_code="provider_timeout",
        resume_phase=Phase.PARSING,
        retry_allowed=True,
    ) == ["retry", "evidence"]

    assert compute_allowed_actions(
        phase=Phase.FAILED,
        mode=Mode.NONFICTION,
        source=Source.TEXT,
        round_number=0,
        is_latest_round=True,
        demo=False,
        demo_clock_enabled=False,
        has_future_due=False,
        error_code="reconciliation_pending",
        resume_phase=Phase.TRANSCRIBING,
        retry_allowed=True,
    ) == ["defences"]


def test_appeals_schedule_and_demo_clock_boundaries() -> None:
    t0 = datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)
    assert compute_next_due_at(initial_verdict_at=t0, completed_round=0, scheduled=False) is None
    assert (
        compute_next_due_at(
            initial_verdict_at=t0, completed_round=0, scheduled=True, has_open_child=True
        )
        is None
    )
    assert compute_next_due_at(initial_verdict_at=None, completed_round=0, scheduled=True) is None
    assert compute_next_due_at(
        initial_verdict_at=t0, completed_round=0, scheduled=True
    ) == t0 + timedelta(days=1)
    assert compute_next_due_at(
        initial_verdict_at=t0, completed_round=1, scheduled=True
    ) == t0 + timedelta(days=3)
    assert compute_next_due_at(
        initial_verdict_at=t0, completed_round=2, scheduled=True
    ) == t0 + timedelta(days=7)
    assert compute_next_due_at(initial_verdict_at=t0, completed_round=3, scheduled=True) is None

    due = t0 + timedelta(days=1)
    assert not compute_is_due(
        now=due - timedelta(seconds=1),
        next_due_at=due,
        demo=False,
        demo_offset_seconds=0,
        is_latest_round=True,
    )
    assert compute_is_due(
        now=due, next_due_at=due, demo=False, demo_offset_seconds=0, is_latest_round=True
    )
    assert not compute_is_due(
        now=due, next_due_at=due, demo=False, demo_offset_seconds=0, is_latest_round=False
    )
    assert not compute_is_due(
        now=due, next_due_at=None, demo=False, demo_offset_seconds=0, is_latest_round=True
    )

    offset = compute_advance_offset_seconds(
        real_now=t0, next_due_at=due + timedelta(milliseconds=250), current_offset_seconds=0
    )
    assert effective_now(t0, demo=True, demo_offset_seconds=offset) >= due + timedelta(
        milliseconds=250
    )
    assert effective_now(t0, demo=False, demo_offset_seconds=offset) == t0
