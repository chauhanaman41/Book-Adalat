# HTTP interface v1

All routes below except health use /api/v1. Same-origin cookie session. UTF-8 JSON unless marked multipart. Reject unknown fields. UUID identifiers, RFC3339 UTC dates. Use 201 for synchronous creation, 202 for queued work, 200 for reads and synchronous edits, 204 for deletion. Case writes return the latest snapshot except deletion. Creation of an appeal returns the child snapshot. No websocket dependency.

POST /session creates or resumes an anonymous session and returns {expires_at, csrf_token, capabilities}. Capabilities include modes, supported locales, sample availability, provider mode and enabled optional features. Validate Origin on bootstrap. Require X-CSRF-Token on subsequent writes. DELETE /session erases owned records and clears cookie. GET /health/live and /health/ready are unprefixed.

Use Idempotency-Key UUID for POST/PATCH except bootstrap. Cache scoped request digests for 24h including path, fields, version and file hash. Same key and body returns the original resource’s latest snapshot without repeating effects. Different body gives 409. Existing case writes require If-Match with quoted integer version. Return 428 if absent and 412 if stale. For an existing key, authenticate and verify ownership, then check the digest before comparing versions. Replay of a child creation resolves to that same child. A fresh key with a stale version gets 412 before phase validation. Media status can change in the background without a version change. Use Cache-Control no-store on private responses. GET is read-only.

## Everyday trial

After session bootstrap, POST /cases/quick with {} for a prepared challenge or {"note":"I learn best by watching videos."} for a personal thought. For a specific prepared card, pass starter_id and its matching court_locale from GET /api/v1/starters. Reject an unknown ID, mismatched locale or simultaneous note with 422. Omit starter_id for rotation. Optional court_locale defaults to en-IN, speech and scheduled default false. Reject blank supplied notes, limit to 1–1500 trimmed characters. Return 201 charge_review for prepared cases or 202 charging for a note requiring generation. Poll GET C until charge_review or failed. Use source starter or note. Notes use mode reflection, null page_locale, empty evidence and a private note field. Charge line_id and quote are null for reflection. PATCH C/charge accepts null line_id only here. No C/evidence in reflection.

POST C/answer with {"text":"I can test that by solving a new example."} and current version. Return 202 judging. Poll until decided or failed. This command atomically locks the displayed question and submits the typed answer as final. No further confirmation. A stale question gets 412. A second answer with a fresh key and current version while judging or decided gets 409. For spoken answers keep lock, defences and confirm to review recognition.

All snapshots include speech, scheduled, note (nullable) and verdict.rubric when decided. Use passage_v1 for source cases. For reflection_v1 return specificity instead of evidence, null missed_id and missed_quote, and a practical next experiment in next_read. No factual accuracy claim.

## Credit-sensitive commands

Speech is a playback preference only. No value triggers synthesis on creation, lock, answer, confirmation or verdict. Playback POST is explicit consent for the selected clip, even if speech defaults off. GET never enqueues paid work. Use the same CSRF, idempotency and revision checks for playback as other writes. Repeated POSTs join pending work or reuse an authorized hit. Role and content come from the server. An expired asset requires a new deliberate playback request with a fresh key.

Optional reaction_requested defaults false on answer and confirm. Require both operator enablement and request consent for Prism. When Prism is disabled or unaffordable, skip it and continue judging. A submitted audio file requests STT independently of playback. An uploaded photo requires explicit parse=true. Plain text bypasses Parse. Caption requests reuse existing results and skip same-language translation.

Expose capabilities for local practice and paid availability without revealing balances. On refusal before acceptance return 429 with code budget_exhausted or session_limit, no state change and no queued retry. Include reset time when known. For queued failures preserve approved input and surface the code on the affected resource. Unknown remote outcomes return reconciliation_pending and disable retry. Never replace a missing verdict with a zero or self-check. Prepared material and the standalone offline exercise remain usable. A paid limit must not block existing media or deletion.

## Commands

Use C = /cases/{id}. In the table a trailing ? denotes an optional field. Each phase transition or core edit increments version. Media, caption and reaction updates do not. A queued transition may already have finished by the first poll. For paid work use 200 for a synchronous hit on an existing resource, 201 for a created resource with no pending core work and 202 for queued work. Auxiliary writes return the case snapshot. GET C/media/{kind} alone returns audio.

Quick starter uses the selected court locale as page locale. Sample clones [the test fixture](../samples/trial.json) with its own locales unless a separately configured public sample is active. Only sample accepts demo=true, which requires DEMO_CLOCK_ENABLED and scheduled=true. Text and image submissions accept nonfiction or fiction. Require subject only for fiction. Reject mixed text and file payloads. A new appeal inherits mode, subject, court locale and preferences. Reused material keeps its source. A new passage supplies its own source and page locale. If an approved passage replaces the sample or starter text, set source to text and revoke public-cache eligibility. OCR corrections keep the photo source. All reader edits are private.

