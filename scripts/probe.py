from __future__ import annotations

import argparse
import io
import json
import sys
import time
import uuid

from PIL import Image, ImageDraw

from book_adalat.config import load_settings
from book_adalat.domain.clock import SystemClock
from book_adalat.domain.entities import Charge, EvidenceLine, Mode
from book_adalat.domain.errors import DomainError
from book_adalat.domain.pricing import estimate_upper_bound_nano_inr
from book_adalat.providers.fake.adapters import build_fake_providers, make_synthetic_wav
from book_adalat.providers.sarvam.factory import build_sarvam_providers
from book_adalat.services.ledger import CreditLedger
from book_adalat.storage.database import Database
from book_adalat.storage.models import Base

_SYNTHETIC_EVIDENCE = (
    EvidenceLine(id="L1", text="The group recalled more words after a twenty-minute walk."),
    EvidenceLine(id="L2", text="Only six volunteers took part and no control group was used."),
)
_SYNTHETIC_CHARGE = Charge(
    line_id="L1",
    quote=_SYNTHETIC_EVIDENCE[0].text,
    question="Does this prove that walking improves recall for everyone?",
    keyterms=("recall", "six volunteers"),
)


def _synthetic_png() -> bytes:
    img = Image.new("RGB", (600, 180), color=(250, 246, 238))
    draw = ImageDraw.Draw(img)
    draw.text((24, 48), "The group recalled more words after a walk.", fill=(35, 27, 22))
    draw.text((24, 96), "Only six volunteers took part.", fill=(35, 27, 22))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Single-feature Sarvam probe using synthetic inputs only."
    )
    parser.add_argument(
        "--live", action="store_true", help="Explicitly authorize a live provider call."
    )
    parser.add_argument(
        "--service",
        required=True,
        choices=["parse", "prosecutor", "judge", "listen", "speak", "prism", "captions"],
    )
    parser.add_argument("--locale", default="en-IN", choices=["en-IN", "hi-IN"])
    args = parser.parse_args(argv)

    settings = load_settings()
    if args.live:
        if settings.PROVIDER_MODE != "live":
            print("Refusing --live probe because PROVIDER_MODE is not 'live'.", file=sys.stderr)
            return 2
        if not settings.SARVAM_API_KEY.strip():
            print("Refusing --live probe because SARVAM_API_KEY is empty.", file=sys.stderr)
            return 2
    else:
        if settings.PROVIDER_MODE == "live":
            print("Refusing implicit live call without --live flag.", file=sys.stderr)
            return 2

    settings.ensure_data_dir()
    db = Database(settings.sqlite_url)
    Base.metadata.create_all(bind=db.engine)
    ledger = CreditLedger(settings)
    clock = SystemClock()
    providers = (
        build_sarvam_providers(settings, clock=clock)
        if settings.PROVIDER_MODE == "live"
        else build_fake_providers(clock=clock)[0]
    )
    now = clock.now()
    op_id = str(uuid.uuid4())
    owner_id = "probe-synthetic"

    feature_map = {
        "parse": (
            "parse",
            providers.parse.provider_name,
            providers.parse.model_name,
            estimate_upper_bound_nano_inr("parse", rate_card=ledger.rate_card, pages=1),
        ),
        "prosecutor": (
            "prosecutor",
            providers.prosecutor.provider_name,
            providers.prosecutor.model_name,
            estimate_upper_bound_nano_inr(
                "prosecutor",
                rate_card=ledger.rate_card,
                input_chars=180,
                max_output_tokens=settings.PROSECUTOR_MAX_TOKENS,
            ),
        ),
        "judge": (
            "judge",
            providers.judge.provider_name,
            providers.judge.model_name,
            estimate_upper_bound_nano_inr(
                "judge",
                rate_card=ledger.rate_card,
                input_chars=260,
                max_output_tokens=settings.JUDGE_MAX_TOKENS,
            ),
        ),
        "listen": (
            "stt",
            providers.speech.provider_name,
            providers.speech.stt_model_name,
            estimate_upper_bound_nano_inr(
                "stt", rate_card=ledger.rate_card, audio_duration_seconds=2.0
            ),
        ),
        "speak": (
            "tts",
            providers.speech.provider_name,
            providers.speech.tts_model_name,
            estimate_upper_bound_nano_inr("tts", rate_card=ledger.rate_card, input_chars=60),
        ),
        "prism": (
            "prism",
            providers.reaction.provider_name,
            providers.reaction.model_name,
            estimate_upper_bound_nano_inr("prism", rate_card=ledger.rate_card, input_chars=160),
        ),
        "captions": (
            "translate",
            providers.language.provider_name,
            providers.language.translate_model_name,
            estimate_upper_bound_nano_inr("translate", rate_card=ledger.rate_card, input_chars=60),
        ),
    }
    feature, provider_name, model_name, est = feature_map[args.service]

    try:
        with db.write_transaction() as sess:
            attempt = ledger.reserve_attempt(
                sess,
                operation_id=op_id,
                job_id=None,
                owner_id=owner_id,
                series_id=None,
                feature=feature,
                provider=provider_name,
                model=model_name,
                estimated_upper_nano_inr=est,
                now=now,
                is_paid_call=settings.PROVIDER_MODE == "live",
            )
            attempt_id = attempt.id
    except DomainError as exc:
        print(json.dumps({"ok": False, "error": exc.code, "message": exc.message}))
        return 1

    start = time.monotonic()
    try:
        summary: dict[str, object]
        if args.service == "parse":
            resp = providers.parse.submit(
                image_bytes=_synthetic_png(),
                filename="synthetic.png",
                mime="image/png",
                language=args.locale,
                operation_id=op_id,
            )
            units = resp.usage
            summary = {"provider_job_id": resp.provider_job_id}
        elif args.service == "prosecutor":
            res = providers.prosecutor.charge(
                mode=Mode.NONFICTION,
                subject=None,
                evidence=_SYNTHETIC_EVIDENCE,
                note=None,
                court_locale=args.locale,
                prior_miss=None,
                excluded_questions=(),
                operation_id=op_id,
                max_tokens=settings.PROSECUTOR_MAX_TOKENS,
            )
            units = res.usage
            summary = {"line_id": res.charge.line_id, "question_len": len(res.charge.question)}
        elif args.service == "judge":
            jres = providers.judge.grade(
                mode=Mode.NONFICTION,
                subject=None,
                evidence=_SYNTHETIC_EVIDENCE,
                note=None,
                charge=_SYNTHETIC_CHARGE,
                defence="They recalled more words, though only six people were tested.",
                court_locale=args.locale,
                operation_id=op_id,
                reasoning_effort=settings.JUDGE_REASONING_EFFORT,
                max_tokens=settings.JUDGE_MAX_TOKENS,
            )
            units = jres.usage
            summary = {"rubric": jres.verdict.rubric.value, "total": jres.verdict.total}
        elif args.service == "listen":
            tres = providers.speech.listen(
                wav_bytes=make_synthetic_wav(duration_seconds=1.5),
                duration_seconds=1.5,
                keyterms=("recall",),
                operation_id=op_id,
            )
            units = tres.usage
            summary = {"text_len": len(tres.text), "detected_locale": tres.detected_locale}
        elif args.service == "speak":
            speaker = settings.speaker_for(args.locale, "prosecutor")
            if not speaker:
                raise RuntimeError(f"No speaker configured for {args.locale} prosecutor.")
            sres = providers.speech.speak(
                text="Does this prove that walking improves recall for everyone?",
                language_code=args.locale,
                speaker=speaker,
                dict_id=settings.PRONUNCIATION_DICT_ID.strip() or None,
                operation_id=op_id,
            )
            units = sres.usage
            summary = {"wav_bytes": len(sres.wav_bytes), "speaker": sres.speaker}
        elif args.service == "prism":
            pres = providers.reaction.check(
                question=_SYNTHETIC_CHARGE.question,
                transcript="Only six volunteers took part, so we cannot generalize.",
                operation_id=op_id,
            )
            units = pres.usage
            summary = {"reaction": pres.reaction.value, "score": pres.score}
        else:
            target = "hi-IN" if args.locale == "en-IN" else "en-IN"
            cres = providers.language.translate(
                text="Does this prove that walking improves recall?",
                source_locale=args.locale,
                target_locale=target,
                operation_id=op_id,
            )
            units = cres.usage
            summary = {"text_len": len(cres.text), "target_locale": target}
    except Exception as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        with db.write_transaction() as sess:
            ledger.mark_uncertain(
                sess, attempt_id=attempt_id, error_code=type(exc).__name__, latency_ms=latency_ms
            )
        print(json.dumps({"ok": False, "service": args.service, "error": type(exc).__name__}))
        return 1

    latency_ms = int((time.monotonic() - start) * 1000)
    with db.write_transaction() as sess:
        settled = ledger.settle_attempt(
            sess,
            attempt_id=attempt_id,
            units=units,
            latency_ms=latency_ms,
            now=clock.now(),
        )
    print(
        json.dumps(
            {
                "ok": True,
                "mode": settings.PROVIDER_MODE,
                "service": args.service,
                "model": model_name,
                "latency_ms": latency_ms,
                "settled_nano_inr": settled,
                "units": units.to_dict(),
                "summary": summary,
            }
        )
    )
    db.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
