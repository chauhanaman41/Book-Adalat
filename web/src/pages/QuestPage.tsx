import { useEffect, useState, type ReactNode } from "react";
import { GITHUB_URL, type AppRoute } from "../components/NavBar.tsx";
import {
  QuestEnvShot,
  QuestGithubShot,
  QuestInstallShot,
  QuestInvitationArt,
  QuestLaunchShot,
  QuestThresholdArt,
  QuestToolsShot,
} from "../components/QuestIllustrations.tsx";

interface QuestPageProps {
  onNavigate: (to: AppRoute) => void;
}

interface QuestStep {
  id: string;
  chapter: string;
  roman: string;
  title: string;
  story: string;
  action: string;
  tip?: string;
  winCmd?: string;
  macCmd?: string;
  linuxCmd?: string;
  cmdLabel?: string;
  art: ReactNode;
}

const QUEST_STEPS: QuestStep[] = [
  {
    id: "prologue",
    chapter: "Prologue",
    roman: "I",
    title: "Your Letter of Invitation",
    story:
      "Every great reading hall begins with a single lantern. This short quest walks you through setting up Book Adalat right on your own laptop — calmly, one tiny step at a time.",
    action:
      "No coding background needed. You can copy each line with one click, tick off every chapter as you go, and unlock your own Local Reading Room at the end.",
    tip: "Takes about five quiet minutes. Keep this page open while you follow along.",
    art: <QuestInvitationArt />,
  },
  {
    id: "gather",
    chapter: "Chapter One",
    roman: "II",
    title: "Gather the Tome from GitHub",
    story:
      "Before lighting the reading lamp, you need your own copy of the Book Adalat shelf. It rests safely inside the project’s public GitHub hall.",
    action:
      "Visit the GitHub link, click the green Code button (shown on the right), and copy the folder onto your computer — or run this one line in your Terminal:",
    winCmd: "git clone https://github.com/chauhanaman41/Book-Adalat.git\ncd Book-Adalat",
    macCmd: "git clone https://github.com/chauhanaman41/Book-Adalat.git\ncd Book-Adalat",
    cmdLabel: "Copy this command",
    tip: "Prefer no Terminal yet? Click Code → Download ZIP on GitHub, unzip it, then open a terminal inside the folder containing pyproject.toml.",
    art: <QuestGithubShot />,
  },
  {
    id: "tools",
    chapter: "Chapter Two",
    roman: "III",
    title: "Check Your Workshop Tools",
    story:
      "Every quiet workshop relies on a few trusted helpers: a Python runner to think with you, Node to display the pages, and FFmpeg to listen neatly to voice notes.",
    action:
      "Open PowerShell (on Windows) or Terminal (on Mac/Linux) and run these quick installs if any tool is missing:",
    winCmd: "winget install astral-sh.uv\nwinget install OpenJS.NodeJS.LTS\nwinget install Gyan.FFmpeg",
    macCmd: "brew install uv node ffmpeg",
    linuxCmd: "uv --version && node --version && npm --version && ffmpeg -version && ffprobe -version",
    cmdLabel: "Install missing helpers",
    tip: "Linux: install missing tools with your package manager. Use Node 22+ and reopen your terminal after installing.",
    art: <QuestToolsShot />,
  },
  {
    id: "awaken",
    chapter: "Chapter Three",
    roman: "IV",
    title: "Awaken the Private Notebook",
    story:
      "Now step inside the Book-Adalat folder and prepare your own quiet desk. This creates a clean local notebook where your reading rounds stay private to your computer.",
    action: "Paste these two lines inside the Book-Adalat folder to install everything safely:",
    winCmd: "uv sync --frozen --python 3.12\nuv run --frozen alembic upgrade head",
    macCmd: "uv sync --frozen --python 3.12\nuv run --frozen alembic upgrade head",
    cmdLabel: "Prepare your local desk",
    tip: "You should see your notebook upgrade cleanly without any red error lines.",
    art: <QuestInstallShot />,
  },
  {
    id: "scroll",
    chapter: "Chapter Four",
    roman: "V",
    title: "Inscribe Your Secret Scroll",
    story:
      "Practice works without a key. This opens your private .env and preserves existing settings. For free practice, leave the defaults unchanged.",
    action:
      "For live mode, paste your key after SARVAM_API_KEY= in .env. Set PROVIDER_MODE=live and enter positive rupee caps for DAILY_BUDGET_INR and SESSION_BUDGET_INR. Save, then start or restart the local server.",
    winCmd: "if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }\nnotepad .env",
    macCmd: "test -e .env || cp -n .env.example .env\nopen -e .env",
    linuxCmd: "test -e .env || cp -n .env.example .env\nnano .env",
    cmdLabel: "Create and open your private .env",
    tip: "Never share .env. For captions set CAPTIONS_ENABLED=true. Keep both Hindi speaker IDs from the template for playback.",
    art: <QuestEnvShot />,
  },
  {
    id: "lantern",
    chapter: "Chapter Five",
    roman: "VI",
    title: "Build the Pages & Light the Lantern",
    story:
      "One final spark brings the whole hall to life. Build the reading pages once, then light the local server so everything runs right inside your browser.",
    action: "Run these commands from the Book-Adalat folder:",
    winCmd:
      "uv run --frozen python scripts/start_local.py",
    macCmd:
      "uv run --frozen python scripts/start_local.py",
    cmdLabel: "Build & start your local server",
    tip: "Keep that window open while you read. Press Ctrl + C anytime to turn the lamp off.",
    art: <QuestLaunchShot />,
  },
  {
    id: "threshold",
    chapter: "Epilogue",
    roman: "VII",
    title: "The Doors Are Open",
    story:
      "Well done, reader. Your private reading hall is ready to welcome articles, stories, book photos, voice thoughts, and personal notes in English and Hindi.",
    action:
      "Wait for the server to start. Open http://127.0.0.1:8000/app on this computer. Check the mode, choose a book trial and lock the question. Listen or type your defence.",
    art: <QuestThresholdArt />,
  },
];

