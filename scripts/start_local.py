"""Local preflight, build and launch. Never contacts a model provider."""

import argparse
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from book_adalat.config import Settings
from book_adalat.services.ledger import build_rate_card
from book_adalat.services.media_safety import find_media_binary

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:8000"


def check(settings: Settings) -> list[str]:
    issues = []
    if ORIGIN not in settings.allowed_origins:
        issues.append(f"Set PUBLIC_ORIGIN={ORIGIN} for local use.")
    if not all(find_media_binary(binary) for binary in ("ffmpeg", "ffprobe")):
        issues.append("Install FFmpeg with ffprobe to enable microphone answers.")
    if settings.PROVIDER_MODE == "live":
        if not settings.SARVAM_API_KEY.strip():
            issues.append("Set SARVAM_API_KEY before starting live mode.")
        if not settings.daily_budget_nano_inr or not settings.session_budget_nano_inr:
            issues.append("Live requests require positive DAILY_BUDGET_INR and SESSION_BUDGET_INR.")
        now = datetime.now(UTC)
        card = build_rate_card(settings)
        if card.is_expired(now):
            issues.append(
                "Rate card expired. Verify rates and update the table and expiry before paid use."
            )
        elif card.is_expired(now + timedelta(days=7)):
            issues.append(f"Review rates before {card.expires_at.isoformat()}.")
        for locale in ("EN_IN", "HI_IN"):
            for role in ("PROSECUTOR", "JUDGE"):
                key = f"VOICE_{locale}_{role}"
                if not getattr(settings, key).strip():
                    issues.append(f"Set {key} to a verified voice for playback.")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    if not args.check and not Path(".env").exists():
        with Path(".env").open("xb") as target:
            target.write(Path(".env.example").read_bytes())
    try:
        settings = Settings()
        print(f"Local settings: {settings.PROVIDER_MODE} mode. No credentials sent.")
        issues = check(settings)
        for issue in issues:
            print(" -", issue)
        settings.validate_startup()
    except ValueError:
        print("Check .env values and required keys. Use PROVIDER_MODE=fake for practice.")
        return 2
    if args.check:
        return int(bool(issues))
    if settings.is_production or ORIGIN not in settings.allowed_origins:
        print("Use APP_ENV=local and a local origin for this launcher.")
        return 2
    web = ROOT / "web"
    if not args.skip_build:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            print("Install Node.js with npm, then reopen the terminal.")
            return 2
        for command in [["ci", "--no-audit", "--no-fund"], ["run", "build"]]:
            subprocess.run([npm, *command], cwd=web, check=True)
    if not (web / "dist/index.html").is_file():
        print("Missing web/dist. Run again without --skip-build.")
        return 2
    settings.ensure_data_dir()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    print(f"Open {ORIGIN}/app when the server is ready.", flush=True)
    import uvicorn

    uvicorn.run("book_adalat.main:app", host="127.0.0.1", port=8000)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
