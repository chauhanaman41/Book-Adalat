from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import uvicorn

from book_adalat.config import Settings
from book_adalat.main import create_app


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_demo_cli_twice_isolated_owners_over_loopback(tmp_path: Path) -> None:
    port = _free_port()
    settings = Settings(
        APP_ENV="test",
        PROVIDER_MODE="fake",
        PUBLIC_ORIGIN=f"http://127.0.0.1:{port}",
        DATA_DIR=tmp_path / "cli_data",
        DAILY_BUDGET_INR="50",
        SESSION_BUDGET_INR="20",
        VOICE_EN_IN_PROSECUTOR="simran_en_customer",
        VOICE_EN_IN_JUDGE="simran_en_customer",
        CACHE_HMAC_SECRET="cli-test-secret",
        DISABLE_WORKER=False,
        WORKER_POLL_INTERVAL_SECONDS=0.05,
        RATE_LIMIT_CASES_PER_SESSION_HOUR=100,
        RATE_LIMIT_CASES_PER_IP_HOUR=100,
        RATE_LIMIT_SESSIONS_PER_IP_HOUR=100,
    )
    app = create_app(settings=settings)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10.0
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started

        base_url = f"http://127.0.0.1:{port}"
        ids: list[str] = []
        for idx in range(2):
            out_dir = tmp_path / f"out_{idx}"
            proc = subprocess.run(
                [
                    sys.executable,
                    "scripts/demo.py",
                    "--base-url",
                    base_url,
                    "--sample",
                    "--play-verdict",
                    "--output-dir",
                    str(out_dir),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            assert proc.returncode == 0, proc.stderr
            snap = json.loads(proc.stdout)
            assert snap["phase"] == "decided"
            assert snap["verdict"]["rubric"] == "passage_v1"
            assert (out_dir / f"{snap['id']}_verdict.wav").is_file()
            ids.append(snap["id"])
        assert ids[0] != ids[1]
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
