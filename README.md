# Book Adalat

**Would you follow a rabbit with a pocket watch?** The Prosecutor calls Alice reckless. You have one paragraph to defend her. Find a detail, make your case in English, Hindi or Hinglish, then turn the page to see what she does next.

[Try the free courtroom](https://book-adalat.chauhanaman41.workers.dev/app) · [Watch the short walkthrough](docs/images/trial.mp4) · [Set up Sarvam AI](https://book-adalat.chauhanaman41.workers.dev/quest) · [Reader’s guide](https://book-adalat.chauhanaman41.workers.dev/docs)

![Book Adalat home with a page from the first case](docs/images/home.png)

## A chapter at a time

Start with [Alice’s Adventures in Wonderland](https://www.gutenberg.org/ebooks/11) by Lewis Carroll or [The Wonderful Wizard of Oz](https://www.gutenberg.org/ebooks/55) by L. Frank Baum. Each has three trials, short quotations from Project Gutenberg, original English and Hindi retellings, and links to full chapters. Bookmarks stay in your browser.

![The Clerk reads the scene and the Prosecutor asks a question beside the defence box](docs/images/court.png)

**Free browser demo** · No account or key. Listen with available browser voices, request a clue, type a defence and compare it with a prepared argument. There is no AI grading here. Your answer stays on the page.

**Local Sarvam court** · Bring your own passage or photograph. Sarvam Vision reads the page, 105B Conversations prepares a challenge, Bulbul voices the court on demand and Saaras transcribes your spoken answer. Review the words before submitting. The 105B Judge assesses relevance, evidence and reasoning against the passage. You can type throughout.

![A guided self-check links the reader to the next chapter](docs/images/defence.png)

## Run the full Reading Room

Follow the [illustrated setup guide](https://book-adalat.chauhanaman41.workers.dev/quest) or install uv, Node.js 22+ with npm, and FFmpeg with ffprobe. From the repository root run

```sh
uv sync --frozen --python 3.12
uv run --frozen python scripts/start_local.py
```

The launcher creates a missing `.env` from [.env.example](.env.example), installs the locked web dependencies, builds the site and migrates SQLite. Open [your local court](http://127.0.0.1:8000/app). A fresh install uses simulated practice. Leave the terminal running and use Ctrl+C to stop it.

### Enable live feedback on your computer

1. Create a key via [Sarvam’s quickstart](https://docs.sarvam.ai/api/getting-started/quickstart). Keep it in the local root `.env` only. Never enter it into the hosted site or commit it.
2. Set `SARVAM_API_KEY`, `PROVIDER_MODE=live` and positive rupee amounts for both `DAILY_BUDGET_INR` and `SESSION_BUDGET_INR`. Live features send relevant content to Sarvam and may spend credits. Use material you have permission to share.
3. Run `uv run --frozen python scripts/start_local.py --check` to inspect configuration without calling Sarvam. Restart the launcher. Check the mode in the Reading Room, choose a scene, lock the charge and tap Listen or type your defence.
4. If spending is paused, check both budgets and the pricing expiry. Verify current rates before updating an expired rate card. For free local practice set `PROVIDER_MODE=fake` and restart.

## Verify offline

```sh
uv run --frozen python scripts/check_plan.py
uv run --frozen pytest -m "not live"
```

After building the web app, with Playwright and Chromium installed, run `node web/tests/public-demo.cjs` and `node web/tests/reading-room.cjs`. The first verifies the hosted experience without a backend. The second starts a temporary loopback server with a fake provider.

[API guide](docs/API.md) · [OpenAPI schema](docs/openapi.json) · [Project home](https://book-adalat.chauhanaman41.workers.dev/)

Cloudflare serves only the built static site in `web/dist`. The Python service, personal key and database stay on the reader’s machine.