const STORAGE_KEY = "book_adalat_quest_done_v1";

export function QuestPage({ onNavigate }: QuestPageProps) {
  const [stepIdx, setStepIdx] = useState(0);
  const [os, setOs] = useState<"win" | "mac" | "linux">(() => /Mac/.test(navigator.platform) ? "mac" : /Linux/.test(navigator.platform) ? "linux" : "win");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [completed, setCompleted] = useState<number[]>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) return parsed.filter((n) => typeof n === "number");
      }
    } catch {
      // Ignore storage restrictions.
    }
    return [];
  });

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(completed));
    } catch {
      // Ignore storage restrictions.
    }
  }, [completed]);

  // Keyboard navigation for effortless one-step-at-a-time exploration.
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.target instanceof HTMLInputElement || ev.target instanceof HTMLTextAreaElement) return;
      if (ev.key === "ArrowDown" || ev.key === "PageDown") {
        ev.preventDefault();
        setStepIdx((i) => Math.min(QUEST_STEPS.length - 1, i + 1));
      } else if (ev.key === "ArrowUp" || ev.key === "PageUp") {
        ev.preventDefault();
        setStepIdx((i) => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Gentle scroll-wheel stepping with cooldown so exactly one chapter occupies the viewport.
  useEffect(() => {
    let locked = false;
    const onWheel = (ev: WheelEvent) => {
      if (Math.abs(ev.deltaY) < 28 || locked) return;
      locked = true;
      if (ev.deltaY > 0) {
        setStepIdx((i) => Math.min(QUEST_STEPS.length - 1, i + 1));
      } else {
        setStepIdx((i) => Math.max(0, i - 1));
      }
      window.setTimeout(() => {
        locked = false;
      }, 520);
    };
    window.addEventListener("wheel", onWheel, { passive: true });
    return () => window.removeEventListener("wheel", onWheel);
  }, []);

  const step = QUEST_STEPS[stepIdx];
  const isLast = stepIdx === QUEST_STEPS.length - 1;
  const setupStepsCount = QUEST_STEPS.length - 1;
  const doneCount = completed.filter((i) => i < setupStepsCount).length;
  const allSetupDone = doneCount >= setupStepsCount;
  const progressPct = (stepIdx / (QUEST_STEPS.length - 1)) * 100;

  function toggleDone(idx: number) {
    setCompleted((prev) =>
      prev.includes(idx) ? prev.filter((item) => item !== idx) : [...prev, idx],
    );
  }

  function markAllComplete() {
    setCompleted([0, 1, 2, 3, 4, 5]);
  }

  async function copyCommand(text: string, key: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      // Clipboard fallback ignored silently.
    }
  }

  const commandText = os === "win" ? step.winCmd : os === "linux" ? step.linuxCmd ?? step.macCmd : step.macCmd;

  return (
    <main className="quest-stage" aria-label="Setup quest walkthrough">
      {/* Subtle floating chapter indicator */}
      <div className="quest-top-meta">
        <span>
          {step.chapter} · Step {stepIdx + 1} of {QUEST_STEPS.length}
        </span>
        <div className="wb-row" style={{ gap: 8 }}>
          <span className="quest-os-switch" role="tablist" aria-label="Operating system">
            <button
              type="button"
              className={os === "win" ? "active" : ""}
              onClick={() => setOs("win")}
            >
              Windows
            </button>
            <button
              type="button"
              className={os === "mac" ? "active" : ""}
              onClick={() => setOs("mac")}
            >
              Mac
            </button>
            <button type="button" className={os === "linux" ? "active" : ""} onClick={() => setOs("linux")}>
              Linux
            </button>
          </span>
          <span className="wb-phase-pill neutral">
            {doneCount}/{setupStepsCount} completed
          </span>
        </div>
      </div>

      {/* Strictly ONE step on screen with the SLIDING PROGRESS POLE in the middle */}
      <div className="quest-frame" key={step.id}>
        <section className="quest-left">
          <div className="eyebrow">{step.chapter}</div>
          <h1 className="display-serif quest-title">{step.title}</h1>
          <p className="quest-story">{step.story}</p>
          <p className="quest-action">{step.action}</p>

          {step.id === "gather" && (
            <div style={{ marginBottom: 14 }}>
              <a
                className="btn-pill btn-ghost btn-sm"
                href={GITHUB_URL}
                target="_blank"
                rel="noopener noreferrer"
              >
                Open GitHub repository ↗
              </a>
            </div>
          )}

          {commandText && (
            <div className="quest-cmd-card">
              <div className="quest-cmd-head">
                <span>{step.cmdLabel || "Copy command"}</span>
                <button
                  type="button"
                  className="quest-copy-btn"
                  onClick={() => void copyCommand(commandText, step.id)}
                >
                  {copiedKey === step.id ? "Copied ✓" : "Copy"}
                </button>
              </div>
              <pre>
                <code>{commandText}</code>
              </pre>
            </div>
          )}

          {step.id==="scroll" && <p><a href="https://docs.sarvam.ai/api/getting-started/quickstart" target="_blank" rel="noopener noreferrer">Create your own key via Sarvam’s quickstart ↗</a> · Live use can spend your credits.</p>}
          {step.tip && <div className="quest-tip">{step.tip}</div>}

          {!isLast ? (
            <div className="wb-row" style={{ marginTop: 18 }}>
              <button
                type="button"
                className={`btn-pill ${completed.includes(stepIdx) ? "btn-crimson" : "btn-ghost"} btn-sm`}
                onClick={() => toggleDone(stepIdx)}
              >
                {completed.includes(stepIdx) ? "Completed ✓" : "Mark this chapter done"}
              </button>
              <button
                type="button"
                className="btn-pill btn-dark btn-sm"
                onClick={() => {
                  if (!completed.includes(stepIdx)) toggleDone(stepIdx);
                  setStepIdx((i) => Math.min(QUEST_STEPS.length - 1, i + 1));
                }}
              >
                Next chapter →
              </button>
            </div>
          ) : (
            <div className="quest-finale-actions">
              <button
                type="button"
                className="btn-pill btn-ghost"
                onClick={() => onNavigate("/")}
              >
                ← Back to main page
              </button>
              {allSetupDone ? (
                <>
                  <button
                    type="button"
                    className="btn-pill btn-crimson"
                    onClick={() => onNavigate("/app")}
                  >
                    Try the free demo →
                  </button>
                  <a
                    className="btn-pill btn-dark"
                    href="http://127.0.0.1:8000/app"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Open local Sarvam court (127.0.0.1:8000) ↗
                  </a>
                </>
              ) : (
                <button
                  type="button"
                  className="btn-pill btn-dark"
                  onClick={() => markAllComplete()}
                >
                  I’ve completed the steps — unlock Localhost →
                </button>
              )}
            </div>
          )}
        </section>

        {/* CENTER VERTICAL SLIDING PROGRESS POLE */}
        <div className="quest-center-pole" aria-label="Quest progress">
          <div className="pole-rail">
            <div className="pole-fill" style={{ height: `${progressPct}%` }} />
            <div className="pole-knob" style={{ top: `${progressPct}%` }}>
              <span>{step.roman}</span>
            </div>
            {QUEST_STEPS.map((s, idx) => {
              const pct = (idx / (QUEST_STEPS.length - 1)) * 100;
              const isDone = completed.includes(idx);
              return (
                <button
                  key={s.id}
                  type="button"
                  title={`${s.chapter}: ${s.title}`}
                  aria-label={`Jump to ${s.chapter}: ${s.title}`}
                  className={`pole-stop ${stepIdx === idx ? "active" : ""} ${isDone ? "done" : ""}`}
                  style={{ top: `${pct}%` }}
                  onClick={() => setStepIdx(idx)}
                />
              );
            })}
          </div>
        </div>

        <section className="quest-right">{step.art}</section>
      </div>

      {/* Calm bottom controls */}
      <div className="quest-bottom-bar">
        <button
          type="button"
          className="btn-pill btn-ghost btn-sm"
          disabled={stepIdx === 0}
          onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
        >
          ← Previous
        </button>
        <span className="quest-scroll-hint">
          {isLast ? "Quest complete — choose where to go above" : "Scroll down or press ↓ for the next chapter"}
        </span>
        <button
          type="button"
          className="btn-pill btn-ghost btn-sm"
          disabled={isLast}
          onClick={() => setStepIdx((i) => Math.min(QUEST_STEPS.length - 1, i + 1))}
        >
          Next →
        </button>
      </div>
    </main>
  );
}
