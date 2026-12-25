# Delivery log

## Local P0 and P1 revision after 3525b32

This revision is local and has not been published. No paid calls were made. The deployed build and previous provider observations below predate these changes.

- Fixed loopback setup, opt-in budgets, capability checks, explicit starter selection, replay-safe transport retries, polling recovery, microphone cleanup and case-scoped audio. See the [launcher instructions](../README.md).
- Judge v2 now validates support and applies category ceilings. Synthetic adapter tests cover the scoring rules. The 50-example fake command returned 6/15 core and 16/35 additional in range with zero provider errors, correctly exiting 1. This measures the scripted substitute only. Live quality, comparative reasoning performance, Hindi voices and real microphone capture remain unverified for v2. See [verification](QUALITY.md).
- Offline pytest: 51 passed, one live test deselected, 96.13% domain coverage. Ruff, mypy, plan checks, migrations, TypeScript and Vite passed. A temporary local launch using the prebuilt bundle served all four pages and the starter API. Headless Chromium exercised retries, selection, feedback, stale polling, media cleanup, budget messaging and mobile setup.

## Previous deployment report


Backend B0–B5, offline suite, CI parity checks, **all 7 live Sarvam AI service probes**, dynamic 15-case live Judge evaluation, and the multi-page Chapterly-inspired frontend (`/`, `/quest`, `/app`, `/docs`) deployed to Cloudflare Workers Static Assets (`https://book-adalat.chauhanaman41.workers.dev`).

> **Gemini status:** `GEMINI_API_KEY` is stored privately in gitignored `.env`, and Gemini remains **disabled and unrouted** per [CREDIT_POLICY.md](file:///d:/Sarvam%20hackathon/docs/CREDIT_POLICY.md) (`capabilities.gemini_enabled = false`).

| Task | Changes | Commands and results | Outstanding checks |
|---|---|---|---|
| B0–B5 Backend | Complete FastAPI + SQLAlchemy 2 + Alembic (14 tables, `UTCDateTime`) + WAL/FK/`BEGIN IMMEDIATE` + nano-INR credit ledger + worker + Sarvam adapters + FFmpeg/Pillow/ZIP safety | `uv run alembic upgrade head` (×2) + `alembic check` → exit 0 (`No new upgrade operations detected.`) | Deploy persistent HTTPS container (`deploy/Dockerfile`) for remote backend |
| CI Fixes | Fixed `SIM905` in `scripts/check_plan.py` and formatting in `scripts/check_plan.py` & `scripts/practice.py`; moved FastAPI Swagger UI to `/api/docs` with SPA routes for `/quest`, `/app`, `/docs` | `uv run python scripts/check_plan.py`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src` → **all exit 0** | Confirm GitHub Actions run green after push |
| Live Sarvam Probes (`scripts/probe.py --live`) | Verified all 7 services using tiny synthetic inputs inside ₹2.00 cap | Prosecutor (`sarvam-105b-conversations`, 594 ms, ₹0.0052), Judge (`sarvam-105b`, `reasoning_effort=none`, 813 ms, ₹0.0028, 512/527 cached), Parse (`sarvam-vision-v1`, 686 ms submit + completed poll + ZIP Markdown read, ₹0.50), Listen (`saaras:v4`, 733 ms, ₹0.0163), Speak (`bulbul:v4-flash`, `simran_en_customer`, 936 ms, 105 KB WAV, ₹0.116), Prism (`sarvam-prism`, 328 ms, `addressed` 0.927, ₹0.0003), Captions (`mayura:v1`, 938 ms, ₹0.09) | User's real microphone voice note & public-domain book photo; Hindi speaker IDs (`VOICE_HI_IN_*`) |
| Live Judge Eval (`scripts/evaluate.py --mode live`) | Updated Judge default `reasoning_effort="none"`, `JUDGE_MAX_TOKENS=1024` (eliminated `low` reasoning truncation at 1817/2048 tokens and cut cost ~16×), added crisp `<180 char` prose instruction, recorded errors cleanly without crashing or fabricating scores | **15/15 valid JSON**, 0 errors, total ~₹0.059. **8/15 in band**: off-topic `0/10` (0–2), injection `0/10` (0–1), overclaim `5/10` (4–7), qualified `8/10` (8–10), control `10/10` (9–10), Hindi `10/10` (9–10), Hinglish `10/10` (8–10), challenge `8/10` (8–10). **7/15 generous** (`id=3→4`, `id=4→4`, `id=5→2`, `id=6→8`, `id=7→6`, `id=9→10`, `id=10→9`) | Optional rubric prompt tightening vs `reasoning_effort="low"` + `3072` tokens comparison |
| Multi-page Frontend (`web/`) | Added crimson open-book favicon (`favicon.svg`), safe non-JSON guard (removes `Unexpected token '<'`), plain-English novice copy, scroll-driven sticky walkthrough (`/`), **Setup Quest** (`/quest`) with center sliding progress pole & single step per screen & editorial reference mockups, **Local Reading Room** (`/app`), **Product Docs** (`/docs`), **Extras** menu with Docs + GitHub link | `cd web; npm run build` exit 0 (`319.64 kB` JS / `96.08 kB` gzip); `npx wrangler deploy` → **`https://book-adalat.chauhanaman41.workers.dev`** (Version `f5d39308-41d1-40be-833e-50af93335803`) | Live visual browser walkthrough once Chrome remote debugging is open |

## Live findings & verified defaults

1. **`sarvam-105b` Judge default switched to `reasoning_effort="none"` (`JUDGE_MAX_TOKENS=1024`):** At `low`, the model burned `~1817–2048` reasoning tokens, risking truncation (`OutputContractError`) on `max_tokens=2048`. At `none`, latency dropped to `813 ms`, cached input hit `512/527` tokens, cost fell to `~₹0.0028–₹0.004`/verdict, and `15/15` eval calls returned valid JSON (with partial/generic answers scoring ~1–3 pts high).
2. **`sarvam-105b` feedback length:** One eval call exceeded 240 chars before we added `"strictly under 180 characters"` to `PASSAGE_JUDGE_SYSTEM_V1` and `REFLECTION_JUDGE_SYSTEM_V1`.
3. **B6 items deferred:** Signed share receipt, stdio MCP, and beta Pro blind ratings remain deferred per `AGENTS.md`.
