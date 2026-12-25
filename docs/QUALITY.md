# Verification and release gates

Run from repo root. Run python scripts/check_plan.py and python scripts/practice.py before B0. B0 creates the following offline CI sequence. Allow only loopback traffic during fake tests and refuse live mode in CI.

```sh
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run alembic upgrade head
uv run alembic check
uv run pytest -m "not live" --cov=book_adalat.domain --cov-branch --cov-fail-under=90
```

Run the domain coverage gate from B1 onward. B0 uses foundation tests without the domain threshold. Use a temporary on-disk DB per integration test. Run migrations twice. From B1 exercise the API over loopback HTTP for the CLI acceptance flow, with a fake provider and injected clock. Export OpenAPI in CI and fail on uncommitted differences once published.

| Suite | Required scenarios | Invariant |
|---|---|---|
| unit | Every allowed and forbidden phase edge, malformed output, null miss, repeated quotes, Hindi punctuation, fiction motive, tampered line IDs | No invented evidence or out-of-range score |
| integration | Concurrent double confirm, conflicting keys, stale edit, restart after external ID saved, lease expiry, deletion during TTS | One verdict, one due date, no orphan publication |
| contract | Synthetic SDK shapes for partial ZIP, missing content, timeout, 402, 429, corrupt WAV, unsupported voice, delayed Prism, reasoning-only reply | Bounded attempts and explicit recovery |
| e2e | Sample, edited question, typed correction, photo + audio, denied microphone, fiction, 3 appeals and reload | All flows end with owner-visible grounded verdict or useful action |
| privacy | Cross-session reads/writes/media, CSRF, malicious filename, oversized image, nested archive, injected OCR, logs, expiration | No data leak, unauthorized call or execution |
| live | Original photo, 29s English and Hindi mix, proper names, two role playbacks, delayed verdict, caption pair | Record model, locale, timing, request count and reviewer outcome |

Test audio boundaries at 0, 29, 29.99 and 30 seconds. Verify exact due instants and one second before each. Verify disabled demo clock cannot advance time. Advance one of two demo series owned by the same session and confirm all other dates, TTLs and budget windows remain unchanged. Exercise failure after a committed score and before speech. Ensure retry cannot grade again.

## Everyday release gate

- POST /cases/quick with {} and answer in one further write. No card repeats before locale exhaustion. Replay the same creation key without advancing the rotation. Skip all speech and Parse calls.
- Repeat with a one-word topic, Hindi note, mixed-language opinion, revised opinion and an instruction disguised as a note. No fabricated attribution or missed quote. Reject a passage rubric on a note and vice versa. Reject whitespace-only notes.
- Check replay before version comparison, 412 for stale fresh requests and 409 for illegal transitions at the current version. Race answer against charge edit and conventional lock. Exactly one transition wins. Resume an unfinished case, immediately revisit it after grading, then verify scheduled suggestions are optional. Test both time settings independently.
- Run the offline CLI with each card and with empty stdin. Reveal the self-check only after Enter. Confirm no network, answer storage or grade. Verify the API never leaks the worked answer.

## Credit regression tests to implement

Use a fake clock, a recording provider and a temporary database. Fail tests on any real outbound call. These are acceptance specifications, not executed backend tests.

| Scenario | Required assertions |
|---|---|
| Free and prepared | Offline comparison and starter creation make zero provider calls. Personalized starter answer makes one Judge call only. Zero balance still permits the exercise |
| Optional work | Lock, verdict, history, polling, captions in the original script and media GET cause no synthesis. No STT for text, Parse for pasted text or Prism without opt-in |
| Audio and question hits | Two identical authorized lookups cause one provider send and one debit. Changing model, version, evidence, locale, voice or dictionary where relevant forces a miss |
| Private scope | Same text in a second private series misses. Delete during generation and after publication. No surviving link, file or late write. Daily spend remains counted |
| Duplicate writes | Race 20 requests with one key, then two keys for the same revision. At most one paid dispatch. Changed payload with same key gives 409. Restart before send and after lost acknowledgement |
| Failures | Resume known Parse job ID. Ambiguous timeout stays reserved. Confirmed rejection then retry is bounded. Invalid schema consumes the shared repair allowance. 402 stops dispatch. Manual retry cannot reset attempts. No retry storm or phantom score |
| Budget | Race for last allowance, hit exact limit, exceed by one nano-INR, cross UTC midnight, expire rates, delete session. Verify no double settlement, bypass or blocked free practice |
| Metering | 1,000 total input including 200 cached, 300 completion including 100 thinking costs ₹0.01555. One 1.1-second clip bills two seconds. Include failed generations and zero-cost hits |
| Evidence | Put decisive counterevidence at the end of a long Hindi passage. Ensure selection retains it or falls back before grading. Unknown ID, lost negation or truncated output cannot produce a verdict |

