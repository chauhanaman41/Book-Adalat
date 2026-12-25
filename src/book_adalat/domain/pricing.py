from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal, InvalidOperation

from book_adalat.domain.entities import UsageUnits
from book_adalat.domain.errors import DomainError

NANO_INR_PER_INR = 1_000_000_000
TOKENS_PER_MILLION = 1_000_000
CHARS_PER_THOUSAND = 1_000
SECONDS_PER_MINUTE = 60


def _ceil_div(numerator: int, denominator: int) -> int:
    if numerator <= 0:
        return 0
    return (numerator + denominator - 1) // denominator


def parse_inr_to_nano_inr(raw: str | Decimal | int) -> int:
    """Parse a non-negative INR decimal string to integer nano-INR using ceiling rounding."""
    if isinstance(raw, int):
        if raw < 0:
            raise ValueError("Budget INR cannot be negative.")
        return raw * NANO_INR_PER_INR
    try:
        dec = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid INR amount: {raw!r}") from exc
    if not dec.is_finite() or dec < 0:
        raise ValueError(f"INR amount must be finite and non-negative: {raw!r}")
    scaled = (dec * Decimal(NANO_INR_PER_INR)).to_integral_value(rounding=ROUND_CEILING)
    return int(scaled)


def billable_audio_seconds(duration_seconds: float) -> int:
    """Round clip duration up to whole seconds, minimum 1 second per docs/COSTS.md."""
    if duration_seconds <= 0:
        return 1
    return max(1, math.ceil(duration_seconds))


@dataclass(frozen=True, slots=True)
class RateCard:
    version: str
    expires_at: datetime
    # All rates in nano-INR per billing unit.
    chat_uncached_input_per_million: int
    chat_cached_input_per_million: int
    chat_output_per_million: int
    prism_input_per_million: int
    prism_output_per_million: int
    tts_per_1k_chars: int
    stt_per_minute: int
    translate_per_1k_chars: int
    transliterate_per_1k_chars: int
    parse_per_page: int

    def is_expired(self, now: datetime) -> bool:
        current = now.astimezone(UTC) if now.tzinfo else now.replace(tzinfo=UTC)
        expiry = (
            self.expires_at.astimezone(UTC)
            if self.expires_at.tzinfo
            else self.expires_at.replace(tzinfo=UTC)
        )
        return current >= expiry

    def ensure_valid(self, now: datetime) -> None:
        if self.is_expired(now):
            raise DomainError(
                "rate_card_expired",
                f"Rate card {self.version} expired at {self.expires_at.isoformat()}.",
                status_code=503,
                retryable=False,
            )


def default_rate_card(
    *,
    version: str = "2026-12-23",
    expires_at: datetime = datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC),
) -> RateCard:
    """Published pay-as-you-go rates from docs/COSTS.md (1 INR = 1,000,000,000 nano-INR)."""
    return RateCard(
        version=version,
        expires_at=expires_at,
        chat_uncached_input_per_million=10 * NANO_INR_PER_INR,
        chat_cached_input_per_million=250_000_000,  # ₹0.25
        chat_output_per_million=25 * NANO_INR_PER_INR,
        prism_input_per_million=4 * NANO_INR_PER_INR,
        prism_output_per_million=0,
        tts_per_1k_chars=2 * NANO_INR_PER_INR,
        stt_per_minute=490_000_000,  # ₹0.49
        translate_per_1k_chars=2 * NANO_INR_PER_INR,
        transliterate_per_1k_chars=2 * NANO_INR_PER_INR,
        parse_per_page=500_000_000,  # ₹0.50
    )


KNOWN_PAID_FEATURES: frozenset[str] = frozenset(
    {
        "prosecutor",
        "judge",
        "prism",
        "tts",
        "stt",
        "parse",
        "translate",
        "transliterate",
    }
)


def compute_cost_nano_inr(feature: str, units: UsageUnits, rate_card: RateCard) -> int:
    """Compute exact integer nano-INR cost with ceiling rounding.

    - Chat: subtract provider-reported cached input from total input once.
            Reasoning tokens are already a subset of output_tokens (billed once).
    - Audio: billable_seconds rounded up to whole seconds, minimum 1s.
    """
    if feature not in KNOWN_PAID_FEATURES:
        raise DomainError(
            "unknown_rate",
            f"No rate is configured for feature '{feature}'.",
            status_code=503,
            retryable=False,
        )

    if feature in {"prosecutor", "judge"}:
        cached = min(units.cached_input_tokens, units.input_tokens)
        uncached = max(0, units.input_tokens - cached)
        numerator = (
            uncached * rate_card.chat_uncached_input_per_million
            + cached * rate_card.chat_cached_input_per_million
            + units.output_tokens * rate_card.chat_output_per_million
        )
        return _ceil_div(numerator, TOKENS_PER_MILLION)

    if feature == "prism":
        numerator = (
            units.input_tokens * rate_card.prism_input_per_million
            + units.output_tokens * rate_card.prism_output_per_million
        )
        return _ceil_div(numerator, TOKENS_PER_MILLION)

    if feature == "tts":
        return _ceil_div(units.characters * rate_card.tts_per_1k_chars, CHARS_PER_THOUSAND)

    if feature == "stt":
        seconds = max(1, units.audio_seconds_billed) if units.audio_seconds_billed > 0 else 0
        return _ceil_div(seconds * rate_card.stt_per_minute, SECONDS_PER_MINUTE)

    if feature == "translate":
        return _ceil_div(units.characters * rate_card.translate_per_1k_chars, CHARS_PER_THOUSAND)

    if feature == "transliterate":
        return _ceil_div(
            units.characters * rate_card.transliterate_per_1k_chars, CHARS_PER_THOUSAND
        )

    if feature == "parse":
        return units.pages * rate_card.parse_per_page

    raise DomainError("unknown_rate", f"Unsupported feature '{feature}'.", status_code=503)


def estimate_upper_bound_nano_inr(
    feature: str,
    *,
    rate_card: RateCard,
    input_chars: int = 0,
    max_output_tokens: int = 0,
    audio_duration_seconds: float = 0.0,
    pages: int = 1,
) -> int:
    """Conservative upper-bound cost in nano-INR assuming zero cache discount and worst-case tokens."""
    # Upper-bound tokens conservatively: 1 char <= 1 token + framing overhead (covers Indic scripts safely).
    if feature in {"prosecutor", "judge"}:
        upper_input_tokens = max(512, input_chars + 600)
        return compute_cost_nano_inr(
            feature,
            UsageUnits(input_tokens=upper_input_tokens, output_tokens=max_output_tokens),
            rate_card,
        )
    if feature == "prism":
        upper_input_tokens = max(256, input_chars + 300)
        return compute_cost_nano_inr(
            feature,
            UsageUnits(input_tokens=upper_input_tokens, output_tokens=0),
            rate_card,
        )
    if feature in {"tts", "translate", "transliterate"}:
        return compute_cost_nano_inr(
            feature,
            UsageUnits(characters=max(1, input_chars)),
            rate_card,
        )
    if feature == "stt":
        return compute_cost_nano_inr(
            feature,
            UsageUnits(audio_seconds_billed=billable_audio_seconds(audio_duration_seconds)),
            rate_card,
        )
    if feature == "parse":
        return compute_cost_nano_inr(feature, UsageUnits(pages=max(1, pages)), rate_card)

    raise DomainError("unknown_rate", f"No upper-bound estimator for '{feature}'.", status_code=503)
