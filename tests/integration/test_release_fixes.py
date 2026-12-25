from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from scripts import evaluate
from sqlalchemy import select
from tests.conftest import bootstrap_session, cmd_headers

from book_adalat.domain.entities import Mode
from book_adalat.domain.errors import ProviderError
from book_adalat.main import create_app
from book_adalat.providers.sarvam.chat import SarvamJudgeAdapter
from book_adalat.services.starters import load_sample_fixture, load_starter_cards
from book_adalat.storage.database import Database
from book_adalat.storage.models import AttemptRow, Base


def test_loopback(make_settings, fixed_clock):
    settings = make_settings(
        APP_ENV="local",
        PUBLIC_ORIGIN="http://localhost:8000",
        ALLOWED_ORIGINS="",
        DAILY_BUDGET_INR="0",
        SESSION_BUDGET_INR="0",
    )
    with TestClient(create_app(settings=settings, clock=fixed_clock)) as client:
        for origin in ("http://127.0.0.1:8000", "http://localhost:8000"):
            response = client.post("/api/v1/session", headers={"Origin": origin})
            assert response.status_code == 200
            assert not response.json()["capabilities"]["paid_available"]
        assert (
            client.post("/api/v1/session", headers={"Origin": "http://localhost:8123"}).status_code
            == 403
        )
    settings.APP_ENV = "production"
    assert "http://127.0.0.1:8000" not in settings.allowed_origins


def test_explicit_starters(app_ctx):
    _, client, _, _ = app_ctx
    csrf = bootstrap_session(client)["csrf_token"]
    url = "/api/v1/cases/quick"
    for card in reversed(load_starter_cards()):
        headers = cmd_headers(csrf)
        body = {"starter_id": card.id, "court_locale": card.locale.value}
        first = client.post(url, headers=headers, json=body).json()
        assert first["charge"]["question"] == card.question
        assert client.post(url, headers=headers, json=body).json()["id"] == first["id"]
        assert client.post(url, headers=headers, json={}).status_code == 409
    for body in (
        {"starter_id": "missing"},
        {"starter_id": "alice-hi", "court_locale": "en-IN"},
        {"starter_id": "alice", "note": "x"},
    ):
        assert client.post(url, headers=cmd_headers(csrf), json=body).status_code == 422


@pytest.mark.parametrize(
    ("basis", "support", "expected"),
    [
        ("empty", None, 0),
        ("generic", None, 2),
        ("fabricated", None, 3),
        ("restatement", "L1", 5),
        ("partial", "L2", 7),
        ("supported", "L2", 10),
        ("supported", None, 5),
        ("supported", "L99", None),
        ("wrong", None, None),
    ],
)
def test_live_adapter_with_synthetic_overgrading(fixed_clock, basis, support, expected):
    _, _, locale, evidence, charge = load_sample_fixture()
    payload = dict(
        basis=basis,
        support_id=support,
        relevance=4,
        reasoning=3,
        evidence=3,
        strength="A claim",
        feedback="Consider the comparison",
        next_read="Check L2",
        missed_id="L2",
    )

    def complete(**kwargs):
        assert "basis" in kwargs["messages"][0]["content"]
        assert "expected_min" not in str(kwargs)
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=15),
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=json.dumps(payload)), finish_reason="stop"
                )
            ],
        )

    provider = SarvamJudgeAdapter(
        SimpleNamespace(chat=SimpleNamespace(completions_v2=complete)), clock=fixed_clock
    )

    def grade():
        return provider.grade(
            mode=Mode.NONFICTION,
            subject=None,
            evidence=evidence,
            note=None,
            charge=charge,
            defence="A mixed जवाब",
            court_locale=locale,
            operation_id=str(uuid4()),
        )

    if expected is None:
        with pytest.raises(ProviderError) as exc:
            grade()
        assert exc.value.units["output_tokens"] == 15
    else:
        verdict = grade().verdict
        assert verdict.total == expected
        assert verdict.missed_quote == evidence[1].text


