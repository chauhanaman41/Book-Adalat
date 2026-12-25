import { useEffect, useRef, useState } from "react";
import { api, ApiClientError, type Capabilities, type CaseSnapshot, type StarterPreview } from "./api.ts";
import {
  CrescentMoonSvg,
  InkwellSvg,
  LogoMark,
  MarginArrow,
  PendantLampSvg,
  TeacupSvg,
} from "./components/Icons.tsx";
import { GITHUB_URL, NavBar, type AppRoute } from "./components/NavBar.tsx";
import { Workbench, type WorkbenchTab } from "./components/Workbench.tsx";
import { localRoom, chapters, books } from "./books.ts";
import { FALLBACK_STARTERS } from "./data/starters.ts";
import { DocsPage } from "./pages/DocsPage.tsx";
import { QuestPage } from "./pages/QuestPage.tsx";
import { ReadingRoomPage } from "./pages/ReadingRoomPage.tsx";

const HERO_PROSE_LEAD =
  "A rabbit runs past Alice, worrying aloud about the time. She barely notices the talking. ";
const HERO_PROSE_PINNED = "Then it pulls a watch from its waistcoat.";

const TOAST_ITEMS = [
  { initial: "R", title: "Exhibit A · The watch", sub: "The watch changed everything" },
  { initial: "Q", title: "The Prosecutor calls Alice", sub: "Reckless or curious?" },
  { initial: "F", title: "The Judge is listening", sub: "Your turn to defend her" },
];

const MARQUEE_ITEMS = [
  "nonfiction",
  "essays",
  "fiction",
  "book clubs",
  "study notes",
  "English & हिन्दी",
  "Hinglish",
];

const STUDIO_STEPS = [
  {
    num: "01",
    title: "Read one quiet page.",
    desc: "Bring a short article, a story excerpt, a book photo, or one personal thought. We tidy the sentences so nothing distracts you.",
    tab: "passage" as WorkbenchTab,
  },
  {
    num: "02",
    title: "Face one fair question.",
    desc: "No long quizzes. Just one thoughtful question tied to a specific line — and you can edit it before you answer.",
    tab: "question" as WorkbenchTab,
  },
  {
    num: "03",
    title: "Answer in your own voice.",
    desc: "Speak naturally for under 30 seconds or type quietly in English, Hindi, or Hinglish. Review your words before submitting.",
    tab: "answer" as WorkbenchTab,
  },
  {
    num: "04",
    title: "See what you missed.",
    desc: "Get calm, clear feedback out of 10 with the exact sentence to double-check and a simple idea to try next time.",
    tab: "feedback" as WorkbenchTab,
  },
];

const SHELF_BOOKS = [
  {
    id: "reader",
    vol: "VOLUME I",
    roman: "I",
    title: "Clean Reading",
    spine: "Clean Reading",
    color: "#7D202A",
    height: 232,
    desc: "Messy pasted text, extra headings, and stray symbols are tidied into numbered lines across English and Hindi before any question is written.",
    tag: "Calm layout",
  },
  {
    id: "questioner",
    vol: "VOLUME II",
    roman: "II",
    title: "One Fair Question",
    spine: "One Question",
    color: "#2F4F3E",
    height: 256,
    desc: "Instead of overwhelming you with twenty flashcards, you get one thoughtful question grounded right in what you read or wrote.",
    tag: "No trick questions",
  },
  {
    id: "feedback",
    vol: "VOLUME III",
    roman: "III",
    title: "Clear Feedback",
    spine: "Feedback",
    color: "#2D5858",
    height: 242,
    desc: "See what you got right, which detail slipped past, and a simple next step — never a vague score with no explanation.",
    tag: "Plain-English notes",
  },
  {
    id: "voice",
    vol: "VOLUME IV",
    roman: "IV",
    title: "Voice & Listening",
    spine: "Voice Notes",
    color: "#283850",
    height: 264,
    desc: "Answer aloud in under 30 seconds, edit any misheard words before grading, and tap Listen only when you want to hear audio.",
    tag: "Speak or type",
  },
  {
    id: "topic",
    vol: "VOLUME V",
    roman: "V",
    title: "Topic Check",
    spine: "Topic Check",
    color: "#9A4638",
    height: 224,
    desc: "Want a quick hint on whether your answer stayed on topic? Turn it on when you want it — otherwise it stays out of the way.",
    tag: "Always optional",
  },
  {
    id: "revisit",
    vol: "VOLUME VI",
    roman: "VI",
    title: "Second Look",
    spine: "Second Look",
    color: "#8B6D3F",
    height: 250,
    desc: "Revisit the same idea a day, three days, and a week later with a fresh question so good ideas actually stick.",
    tag: "Gentle reminders",
  },
  {
    id: "languages",
    vol: "VOLUME VII",
    roman: "VII",
    title: "Indian Languages",
    spine: "Languages",
    color: "#3A332E",
    height: 236,
    desc: "Read and reply comfortably in English, Hindi, or mixed Hinglish — and switch feedback captions whenever you like.",
    tag: "English · हिन्दी · Hinglish",
  },
  {
    id: "privacy",
    vol: "VOLUME VIII",
    roman: "VIII",
    title: "Private by Default",
    spine: "Privacy",
    color: "#52444D",
    height: 258,
    desc: "No public profile and no social feed. Camera details are stripped from photos, uploads are erased after reading, and you can delete any note anytime.",
    tag: "Your words stay yours",
  },
];

