from __future__ import annotations

import socket
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from book_adalat.config import Settings
from book_adalat.domain.clock import FixedClock
from book_adalat.main import create_app
from book_adalat.providers.fake.adapters import (
    FakeFailurePlan,
    RecordingState,
    build_fake_providers,
)
from book_adalat.services.ports import ProviderBundle


@pytest.fixture
def fixed_clock() -> FixedClock:
    return FixedClock(datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC))


@pytest.fixture
def failure_plan() -> FakeFailurePlan:
    return FakeFailurePlan()


@pytest.fixture
def fake_providers_and_state(
    failure_plan: FakeFailurePlan,
    fixed_clock: FixedClock,
) -> tuple[ProviderBundle, RecordingState]:
    return build_fake_providers(plan=failure_plan, clock=fixed_clock)


@pytest.fixture
def fake_providers(
    fake_providers_and_state: tuple[ProviderBundle, RecordingState],
) -> ProviderBundle:
    return fake_providers_and_state[0]


@pytest.fixture
def recording_state(
    fake_providers_and_state: tuple[ProviderBundle, RecordingState],
) -> RecordingState:
    return fake_providers_and_state[1]


@pytest.fixture
def make_settings(tmp_path: Path):  # type: ignore[no-untyped-def]
    def _factory(**overrides: Any) -> Settings:
        data_dir = overrides.pop("DATA_DIR", tmp_path / f"data_{uuid.uuid4().hex[:8]}")
        defaults: dict[str, Any] = {
            "APP_ENV": "test",
            "PROVIDER_MODE": "fake",
            "PUBLIC_ORIGIN": "http://testserver",
            "DATA_DIR": data_dir,
            "DAILY_BUDGET_INR": "50",
            "SESSION_BUDGET_INR": "20",
            "DAILY_PROVIDER_CALL_LIMIT": 200,
            "SESSION_PAID_CALL_LIMIT": 20,
            "DEMO_CLOCK_ENABLED": True,
            "PRISM_ENABLED": True,
            "CAPTIONS_ENABLED": True,
            "VOICE_EN_IN_PROSECUTOR": "simran_en_customer",
            "VOICE_EN_IN_JUDGE": "simran_en_customer",
            "VOICE_HI_IN_PROSECUTOR": "simran_en_customer",
            "VOICE_HI_IN_JUDGE": "simran_en_customer",
            "CACHE_HMAC_SECRET": "test-hmac-secret-for-unit-tests-only",
            "CACHE_HMAC_VERSION": "v1",
            "DISABLE_WORKER": True,
            "PARSE_POLL_INTERVAL_SECONDS": 1,
            "RATE_LIMIT_CASES_PER_SESSION_HOUR": 100,
            "RATE_LIMIT_CASES_PER_IP_HOUR": 200,
            "RATE_LIMIT_WRITES_PER_SESSION_MIN": 200,
            "RATE_LIMIT_SESSIONS_PER_IP_HOUR": 100,
        }
        defaults.update(overrides)
        return Settings(**defaults)

    return _factory


@pytest.fixture
def block_external_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fail any test that accidentally opens a non-loopback network connection."""
    real_create_conn = socket.create_connection

    def _guarded(address: tuple[str, int], *args: Any, **kwargs: Any) -> socket.socket:
        host = address[0]
        if host not in {"127.0.0.1", "::1", "localhost"}:
            raise AssertionError(
                f"Blocked outbound network call to {host}:{address[1]} in offline test!"
            )
        return real_create_conn(address, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", _guarded)
    yield


def bootstrap_session(client: TestClient) -> dict[str, Any]:
    resp = client.post("/api/v1/session", headers={"Origin": "http://testserver"})
    assert resp.status_code == 200, resp.text
    return resp.json()  # type: ignore[no-any-return]


def cmd_headers(
    csrf: str,
    *,
    version: int | None = None,
    key: str | None = None,
) -> dict[str, str]:
    headers = {
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key or str(uuid.uuid4()),
    }
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


@pytest.fixture
def app_ctx(
    make_settings,  # type: ignore[no-untyped-def]
    fixed_clock: FixedClock,
    fake_providers_and_state: tuple[ProviderBundle, RecordingState],
    block_external_network: None,
) -> Iterator[tuple[Any, TestClient, FixedClock, RecordingState]]:
    bundle, rec_state = fake_providers_and_state
    settings = make_settings()
    app = create_app(settings=settings, clock=fixed_clock, providers=bundle)
    with TestClient(app, base_url="http://testserver") as client:
        yield app, client, fixed_clock, rec_state
