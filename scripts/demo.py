from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import httpx


def _headers(csrf: str, *, version: int | None = None) -> dict[str, str]:
    headers = {
        "X-CSRF-Token": csrf,
        "Idempotency-Key": str(uuid.uuid4()),
    }
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _poll_until(
    client: httpx.Client,
    case_id: str,
    *,
    stop_phases: set[str],
    timeout_seconds: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    interval = 0.25
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/cases/{case_id}")
        resp.raise_for_status()
        snap: dict[str, Any] = resp.json()
        if snap["phase"] in stop_phases or snap["phase"] == "failed":
            return snap
        time.sleep(interval)
        interval = min(2.0, interval * 1.4)
    raise TimeoutError(
        f"Case {case_id} did not reach {sorted(stop_phases)} within {timeout_seconds}s."
    )


def run_demo(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir) if args.output_dir else None
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)

    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=30.0) as client:
        boot = client.post("/api/v1/session")
        boot.raise_for_status()
        csrf = boot.json()["csrf_token"]

        if args.sample:
            resp = client.post(
                "/api/v1/cases/sample",
                json={"demo": args.demo_clock, "scheduled": args.demo_clock},
                headers=_headers(csrf),
            )
        elif args.quick:
            resp = client.post(
                "/api/v1/cases/quick",
                json={"court_locale": args.locale},
                headers=_headers(csrf),
            )
        elif args.note:
            resp = client.post(
                "/api/v1/cases/quick",
                json={"note": args.note, "court_locale": args.locale},
                headers=_headers(csrf),
            )
        elif args.photo:
            photo_path = Path(args.photo)
            with photo_path.open("rb") as fh:
                resp = client.post(
                    "/api/v1/cases",
                    files={"file": (photo_path.name, fh, "application/octet-stream")},
                    data={
                        "parse": "true",
                        "mode": args.mode,
                        "page_locale": args.locale,
                        "court_locale": args.locale,
                    },
                    headers=_headers(csrf),
                )
        elif args.text:
            payload: dict[str, Any] = {
                "text": args.text,
                "mode": args.mode,
                "page_locale": args.locale,
                "court_locale": args.locale,
            }
            if args.subject:
                payload["subject"] = args.subject
            resp = client.post("/api/v1/cases", json=payload, headers=_headers(csrf))
        else:
            resp = client.post("/api/v1/cases/sample", json={"demo": False}, headers=_headers(csrf))

        if resp.status_code >= 400:
            print(resp.text, file=sys.stderr)
            return 1

        snap: dict[str, Any] = resp.json()
        case_id = snap["id"]

        if snap["phase"] == "parsing":
            snap = _poll_until(
                client, case_id, stop_phases={"evidence_review"}, timeout_seconds=args.timeout
            )
            if snap["phase"] == "failed":
                print(json.dumps(snap, ensure_ascii=False, indent=2), file=sys.stderr)
                return 1

        if snap["phase"] == "evidence_review":
            ev_text = " ".join(line["text"] for line in snap["evidence"])
            r_ev = client.post(
                f"/api/v1/cases/{case_id}/evidence",
                json={"text": ev_text},
                headers=_headers(csrf, version=snap["version"]),
            )
            r_ev.raise_for_status()
            snap = r_ev.json()

        if snap["phase"] == "charging":
            snap = _poll_until(
                client, case_id, stop_phases={"charge_review"}, timeout_seconds=args.timeout
            )
            if snap["phase"] == "failed":
                print(json.dumps(snap, ensure_ascii=False, indent=2), file=sys.stderr)
                return 1

        if args.audio:
            r_lock = client.post(
                f"/api/v1/cases/{case_id}/lock",
                json={},
                headers=_headers(csrf, version=snap["version"]),
            )
            r_lock.raise_for_status()
            snap = r_lock.json()
            audio_path = Path(args.audio)
            with audio_path.open("rb") as afh:
                r_def = client.post(
                    f"/api/v1/cases/{case_id}/defences",
                    files={"file": (audio_path.name, afh, "application/octet-stream")},
                    headers=_headers(csrf, version=snap["version"]),
                )
            r_def.raise_for_status()
            snap = _poll_until(
                client, case_id, stop_phases={"transcript_review"}, timeout_seconds=args.timeout
            )
            if snap["phase"] == "failed":
                print(json.dumps(snap, ensure_ascii=False, indent=2), file=sys.stderr)
                return 1
            r_conf = client.post(
                f"/api/v1/cases/{case_id}/confirm",
                json={"text": snap["transcript"] or args.answer},
                headers=_headers(csrf, version=snap["version"]),
            )
            r_conf.raise_for_status()
            snap = r_conf.json()
        else:
            r_ans = client.post(
                f"/api/v1/cases/{case_id}/answer",
                json={"text": args.answer},
                headers=_headers(csrf, version=snap["version"]),
            )
            r_ans.raise_for_status()
            snap = r_ans.json()

        snap = _poll_until(client, case_id, stop_phases={"decided"}, timeout_seconds=args.timeout)
        if snap["phase"] != "decided":
            print(json.dumps(snap, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1

        if output_dir and args.play_verdict:
            r_pm = client.post(
                f"/api/v1/cases/{case_id}/media/verdict",
                json={},
                headers=_headers(csrf, version=snap["version"]),
            )
            r_pm.raise_for_status()
            deadline = time.monotonic() + args.timeout
            while time.monotonic() < deadline:
                s = client.get(f"/api/v1/cases/{case_id}").json()
                if s["media"]["verdict"] in {"ready", "unavailable"}:
                    snap = s
                    break
                time.sleep(0.25)
            if snap["media"]["verdict"] == "ready":
                audio_resp = client.get(f"/api/v1/cases/{case_id}/media/verdict")
                audio_resp.raise_for_status()
                (output_dir / f"{case_id}_verdict.wav").write_bytes(audio_resp.content)

        print(json.dumps(snap, ensure_ascii=False, indent=2))
        return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Book Adalat HTTP CLI demo client.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--sample", action="store_true")
    group.add_argument("--quick", action="store_true")
    group.add_argument("--note", type=str)
    group.add_argument("--photo", type=str)
    group.add_argument("--text", type=str)
    parser.add_argument("--mode", default="nonfiction", choices=["nonfiction", "fiction"])
    parser.add_argument("--subject", type=str, default=None)
    parser.add_argument("--locale", default="en-IN", choices=["en-IN", "hi-IN"])
    parser.add_argument("--demo-clock", action="store_true")
    parser.add_argument("--audio", type=str, default=None)
    parser.add_argument(
        "--answer",
        default="The passage mentions only a small group with no control group, so we cannot generalize.",
    )
    parser.add_argument("--play-verdict", action="store_true")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)
    try:
        return run_demo(args)
    except (TimeoutError, httpx.HTTPError) as exc:
        print(f"Demo failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