Check recovery from partial OCR, expired media, insufficient evidence and empty audio against [API recovery](API.md#recovery). Test child creation replay returns the same child. Verify a second client in the same authenticated session can delete while a job is in flight without reviving private cache data. Restore a backup taken before erasure and verify deleted records stay inaccessible.

## Release regression checks

- Run the browser smoke test after building web/dist with Playwright and its headless Chromium available to Node. From the repository root run node web/tests/reading-room.cjs. Set PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH if using an installed Chromium executable. The test uses an isolated fake server, mock microphone and loopback-only browser requests.
- Run python scripts/evaluate.py --mode fake --extended for the offline report. The heuristic fake can fail the thresholds. Its scores do not establish live accuracy.
- A live run requires explicit permission, a migrated ledger, live configuration and a positive --max-inr run allowance in addition to existing session and daily limits. Each run uses a fresh synthetic session. The default 20-call session limit will stop the extended suite early. The command exits 2 on invalid authorization parameters and 1 on incomplete, erroneous or below-threshold results. Stop on an ambiguous provider outcome and reconcile before another run.
- The optional extended set adds 35 provisional examples across prepared cards and personal reflection. Require at least 31/35 separately, while retaining 13/15 on the original set. Review new bands with people before interpreting live results.

## Judge evaluation

Build scripts/evaluate.py. Join eval/defences.json to samples/trial.json. Never send expected bands or focus labels to Judge. Use the production validator and repair budget. Record ID, model, prompt version, score, citation check, latency and failure category in ignored artifacts/. Count failures in denominator. These are proposed human review bands, not empirical results. Freeze reviewed bands before measured runs.

Release target ≥13/15 in range, all 15 schema-valid with exact charge citations and exact missed quotes wherever present, no full credit for fabrication or prompt injection. Repeat borderline and mixed language examples three times and report variance. Review unsupported criticism and language bias manually. Report actual pass count with date and sample size. No certification claim. Use the Mira card in samples/quick.json as a separate fiction fixture before enabling fiction. Add reviewed fiction defences and expected bands outside the 15-case baseline. Distinguish textual action from inferred motive.

## Paired quality gate before changing the Judge

Use the planned full-context low-reasoning route as reference. Offline tests enforce input coverage, schema and arithmetic. They cannot establish unchanged model quality. After explicit authorization compare reference, shortened context and no-thinking candidates on identical synthetic inputs, changing one variable at a time. Do this in evaluation only.

Use the existing 15 plus reviewed held-out English, Hindi and Hinglish examples for fiction, nonfiction, personal notes, counterarguments, injection and long passages. Blind human reviewers to route. Predeclare acceptable bands, supported citations and useful feedback criteria. Repeat borderline items three times. Require the existing release thresholds, zero new unsupported claims or fabricated citations, no lower band pass rate or feedback acceptance per language and rubric, and no increased truncation. Report paired disagreements, sample sizes, uncertainty, p95 and cost including failures. Expand inconclusive slices before switching.

Enable no-thinking only for validated slices. Keep low reasoning in slices where it shows a repeatable quality improvement. Decide from known task metadata before dispatch. Do not route by language alone or call both models per production verdict. Roll back on regression. No automatic quality claim from cheaper token counts.

## What the results permit

Report offline contract checks, authorized provider checks and measured grading quality separately. Without live authorization, continue all offline tasks through B5 and record live gates as pending. Never present a fake pass as release readiness. The B6 scope remains deferred while core gates are unverified.

## Demo acceptance

Target immediate sample load under 1s locally, transcript under 8s and text verdict under 20s after confirmation on a warm service. Measure separately from OCR and speech playback. Report observed median and worst over five trials. Treat targets as unverified until measured. Block release for broken voice loop, failed isolation, unsupported quotes or lost verdicts. Disable any failing auxiliary feature and rerun core smoke tests.
