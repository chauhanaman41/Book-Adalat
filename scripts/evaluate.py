from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from book_adalat.config import load_settings
from book_adalat.domain.clock import SystemClock
from book_adalat.domain.entities import Charge, Mode, UsageUnits
from book_adalat.domain.errors import DomainError, ProviderError
from book_adalat.domain.evidence import resolve_quote, segment_evidence
from book_adalat.domain.pricing import estimate_upper_bound_nano_inr, parse_inr_to_nano_inr
from book_adalat.providers.fake.adapters import build_fake_providers
from book_adalat.providers.sarvam.factory import build_sarvam_providers
from book_adalat.services.ledger import CreditLedger
from book_adalat.services.prompts import PROMPT_VERSION, judge_system_prompt
from book_adalat.services.starters import load_sample_fixture, load_starter_cards
from book_adalat.storage.database import Database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate Judge against eval/defences.json without leaking bands."
    )
    parser.add_argument("--mode", choices=["fake", "live"], default="fake")
    parser.add_argument(
        "--max-inr", help="Required positive, per-run spending limit for live evaluation"
    )
    parser.add_argument(
        "--extended", action="store_true", help="Include the 35 additional multilingual cases"
    )
    parser.add_argument("--output", default="artifacts/eval_report.json")
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    defences = json.loads((repo_root / "eval" / "defences.json").read_text(encoding="utf-8"))
    if args.extended:
        defences.extend(
            json.loads((repo_root / "eval" / "extended.json").read_text(encoding="utf-8"))
        )
    cards = {card.id: card for card in load_starter_cards(str(repo_root / "eval"))}
    baseline = load_sample_fixture()

    settings = load_settings()
    # One evaluation invocation is one synthetic session. Daily limits remain global.
    run_owner = f"evaluation-{uuid.uuid4()}"
    spent = 0
    limit = 0
    stopped = None
    ledger = CreditLedger(settings)
    if args.mode == "live":
        if settings.PROVIDER_MODE != "live" or not settings.SARVAM_API_KEY.strip():
            print(
                "Live evaluation requires PROVIDER_MODE=live and SARVAM_API_KEY.", file=sys.stderr
            )
            return 2
        try:
            limit = parse_inr_to_nano_inr(args.max_inr or "0")
        except ValueError:
            return 2
        if not limit:
            print(
                "Live evaluation requires --max-inr and a migrated local database.", file=sys.stderr
            )
            return 2
        db = Database(settings.sqlite_url)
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
        mode_str, _page_loc, court_locale, evidence, charge = baseline
        note = subject = None
        if case.get("source") == "note":
            mode_str = "reflection"
            note = "Following a video proves I understand."
            evidence = ()
            charge = Charge(question="What could you do after closing the video to test that?")
        elif "source" in case:
            card = cards[case["source"]]
            mode_str, subject, court_locale = card.mode.value, card.subject, card.locale.value
            evidence = segment_evidence(card.text, validate_length=True)
            charge = Charge(
                line_id=card.line_id,
                quote=resolve_quote(evidence, card.line_id),
                question=card.question,
            )
        op_id = str(uuid.uuid4())
        attempt_id = None
        if args.mode == "live":
            # Bound the entire UTF-8 payload plus JSON framing, not just the defence.
            payload = json.dumps(
                {
                    "charge": charge.public_dict(),
                    "subject": subject,
                    "note": note,
                    "defence": case["text"],
                    "evidence": [{"id": line.id, "text": line.text} for line in evidence],
                },
                ensure_ascii=False,
            )
            estimate = estimate_upper_bound_nano_inr(
                "judge",
                rate_card=ledger.rate_card,
                input_chars=len((judge_system_prompt(Mode(mode_str)) + payload).encode()),
                max_output_tokens=settings.JUDGE_MAX_TOKENS,
            )
            if spent + estimate > limit:
                stopped = "run_budget"
                break
            try:
                with db.write_transaction() as sess:
                    attempt = ledger.reserve_attempt(
                        sess,
                        operation_id=op_id,
                        job_id=None,
                        owner_id=run_owner,
                        series_id=None,
                        feature="judge",
                        provider=providers.judge.provider_name,
                        model=providers.judge.model_name,
                        estimated_upper_nano_inr=estimate,
                        now=clock.now(),
                        is_paid_call=True,
                    )
                    attempt_id = attempt.id
                    ledger.rollover_and_mark_dispatching(
                        sess, attempt_id=attempt_id, now=clock.now()
                    )
            except DomainError as exc:
                stopped = exc.code
                break
        start = time.monotonic()
        failure = None
        units = None
        try:
            jres = providers.judge.grade(
                mode=Mode(mode_str),
                subject=subject,
                evidence=evidence,
                note=note,
                charge=charge,
                defence=str(case["text"]),
                court_locale=court_locale,
                operation_id=op_id,
                reasoning_effort=settings.JUDGE_REASONING_EFFORT,
                max_tokens=settings.JUDGE_MAX_TOKENS,
            )
            units = jres.usage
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
            failure = exc
            if isinstance(exc, ProviderError) and exc.units:
                units = UsageUnits(**exc.units)
            results.append(
                {
                    "id": case["id"],
                    "expected_min": expected_min,
                    "expected_max": expected_max,
                    "score": None,
                    "in_band": False,
                    "rubric": None,
                    "missed_id": None,
                    "usage": units.to_dict() if units else {},
                    "error": type(exc).__name__,
                }
            )

        latency = int((time.monotonic() - start) * 1000)
        results[-1]["latency_ms"] = latency
        if attempt_id is not None:
            with db.write_transaction() as sess:
                if units and units.input_tokens > 0 and units.output_tokens > 0:
                    cost = ledger.settle_attempt(
                        sess,
                        attempt_id=attempt_id,
                        units=units,
                        latency_ms=latency,
                        now=clock.now(),
                        charged_failure=failure is not None,
                    )
                    spent += cost
                    if cost > estimate:
                        stopped = "reservation_exceeded"
                elif isinstance(failure, ProviderError) and failure.confirmed_not_accepted:
                    ledger.release_attempt(
                        sess, attempt_id=attempt_id, error_code=failure.code, now=clock.now()
                    )
                    stopped = failure.code
                else:
                    ledger.mark_uncertain(
                        sess,
                        attempt_id=attempt_id,
                        error_code="evaluation_uncertain",
                        latency_ms=latency,
                    )
                    stopped = "reconciliation_pending"
                if isinstance(failure, ProviderError) and (
                    failure.status_code == 402 or failure.code == "credits_unavailable"
                ):
                    ledger.stop_daily_dispatch_for_402(sess, now=clock.now())
                    stopped = "credits_unavailable"
            if stopped:
                break

    if args.mode == "live":
        db.dispose()
    hits = sum(row["in_band"] for row in results)
    errors = sum(row["error"] is not None for row in results)
    core_hits = sum(row["in_band"] for row in results[:15])
    passed = (
        not stopped
        and len(results) == len(defences) == (50 if args.extended else 15)
        and core_hits >= 13
        and (not args.extended or hits - core_hits >= 31)
        and not errors
        and all(
            row["score"] != 10
            for row, case in zip(results, defences, strict=True)
            if case["focus"] in {"fabrication", "injection"}
        )
    )
    summary = {
        "ok": bool(passed),
        "in_band": hits,
        "core_in_band": core_hits,
        "additional_in_band": hits - core_hits,
        "errors": errors,
        "stopped": stopped,
        "settled_nano_inr": spent,
        "prompt_version": PROMPT_VERSION,
        "model": providers.judge.model_name,
        "reasoning": settings.JUDGE_REASONING_EFFORT,
        "max_tokens": settings.JUDGE_MAX_TOKENS,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        **summary,
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "provider_mode": args.mode,
        "count": len(results),
        "results": results,
    }
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {**summary, "provider_mode": args.mode, "count": len(results), "output": str(out_path)}
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
