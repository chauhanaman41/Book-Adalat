import { useEffect, useState } from "react";
import { api, type Capabilities, type CaseSnapshot, type StarterPreview } from "./api.ts";
import { LogoMark, MarginArrow, PendantLampSvg, TeacupSvg } from "./components/Icons.tsx";
import { Workbench, type WorkbenchTab } from "./components/Workbench.tsx";

const HERO_PROSE_LEAD =
  "The study reported that walkers recalled more words after twenty quiet minutes outdoors. ";
const HERO_PROSE_PINNED = "Only six volunteers took part, and no control group was used.";

const TOAST_ITEMS = [
  "Clerk · Line L2 pinned as counterevidence",
  "Prosecutor · One fair question prepared",
  "Judge · Verdict waits for your defence",
];

const MARQUEE_ITEMS = [
  "nonfiction",
  "essays",
  "fiction",
  "podcasts",
  "conversations",
  "Hindi & English",
  "Hinglish",
];

const STUDIO_STEPS = [
  {
    num: "01",
    title: "Bring one page or note",
    desc: "Open a free starter card, jot a personal thought, paste text, or upload a photo with explicit OCR consent.",
    tab: "passage" as WorkbenchTab,
  },
  {
    num: "02",
    title: "Examine the charge",
    desc: "One fair question anchored to a verbatim quote. Amend the line or wording before locking.",
    tab: "charge" as WorkbenchTab,
  },
  {
    num: "03",
    title: "Offer your defence",
    desc: "Speak for under 29 seconds with Saaras v4 review, or type directly at zero transcription cost.",
    tab: "defence" as WorkbenchTab,
  },
  {
    num: "04",
    title: "Read the rubric verdict",
    desc: "Transparent passage_v1 or reflection_v1 scoring, missed quote, optional audio playback, and 1/3/7-day appeals.",
    tab: "verdict" as WorkbenchTab,
  },
];

const SHELF_BOOKS = [
  {
    id: "clerk",
    vol: "VOLUME I",
    title: "Clerk",
    spine: "Clerk",
    color: "#7D202A",
    height: 230,
    desc: "Deterministically strips markup, normalizes Unicode NFC, and numbers every sentence L1…Ln across English and Hindi dandas before any model sees the page.",
    tag: "Zero provider cost",
  },
  {
    id: "prosecutor",
    vol: "VOLUME II",
    title: "Prosecutor",
    spine: "Prosecutor",
    color: "#2F4F3E",
    height: 256,
    desc: "Powered by sarvam-105b-conversations to pose exactly one grounded question from your evidence or private reflection note — never a quiz dump.",
    tag: "Scoped question cache",
  },
  {
    id: "judge",
    vol: "VOLUME III",
    title: "Judge",
    spine: "Judge",
    color: "#2D5858",
    height: 242,
    desc: "Scores relevance, evidence (or specificity for reflections), and reasoning strictly out of 10 with server-computed totals and verbatim missed quotes.",
    tag: "Strict JSON contract",
  },
  {
    id: "voice",
    vol: "VOLUME IV",
    title: "Voice Loop",
    spine: "Voice Loop",
    color: "#283850",
    height: 266,
    desc: "Hold-to-talk clips under 29 seconds are inspected with ffprobe, normalized to 16 kHz mono WAV, and reviewed before grading. Playback is strictly on demand.",
    tag: "Saaras v4 & Bulbul v4",
  },
  {
    id: "prism",
    vol: "VOLUME V",
    title: "Prism",
    spine: "Prism",
    color: "#9A4638",
    height: 222,
    desc: "An optional relevance check using sarvam-prism. It stays off by default and requires both operator enablement and explicit per-request consent.",
    tag: "Never delays Judge",
  },
  {
    id: "appeals",
    vol: "VOLUME VI",
    title: "Appeals",
    spine: "Appeals",
    color: "#8B6D3F",
    height: 250,
    desc: "Revisit the same idea up to 3 rounds later (1, 3, and 7 days from the first verdict). Each round tracks its own due instant and excludes repeated questions.",
    tag: "Isolated demo clock",
  },
  {
    id: "captions",
    vol: "VOLUME VII",
    title: "Captions",
    spine: "Captions",
    color: "#3A332E",
    height: 236,
    desc: "Optional Mayura translation and Devanagari-to-Roman transliteration on locked charges or final verdicts. Same-locale native requests cost zero credits.",
    tag: "Display copy only",
  },
  {
    id: "privacy",
    vol: "VOLUME VIII",
    title: "Privacy",
    spine: "Privacy",
    color: "#52444D",
    height: 260,
    desc: "Anonymous HttpOnly sessions, CSRF tokens, EXIF stripping, UUID-only private files, immediate upload erasure, and one-click series deletion.",
    tag: "Revoked-ID replay",
  },
];

