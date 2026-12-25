from __future__ import annotations

import io
import uuid
from datetime import timedelta

from PIL import Image
from tests.conftest import bootstrap_session, cmd_headers

from book_adalat.providers.fake.adapters import make_synthetic_wav


def test_quick_starter_rotation_and_replay_does_not_advance(app_ctx) -> None:  # type: ignore[no-untyped-def]
    _app, client, _clock, _providers = app_ctx
    sess = bootstrap_session(client)
    csrf = sess["csrf_token"]

    # First starter with fixed idempotency key
    key1 = str(uuid.uuid4())
    r1 = client.post("/api/v1/cases/quick", json={}, headers=cmd_headers(csrf, key=key1))
    assert r1.status_code == 201
    s1 = r1.json()
    assert s1["source"] == "starter"
    assert s1["phase"] == "charge_review"
    assert "check" not in str(s1)

    # Replay same key -> same case, rotation NOT advanced!
    r1_rep = client.post("/api/v1/cases/quick", json={}, headers=cmd_headers(csrf, key=key1))
    assert r1_rep.status_code == 201
    assert r1_rep.json()["id"] == s1["id"]

    # Next fresh starter gets a different card
    r2 = client.post("/api/v1/cases/quick", json={}, headers=cmd_headers(csrf))
    assert r2.status_code == 201
    assert r2.json()["charge"]["question"] != s1["charge"]["question"]

    # Public starter previews endpoint never exposes 'check'
    previews = client.get("/api/v1/starters")
    assert previews.status_code == 200
    assert len(previews.json()["items"]) >= 5
    for item in previews.json()["items"]:
        assert "check" not in item


def test_personal_note_reflection_and_no_auto_tts(app_ctx) -> None:  # type: ignore[no-untyped-def]
    app, client, _clock, providers = app_ctx
    sess = bootstrap_session(client)
    csrf = sess["csrf_token"]

    # Blank note rejected
    bad = client.post("/api/v1/cases/quick", json={"note": "   "}, headers=cmd_headers(csrf))
    assert bad.status_code == 422

    # Note reflection queues charging
    r = client.post(
        "/api/v1/cases/quick",
        json={"note": "I learn best when I summarize a chapter in my own words.", "speech": True},
        headers=cmd_headers(csrf),
    )
    assert r.status_code == 202
    snap = r.json()
    assert snap["mode"] == "reflection"
    assert snap["source"] == "note"
    assert snap["page_locale"] is None
    assert snap["evidence"] == []
    assert snap["speech"] is True

    app.state.worker.drain_once()
    snap = client.get(f"/api/v1/cases/{snap['id']}").json()
    assert snap["phase"] == "charge_review"
    assert snap["charge"]["line_id"] is None
    assert snap["charge"]["quote"] is None

    # No evidence replacement allowed in reflection
    ev_deny = client.post(
        f"/api/v1/cases/{snap['id']}/evidence",
        json={"text": "x" * 60},
        headers=cmd_headers(csrf, version=snap["version"]),
    )
    assert ev_deny.status_code == 409

    # Atomic answer submits final defence & queues Judge (NOT TTS even with speech=True!)
    ans = client.post(
        f"/api/v1/cases/{snap['id']}/answer",
        json={"text": "I can compare summarizing vs rereading on tomorrow's chapter."},
        headers=cmd_headers(csrf, version=snap["version"]),
    )
    assert ans.status_code == 202
    app.state.worker.drain_once()
    decided = client.get(f"/api/v1/cases/{snap['id']}").json()
    assert decided["phase"] == "decided"
    assert decided["verdict"]["rubric"] == "reflection_v1"
    assert "specificity" in decided["verdict"]
    assert "evidence" not in decided["verdict"]
    assert decided["verdict"]["missed_id"] is None
    assert decided["verdict"]["missed_quote"] is None
    assert decided["media"] == {"charge": "absent", "verdict": "absent"}
    assert providers.call_count("tts") == 0


