# Implementation backlog

Choose Read More Books. Read docs/PRODUCT.md, docs/CREDIT_POLICY.md and docs/COSTS.md first. Deliver a one-question text trial from a prepared passage or personal note first, then the full voice trial. Start with English and Hindi, including mixed defences. Expand only after per-language smoke tests. Support nonfiction and fiction from the same state machine. Keep the public demo independent of the beta track.

## B0 · Foundation and provider probes · first

- [ ] Define versioned rates, per-session and daily reservations, cache ownership, durable dispatch and fake usage counters before any paid integration. Cover failures in docs/QUALITY.md. Keep paid operations disabled until separately authorized. Dates are original planning targets. Use task dependencies and the gates in [QUALITY.md](QUALITY.md) to determine readiness.
- [ ] Create pyproject.toml for CPython 3.12, uv.lock, src layout and editable package. Use FastAPI, Uvicorn, pydantic-settings, SQLAlchemy 2, Alembic, python-multipart, Pillow, httpx, sarvamai >=0.1.52, itsdangerous. Dev group pytest, pytest-cov, Ruff and mypy. Install FFmpeg with ffprobe separately. Pin resolved versions in lock. Verify SDK methods in docs/SARVAM.md before accepting lock.
- [ ] Implement config, app factory, lifespan, health, session and errors. Add initial migration, temp DB fixtures, provider interfaces and scripted fakes. Build scripts/probe.py with explicit --live and per-service selector. Use synthetic input. Record sanitized metadata and metered units under the same limits as other jobs. Add probe selectors as their adapters land.
- [ ] Add .github/workflows/ci.yml on push/PR using Python 3.12, uv and FFmpeg. Run applicable offline gates from QUALITY.md. Add domain coverage at B1. Exit when fresh DB migrates and no-key fake mode boots, live mode refuses missing key.

## B1 · Everyday trial · Dec 25

- [ ] Build repository, job leasing and state transitions first. Seed samples/trial.json into a fresh private case per request. Implement session → sample → amend → confirm charge → text defence → confirm transcript → verdict → reload → erase. Implement Judge validation and scoring with fakes now. Repeated clicks and worker recovery must pass before adding network requests.
- [ ] Implement POST /cases/quick and POST C/answer per API.md. Load samples/quick.json, rotate within locale, support personal notes, and validate the separate reasoning rubric. Add --quick and --note to the HTTP demo. Gate on two case writes after bootstrap to verdict with no audio requests, including when speech services are unavailable. Keep scripts/practice.py independent of server installation. Implement typed passage submission, evidence correction and charge edits with fakes. Include the Mira fiction starter in tests before adding it to rotation.
- [ ] Create scripts/demo.py using HTTP and cookies. Print phase changes, charge, transcript, verdict and due date. Bound polling and return nonzero on timeout. Exit when a fresh offline run works twice with isolated owners.

## B2 · Photo to charge · Dec 25

- [ ] Connect Conversations for notes and approved passages. Validate and clean image, persist upload briefly, start Parse, resume by job ID, map output to numbered evidence, allow OCR correction, reuse eligible questions or run bounded Conversations and validate citations. Apply the same fiction and edit rules to OCR. Gate on bad ZIP, empty scan, fabricated quote, interrupted poll and changed evidence tests. Defer live probes until authorized.

## B3 · Voice trial · Dec 26

- [ ] Implement normalized audio ingest, Saaras with grounded names, transcript correction and 105B Judge. Generate Bulbul audio only on explicit playback POST after checking the scoped cache. Add authenticated replay. Extend CLI with --photo, --audio and --output-dir. Test with a consenting short recording. Gate on complete live path in both launch languages before claiming readiness. Preserve typed path on microphone failure.

## B4 · Return visits and resilience · Dec 27

- [ ] Add opt-in Prism alongside Judge, deadlines, due queries, immediate same-material and optional new-page appeals, targeted misses, sandboxed demo clock, expiry sweep, limits and telemetry. Prove recovery with restart during parse and duplicate submit. Build deploy artifacts and rehearse locally. Begin optional recall study.

## B5 · Release · Dec 28–29

- [ ] Add requested Mayura subtitles, transliteration and pronunciation dictionary where verified. Keep standalone language detection deferred until it has a confirmed rate and API contract. Run offline evaluation, security and latency checks. Require separate authorization and paired evidence before enabling a cheaper grading route. Report spend per feature and completed result. Rehearse the public sample with rights evidence per OPERATIONS.md. Generate docs/openapi.json, CLI usage, supported language matrix and deployment instructions from tested implementation. Prepare sample replay and demo recording script. Keep Dec 30 as buffer.

## B6 · Optional after release gates

Keep all B6 work outside v1. Revisit language detection here. Never imply an optional feature is active without separate verification.

1. Signed share receipt via itsdangerous timestamp signer with dedicated secret. Opt-in only, random receipt ID, score, rubric version, expiry 24h. Verify signature, age and active case before returning minimal payload. Revoke on deletion. No reader text.
2. Local stdio MCP exposing file_case, submit_defence and get_verdict through the same authenticated HTTP flow. Bind one owner per process. Require explicit confirmation for graded submissions. No arbitrary file reads or remote URL fetching.
3. Only with verified Pro access and a beta track decision, add blinded paired voice ratings. Randomize order server-side, same text and language, conceal model IDs until one immutable vote per session/pair, include tie and aggregate counts.
4. Defer witness, voice cloning, telephony, managed agents, dubbing, Dictate and multi-speaker batch. Cut optional items, then captions before cutting grounded grading, voice or sample.