const FAQS = [
  {
    q: "Do I need an account or signup to try it?",
    a: "The hosted trials are free and need no sign-in. The local AI court requires your own Sarvam API account and credits.",
  },
  {
    q: "What if I don’t want to use my microphone?",
    a: "You never have to speak. Every single question can be answered by typing quietly — voice recording is completely optional.",
  },
  {
    q: "Can I use Hindi or Hinglish?",
    a: "Yes. Switch the demo between English and Hindi, or answer in Hinglish. Optional translated captions are available with Sarvam in the local app.",
  },
  {
    q: "Can I test a story or a personal thought?",
    a: "With the local app, stories ask fair questions about characters using only the scene you pasted. Personal notes skip fact-checking and suggest a simple real-world test instead.",
  },
  {
    q: "What happens to photos and voice recordings I upload?",
    a: "The public demo has no file uploads. In local mode, requested AI features send your page, voice or answer to Sarvam. Use material you have permission to share.",
  },
  {
    q: "Will audio ever start playing on its own?",
    a: "Never. Audio is only prepared and played when you deliberately click Listen.",
  },
];

function parseRoute(pathname: string): AppRoute {
  if (pathname === "/quest" || pathname.startsWith("/quest/")) return "/quest";
  if (pathname === "/app" || pathname.startsWith("/app/")) return "/app";
  if (pathname === "/docs" || pathname.startsWith("/docs/")) return "/docs";
  return "/";
}