| Route | Input | Outcome |
|---|---|---|
| POST /cases/sample | {demo:boolean} | Clone sample to charge_review, fresh ID, round 0 |
| POST /cases/quick | {} or note and optional preferences | charge_review or charging as above |
| POST C/answer | {text,reaction_requested?} final typed defence | charge_review or awaiting_defence → judging → decided |
| POST /cases | multipart photo with parse=true or JSON {text}, plus optional mode (default nonfiction), page_locale and court_locale (default en-IN), subject for fiction | parsing → evidence_review or directly evidence_review |
| GET /cases | optional due=true, cursor, limit 1..50 | {items,next_cursor}, latest round per series, newest first, include next_due_at and is_due |
| GET C | none | Snapshot. Poll every 1s while pending, then 2–5s with jitter. Stop on action required or completion of requested media |
| POST C/evidence | {text} reviewed plain text | evidence_review or charge_review → charging → charge_review. Replace evidence and invalidate prior charge |
| PATCH C/charge | {question,line_id} | charge_review → charge_review. Derive quote server-side |
| POST C/lock | {} | charge_review → awaiting_defence. Freeze charge without synthesis |
| POST C/defences | multipart audio or JSON {text} | awaiting_defence or transcript_review → transcribing → transcript_review. Text skips STT |
| POST C/confirm | {text,reaction_requested?} final transcript | transcript_review → judging → decided. Queue Judge and only explicitly requested Prism independently |
| POST C/media/{kind} | {} for locked charge or decided verdict | 200 ready hit or 202 pending, no command version bump |
| GET C/media/{kind} | charge or verdict | Private audio/wav, 404 absent, 409 pending, 410 expired. Read only |
| POST C/captions | {kind,target_locale,romanize} | 202. Only locked charge or final verdict. Store display copy keyed by kind, locale and script |
| POST C/retry | {} | failed → resume_phase for retryable core step only |
| POST C/appeals | {} to reuse material, or new photo with parse=true or text with page_locale for passage cases | Latest decided case, rounds 0–2, anytime → child in same series. Reuse enters charging, new material follows creation |
| POST C/advance | {} | Latest decided demo round with future suggestion only. Advance this series to that instant |
| DELETE /series/{id} | none | Erase all rounds, assets and jobs for owned series |

## Recovery

A failed core job sets phase failed, records the error and exposes only valid recovery commands. Preserve the last approved evidence, charge and final defence as applicable. Resume phases are internal. Never let a client choose an arbitrary phase.

| Failure | Allowed recovery |
|---|---|
| Unreadable photo or expired upload | Submit reviewed text to C/evidence, or start a new image case. A partial result with usable text goes to evidence_review with a warning |
| Unsupported passage or insufficient_evidence during charging | Return to evidence_review with a warning. Submit revised text. A reflection never invents evidence |
| Empty or failed transcription | C/defences with typed text or a fresh recording. Review before confirmation |
| Unsent job or confirmed nonacceptance with attempts left | C/retry only after the cause clears and within the original attempt allowance. Resume parsing, charging, transcribing or judging as applicable |
| Unknown remote result | reconciliation_pending. No resend until reconciled. Preserve access to history and deletion |
| Exhausted attempts or nonrecoverable model output | No further sends for that operation. Expose a safe error and allow a new case |
| Optional service failure | Keep core phase and score. Record the affected resource error. No automatic repeat or new attempt allowance |

GET /cases returns summaries with id, series_id, round, phase, version, mode, source, next_due_at and is_due. A direct GET of a prior round remains available to the owner. Only the latest round advertises a due date and eligibility for another appeal. On child creation, advance the parent version and clear its due status in the same transaction. If the new round cannot be completed, history remains readable and a fresh series can start.

## Snapshot example after grading

Illustrative text case after explicit reaction and both playback requests. A demo sample would additionally permit advance when scheduled and eligible.

```json
{
  "id":"00000000-0000-4000-8000-000000000001",
  "series_id":"00000000-0000-4000-8000-000000000002",
  "round":0,"version":8,"phase":"decided","mode":"nonfiction","subject":null,
  "speech":true,"scheduled":true,"note":null,
  "source":"text","demo":false,"page_locale":"en-IN","court_locale":"en-IN",
  "evidence":[{"id":"L1","text":"The group recalled more words after a walk."},{"id":"L2","text":"Only six people took part."}],
  "charge":{"line_id":"L1","quote":"The group recalled more words after a walk.","question":"Does this prove that walking improves recall for everyone?"},
  "transcript":"They improved, but that only describes this group.",
  "reaction":"addressed","warnings":[],"auxiliary_errors":{},
  "verdict":{"rubric":"passage_v1","relevance":4,"evidence":2,"reasoning":2,"total":8,"strength":"You limited the claim to this group.","missed_id":"L2","missed_quote":"Only six people took part.","feedback":"Mention the sample size.","next_read":"Look for a larger comparison group."},
  "media":{"charge":"ready","verdict":"pending"},"captions":[],
  "next_due_at":"2026-12-26T12:00:00Z","is_due":false,"error":null,"allowed_actions":["appeals"]
}
```

Before completion use null for missing values and empty arrays for lists. Media states absent, pending, ready, unavailable, expired. Caption entries contain kind, target_locale, romanize, status and text. Reaction nullable or addressed/uncertain. Server computes allowed_actions for case workflow commands, excluding reads, auxiliary requests and deletion. Use route suffixes such as answer, confirm, retry and appeals. Warnings are stable code strings. Key auxiliary_errors by media kind, caption variant or reaction, using the same error object as core failures. Use sample, starter, note, photo or text as source. Standard and sample creation accept speech (default false) and scheduled (default false). Retain only the confirmed transcript after edit. One page 40–8000 characters, question 10–350, subject 1–80, defence 1–1500 after trimming. Launch locales en-IN and hi-IN.

Errors use {error:{code,message,retryable,request_id,retry_after_seconds}}. Set snapshot.error to the inner object on core failure and null otherwise. Extend the error object with optional reset_at in UTC for known quota resets. Use 401 session expired, 403 CSRF, 404 missing or foreign, 409 invalid transition/duplicate appeal/key conflict, 413 too large, 415 unsupported media, 422 invalid content, 429 local quota, 503 provider unavailable. Map exhausted credits to credits_unavailable, invalid scan to unreadable_page and model contract failure to invalid_output. Never expose provider bodies. Offer manual text after failed OCR or STT via evidence or defences respectively when allowed_actions permits. A failed STT request can accept a typed replacement without a new paid transcription.
