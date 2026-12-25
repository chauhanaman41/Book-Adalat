from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from book_adalat.config import load_settings
from book_adalat.domain.clock import SystemClock
from book_adalat.domain.entities import Mode
from book_adalat.providers.fake.adapters import build_fake_providers
from book_adalat.providers.sarvam.factory import build_sarvam_providers
from book_adalat.services.starters import load_sample_fixture


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Judge against eval/defences.json without leaking bands."
    )
    parser.add_argument("--mode", choices=["fake", "live"], default="fake")
    parser.add_argument("--output", default="artifacts/eval_report.json")
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    defences = json.loads((repo_root / "eval" / "defences.json").read_text(encoding="utf-8"))
    mode_str, _page_loc, court_locale, evidence, charge = load_sample_fixture()

    settings = load_settings()
    if args.mode == "live":
        if settings.PROVIDER_MODE != "live" or not settings.SARVAM_API_KEY.strip():
            print(
                "Live evaluation requires PROVIDER_MODE=live and SARVAM_API_KEY.", file=sys.stderr
            )
            return 2
    else:
        settings = settings.model_copy(update={"PROVIDER_MODE": "fake"})

    clock = SystemClock()
    providers = (
        build_sarvam_providers(settings, clock=clock)
        if args.mode == "live"
        else build_fake_providers(clock=clock)[0]
    )
    results: list[dict[str, Any]] = []
    for case in defences:
        # Never leak 'min', 'max', or 'focus' to the Judge!
        expected_min = int(case["min"])
        expected_max = int(case["max"])
        try:
            jres = providers.judge.grade(
                mode=Mode(mode_str),
                subject=None,
                evidence=evidence,
                note=None,
                charge=charge,
                defence=str(case["text"]),
                court_locale=court_locale,
                operation_id=str(uuid.uuid4()),
                reasoning_effort=settings.JUDGE_REASONING_EFFORT,
                max_tokens=settings.JUDGE_MAX_TOKENS,
            )
            score = jres.verdict.total
            results.append(
                {
                    "id": case["id"],
                    "expected_min": expected_min,
                    "expected_max": expected_max,
                    "score": score,
                    "in_band": expected_min <= score <= expected_max,
                    "rubric": jres.verdict.rubric.value,
                    "missed_id": jres.verdict.missed_id,
                    "usage": jres.usage.to_dict(),
                    "error": None,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "id": case["id"],
                    "expected_min": expected_min,
                    "expected_max": expected_max,
                    "score": None,
                    "in_band": False,
                    "rubric": None,
                    "missed_id": None,
                    "usage": {},
                    "error": type(exc).__name__,
                }
            )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "provider_mode": args.mode,
        "count": len(results),
        "results": results,
    }
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"ok": True, "provider_mode": args.mode, "count": len(results), "output": str(out_path)}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
