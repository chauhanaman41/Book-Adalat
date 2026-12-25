# Runtime and persistence

Run one FastAPI process on one host with a persistent local disk. A lifespan task claims SQLite jobs, dispatching blocking SDK calls through a bounded thread pool. No separate broker, cron service or in-memory source of truth. Use one DB session per unit of work, WAL, foreign keys on each connection, busy timeout 5s and short writes. Migrate before starting. Revisit Postgres and external workers before adding replicas.

## Modules under src/book_adalat

| Path | Owns |
|---|---|
| main.py, config.py | App factory, dependency wiring, environment checks and shutdown |
| api/ | sessions.py, cases.py, media.py, schemas.py, errors.py. Validate owner and payload before services |
| domain/ | entities.py, transitions.py, rubric.py, evidence.py, appeals.py. Pure functions and clock interface |
| services/ | trials.py, grading.py, housekeeping.py and ports.py. Coordinate commands and transactions |
| providers/sarvam/ | client.py plus parse.py, chat.py, speech.py, decisions.py, language.py. Map provider failures into typed errors |
| providers/fake/ | Same ports with deterministic fixture responses and injectable failures |
| storage/ | models.py, repositories.py, database.py, private_files.py. Only generated file names |
| worker/ | runner.py, handlers.py, limits.py. Poll due jobs, enforce budget and retries |

Ports return domain values. Parse.submit → external ID, Parse.poll → status, Parse.read → text, Prosecutor.charge → Charge, Speech.listen → Transcript, Speech.speak → WAV, Reaction.check → provisional enum, Judge.grade → Assessment, Language.translate/romanize → locale or text.

## Migration 0001

Use random UUIDs, UTC timestamps, created_at on all rows and updated_at on mutable rows. Cascade owner deletion through series and cases. Index parent keys and scheduled work. JSON columns require strict versioned Pydantic validation on read and write.

| Table | Important columns and constraints |
|---|---|
| sessions | id, token_digest unique, csrf_digest, expires_at |
| series | id, owner_id, mode, subject nullable, scheduled boolean, speech boolean, initial_verdict_at, next_due_at, demo boolean, demo_offset_seconds default 0 |
| cases | id, series_id, round 0..3, unique(series_id,round), version, phase, source, starter_id nullable, note nullable, page_locale nullable, court_locale, evidence_json, charge_json, transcript, transcript_source, reaction_requested, reaction, warnings_json, error_code, resume_phase, input_revision |
| verdicts | case_id primary key, assessment_json, total check 0..10, missed_id nullable, model, rubric_version, prompt_version, graded_at |
| blobs | id, scope, generated private_path unique, mime, expires_at. Shared only inside the permitted cache scope |
| assets | case_id, kind, revision, blob_id nullable, status, error_code, unique(case_id,kind,revision). Revoke links before removing unused blobs |
| captions | case_id, kind, revision, target_locale, romanize, status, text nullable, error_code. Unique on first five fields |
| jobs | id, case_id, kind, variant, revision, operation_id, state, run_after, lease_token, lease_until, provider_job_id, deadline, error_code, unique(case_id,kind,variant,revision). Use a non-null variant for caption locale/script, playback generation after expiry or default. Index state/run_after |
| requests | owner_id, key, request_digest, target_case_id nullable for creation, result_case_id, status, result_version, expires_at. Primary key owner_id/key. Cascade case deletion |
| generation_cache | unique(scope,feature,digest), state, job_id nullable after publication, revision, blob_id or validated question, expires_at. Separate public and private namespaces |
| attempts | unique(operation_id,attempt_number), job_id nullable, dispatch_state, external_id, rate_version, reserved_nano_inr, settled_nano_inr, units, settled_at. Retain unresolved accounting without content on deletion |
| budgets | unique(scope,window), reserved_nano_inr, spent_nano_inr, calls. UTC daily and session lifetime windows |
| usage | UTC day, provider, feature, model, rate_version, calls, hits, units and cost totals. Anonymous aggregates only |

Apply [credit policy](CREDIT_POLICY.md) before dispatch. Cache ownership and budget reservations must be atomic. Deletion erases private cache and attempt associations without resetting daily counters.

## Atomicity and failure semantics

1. Validate session, permissions and input. Inside one write transaction check request key before version, conditionally change phase and increment version, check for an authorized cache result, reserve admissible misses, enqueue needed jobs and store request result. A refusal rolls back all changes. On collision read winner. Never keep a transaction open over HTTP.
2. Claim one due row by conditional update with a random lease token. Lease 90s with heartbeat every 20s. Recover expired leases on startup and during polling. Only reclaim unsent work or safe reads. Reconcile dispatched writes before resuming. Stop accepting jobs during shutdown. Never sleep through a Parse poll inside a worker. Store ID then reschedule same row.
3. Commit output only if token, expected phase and relevant input revision still match. Update job and case atomically. Media and reaction use immutable charge or verdict revision, independent of phase changes. They never bump the command version. Discard stale output and clean orphan files. A late reaction cannot overwrite a verdict.
4. Unique verdict insert and next due date share one transaction. No synthesis on commit. Recover Parse by external ID. Quarantine ambiguous paid sends until reconciliation, including after a crash.
5. On core job failure follow the [recovery table](API.md#recovery). Resume only the failed step on the existing job. A lease change, new request key or manual retry never resets operation_id, attempt count or input revision. Allocate a new revision for genuinely changed input. Auxiliary failures set unavailable on their own resource.

For idempotent replay check both the target owner and returned resource owner. Keep command version separate from immutable input revisions. Bump the command version when a phase, approved input, demo date or child relationship changes. Derive cache links and job uniqueness from the relevant immutable revision. For each translated and romanized caption, track the two operations separately. Retain a successful translation if romanization fails. Expired media can start a new generation only on fresh playback intent. Reuse the scoped blob through separate case links. A public generation can outlive an owner only after validation and removal of owner references.

## Everyday cases

Choose an unseen eligible samples/quick.json ID per owner and locale in the creation transaction. Use round-zero starter history for rotation. Cycle least recently served after exhaustion. A language with one eligible card repeats it. Derive quote from the numbered passage using the supplied line_id. The check field belongs exclusively to offline practice. Never send it to the models or return it in API snapshots. A note instead goes to Prosecutor as unverified reader text. Distinguish reflection_v1 and passage_v1 with a strict tagged union in storage.

Both answer and confirm use one grading service. Direct answer freezes the displayed revision, records final text and schedules judging atomically. Only an explicit playback command can create a synthesis job. Persist incomplete cases so readers can resume with GET C. Disable rotation on idempotent replay.

## Appeals

Allow immediate appeals regardless of due status. For {} copy frozen evidence or note, then ask a fresh question targeting the prior gap. Never supply the previous answer to the Judge. For a new passage require current support and reuse no old citations. Only the latest decided round may create a child. Keep one open round per series. After round 3 allow a fresh series via the ordinary creation routes.

When scheduled, anchor suggestions to first verdict + [1,3,7] days indexed by completed round. Clear next_due_at while a child is open, after round 3, or when scheduling is off. Compute due on read. Preserve owner, preferences, mode and subject. No cross-series memory.

Each demo series can advance only its own offset to a future due instant. Apply only to demo scheduling and demo verdict timestamps. Do not promise access past session expiry. Real TTLs, leases, limits and non-demo series always use real UTC.