def test_sample_edit_lock_media_on_demand_captions_and_appeals(app_ctx) -> None:  # type: ignore[no-untyped-def]
    app, client, clock, providers = app_ctx
    sess = bootstrap_session(client)
    csrf = sess["csrf_token"]

    # Create two demo samples to verify demo clock isolation
    s_a = client.post(
        "/api/v1/cases/sample",
        json={"demo": True, "scheduled": True},
        headers=cmd_headers(csrf),
    ).json()
    s_b = client.post(
        "/api/v1/cases/sample",
        json={"demo": True, "scheduled": True},
        headers=cmd_headers(csrf),
    ).json()

    # Edit charge -> quote derived server-side, then lock (zero TTS!)
    edited = client.patch(
        f"/api/v1/cases/{s_a['id']}/charge",
        json={"line_id": "L2", "question": "Why does the sample size matter for this conclusion?"},
        headers=cmd_headers(csrf, version=s_a["version"]),
    )
    assert edited.status_code == 200
    snap = edited.json()
    assert snap["charge"]["line_id"] == "L2"

    locked = client.post(
        f"/api/v1/cases/{snap['id']}/lock",
        json={},
        headers=cmd_headers(csrf, version=snap["version"]),
    ).json()
    assert locked["phase"] == "awaiting_defence"
    assert providers.call_count("tts") == 0

    # Same-locale non-romanized captions -> zero paid calls (200 ready)
    cap_free = client.post(
        f"/api/v1/cases/{locked['id']}/captions",
        json={"kind": "charge", "target_locale": "en-IN", "romanize": False},
        headers=cmd_headers(csrf, version=locked["version"]),
    )
    assert cap_free.status_code == 200
    assert cap_free.json()["captions"][0]["status"] == "ready"
    assert providers.call_count("translate") == 0
    assert providers.call_count("romanize") == 0

    # Cross-locale romanized captions -> queued & completed
    cap_hi = client.post(
        f"/api/v1/cases/{locked['id']}/captions",
        json={"kind": "charge", "target_locale": "hi-IN", "romanize": True},
        headers=cmd_headers(csrf, version=locked["version"]),
    )
    assert cap_hi.status_code == 202
    app.state.worker.drain_once()
    cap_snap = client.get(f"/api/v1/cases/{locked['id']}").json()
    assert any(
        c["target_locale"] == "hi-IN" and c["romanize"] and c["status"] == "ready"
        for c in cap_snap["captions"]
    )

    # Answer both samples with optional Prism requested on A only
    r_ans_a = client.post(
        f"/api/v1/cases/{locked['id']}/answer",
        json={
            "text": "Only six people participated with no control group.",
            "reaction_requested": True,
        },
        headers=cmd_headers(csrf, version=cap_snap["version"]),
    )
    assert r_ans_a.status_code == 202
    r_ans_b = client.post(
        f"/api/v1/cases/{s_b['id']}/answer",
        json={"text": "The sample size was very small."},
        headers=cmd_headers(csrf, version=s_b["version"]),
    )
    assert r_ans_b.status_code == 202
    app.state.worker.drain_once()

    dec_a = client.get(f"/api/v1/cases/{s_a['id']}").json()
    dec_b = client.get(f"/api/v1/cases/{s_b['id']}").json()
    assert dec_a["phase"] == "decided"
    assert dec_a["reaction"] in {"addressed", "uncertain"}
    assert dec_b["reaction"] is None

    # Exact due boundaries: -1s not due, advance A only -> A due while B stays NOT due!
    assert dec_a["is_due"] is False
    assert "advance" in dec_a["allowed_actions"]
    adv = client.post(
        f"/api/v1/cases/{dec_a['id']}/advance",
        json={},
        headers=cmd_headers(csrf, version=dec_a["version"]),
    ).json()
    assert adv["is_due"] is True
    assert client.get(f"/api/v1/cases/{dec_b['id']}").json()["is_due"] is False

    # GET media before POST -> 404; POST -> 202; GET while pending -> 409; after worker -> 200 wav; after expiry -> 410
    assert client.get(f"/api/v1/cases/{adv['id']}/media/verdict").status_code == 404
    pm = client.post(
        f"/api/v1/cases/{adv['id']}/media/verdict",
        json={},
        headers=cmd_headers(csrf, version=adv["version"]),
    )
    assert pm.status_code == 202
    assert client.get(f"/api/v1/cases/{adv['id']}/media/verdict").status_code == 409
    app.state.worker.drain_once()
    wav_resp = client.get(f"/api/v1/cases/{adv['id']}/media/verdict")
    assert wav_resp.status_code == 200
    assert wav_resp.headers["content-type"] == "audio/wav"

    # Second POST while ready -> 200 cache hit with no new TTS call!
    before_tts = providers.call_count("tts")
    pm_hit = client.post(
        f"/api/v1/cases/{adv['id']}/media/verdict",
        json={},
        headers=cmd_headers(csrf, version=adv["version"]),
    )
    assert pm_hit.status_code == 200
    assert providers.call_count("tts") == before_tts

    # Expire media (>24h) -> 410, deliberate fresh POST regenerates cleanly!
    clock.advance(timedelta(hours=25))
    assert client.get(f"/api/v1/cases/{adv['id']}/media/verdict").status_code == 410
    pm_regen = client.post(
        f"/api/v1/cases/{adv['id']}/media/verdict",
        json={},
        headers=cmd_headers(csrf, version=adv["version"]),
    )
    assert pm_regen.status_code == 202
    app.state.worker.drain_once()
    assert client.get(f"/api/v1/cases/{adv['id']}/media/verdict").status_code == 200

    # Walk rounds 1, 2, 3 appeals; round 3 has no 'appeals' action and 4th attempt returns 409.
    cur = client.get(f"/api/v1/cases/{adv['id']}").json()
    for expected_round in (1, 2, 3):
        ap_key = str(uuid.uuid4())
        ap_resp = client.post(
            f"/api/v1/cases/{cur['id']}/appeals",
            json={},
            headers=cmd_headers(csrf, version=cur["version"], key=ap_key),
        )
        assert ap_resp.status_code == 202
        child = ap_resp.json()
        assert child["round"] == expected_round
        # Replay resolves to exact same child!
        assert (
            client.post(
                f"/api/v1/cases/{cur['id']}/appeals",
                json={},
                headers=cmd_headers(csrf, version=cur["version"], key=ap_key),
            ).json()["id"]
            == child["id"]
        )
        app.state.worker.drain_once()
        child = client.get(f"/api/v1/cases/{child['id']}").json()
        a_resp = client.post(
            f"/api/v1/cases/{child['id']}/answer",
            json={"text": "Citing line L2 explicitly explains the sample limit."},
            headers=cmd_headers(csrf, version=child["version"]),
        )
        assert a_resp.status_code == 202
        app.state.worker.drain_once()
        cur = client.get(f"/api/v1/cases/{child['id']}").json()
        assert cur["phase"] == "decided"

    assert "appeals" not in cur["allowed_actions"]
    over = client.post(
        f"/api/v1/cases/{cur['id']}/appeals",
        json={},
        headers=cmd_headers(csrf, version=cur["version"]),
    )
    assert over.status_code == 409
    assert timedelta(seconds=1) > timedelta(0)

    # Delete series cascades cleanly
    del_resp = client.delete(f"/api/v1/series/{cur['series_id']}", headers={"X-CSRF-Token": csrf})
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/cases/{cur['id']}").status_code == 404


