from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from book_adalat.domain.cache_keys import (
    build_caption_cache_payload,
    build_playback_cache_payload,
    build_question_cache_payload,
    compute_cache_digest,
)
from book_adalat.domain.entities import UsageUnits
from book_adalat.domain.errors import DomainError
from book_adalat.domain.pricing import (
    billable_audio_seconds,
    compute_cost_nano_inr,
    default_rate_card,
    estimate_upper_bound_nano_inr,
    parse_inr_to_nano_inr,
)


def test_pricing_worked_examples_exact_nano_inr() -> None:
    rc = default_rate_card()
    # Worked check from docs/QUALITY.md:
    # 1,000 total input (200 cached => 800 uncached) + 300 completion (100 thinking subset)
    # = 800*10/1e6 + 200*0.25/1e6 + 300*25/1e6 = 0.008 + 0.00005 + 0.0075 = ₹0.01555 = 15,550,000 nano-INR
    units = UsageUnits(
        input_tokens=1000, cached_input_tokens=200, output_tokens=300, reasoning_tokens=100
    )
    assert compute_cost_nano_inr("judge", units, rc) == 15_550_000
    assert compute_cost_nano_inr("prosecutor", units, rc) == 15_550_000

    # Audio 1.1s rounds up to 2s at ₹0.49/min => ceil(2 * 490_000_000 / 60) = 16,333,334 nano-INR
    assert billable_audio_seconds(1.1) == 2
    assert billable_audio_seconds(0.0) == 1
    assert compute_cost_nano_inr("stt", UsageUnits(audio_seconds_billed=2), rc) == 16_333_334

    assert compute_cost_nano_inr("tts", UsageUnits(characters=500), rc) == 1_000_000_000
    assert compute_cost_nano_inr("translate", UsageUnits(characters=100), rc) == 200_000_000
    assert compute_cost_nano_inr("transliterate", UsageUnits(characters=100), rc) == 200_000_000
    assert compute_cost_nano_inr("parse", UsageUnits(pages=2), rc) == 1_000_000_000
    assert compute_cost_nano_inr("prism", UsageUnits(input_tokens=250), rc) == 1_000_000

    with pytest.raises(DomainError):
        compute_cost_nano_inr("unknown_feature", UsageUnits(), rc)


def test_parse_inr_and_rate_card_expiry_and_upper_bounds() -> None:
    assert parse_inr_to_nano_inr(0) == 0
    assert parse_inr_to_nano_inr("0.50") == 500_000_000
    assert parse_inr_to_nano_inr("1.0000000001") == 1_000_000_001  # ceiling!
    with pytest.raises(ValueError):
        parse_inr_to_nano_inr(-1)
    with pytest.raises(ValueError):
        parse_inr_to_nano_inr("NaN")
    with pytest.raises(ValueError):
        parse_inr_to_nano_inr("abc")

    now = datetime(2026, 12, 25, 0, 0, 0, tzinfo=UTC)
    rc = default_rate_card(expires_at=now + timedelta(days=1))
    assert not rc.is_expired(now)
    rc.ensure_valid(now)
    with pytest.raises(DomainError) as exc:
        rc.ensure_valid(now + timedelta(days=1))
    assert exc.value.code == "rate_card_expired"

    for feat in (
        "prosecutor",
        "judge",
        "prism",
        "tts",
        "stt",
        "parse",
        "translate",
        "transliterate",
    ):
        est = estimate_upper_bound_nano_inr(
            feat,
            rate_card=rc,
            input_chars=200,
            max_output_tokens=100,
            audio_duration_seconds=3.2,
            pages=1,
        )
        assert est > 0
    with pytest.raises(DomainError):
        estimate_upper_bound_nano_inr("nope", rate_card=rc)


def test_cache_digests_public_vs_private_and_sensitivity() -> None:
    q1 = build_question_cache_payload(
        provider="fake",
        model="m",
        mode="nonfiction",
        subject=None,
        court_locale="en-IN",
        page_locale="en-IN",
        prompt_version="v1",
        schema_version="v1",
        max_tokens=320,
        evidence=[{"id": "L1", "text": "Hello."}],
        note=None,
        prior_miss=None,
        excluded_questions=[],
        appeal_intent=False,
    )
    q2 = {**q1, "evidence": [{"id": "L1", "text": "hello."}]}
    d_pub_1 = compute_cache_digest(is_public=True, payload=q1)
    d_pub_2 = compute_cache_digest(is_public=True, payload=q2)
    assert d_pub_1.startswith("sha256:")
    assert d_pub_1 != d_pub_2  # preserves case!

    d_priv_a = compute_cache_digest(
        is_public=False, payload=q1, series_id="s1", hmac_secret=b"sec", hmac_version="v1"
    )
    d_priv_b = compute_cache_digest(
        is_public=False, payload=q1, series_id="s2", hmac_secret=b"sec", hmac_version="v1"
    )
    d_priv_v2 = compute_cache_digest(
        is_public=False, payload=q1, series_id="s1", hmac_secret=b"sec", hmac_version="v2"
    )
    assert d_priv_a.startswith("hmac-v1:")
    assert d_priv_a != d_priv_b  # cross-series isolation!
    assert d_priv_a != d_priv_v2  # versioned HMAC!

    with pytest.raises(ValueError):
        compute_cache_digest(is_public=False, payload=q1, series_id=None, hmac_secret=b"sec")

    p1 = build_playback_cache_payload(
        provider="fake",
        model="bulbul",
        role="judge",
        speaker="s1",
        language_code="en-IN",
        text="Hi",
        dictionary_revision="none",
    )
    c1 = build_caption_cache_payload(
        provider="fake",
        model="mayura",
        kind="charge",
        source_locale="en-IN",
        target_locale="hi-IN",
        romanize=False,
        text="Hi",
        step="translate",
    )
    assert p1["feature"] == "tts"
    assert c1["feature"] == "translate"