const FAQS = [
  {
    q: "How are Sarvam API credits protected?",
    a: "Every server boots with zero-spend defaults (DAILY_BUDGET_INR=0 and SESSION_BUDGET_INR=0). Free starter cards work completely offline with zero provider calls. Speech synthesis, Prism checks, OCR, and captions only run after explicit consent, and atomic integer nano-INR reservations fail closed before calling any paid API.",
  },
  {
    q: "What happens if I don't have a microphone or API key yet?",
    a: "You can run the full courtroom loop locally with typed defences and deterministic offline practice providers. When live Sarvam credentials and positive budgets are added to the backend .env, the exact same interface routes to real Sarvam models — never silently switching a live run to fake output.",
  },
  {
    q: "Does Book Adalat grade Hindi and Hinglish passages?",
    a: "Yes. The Clerk splits both English punctuation and Hindi dandas (। ॥), Prosecutor and Judge support en-IN and hi-IN court locales, Saaras v4 runs in codemix mode for Hinglish voice defences, and optional captions can translate or romanize on demand.",
  },
  {
    q: "Can I use fiction or personal notes without factual claims?",
    a: "Yes. Fiction cases require a character or subject name and ground questions strictly in the excerpt. Personal notes use reflection_v1, scoring specificity and proposing a practical next experiment instead of inventing factual evidence.",
  },
  {
    q: "Are my uploaded photos and voice recordings stored permanently?",
    a: "No. Images are re-encoded with EXIF metadata stripped and deleted right after OCR handoff. Audio defences are normalized to mono WAV and deleted after transcription. Generated playback audio expires after 24 hours, and deleting a series wipes every round, blob, and private cache entry immediately.",
  },
  {
    q: "Is Gemini enabled anywhere in this build?",
    a: "No. Per the project credit policy, Gemini remains disabled and unrouted — there is no double-routing, shadow calling, or silent fallback between providers.",
  },
];

