from __future__ import annotations

from book_adalat.domain.entities import Mode, Phase, Source
from book_adalat.domain.errors import ConflictError

# Retryable core phases from docs/API.md#recovery
RETRYABLE_RESUME_PHASES: frozenset[Phase] = frozenset(
    {Phase.PARSING, Phase.CHARGING, Phase.TRANSCRIBING, Phase.JUDGING}
)

# Strict allowed transitions by command name.
ALLOWED_PHASE_EDGES: dict[str, frozenset[Phase]] = {
    "evidence": frozenset({Phase.EVIDENCE_REVIEW, Phase.CHARGE_REVIEW, Phase.FAILED}),
    "charge_edit": frozenset({Phase.CHARGE_REVIEW}),
    "lock": frozenset({Phase.CHARGE_REVIEW}),
    "answer": frozenset({Phase.CHARGE_REVIEW, Phase.AWAITING_DEFENCE}),
    "defences_text": frozenset({Phase.AWAITING_DEFENCE, Phase.TRANSCRIPT_REVIEW, Phase.FAILED}),
    "defences_audio": frozenset({Phase.AWAITING_DEFENCE, Phase.TRANSCRIPT_REVIEW, Phase.FAILED}),
    "confirm": frozenset({Phase.TRANSCRIPT_REVIEW}),
    "retry": frozenset({Phase.FAILED}),
    "appeals": frozenset({Phase.DECIDED}),
    "advance": frozenset({Phase.DECIDED}),
}

NEXT_PHASE: dict[str, Phase] = {
    "evidence": Phase.CHARGING,
    "charge_edit": Phase.CHARGE_REVIEW,
    "lock": Phase.AWAITING_DEFENCE,
    "answer": Phase.JUDGING,
    "defences_text": Phase.TRANSCRIPT_REVIEW,
    "defences_audio": Phase.TRANSCRIBING,
    "confirm": Phase.JUDGING,
}


def ensure_transition_allowed(
    command: str,
    phase: Phase,
    *,
    mode: Mode | None = None,
    resume_phase: Phase | None = None,
    error_code: str | None = None,
    retry_allowed: bool = False,
) -> Phase:
    """Validate whether a workflow command can run from the current case state."""
    if command == "evidence" and mode == Mode.REFLECTION:
        raise ConflictError("Reflection cases do not accept evidence.", code="invalid_transition")

    allowed = ALLOWED_PHASE_EDGES.get(command)
    if allowed is None or phase not in allowed:
        raise ConflictError(
            f"Action '{command}' is not allowed in phase '{phase.value}'.",
            code="invalid_transition",
        )

    if command == "evidence" and phase == Phase.FAILED:
        if resume_phase not in {Phase.PARSING, Phase.CHARGING} and error_code not in {
            "unreadable_page",
            "insufficient_evidence",
        }:
            raise ConflictError(
                "Evidence replacement is only allowed after OCR or charging failure.",
                code="invalid_transition",
            )
        return Phase.CHARGING

    if command in {"defences_text", "defences_audio"} and phase == Phase.FAILED:
        if resume_phase != Phase.TRANSCRIBING:
            raise ConflictError(
                "Defence replacement is only allowed after transcription failure.",
                code="invalid_transition",
            )
        return NEXT_PHASE[command]

    if command == "retry":
        if error_code == "reconciliation_pending":
            raise ConflictError(
                "Remote outcome is uncertain; wait for reconciliation before retrying.",
                code="reconciliation_pending",
            )
        if not retry_allowed or resume_phase not in RETRYABLE_RESUME_PHASES:
            raise ConflictError(
                "This failure cannot be retried automatically.",
                code="retry_not_allowed",
            )
        return resume_phase

    if command in NEXT_PHASE:
        return NEXT_PHASE[command]
    return phase


def compute_allowed_actions(
    *,
    phase: Phase,
    mode: Mode,
    source: Source,
    round_number: int,
    is_latest_round: bool,
    demo: bool,
    demo_clock_enabled: bool,
    has_future_due: bool,
    error_code: str | None = None,
    resume_phase: Phase | None = None,
    retry_allowed: bool = False,
) -> list[str]:
    """Compute workflow route suffixes permitted for the current snapshot."""
    actions: list[str] = []

    if phase == Phase.EVIDENCE_REVIEW and mode != Mode.REFLECTION:
        actions.append("evidence")
    elif phase == Phase.CHARGE_REVIEW:
        if mode != Mode.REFLECTION:
            actions.append("evidence")
        actions.extend(["charge", "lock", "answer"])
    elif phase == Phase.AWAITING_DEFENCE:
        actions.extend(["defences", "answer"])
    elif phase == Phase.TRANSCRIPT_REVIEW:
        actions.extend(["defences", "confirm"])
    elif phase == Phase.DECIDED:
        if is_latest_round and round_number < 3:
            actions.append("appeals")
        if is_latest_round and demo and demo_clock_enabled and has_future_due:
            actions.append("advance")
    elif phase == Phase.FAILED:
        if (
            retry_allowed
            and error_code != "reconciliation_pending"
            and resume_phase in RETRYABLE_RESUME_PHASES
        ):
            actions.append("retry")
        if mode != Mode.REFLECTION and (
            resume_phase in {Phase.PARSING, Phase.CHARGING}
            or error_code in {"unreadable_page", "insufficient_evidence"}
        ):
            actions.append("evidence")
        if resume_phase == Phase.TRANSCRIBING:
            actions.append("defences")

    return actions