def test_evaluation_caps_and_failure_exit(
    tmp_path, make_settings, monkeypatch, fake_providers, fixed_clock, block_external_network
):
    # The live CLI code path is exercised only via a fully substituted in-memory adapter.
    settings = make_settings(
        PROVIDER_MODE="live", SARVAM_API_KEY="offline-stub", SESSION_PAID_CALL_LIMIT=1
    )
    settings.ensure_data_dir()
    db = Database(settings.sqlite_url)
    Base.metadata.create_all(db.engine)
    monkeypatch.setattr(evaluate, "load_settings", lambda: settings)
    monkeypatch.setattr(evaluate, "SystemClock", lambda: fixed_clock)
    monkeypatch.setattr(evaluate, "build_sarvam_providers", lambda *a, **kw: fake_providers)
    output = tmp_path / "report.json"
    args = ["--output", str(output), "--mode", "live"]
    assert evaluate.main(args) == 2
    assert evaluate.main([*args, "--max-inr", "0.00001"]) == 1
    assert json.loads(output.read_text())["stopped"] == "run_budget"
    assert evaluate.main([*args, "--max-inr", "1"]) == 1
    report = json.loads(output.read_text())
    assert report["stopped"] == "session_limit" and not report["ok"]
    assert report["count"] == 1 and report["settled_nano_inr"] > 0
    with db.session() as session:
        attempt = session.scalars(select(AttemptRow)).one()
        assert attempt.settled_nano_inr == report["settled_nano_inr"]
    db.dispose()


def test_preflight_preserves_existing_config(tmp_path, monkeypatch, capsys):
    import sys

    from scripts import start_local

    monkeypatch.setattr(start_local, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("PUBLIC_ORIGIN", "http://127.0.0.1:8000")
    monkeypatch.setenv("PROVIDER_MODE", "fake")
    monkeypatch.setattr(sys, "argv", ["start_local.py", "--skip-build"])
    (tmp_path / ".env.example").write_text("PROVIDER_MODE=fake\n")
    assert start_local.main() == 2  # dist deliberately absent, no process spawned
    target = tmp_path / ".env"
    assert target.read_text() == "PROVIDER_MODE=fake\n"
    target.write_text("SARVAM_API_KEY=offline-placeholder\n")
    assert start_local.main() == 2
    assert target.read_text() == "SARVAM_API_KEY=offline-placeholder\n"
    assert "offline-placeholder" not in capsys.readouterr().out


def test_live_preflight_reports_missing_configuration(make_settings):
    from datetime import UTC, datetime

    from scripts.start_local import check

    cfg = make_settings(
        PROVIDER_MODE="live",
        SARVAM_API_KEY="",
        VOICE_HI_IN_JUDGE="",
        SESSION_BUDGET_INR="0",
        RATE_CARD_EXPIRES_AT=datetime(2020, 1, 1, tzinfo=UTC),
    )
    messages = " ".join(check(cfg))
    for field in ("SARVAM_API_KEY", "SESSION_BUDGET_INR", "VOICE_HI_IN_JUDGE", "expired"):
        assert field in messages


def test_reflection_requires_no_passage_support():
    from book_adalat.domain.errors import OutputContractError
    from book_adalat.domain.rubric import validate_calibrated_judge

    answer = dict(
        basis="supported",
        support_id=None,
        specificity=3,
        relevance=4,
        reasoning=3,
        missed_id=None,
        strength="Good example",
        feedback="Try a different setting",
        next_read="Test it",
    )

    def judge():
        return validate_calibrated_judge(
            json.dumps(answer), mode=Mode.REFLECTION, evidence=(), supplied_evidence_ids=frozenset()
        )

    assert judge().total == 10
    answer["support_id"] = "L1"
    with pytest.raises(OutputContractError):
        judge()
    answer["support_id"] = None
    answer["basis"] = "fabricated"
    with pytest.raises(OutputContractError):
        judge()
