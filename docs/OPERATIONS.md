# Build and operator runbook

## Local practice today

Run python scripts/practice.py --card bus for a short self-check. Press Enter after thinking through the question. No transmission or persistence. In the eventual live demo, start with a prepared question and a typed answer before showing the photo and voice flow. Explain provider processing before sending personal notes or answers.

## Local startup

Use the [one-command launcher](../README.md). For diagnostics run uv run --frozen python scripts/start_local.py --check. This inspects configuration without probing a provider. Local fake jobs carry zero monetary charge and require no API key. Direct browser use should start at http://127.0.0.1:8000/app. The localhost alias is also accepted in local mode. Stay on one hostname to retain your session cookie.

## Manual backend setup

PowerShell, from project root. Use a fresh environment file only when absent. Keep the key out of shell history. The planned startup commands are acceptance requirements.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$env:UV_CACHE_DIR = "$PWD/.uv-cache"
uv python install 3.12
uv sync --frozen
ffmpeg -version
ffprobe -version
uv run alembic upgrade head
uv run uvicorn book_adalat.main:create_app --factory --workers 1 --port 8000
```

After B1, in another terminal run `uv run python scripts/demo.py --sample`. For separately authorized live tests set PROVIDER_MODE=live, key, verified speakers and positive daily and session allowances privately. Use the configured PUBLIC_ORIGIN on CLI requests and keep the cookie and CSRF token in memory. Run `uv run python scripts/probe.py --live --service parse` only for the approved scope. Other selectors are prosecutor, listen, judge, speak, prism and captions. Each requires its own applicable budget and entitlement. Restart after settings changes. Fake mode must be clearly marked. Production refuses fake mode, missing origin or missing secrets. Use actual live grading for a prepared sample or explicitly label a separate recorded replay. Never score arbitrary input with fixture output.

### Settings to add during B0

The existing .env.example is a partial scaffold. Update it during implementation to match [credit defaults](CREDIT_POLICY.md). Document DAILY_BUDGET_INR, SESSION_BUDGET_INR, SESSION_PAID_CALL_LIMIT, a versioned private cache HMAC secret and the rate card version and expiry. Keep actual secrets out of source control. Generate isolated local test secrets. Live startup requires a valid key and stable secret. Zero monetary budgets disable paid dispatch. Fake tests use synthetic allowances and never dispatch externally.

## Privacy and abuse controls

- Explain before upload that content is sent to Sarvam for processing. Capture only consented audio and authorized pages. State local retention separately from provider retention. No analytics containing text, audio, signed URLs, tokens or raw exceptions.
- Issue opaque 256-bit random cookie tokens. Store digest only. HttpOnly, SameSite=Lax, Secure in production, exact allowed origin, no wildcard CORS. Session-bound CSRF. No public media paths. Require ownership in every query. Render plain text only. Anonymous access is lost if cookie is cleared.
- Limit streamed bodies before decoding. JPEG/PNG ≤8 MiB and ≤16 MP, verify, auto-orient and re-encode without metadata. Audio WAV, WebM/Opus or MP4/AAC ≤6 MiB. Inspect actual stream, sandbox FFmpeg with local-only inputs, no shell, time and decoded-size caps, mono 16 kHz PCM WAV. Never trust extension or provided duration.
- Restrict provider downloads to verified HTTPS storage hosts and reject unvalidated redirects. Cap ZIP 10 MiB, 20 entries and 20 MiB expanded, reject traversal, links and nested archives. Read expected Markdown in memory. Never execute markup.
- Remove raw uploads after successful handoff or terminal failure, hard limit one hour. Expire generated audio after 24h. Expire the session and all its cases together 14 days after session creation by default. Enforce expiry on access before the next sweep. Sweep at startup and every 15 minutes. On explicit deletion revoke access immediately and purge associated files. Reconcile leftovers after crashes.
- For HTTP traffic start at 5 new cases per session/hour, 20 per IP/hour and 30 writes/min/session. Limit session creation separately. Exempt erasure from write throttling. The standalone CLI has no server limits. Trust only configured proxy headers. Reserve daily provider calls transactionally. Track usage and dashboard spend separately because requests vary in cost.

## Credit operations

Review [cost assumptions](COSTS.md) and [dispatch policy](CREDIT_POLICY.md) before enabling paid work. Verify rate validity, spending authorization, daily allowance and session limits. Ensure probes and any live tests share those limits. No paid health checks. Alert on uncertain attempts, 80% spend and any provider 402. At exhaustion pause new paid dispatch, keep the free CLI available and reconcile the ledger with billing before reopening. Purge private cache entries on expiry, deletion and restore.

## Deployment after B4

Build deploy/Dockerfile with pinned Python 3.12 slim image, uv frozen lock, FFmpeg and non-root user. Exclude .env, data and artifacts via root .dockerignore. Single container behind HTTPS on one persistent host. Mount /data for DB and private files, inject secrets, disable public API docs in production. No ephemeral filesystem or multiple replicas. Liveness checks process. Readiness checks schema, writable disk, worker heartbeat and config without billing calls.

Before migration drain jobs and take a private SQLite online backup. Test restore on temporary volume. Expire backup within 24h and honor erasures before serving restored data. Keep a separate minimal list of revoked random IDs for the backup lifetime. On restore replay erasures, invalidate missing assets and reconcile uncertain jobs and budget totals before enabling dispatch. On regression stop writes, restore compatible image/schema and reconcile external IDs before enabling worker. Record request IDs, stage latency, queue age, attempt counts and provider status only. Alert on any 402, repeated auth failures, stuck jobs or low disk. Disable extras first. During outage preserve text results and show retry or labelled replay.

## Hackathon checklist

Verify dates and final submission channel on the [event page](https://www.sarvam.ai/year-end-hackathon) and Discord. Registration, public repository, daily commits, progress updates, social posts and final submission are owner actions. The progress form is separate from final submission.

For the public demo select a verified public-domain edition and record title, author, URL, edition and rights basis in samples/SOURCES.md. Pre-parse a page and validate quotes. Keep the original synthetic test fixture separate. Keep samples/trial.json fixed for evaluation. Use the rights-cleared demo sample separately. Enable the demo clock and create a scheduled demo sample. Show a changed charge, lock it, request playback, submit a mixed-language defence, confirm the transcript, show the exact missed line if present and request verdict playback. Advance to the next suggestion and explicitly submit an appeal. Keep a consented replay ready. Check credits and live link before submission.

Optional five-reader study with consent. Counterbalance two similar passages between defence and rereading, equal time, next-day identical scoring procedure and anonymized aggregate results. Report limitations. Never imply proof of improved memory.
