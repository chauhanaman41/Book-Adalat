from __future__ import annotations

import os

import pytest


@pytest.mark.live
def test_live_sarvam_requires_explicit_credentials_and_budget() -> None:
    if not os.environ.get("SARVAM_API_KEY"):
        pytest.skip("SARVAM_API_KEY not configured for live test.")
    if float(os.environ.get("DAILY_BUDGET_INR", "0") or 0) <= 0:
        pytest.skip("DAILY_BUDGET_INR must be > 0 for explicit live test.")
    pytest.skip("Live smoke probes run via scripts/probe.py --live after user configures .env.")
