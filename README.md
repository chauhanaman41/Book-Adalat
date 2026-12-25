# Book Adalat

Put one idea on trial. Start with a short passage we supply, a thought you remember, or a page from your book. Answer one challenge in your own words. Leave with one thing to try next.

**Try it now** with Python from this folder. No account, microphone, API key or book required.

```powershell
python scripts/practice.py
python scripts/practice.py --language hi
```

The offline exercise offers a worked answer for self-review. For the full Reading Room, install uv and Node 22+ (including npm), plus FFmpeg for recordings. From the project root run:

```sh
uv run --frozen --python 3.12 python scripts/start_local.py
```

Open [the local Reading Room](http://127.0.0.1:8000/app). The launcher preserves an existing .env, checks local settings without provider requests, migrates SQLite and builds the frontend. Use --check for diagnostics alone or --skip-build to reuse web/dist.

New installations use simulated practice. Live use requires explicit PROVIDER_MODE=live, SARVAM_API_KEY and positive DAILY_BUDGET_INR and SESSION_BUDGET_INR. Restart after changes. Hindi voice defaults use [Sarvam’s documented personas](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices). Verify locale-specific voices before enabling playback and review the price table before changing its expiry. Never commit .env.

The original [brief](Book%20Adalat%20project%20brief%20and%20build%20plan.md) is preserved. Run `python scripts/check_plan.py` to check the handoff.

## Start here

For the current state see the [delivery log](docs/STATUS.md). The original brief records the initial idea. The current plan allows immediate appeals, optional playback and text-only use. The remaining sections describe intended behavior.

When implementation is requested, follow [AGENTS.md](AGENTS.md) and [the backlog](docs/BUILD.md) for scope and order. The HTTP contract defines public behavior, architecture defines persistence, credit policy controls every paid dispatch, and quality gates govern release. Provider documentation controls wire details. Examples, projected spending and hackathon dates do not authorize live calls or publication.

| Question | Reference |
|---|---|
| How much could a trial cost? | [Projected costs](docs/COSTS.md) and [credit controls](docs/CREDIT_POLICY.md) |
| How does a casual session work? | [Product flow](docs/PRODUCT.md) and [starter passages](samples/quick.json) |
| What owns each operation and what survives restarts? | [Architecture and storage](docs/ARCHITECTURE.md) |
| What will a future client call? | [HTTP contract](docs/API.md) |
| Which Sarvam products, parameters and fallbacks? | [Integration guide](docs/SARVAM.md) |
| How does the court assess the reader? | [Role instructions](prompts/README.md) and [sample](samples/trial.json) |
| What has to pass? | [Test and evaluation plan](docs/QUALITY.md) |
| How do we deploy, protect data and demo? | [Runbook](docs/OPERATIONS.md) |

## Build

One service coordinates Clerk, Prosecutor and Judge. Readers can amend evidence and charges. A local MCP interface is optional after the voice loop passes.

## Think

On request, Prism supplies a provisional reaction. Only the Judge grades the defence. Stored misses guide later questions. No training occurs.

## Act

Readers can revisit the same material anytime or opt into three suggested review dates. Any reader experiment is exploratory. Report measured results separately from plans and label simulations.