export default function App() {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [starters, setStarters] = useState<StarterPreview[]>([]);
  const [activeCase, setActiveCase] = useState<CaseSnapshot | null>(null);
  const [activeTab, setActiveTab] = useState<WorkbenchTab>("passage");
  const [activeStep, setActiveStep] = useState(0);
  const [selectedShelf, setSelectedShelf] = useState(0);
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [footerNote, setFooterNote] = useState("");
  const [footerErr, setFooterErr] = useState<string | null>(null);
  const [typedLen, setTypedLen] = useState(0);
  const [toastIdx, setToastIdx] = useState(0);

  // Scroll hairline.
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 18);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Bootstrap anonymous session + safe public starter previews.
  useEffect(() => {
    api
      .bootstrap()
      .then((info) => setCapabilities(info.capabilities))
      .catch(() => {
        // Offline / API not started yet; UI stays honest and readable.
      });
    api
      .listStarters()
      .then((items) => setStarters(items))
      .catch(() => {});
  }, []);

  // Hero typewriter prose reveal.
  useEffect(() => {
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
  }, []);

  // Cycling courtroom toast beneath hero page.
  useEffect(() => {
    const id = window.setInterval(() => {
      setToastIdx((prev) => (prev + 1) % TOAST_ITEMS.length);
    }, 3200);
    return () => window.clearInterval(id);
  }, []);

  function jumpToWorkbench(tab: WorkbenchTab) {
    setActiveTab(tab);
    document.getElementById("workbench")?.scrollIntoView({ behavior: "smooth" });
  }

  async function launchStarterQuick(locale: "en-IN" | "hi-IN" = "en-IN") {
    try {
      const snap = await api.createQuick({ court_locale: locale });
      setActiveCase(snap);
      jumpToWorkbench("charge");
    } catch {
      jumpToWorkbench("passage");
    }
  }

  async function launchFooterNote(e: React.FormEvent) {
    e.preventDefault();
    setFooterErr(null);
    if (!footerNote.trim()) return;
    try {
      const snap = await api.createQuick({ note: footerNote.trim() });
      setActiveCase(snap);
      setFooterNote("");
      jumpToWorkbench(snap.phase === "charge_review" ? "charge" : "passage");
    } catch (err) {
      setFooterErr(err instanceof Error ? err.message : "Could not start note trial.");
    }
  }

  const currentBook = SHELF_BOOKS[selectedShelf];
  const firstChar = HERO_PROSE_LEAD.slice(0, 1);
  const restLead = HERO_PROSE_LEAD.slice(1, Math.max(1, typedLen));
  const doneTyping = typedLen >= HERO_PROSE_LEAD.length;

  return (
    <>
      <header className={`site-header ${scrolled ? "scrolled" : ""}`}>
        <div className="container nav-inner">
          <a href="#top" className="brand">
            <LogoMark size={24} />
            <span>Book Adalat</span>
          </a>

          <nav className="nav-links" aria-label="Primary">
            <a href="#starters">Quick Trial</a>
            <a href="#workbench">How It Works</a>
            <a href="#shelf">Voices</a>
            <button type="button" className="link-subtle" onClick={() => jumpToWorkbench("history")}>
              My Cases
            </button>
            <div className="nav-dropdown">
              <button
                type="button"
                className="nav-dropdown-btn"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((o) => !o)}
              >
                Archive ▾
              </button>
              {menuOpen && (
                <div className="nav-menu" onMouseLeave={() => setMenuOpen(false)}>
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      void launchStarterQuick("en-IN");
                    }}
                  >
                    <strong>Starter cards</strong>
                    <span>Zero-credit practice passages</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      jumpToWorkbench("passage");
                    }}
                  >
                    <strong>Upload or paste</strong>
                    <span>Nonfiction, fiction &amp; notes</span>
                  </button>
                  <a href="#faq" onClick={() => setMenuOpen(false)}>
                    <strong>Credits &amp; privacy</strong>
                    <span>How data and spend are bounded</span>
                  </a>
                </div>
              )}
            </div>
          </nav>

          <div className="nav-actions">
            <button type="button" className="link-subtle" onClick={() => jumpToWorkbench("history")}>
              History
            </button>
            <button type="button" className="btn-pill btn-dark btn-sm" onClick={() => void launchStarterQuick("en-IN")}>
              Start a trial →
            </button>
          </div>
        </div>
      </header>

      <main id="top">
        {/* Hero */}
        <section className="hero">
          <div className="container hero-grid">
            <div>
              <div className="eyebrow">for readers</div>
              <h1 className="display-serif hero-title">
                Put one idea
                <br />
                on <em>trial.</em>
              </h1>
              <p className="hero-sub">
                A calm reading courtroom for English and Hindi passages, fiction excerpts, and
                personal notes. One pinned sentence, one fair question, one rubric verdict — with
                strict credit control built in.
              </p>
              <div className="hero-ctas">
                <button
                  type="button"
                  className="btn-pill btn-dark"
                  onClick={() => void launchStarterQuick("en-IN")}
                >
                  Start quick trial →
                </button>
                <button
                  type="button"
                  className="btn-pill btn-ghost"
                  onClick={() => jumpToWorkbench("passage")}
                >
                  Try your own note
                </button>
              </div>
              <div className="mode-strip">
                <span className={`mode-dot ${capabilities?.provider_mode === "live" ? "live" : ""}`} />
                <span>
                  {capabilities?.provider_mode === "live"
                    ? "Live Sarvam AI connected"
                    : "Local practice mode active · zero paid calls on starters"}
                </span>
              </div>
              <div className="turn-cue">Turn the page</div>
            </div>

            <div className="hero-stage">
              <div className="hero-page">
                <div className="hero-page-meta">
                  <span>EXHIBIT 01 · NONFICTION</span>
                  <span>en-IN</span>
                </div>
                <p className="hero-prose">
                  <span className="drop-cap">{firstChar}</span>
                  {restLead}
                  {doneTyping && <span className="pinned-phrase">{HERO_PROSE_PINNED}</span>}
                  {!doneTyping && <span className="cursor-blink" aria-hidden="true" />}
                </p>
              </div>

              <div className="margin-note" aria-hidden="true">
                <span>wait — only six people?</span>
                <MarginArrow />
              </div>

              <div className="hero-toast" role="status" aria-live="polite">
                <span className="hero-toast-dot" />
                <span>{TOAST_ITEMS[toastIdx]}</span>
              </div>
            </div>
          </div>
        </section>

        {/* Infinite Marquee */}
        <section className="marquee-band" aria-label="Supported reading formats">
          <p className="marquee-label">every kind of idea belongs here</p>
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

        {/* Sticky Studio Walkthrough + Interactive Workbench */}
        <section className="section" id="workbench">
          <div className="container">
            <div className="section-header">
              <div className="eyebrow">the courtroom</div>
              <h2 className="display-serif section-title">
                From one passage to a <em>sharper answer.</em>
              </h2>
              <p className="section-sub">
                Every action in the binder below speaks directly to the Book Adalat API — with
                strict idempotency keys, optimistic versioning, and zero auto-synthesized audio.
              </p>
            </div>

            <div className="studio-grid">
              <div className="stepper" role="tablist" aria-label="Trial stages">
                {STUDIO_STEPS.map((step, idx) => (
                  <button
                    key={step.num}
                    type="button"
                    role="tab"
                    aria-selected={activeStep === idx}
                    className={`step-card ${activeStep === idx ? "active" : ""}`}
                    onClick={() => {
                      setActiveStep(idx);
                      setActiveTab(step.tab);
                    }}
                  >
                    <span className="step-num">{step.num}</span>
                    <div>
                      <h3>{step.title}</h3>
                      <p>{step.desc}</p>
                    </div>
                  </button>
                ))}
              </div>

              <Workbench
                capabilities={capabilities}
                activeCase={activeCase}
                onCaseChange={setActiveCase}
                activeTab={activeTab}
                onTabChange={setActiveTab}
                onStepSync={setActiveStep}
              />
            </div>
          </div>
        </section>

        {/* Interactive Bookshelf */}
        <section className="section shelf-band" id="shelf">
          <div className="container">
            <div className="section-header">
              <div className="eyebrow">the whole courtroom</div>
              <h2 className="display-serif section-title">
                Every role you need, on <em>one shelf.</em>
              </h2>
              <p className="section-sub">
                Hover or select any spine to inspect how Book Adalat separates deterministic rules
                from model calls.
              </p>
            </div>

            <div className="shelf-layout">
              <div>
                <div className="shelf-stage">
                  <div className="book-spines" role="tablist" aria-label="Courtroom roles">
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
                        <span className="spine-band" />
                      </button>
                    ))}
                  </div>
                  <TeacupSvg />
                </div>
                <div className="shelf-ledge" />
              </div>

              <article className="shelf-card" aria-live="polite">
                <div className="shelf-vol">{currentBook.vol}</div>
                <h3>{currentBook.title}</h3>
                <p>{currentBook.desc}</p>
                <span className="shelf-tag">{currentBook.tag}</span>
              </article>
            </div>
          </div>
        </section>

        {/* Fanned Starter Card Deck */}
        <section className="section" id="starters">
          <div className="container">
            <div className="section-header center">
              <div className="eyebrow centered">free cards</div>
              <h2 className="display-serif section-title">
                Starter decks for <em>blank-page days.</em>
              </h2>
              <p className="section-sub">
                No worked answers are leaked to the browser. Click any card to open a zero-credit
                practice trial right in the workbench.
              </p>
            </div>

            <div className="deck-grid">
              {starters.length > 0 ? (
                starters.map((card, idx) => (
                  <button
                    key={card.id}
                    type="button"
                    className="starter-card"
                    onClick={() => void launchStarterQuick(card.locale)}
                  >
                    <div>
                      <div className="starter-meta">
                        <span>NO. {idx + 1}</span>
                        <span>
                          {card.mode} · {card.locale}
                        </span>
                      </div>
                      <h3 className="starter-question" style={{ marginTop: 12 }}>
                        {card.question}
                      </h3>
                    </div>
                    <p className="starter-excerpt">{card.text}</p>
                    <span className="starter-cta">Put on trial →</span>
                  </button>
                ))
              ) : (
                <div
                  className="wb-alert info"
                  style={{ gridColumn: "1 / -1", textAlign: "center" }}
                >
                  Starter cards load from <code>GET /api/v1/starters</code> once the FastAPI
                  backend is connected via <code>VITE_API_BASE_URL</code>.
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Numbered FAQ Accordion */}
        <section className="section" id="faq" style={{ paddingTop: 32 }}>
          <div className="container">
            <div className="section-header center">
              <div className="eyebrow centered">questions</div>
              <h2 className="display-serif section-title">
                Honest notes before you <em>begin.</em>
              </h2>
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
          <PendantLampSvg />
          <h2 className="footer-headline">
            Your next trial starts <em>tonight.</em>
          </h2>
          <p className="footer-sub">
            Jot one claim or belief you want to examine honestly. It stays private to your
            anonymous session.
          </p>
          <form className="footer-form" onSubmit={(e) => void launchFooterNote(e)}>
            <input
              type="text"
              placeholder="I understand a chapter better after explaining it aloud…"
              aria-label="Personal reflection note"
              value={footerNote}
              onChange={(e) => setFooterNote(e.target.value)}
            />
            <button type="submit" className="btn-pill btn-ivory btn-sm">
              Put it on trial →
            </button>
          </form>
          {footerErr && (
            <p style={{ color: "#f2a4a9", fontSize: 13, marginTop: -38, marginBottom: 38 }}>
              {footerErr}
            </p>
          )}
          <div className="footer-meta">
            <span>Book Adalat · Built for grounded reading &amp; fair self-testing</span>
            <span>Sarvam AI backend · Cloudflare Pages frontend</span>
          </div>
          <div className="footer-watermark" aria-hidden="true">
            Book Adalat
          </div>
        </div>
      </footer>
    </>
  );
}
