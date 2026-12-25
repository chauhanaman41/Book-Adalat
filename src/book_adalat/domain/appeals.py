from __future__ import annotations

from datetime import datetime, timedelta

APPEAL_DAY_OFFSETS: tuple[int, ...] = (1, 3, 7)
MAX_ROUND = 3


def compute_next_due_at(
    *,
    initial_verdict_at: datetime | None,
    completed_round: int,
    scheduled: bool,
    has_open_child: bool = False,
) -> datetime | None:
    """Anchor optional review suggestions to first verdict + [1, 3, 7] days indexed by completed round."""
    if not scheduled or has_open_child or initial_verdict_at is None:
        return None
    if completed_round < 0 or completed_round >= len(APPEAL_DAY_OFFSETS):
        return None
    return initial_verdict_at + timedelta(days=APPEAL_DAY_OFFSETS[completed_round])


def effective_now(now: datetime, *, demo: bool, demo_offset_seconds: int) -> datetime:
    if demo and demo_offset_seconds > 0:
        return now + timedelta(seconds=demo_offset_seconds)
    return now


def compute_is_due(
    *,
    now: datetime,
    next_due_at: datetime | None,
    demo: bool,
    demo_offset_seconds: int,
    is_latest_round: bool,
) -> bool:
    if not is_latest_round or next_due_at is None:
        return False
    return effective_now(now, demo=demo, demo_offset_seconds=demo_offset_seconds) >= next_due_at


def compute_advance_offset_seconds(
    *,
    real_now: datetime,
    next_due_at: datetime,
    current_offset_seconds: int,
) -> int:
    """Return the minimum per-series offset so a demo series reaches next_due_at."""
    delta = (next_due_at - real_now).total_seconds()
    needed = max(0, int(delta) + (1 if delta > int(delta) else 0))
    return max(current_offset_seconds, needed)