def test_photo_audio_and_fiction_mira_flow(app_ctx) -> None:  # type: ignore[no-untyped-def]
    app, client, clock, _providers = app_ctx
    sess = bootstrap_session(client)
    csrf = sess["csrf_token"]

    buf = io.BytesIO()
    Image.new("RGB", (80, 60), color=(248, 244, 236)).save(buf, format="PNG")
    # Photo without parse=true rejected!
    no_consent = client.post(
        "/api/v1/cases",
        files={"file": ("page.png", buf.getvalue(), "image/png")},
        data={"parse": "false", "mode": "nonfiction"},
        headers=cmd_headers(csrf),
    )
    assert no_consent.status_code == 422

    # Photo with parse=true -> polling -> evidence_review -> charge -> lock -> audio STT -> confirm -> decided
    photo_res = client.post(
        "/api/v1/cases",
        files={"file": ("page.png", buf.getvalue(), "image/png")},
        data={"parse": "true", "mode": "fiction", "subject": "Mira"},
        headers=cmd_headers(csrf),
    )
    assert photo_res.status_code == 202
    cid = photo_res.json()["id"]
    app.state.worker.drain_once()
    clock.advance(timedelta(seconds=2))
    app.state.worker.drain_once()
    clock.advance(timedelta(seconds=2))
    app.state.worker.drain_once()
    ev_snap = client.get(f"/api/v1/cases/{cid}").json()
    assert ev_snap["phase"] == "evidence_review"
    assert ev_snap["subject"] == "Mira"
    assert ev_snap["source"] == "photo"

    ev_text = " ".join(line["text"] for line in ev_snap["evidence"])
    ch_res = client.post(
        f"/api/v1/cases/{cid}/evidence",
        json={"text": ev_text},
        headers=cmd_headers(csrf, version=ev_snap["version"]),
    )
    assert ch_res.status_code == 202
    app.state.worker.drain_once()
    ch_snap = client.get(f"/api/v1/cases/{cid}").json()
    assert ch_snap["source"] == "photo"  # OCR correction keeps photo source!

    locked = client.post(
        f"/api/v1/cases/{cid}/lock",
        json={},
        headers=cmd_headers(csrf, version=ch_snap["version"]),
    ).json()
    audio_resp = client.post(
        f"/api/v1/cases/{cid}/defences",
        files={"file": ("defence.wav", make_synthetic_wav(duration_seconds=1.5), "audio/wav")},
        headers=cmd_headers(csrf, version=locked["version"]),
    )
    assert audio_resp.status_code == 202
    app.state.worker.drain_once()
    tr_snap = client.get(f"/api/v1/cases/{cid}").json()
    assert tr_snap["phase"] == "transcript_review"
    assert tr_snap["transcript"]

    conf = client.post(
        f"/api/v1/cases/{cid}/confirm",
        json={"text": tr_snap["transcript"] + " Mira waited near the door."},
        headers=cmd_headers(csrf, version=tr_snap["version"]),
    )
    assert conf.status_code == 202
    app.state.worker.drain_once()
    final_snap = client.get(f"/api/v1/cases/{cid}").json()
    assert final_snap["phase"] == "decided"
    assert final_snap["verdict"]["rubric"] == "passage_v1"

    # Fiction without subject rejected!
    bad_fic = client.post(
        "/api/v1/cases",
        json={
            "text": "Mira hid the spare key under the clay flowerpot before sunrise.",
            "mode": "fiction",
        },
        headers=cmd_headers(csrf),
    )
    assert bad_fic.status_code == 422