function WalkthroughPreview({ step, onTryLive }: { step: number; onTryLive: () => void }) {
  return (
    <div className="preview-card" aria-live="polite">
      <aside className="wb-sidebar">
        <div>
          <div className="wb-binder-label">Inside a Reading</div>
          <nav className="wb-nav" aria-label="Walkthrough preview">
            {["PASSAGE", "QUESTION", "ANSWER", "FEEDBACK"].map((label, idx) => (
              <div
                key={label}
                className={`wb-tab ${step === idx ? "active" : ""}`}
                style={{ cursor: "default" }}
              >
                <span>{label}</span>
                {step > idx && <span className="wb-tab-badge">✓</span>}
              </div>
            ))}
          </nav>
        </div>
        <div className="wb-side-foot">
          <button
            type="button"
            className="btn-pill btn-dark btn-sm"
            style={{ width: "100%" }}
            onClick={onTryLive}
          >
            Try it yourself →
          </button>
        </div>
      </aside>

      <div className="preview-body" key={step}>
        {step === 0 && (
          <div style={{ display: "grid", gap: 14 }}>
            <div className="wb-topbar">
              <strong style={{ fontFamily: "var(--font-serif)", fontSize: 21, fontWeight: 500 }}>
                Alice’s Adventures in Wonderland
              </strong>
              <span className="wb-phase-pill neutral">Step 1 of 4</span>
            </div>
            <div className="evidence-list" style={{ maxHeight: "none" }}>
              <div className="evidence-line">
                <span className="evidence-id">L1</span>
                <span>A rabbit runs past Alice, worrying aloud about the time.</span>
              </div>
              <div className="evidence-line">
                <span className="evidence-id">L2</span>
                <span>She barely notices the talking.</span>
              </div>
              <div className="evidence-line pinned">
                <span className="evidence-id">L3</span>
                <span>Then it pulls a watch from its waistcoat.</span>
              </div>
            </div>
            <p style={{ margin: 0, fontSize: 13, color: "var(--ink-faint)" }}>
              Every sentence gets a quiet number so feedback can point straight to the exact line.
            </p>
          </div>
        )}

        {step === 1 && (
          <div style={{ display: "grid", gap: 16 }}>
            <div className="wb-topbar">
              <strong style={{ fontFamily: "var(--font-serif)", fontSize: 21, fontWeight: 500 }}>
                One fair question
              </strong>
              <span className="wb-phase-pill">Step 2 of 4</span>
            </div>
            <div className="quote-callout">
              <div style={{ fontSize: 11, fontStyle: "normal", color: "var(--crimson)", marginBottom: 4 }}>
                From line L1
              </div>
              “A rabbit runs past Alice, worrying aloud about the time.”
            </div>
            <div style={{ fontFamily: "var(--font-serif)", fontSize: 27, lineHeight: 1.28 }}>
              Was Alice reckless to follow the rabbit underground?
            </div>
            <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-muted)" }}>
              Not quite the question you wanted? You can reword it or pick a different line before
              answering.
            </p>
          </div>
        )}

        {step === 2 && (
          <div style={{ display: "grid", gap: 16 }}>
            <div className="wb-topbar">
              <strong style={{ fontFamily: "var(--font-serif)", fontSize: 21, fontWeight: 500 }}>
                Your answer
              </strong>
              <span className="wb-phase-pill">Step 3 of 4</span>
            </div>
            <div
              style={{
                border: "1px solid var(--hairline-strong)",
                borderRadius: 14,
                padding: 18,
                background: "#fff",
                fontFamily: "var(--font-serif)",
                fontSize: 19,
                lineHeight: 1.55,
              }}
            >
              “Alice had never seen a rabbit with a watch. Of course she wanted to know more, even if she forgot to plan her way back.”
              <span className="cursor-blink" aria-hidden="true" />
            </div>
            <div className="wb-row">
              <span className="wb-phase-pill neutral">Speak under 30s</span>
              <span className="wb-phase-pill neutral">Or type quietly</span>
              <span className="wb-phase-pill neutral">English · हिन्दी · Hinglish</span>
            </div>
          </div>
        )}

        {step === 3 && (
          <div style={{ display: "grid", gap: 14 }}>
            <div className="wb-topbar">
              <strong style={{ fontFamily: "var(--font-serif)", fontSize: 21, fontWeight: 500 }}>
                Example feedback
              </strong>
              <span className="wb-phase-pill neutral">Step 4 of 4 · illustration</span>
            </div>
            <div className="verdict-grid">
              <div className="score-tile">
                <span>Focus</span>
                <strong>4/4</strong>
              </div>
              <div className="score-tile">
                <span>Details</span>
                <strong>3/3</strong>
              </div>
              <div className="score-tile">
                <span>Reasoning</span>
                <strong>2/3</strong>
              </div>
              <div className="score-tile total">
                <span>Total</span>
                <strong>9/10</strong>
              </div>
            </div>
            <div style={{ fontSize: 14, color: "var(--ink)" }}>
              <strong>What worked well:</strong> You used the watch to explain Alice’s curiosity and acknowledged the danger.
            </div>
            <div className="quote-callout" style={{ fontSize: 14.5 }}>
              <strong>Next idea:</strong> Read chapter II. Can Alice predict what her tears will do?
            </div>
          </div>
        )}

        <div style={{ fontSize: 12, color: "var(--ink-faint)", textAlign: "right" }}>
          {step < 3 ? "Keep scrolling to see the next step ↓" : "Ready? Try how the court works ↑"}
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [route, setRoute] = useState<AppRoute>(() => parseRoute(window.location.pathname));

  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [connectionError, setConnectionError] = useState("");
  const [backendConnected, setBackendConnected] = useState(false);
  const [starters, setStarters] = useState<StarterPreview[]>(FALLBACK_STARTERS);
  const [activeCase, setActiveCase] = useState<CaseSnapshot | null>(null);
  const [previewStarter, setPreviewStarter] = useState<StarterPreview | null>(null);
  const [activeTab, setActiveTab] = useState<WorkbenchTab>("passage");
  const [showInteractive, setShowInteractive] = useState(false);

  const [activeStep, setActiveStep] = useState(0);
  const stepRefs = useRef<(HTMLDivElement | null)[]>([]);
  const [selectedShelf, setSelectedShelf] = useState(0);
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [footerNote, setFooterNote] = useState("");
  const [footerNotice, setFooterNotice] = useState<string | null>(null);
  const [typedLen, setTypedLen] = useState(0);
  const [toastIdx, setToastIdx] = useState(0);

  // History API navigation
  useEffect(() => {
    const onPop = () => {
      setRoute(parseRoute(window.location.pathname));
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  function navigate(to: AppRoute, hash?: string) {
    const targetUrl = hash ? `${to}#${hash}` : to;
    if (window.location.pathname + window.location.hash !== targetUrl) {
      window.history.pushState({}, "", targetUrl);
    }
    setRoute(to);
    if (hash) {
      window.setTimeout(() => {
        document.getElementById(hash)?.scrollIntoView({ behavior: "smooth" });
      }, 60);
    } else {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  // Update document title cleanly per page
  useEffect(() => {
    if (route === "/quest") document.title = "Setup Quest — Book Adalat";
    else if (route === "/app") document.title = "Reading Room — Book Adalat";
    else if (route === "/docs") document.title = "Docs — Book Adalat";
    else document.title = "Book Adalat — Put a book on trial";
  }, [route]);

  // Scroll-driven walkthrough on home page
  useEffect(() => {
    if (route !== "/" || showInteractive) return;
    const nodes = stepRefs.current.filter((n): n is HTMLDivElement => n !== null);
    if (nodes.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            const idx = Number(entry.target.getAttribute("data-step-idx"));
            if (!Number.isNaN(idx)) setActiveStep(idx);
          }
        }
      },
      { rootMargin: "-38% 0px -38% 0px", threshold: 0.1 },
    );
    nodes.forEach((n) => observer.observe(n));
    return () => observer.disconnect();
  }, [route, showInteractive]);

  // Connect quietly to backend when available; zero alarming errors when offline
  useEffect(() => {
    if (!localRoom) return;
    api
      .bootstrap()
      .then((info) => {
        setCapabilities(info.capabilities);
        setBackendConnected(true);
      })
      .catch((error) => {
        setConnectionError(error instanceof ApiClientError && error.detail.code === "origin_forbidden"
          ? "The server rejected this address. Open http://127.0.0.1:8000/app or check PUBLIC_ORIGIN."
          : ["localhost","127.0.0.1"].includes(location.hostname)
            ? "Local server unavailable. Check the server terminal, then reload this page."
            : "Preview mode. Follow the Setup Quest to start your local reading room.");
        setBackendConnected(false);
      });
    api
      .listStarters()
      .then((items) => {
        if (items.length > 0) {
          const titleMap = new Map(FALLBACK_STARTERS.map((s) => [s.id, s.title]));
          setStarters(items.filter(item=>item.locale==="en-IN").map((item) => ({ ...item, title: titleMap.get(item.id) })));
        }
      })
      .catch(() => {});
  }, []);

  // Hero typewriter reveal
  useEffect(() => {
    if (route !== "/") return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setTypedLen(HERO_PROSE_LEAD.length);
      return;
    }
    const id = window.setInterval(() => {
      setTypedLen((prev) => {
        if (prev >= HERO_PROSE_LEAD.length) {
          window.clearInterval(id);
          return prev;
        }
        return prev + 2;
      });
    }, 34);
    return () => window.clearInterval(id);
  }, [route]);

  // Cycling hero toast
  useEffect(() => {
    if (route !== "/") return;
    const id = window.setInterval(() => {
      setToastIdx((prev) => (prev + 1) % TOAST_ITEMS.length);
    }, 3400);
    return () => window.clearInterval(id);
  }, [route]);

  function openBinder(tab: WorkbenchTab = "passage") {
    if (!backendConnected) { navigate("/app"); return; }
    setShowInteractive(true);
    setActiveTab(tab);
    window.setTimeout(() => {
      document.getElementById("workbench")?.scrollIntoView({ behavior: "smooth" });
    }, 40);
  }

  function scrollToStep(idx: number) {
    setActiveStep(idx);
    if (showInteractive) {
      setActiveTab(STUDIO_STEPS[idx].tab);
      return;
    }
    stepRefs.current[idx]?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  const openingStarter = useRef(false);
  async function launchStarterCard(card?: StarterPreview) {
    if (openingStarter.current) return;
    setConnectionError(backendConnected ? "" : connectionError);
    if (backendConnected) {
      try {
        openingStarter.current = true;
        const snap = await api.createQuick({ starter_id: card?.id, court_locale: card?.locale ?? "en-IN" });
        setPreviewStarter(null);
        setActiveCase(snap);
        navigate("/app");
        return;
      } catch (error) {
        setConnectionError(error instanceof Error ? error.message : "Could not open this starter.");
      } finally {
        openingStarter.current = false;
      }
    }
    setActiveCase(null);
    setPreviewStarter(card ?? starters[0]);
    navigate("/app");
  }

  async function launchFooterNote(e: React.FormEvent) {
    e.preventDefault();
    setFooterNotice(null);
    if (!footerNote.trim()) return;
    if (!backendConnected) {
      setFooterNotice("Follow the Setup Quest to connect your laptop server and score personal notes.");
      return;
    }
    try {
      const snap = await api.createQuick({ note: footerNote.trim() });
      setPreviewStarter(null);
      setActiveCase(snap);
      setFooterNote("");
      navigate("/app");
    } catch {
      setFooterNotice("Please connect the reading service to start feedback on your own note.");
    }
  }

  const currentBook = SHELF_BOOKS[selectedShelf];
  const currentToast = TOAST_ITEMS[toastIdx];
  const firstChar = HERO_PROSE_LEAD.slice(0, 1);
  const restLead = HERO_PROSE_LEAD.slice(1, Math.max(1, typedLen));
  const doneTyping = typedLen >= HERO_PROSE_LEAD.length;
  const railFillPct = (activeStep / (STUDIO_STEPS.length - 1)) * 100;

  return (
    <>
      <NavBar route={route} onNavigate={navigate} />

      {route === "/quest" && <QuestPage onNavigate={navigate} />}

      {route === "/docs" && <DocsPage onNavigate={navigate} />}

      {route === "/app" && (
        <ReadingRoomPage
          capabilities={capabilities}
          backendConnected={backendConnected}
          starters={starters}
          activeCase={activeCase}
          previewStarter={previewStarter}
          onCaseChange={setActiveCase}
          connectionError={connectionError}
          onSelectStarter={(card) => void launchStarterCard(card)}
          onClearPreview={() => setPreviewStarter(null)}
          onNavigate={navigate}
        />
      )}

      {route === "/" && (
        <>
          <main id="top">
            {/* Hero */}
            <section className="hero">
              <div className="container">
                <div className="hero-grid">
                  <div>
                    <div className="eyebrow">Book Adalat · A Sarvam AI courtroom</div>
                    <h1 className="display-serif hero-title">
                      Put a book
                      <br />
                      on <em>trial.</em>
                    </h1>
                    <p className="hero-sub">
                      The Prosecutor challenges a character. You defend them in English, Hindi or Hinglish. Hear the Judge’s verdict and turn the page.
                    </p>
                    <div className="hero-ctas">
                      <button
                        type="button"
                        className="btn-pill btn-dark"
                        onClick={() => navigate("/app")}
                      >
                        Try a book trial →
                      </button>
                      <button
                        type="button"
                        className="btn-pill btn-ghost"
                        onClick={() => navigate("/quest")}
                      >
                        Set up Sarvam
                      </button>
                    </div>
                    <div className="hero-note-line">
                      <span
                        className={`mode-dot ${
                          backendConnected && capabilities?.provider_mode === "live" && capabilities.paid_available ? "live" : ""
                        }`}
                      />
                      <span>
                        {backendConnected
                          ? capabilities?.provider_mode === "live"
                            ? capabilities.paid_available ? "Live reading coach ready · Audio plays only when you tap Listen" : "Live feedback paused · Open the Reading Room for setup details"
                            : "Practice mode ready · Free starter cards need no signup"
                          : "Free browser demo · Use your own key locally for AI and voice"}
                      </span>
                    </div>
                  </div>

                  <div className="hero-stage">
                    <div className="hero-page">
                      <div className="hero-page-meta">Lewis Carroll · Chapter I</div>
                      <h2 className="hero-page-title">Down the Rabbit-Hole</h2>
                      <p className="hero-prose">
                        <span className="drop-cap">{firstChar}</span>
                        {restLead}
                        {doneTyping && <span className="pinned-phrase">{HERO_PROSE_PINNED}</span>}
                        {!doneTyping && <span className="cursor-blink" aria-hidden="true" />}
                      </p>
                    </div>

                    <div className="margin-note" aria-hidden="true">
                      <span>a rabbit with a watch?</span>
                      <MarginArrow />
                    </div>

                    <div className="hero-toast" role="status" aria-live="polite">
                      <span className="toast-avatar">{currentToast.initial}</span>
                      <div className="toast-copy">
                        <strong>{currentToast.title}</strong>
                        <span>{currentToast.sub}</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="turn-cue-wrap">
                  <button
                    type="button"
                    className="turn-cue"
                    onClick={() =>
                      document.getElementById("workbench")?.scrollIntoView({ behavior: "smooth" })
                    }
                  >
                    Turn the page
                  </button>
                </div>
              </div>
            </section>

            {/* Marquee */}
            <section className="marquee-band" aria-label="Kinds of reading">
              <p className="marquee-label">every kind of idea is welcome here</p>
              <div className="marquee-track">
                {[...MARQUEE_ITEMS, ...MARQUEE_ITEMS].map((item, idx) => (
                  <span className="marquee-item" key={`${item}-${idx}`}>
                    <span>{item}</span>
                    <span className="marquee-diamond" aria-hidden="true">
                      ◆
                    </span>
                  </span>
                ))}
              </div>
            </section>

            {/* Scroll-driven Studio Walkthrough + Interactive Binder */}
            <section className="section" id="workbench">
              <div className="container">
                <div className="section-header center">
                  <div className="eyebrow centered">the reading binder</div>
                  <h2 className="display-serif section-title">
                    From a page to a <em>verdict.</em>
                  </h2>
                  <p className="section-sub">
                    Try the free trial now. In local mode, Sarvam Vision reads a page photo, Bulbul voices the court, Saaras transcribes your defence and Sarvam 105B weighs the evidence.
                  </p>
                </div>

                <div className="mode-switch-bar">
                  <span>
                    {showInteractive
                      ? "Interactive binder open — try any tab below."
                      : `Step ${activeStep + 1} of 4 · Scroll or click a circle`}
                  </span>
                  <button
                    type="button"
                    className="btn-pill btn-ghost btn-sm"
                    onClick={() => backendConnected ? setShowInteractive((v) => !v) : navigate("/app")}
                  >
                    {showInteractive ? "View scroll walkthrough" : backendConnected ? "Open interactive binder →" : "Open starter card →"}
                  </button>
                </div>

                {showInteractive ? (
                  <Workbench
                    key={activeCase?.id ?? "new"}
                    capabilities={capabilities}
                    backendConnected={backendConnected}
                    activeCase={activeCase}
                    previewStarter={previewStarter}
                    onCaseChange={setActiveCase}
                    onClearPreview={() => setPreviewStarter(null)}
                    activeTab={activeTab}
                    onTabChange={setActiveTab}
                    onStepSync={setActiveStep}
                  />
                ) : (
                  <div className="studio-scroll-zone">
                    <div className="studio-rail-col">
                      <div className="rail-track">
                        <div className="rail-line">
                          <div className="rail-line-fill" style={{ height: `${railFillPct}%` }} />
                        </div>
                        {STUDIO_STEPS.map((step, idx) => (
                          <button
                            key={step.num}
                            type="button"
                            aria-label={`Jump to step ${step.num}: ${step.title}`}
                            className={`rail-dot ${activeStep === idx ? "active" : activeStep > idx ? "done" : ""}`}
                            onClick={() => scrollToStep(idx)}
                          >
                            {step.num}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="studio-steps-col">
                      {STUDIO_STEPS.map((step, idx) => (
                        <div
                          key={step.num}
                          ref={(el) => {
                            stepRefs.current[idx] = el;
                          }}
                          data-step-idx={idx}
                          className={`scroll-step ${activeStep === idx ? "active" : ""}`}
                          onClick={() => scrollToStep(idx)}
                        >
                          <div className="scroll-step-num">Step {step.num}</div>
                          <h3>{step.title}</h3>
                          <p>{step.desc}</p>
                          {activeStep === idx && (
                            <button
                              type="button"
                              className="btn-pill btn-ghost btn-sm"
                              style={{ alignSelf: "flex-start" }}
                              onClick={(e) => {
                                e.stopPropagation();
                                openBinder(step.tab);
                              }}
                            >
                              Try this step →
                            </button>
                          )}
                        </div>
                      ))}
                    </div>

                    <div className="studio-sticky-col">
                      <WalkthroughPreview
                        step={activeStep}
                        onTryLive={() => openBinder(STUDIO_STEPS[activeStep].tab)}
                      />
                    </div>
                  </div>
                )}
              </div>
            </section>

            {/* Interactive Bookshelf */}
            <section className="section shelf-band" id="shelf">
              <div className="container">
                <div className="shelf-header-row">
                  <div className="section-header" style={{ marginBottom: 0 }}>
                    <div className="eyebrow">the whole library</div>
                    <h2 className="display-serif section-title">
                      Every helper you need, on <em>one shelf.</em>
                    </h2>
                    <p className="section-sub">
                      Hover or tap any book spine to see how Book Adalat keeps reading calm, fair,
                      and private.
                    </p>
                  </div>
                  <InkwellSvg />
                </div>

                <div className="shelf-layout">
                  <div>
                    <div className="shelf-stage">
                      <div className="book-spines" role="tablist" aria-label="Reading helpers">
                        {SHELF_BOOKS.map((book, idx) => (
                          <button
                            key={book.id}
                            type="button"
                            role="tab"
                            aria-selected={selectedShelf === idx}
                            className={`spine-btn ${selectedShelf === idx ? "active" : ""}`}
                            style={{ backgroundColor: book.color, height: book.height }}
                            onMouseEnter={() => setSelectedShelf(idx)}
                            onFocus={() => setSelectedShelf(idx)}
                            onClick={() => setSelectedShelf(idx)}
                          >
                            <span className="spine-band" />
                            <span>{book.spine}</span>
                            <span className="spine-roman">{book.roman}</span>
                          </button>
                        ))}
                      </div>
                      <TeacupSvg />
                    </div>
                    <div className="shelf-ledge" />
                  </div>

                  <article className="shelf-card" key={currentBook.id} aria-live="polite">
                    <div className="shelf-vol">{currentBook.vol}</div>
                    <h3>{currentBook.title}</h3>
                    <p>{currentBook.desc}</p>
                    <span className="shelf-tag">{currentBook.tag}</span>
                  </article>
                </div>
              </div>
            </section>

            {/* 6-Card Single-Row Fanned Starter Deck */}
            <section className="section" id="starters">
              <div className="container">
                <div className="section-header center">
                  <div className="eyebrow centered">free starter cards</div>
                  <h2 className="display-serif section-title">
                    Two books. <em>Six trials.</em>
                  </h2>
                  <p className="section-sub">
                    Pick a chapter from Alice’s Adventures in Wonderland or The Wonderful Wizard of Oz. Each retelling links to the original book.
                  </p>
                </div>

                <div className="deck-fan">
                  {starters.slice(0, 6).map((card, idx) => (
                    <button
                      key={card.id}
                      type="button"
                      className="starter-card" title={books[chapters[idx]?.book]?.title}
                      onClick={() => void launchStarterCard(card)}
                    >
                      <div>
                        <div className="starter-meta">{chapters[idx]?.book === 0 ? 'Alice' : 'Oz'} · Ch. {chapters[idx]?.index + 1}</div>
                        <h3 className="starter-title">{card.title || `Card ${idx + 1}`}</h3>
                      </div>
                      <p className="starter-excerpt">{card.text}</p>
                      <span className="starter-cta">Try it free →</span>
                    </button>
                  ))}
                </div>
              </div>
            </section>

            {/* 2-Column Editorial FAQ */}
            <section className="section" id="faq" style={{ paddingTop: 28 }}>
              <div className="container faq-layout">
                <div>
                  <div className="eyebrow">before you begin</div>
                  <h2 className="display-serif section-title">
                    Questions,
                    <br />
                    <em>answered.</em>
                  </h2>
                  <p className="section-sub">
                    Everything you might wonder before trying your first reading.
                  </p>
                </div>

                <div className="faq-list">
                  {FAQS.map((item, idx) => {
                    const open = openFaq === idx;
                    return (
                      <div className={`faq-item ${open ? "open" : ""}`} key={item.q}>
                        <button
                          type="button"
                          className="faq-trigger"
                          aria-expanded={open}
                          onClick={() => setOpenFaq(open ? null : idx)}
                        >
                          <span className="faq-num">{String(idx + 1).padStart(2, "0")}</span>
                          <span className="faq-q">{item.q}</span>
                          <span className="faq-plus" aria-hidden="true">
                            {open ? "−" : "+"}
                          </span>
                        </button>
                        <div className="faq-panel">
                          <div className="faq-panel-inner">
                            <p>{item.a}</p>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </section>
          </main>

          {/* Nocturnal Spotlight Footer */}
          <footer className="nocturnal-footer">
            <div className="container">
              <div className="footer-spotlight">
                <CrescentMoonSvg />
                <PendantLampSvg />
                <h2 className="footer-headline">
                  Your next reading starts <em>tonight.</em>
                </h2>
                {backendConnected ? <><p className="footer-sub">
                  Jot down one idea or claim you want to examine honestly. It stays private to you.
                </p>
                <form className="footer-form" onSubmit={(e) => void launchFooterNote(e)}>
                  <input
                    type="text"
                    placeholder="I understand a chapter better after explaining it aloud…"
                    aria-label="Write a personal thought"
                    value={footerNote}
                    onChange={(e) => setFooterNote(e.target.value)}
                  />
                  <button type="submit" className="btn-pill btn-ivory btn-sm">
                    Start reading →
                  </button>
                </form>
                {footerNotice && (
                  <p style={{ color: "#f2c4c7", fontSize: 13, marginTop: 14 }}>{footerNotice}</p>
                )}
                </> : <button type="button" className="btn-pill btn-ivory" onClick={()=>navigate("/app")}>Resume your book →</button>}
              </div>

              <div className="footer-columns">
                <div className="footer-col">
                  <div className="brand" style={{ color: "#fffdf8", marginBottom: 10 }}>
                    <LogoMark size={22} />
                    <span>Book Adalat</span>
                  </div>
                  <p style={{ color: "rgba(246,242,234,0.62)", margin: 0, maxWidth: 260 }}>
                    A courtroom for readers. One chapter, one defence, one reason to keep reading.
                  </p>
                </div>
                <div className="footer-col">
                  <h4>Practice</h4>
                  <a href="#starters">Free starter cards</a>
                  <button type="button" onClick={() => navigate("/app")}>
                    Open Reading Room
                  </button>
                  <button type="button" onClick={() => navigate("/quest")}>
                    Local Setup Quest
                  </button>
                </div>
                <div className="footer-col">
                  <h4>Explore</h4>
                  <a href="#workbench">How it works</a>
                  <button type="button" onClick={() => navigate("/docs")}>
                    Product Docs
                  </button>
                  <a href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
                    GitHub ↗
                  </a>
                </div>
                <div className="footer-col">
                  <h4>Languages</h4>
                  <span>English</span>
                  <span>हिन्दी</span>
                  <span>Hinglish</span>
                </div>
              </div>

              <div className="footer-watermark" aria-hidden="true">
                Book Adalat
              </div>

              <div className="footer-legal">
                <span>Book Adalat · Quiet reading, clear thinking</span>
                <span>No ads · No public feed · Audio only when you tap play</span>
              </div>
            </div>
          </footer>
        </>
      )}
    </>
  );
}
