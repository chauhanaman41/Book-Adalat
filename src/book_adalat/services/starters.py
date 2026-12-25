from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from book_adalat.domain.entities import Charge, EvidenceLine, Locale, StarterCard
from book_adalat.domain.errors import ValidationDomainError

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _default_samples_dir() -> Path:
    return _REPO_ROOT / "samples"


@lru_cache(maxsize=4)
def load_starter_cards(samples_dir: str | None = None) -> tuple[StarterCard, ...]:
    root = Path(samples_dir) if samples_dir else _default_samples_dir()
    raw = json.loads((root / "quick.json").read_text(encoding="utf-8"))
    return tuple(StarterCard.model_validate(item) for item in raw)


def list_public_starter_previews(
    *,
    locale: str | None = None,
    samples_dir: str | None = None,
) -> list[dict[str, Any]]:
    """Return safe public starter preview fields — NEVER exposes the offline 'check' worked answer."""
    cards = load_starter_cards(samples_dir)
    out: list[dict[str, Any]] = []
    for card in cards:
        if locale and card.locale.value != locale:
            continue
        out.append(
            {
                "id": card.id,
                "locale": card.locale.value,
                "mode": card.mode.value,
                "subject": card.subject,
                "text": card.text,
                "question": card.question,
            }
        )
    return out


def choose_starter_card(
    *,
    court_locale: Locale,
    served_starter_ids_in_order: list[str],
    samples_dir: str | None = None,
    starter_id: str | None = None,
    include_fiction: bool = True,
) -> StarterCard:
    """Pick an unseen starter for this owner & locale; cycle least-recently-served after exhaustion."""
    cards = [
        card
        for card in load_starter_cards(samples_dir)
        if card.locale == court_locale and (include_fiction or card.mode.value != "fiction")
    ]
    if starter_id is not None:
        for card in cards:
            if card.id == starter_id:
                return card
        raise ValidationDomainError("Unknown starter for this language.", code="invalid_starter")
    if not cards:
        raise ValueError(f"No starter cards available for locale {court_locale.value}.")

    seen = set(served_starter_ids_in_order)
    for card in cards:
        if card.id not in seen:
            return card

    # All cards seen at least once: pick least recently served.
    last_pos: dict[str, int] = {}
    for idx, sid in enumerate(served_starter_ids_in_order):
        last_pos[sid] = idx
    return min(cards, key=lambda c: last_pos.get(c.id, -1))


def load_sample_fixture(
    samples_dir: str | None = None,
) -> tuple[str, str, str, tuple[EvidenceLine, ...], Charge]:
    """Load the synthetic sample fixture (samples/trial.json)."""
    root = Path(samples_dir) if samples_dir else _default_samples_dir()
    data = json.loads((root / "trial.json").read_text(encoding="utf-8"))
    evidence = tuple(EvidenceLine.model_validate(row) for row in data["evidence"])
    ev_map = {line.id: line.text for line in evidence}
    charge_data = data["charge"]
    line_id = charge_data["line_id"]
    charge = Charge(
        line_id=line_id,
        quote=ev_map[line_id],
        question=charge_data["question"],
        keyterms=(),
    )
    return (
        str(data["mode"]),
        str(data["page_locale"]),
        str(data["court_locale"]),
        evidence,
        charge,
    )
