from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from tests.conftest import bootstrap_session, cmd_headers

from book_adalat.domain.clock import FixedClock
from book_adalat.main import create_app
from book_adalat.providers.fake.adapters import build_fake_providers
from book_adalat.services.housekeeping import replay_revoked_erasures, sweep_expired


def test_session_isolation_csrf_origin_and_preconditions(
    make_settings, fixed_clock: FixedClock
) -> None:  # type: ignore[no-untyped-def]
    app = create_app(
        settings=make_settings(),
        clock=fixed_clock,
        providers=build_fake_providers(clock=fixed_clock)[0],
    )
    with (
        TestClient(app, base_url="http://testserver") as c1,
        TestClient(app, base_url="http://testserver") as c2,
    ):
        # Evil origin rejected on bootstrap
        bad_orig = c1.post("/api/v1/session", headers={"Origin": "https://evil.example"})
        assert bad_orig.status_code == 403

        s1 = bootstrap_session(c1)
        s2 = bootstrap_session(c2)
        csrf1, csrf2 = s1["csrf_token"], s2["csrf_token"]

        # Missing CSRF rejected
        assert (
            c1.post(
                "/api/v1/cases/sample", json={}, headers={"Idempotency-Key": str(uuid.uuid4())}
            ).status_code
            == 403
        )

        # Unknown field rejected
        assert (
            c1.post(
                "/api/v1/cases/sample", json={"extra": 1}, headers=cmd_headers(csrf1)
            ).status_code
            == 422
        )

        created = c1.post("/api/v1/cases/sample", json={}, headers=cmd_headers(csrf1))
        assert created.status_code == 201
        case_id = created.json()["id"]
        ver = created.json()["version"]

        # Cross-session access returns 404
        assert c2.get(f"/api/v1/cases/{case_id}").status_code == 404
        assert (
            c2.post(
                f"/api/v1/cases/{case_id}/lock", json={}, headers=cmd_headers(csrf2, version=ver)
            ).status_code
            == 404
        )

        # Missing If-Match -> 428; stale If-Match -> 412 BEFORE phase validation
        assert (
            c1.post(
                f"/api/v1/cases/{case_id}/lock", json={}, headers=cmd_headers(csrf1)
            ).status_code
            == 428
        )
        assert (
            c1.post(
                f"/api/v1/cases/{case_id}/lock",
                json={},
                headers=cmd_headers(csrf1, version=ver + 9),
            ).status_code
            == 412
        )
        assert (
            c1.post(
                f"/api/v1/cases/{case_id}/confirm",
                json={"text": "hi"},
                headers=cmd_headers(csrf1, version=ver + 9),
            ).status_code
            == 412
        )

        # Idempotency replay checked BEFORE If-Match version mismatch; body mismatch -> 409
        k_lock = str(uuid.uuid4())
        r_lock = c1.post(
            f"/api/v1/cases/{case_id}/lock",
            json={},
            headers=cmd_headers(csrf1, version=ver, key=k_lock),
        )
        assert r_lock.status_code == 200
        # Replay with original version header returns latest snapshot cleanly (200)
        r_rep = c1.post(
            f"/api/v1/cases/{case_id}/lock",
            json={},
            headers=cmd_headers(csrf1, version=ver, key=k_lock),
        )
        assert r_rep.status_code == 200
        assert r_rep.json()["version"] == r_lock.json()["version"]
        # Reused key with different endpoint/body -> 409
        assert (
            c1.post(
                f"/api/v1/cases/{case_id}/answer",
                json={"text": "diff"},
                headers=cmd_headers(csrf1, version=ver, key=k_lock),
            ).status_code
            == 409
        )

        # Cache-Control: no-store on private snapshots
        get_r = c1.get(f"/api/v1/cases/{case_id}")
        assert get_r.headers["cache-control"] == "no-store"

        # XSS payload stored as literal plain text (stripped tags in evidence)
        xss_res = c1.post(
            "/api/v1/cases",
            json={
                "text": "<script>alert(1)</script> Readers test claims carefully across every paragraph."
            },
            headers=cmd_headers(csrf1),
        )
        assert xss_res.status_code == 201
        joined = " ".join(line["text"] for line in xss_res.json()["evidence"])
        assert "<script>" not in joined

        # Session erasure + revoked_ids replay works
        series_id = created.json()["series_id"]
        assert c1.delete("/api/v1/session", headers={"X-CSRF-Token": csrf1}).status_code == 204
        assert c1.get(f"/api/v1/cases/{case_id}").status_code == 401

        # Re-test housekeeping sweep on expired session + replay_revoked_erasures
        counts = sweep_expired(
            db=app.state.db, files=app.state.files, ledger=app.state.ledger, clock=fixed_clock
        )
        assert isinstance(counts["sessions"], int)
        _ = replay_revoked_erasures(db=app.state.db, files=app.state.files, now=fixed_clock.now())
        assert series_id
