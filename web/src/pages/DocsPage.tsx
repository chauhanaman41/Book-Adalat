import { GITHUB_URL, type AppRoute } from "../components/NavBar.tsx";

interface DocsPageProps {
  onNavigate: (to: AppRoute) => void;
}

const TOC = [
  ["overview", "What Book Adalat is"],
  ["flow", "How a reading unfolds"],
  ["modes", "Every way to practice"],
  ["languages", "English, Hindi & Hinglish"],
  ["safety", "Privacy & credit protection"],
  ["live-results", "Verified test snapshot"],
  ["local", "Running it on your laptop"],
];

export function DocsPage({ onNavigate }: DocsPageProps) {
  return (
    <main className="docs-page">
      <div className="container docs-grid">
        <aside className="docs-toc" aria-label="Documentation sections">
          <div className="wb-binder-label" style={{ paddingLeft: 0 }}>
            Book Adalat Handbook
          </div>
          {TOC.map(([id, label]) => (
            <a key={id} href={`#${id}`}>
              {label}
            </a>
          ))}
          <div style={{ marginTop: 18, display: "grid", gap: 8 }}>
            <button
              type="button"
              className="btn-pill btn-dark btn-sm"
              onClick={() => onNavigate("/quest")}
            >
              Setup Quest →
            </button>
            <a
              className="btn-pill btn-ghost btn-sm"
              href={GITHUB_URL}
              target="_blank"
              rel="noopener noreferrer"
            >
              GitHub ↗
            </a>
          </div>
        </aside>

        <article className="docs-article">
          <div className="eyebrow">documentation</div>
          <h1 className="display-serif" style={{ fontSize: "clamp(38px, 4.8vw, 58px)", marginBottom: 18 }}>
            Everything we <em>built.</em>
          </h1>
          <p className="docs-lead">
            Book Adalat is a calm reading companion that helps you think clearly about what you read
            — one passage, one fair question, one thoughtful answer, and honest feedback grounded in
            the text.
          </p>

          <section id="overview">
            <h2>What Book Adalat is</h2>
            <p>
              Instead of dumping twenty quiz questions at you, Book Adalat slows reading down into
              one focused conversation. It separates deterministic text rules (cleaning, numbering
              sentences, checking scores, enforcing safety limits) from AI models so every response
              stays honest, grounded, and affordable.
            </p>
          </section>

          <section id="flow">
            <h2>How a reading unfolds</h2>
            <div className="docs-diagram" role="img" aria-label="Reading flow: Passage, Question, Answer, Feedback, Revisit">
              <svg
                viewBox="0 0 720 110"
                width="100%"
                style={{ display: "block", width: "100%", height: "auto" }}
              >
                {[
                  ["1", "Passage", "Tidy lines L1…Ln"],
                  ["2", "Question", "One fair challenge"],
                  ["3", "Answer", "Voice or typed"],
                  ["4", "Feedback", "Score out of 10"],
                  ["5", "Revisit", "1, 3 & 7 days later"],
                ].map(([num, label, sub], idx) => {
                  const x = idx * 144 + 6;
                  return (
                    <g key={num} transform={`translate(${x}, 10)`}>
                      <rect width="124" height="86" rx="14" fill="#FFFDF8" stroke="#D8CEBF" strokeWidth="1.4" />
                      <circle cx="24" cy="24" r="12" fill="#B8323B" />
                      <text x="24" y="28" textAnchor="middle" fill="#FFFDF8" fontSize="11" fontFamily="serif">
                        {num}
                      </text>
                      <text x="44" y="28" fill="#231B16" fontSize="14" fontFamily="Georgia, serif" fontWeight="500">
                        {label}
                      </text>
                      <text x="14" y="60" fill="#5F554D" fontSize="11" fontFamily="Inter, sans-serif">
                        {sub}
                      </text>
                      {idx < 4 && (
                        <path
                          d="M126 43H138M134 39L138 43L134 47"
                          stroke="#B8323B"
                          strokeWidth="1.6"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                      )}
                    </g>
                  );
                })}
              </svg>
            </div>
          </section>

          <section id="modes">
            <h2>Every way to practice</h2>
            <div className="docs-cards">
              <div className="docs-mini-card">
                <h3>Starter Cards</h3>
                <p>Six short practice passages (including fiction and Hindi) that open instantly with zero cost.</p>
              </div>
              <div className="docs-mini-card">
                <h3>Personal Notes</h3>
                <p>Test a belief or study habit. Feedback scores concreteness and suggests a practical next experiment instead of inventing facts.</p>
              </div>
              <div className="docs-mini-card">
                <h3>Articles &amp; Essays</h3>
                <p>Paste 40–8,000 characters to get numbered sentences and a question tied directly to a quoted line.</p>
              </div>
              <div className="docs-mini-card">
                <h3>Fiction Excerpts</h3>
                <p>Name a character and examine choices strictly from the scene you shared — no spoilers or outside guesses.</p>
              </div>
              <div className="docs-mini-card">
                <h3>Book Photos</h3>
                <p>Upload a JPEG or PNG photo after ticking consent. Camera metadata is stripped and raw images are deleted after reading.</p>
              </div>
              <div className="docs-mini-card">
                <h3>Voice Answers</h3>
                <p>Record under 30 seconds in English, Hindi, or Hinglish. Edit any misheard words before grading, or type quietly anytime.</p>
              </div>
            </div>
          </section>

          <section id="languages">
            <h2>English, Hindi &amp; Hinglish</h2>
            <p>
              Sentence splitting respects both English punctuation and Hindi dandas (। ॥). Voice
              recognition runs in mixed-language mode for natural Hinglish answers, and optional
              display captions can translate or romanize feedback on request. Same-language native
              requests reuse the existing text at zero cost.
            </p>
          </section>

          <section id="safety">
            <h2>Privacy &amp; credit protection</h2>
            <ul className="docs-list">
              <li><strong>Anonymous sessions:</strong> HttpOnly cookie sessions with CSRF checks, no public profiles, and no social feed.</li>
              <li><strong>Zero-spend defaults:</strong> New installs boot with `DAILY_BUDGET_INR=0` and `SESSION_BUDGET_INR=0` so nothing paid runs by accident.</li>
              <li><strong>Exact integer ledger:</strong> Budget reservations run atomically before any paid call using integer nano-INR ceiling math and daily/session caps.</li>
              <li><strong>On-demand audio only:</strong> No automatic text-to-speech on creation, locking, answering, or verdicts.</li>
              <li><strong>Clean erasure:</strong> Photos and voice uploads are removed right after handoff, generated audio expires in 24 hours, and deleting a series wipes every round and cached item immediately.</li>
              <li><strong>Single-provider discipline:</strong> Gemini remains disabled and unrouted — no shadow calls, double routing, or silent fallback between providers.</li>
            </ul>
          </section>

          <section id="live-results">
            <h2>Verified test snapshot</h2>
            <p>
              All numbers below come directly from real checks executed in this workspace on
              2026-12-25. Offline tests and live probes are kept strictly separate.
            </p>
            <div className="docs-table-wrap">
              <table className="docs-table">
                <thead>
                  <tr>
                    <th>Feature</th>
                    <th>Model / Tool</th>
                    <th>Result</th>
                    <th>Latency</th>
                    <th>Cost (est.)</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Questioner (Prosecutor)</td>
                    <td>sarvam-105b-conversations</td>
                    <td>Live pass (line L2)</td>
                    <td>594 ms</td>
                    <td>₹0.0052</td>
                  </tr>
                  <tr>
                    <td>Feedback (Judge)</td>
                    <td>sarvam-105b (reasoning none)</td>
                    <td>Live pass (passage_v1)</td>
                    <td>813 ms</td>
                    <td>₹0.0028</td>
                  </tr>
                  <tr>
                    <td>Photo OCR (Parse)</td>
                    <td>sarvam-vision-v1</td>
                    <td>Live submit + poll + read</td>
                    <td>686 ms submit</td>
                    <td>₹0.5000</td>
                  </tr>
                  <tr>
                    <td>Voice Input (STT)</td>
                    <td>saaras:v4 (codemix)</td>
                    <td>Live pass (2 s billed)</td>
                    <td>733 ms</td>
                    <td>₹0.0163</td>
                  </tr>
                  <tr>
                    <td>Read Aloud (TTS)</td>
                    <td>bulbul:v4-flash</td>
                    <td>Live pass (105 KB WAV)</td>
                    <td>936 ms</td>
                    <td>₹0.1160</td>
                  </tr>
                  <tr>
                    <td>Topic Check (Prism)</td>
                    <td>sarvam-prism</td>
                    <td>Live pass (addressed, 0.93)</td>
                    <td>328 ms</td>
                    <td>₹0.0003</td>
                  </tr>
                  <tr>
                    <td>Hindi Caption (Translate)</td>
                    <td>mayura:v1</td>
                    <td>Live pass (hi-IN)</td>
                    <td>938 ms</td>
                    <td>₹0.0900</td>
                  </tr>
                  <tr>
                    <td>Offline Test Suite</td>
                    <td>pytest + FFmpeg + SQLite</td>
                    <td>36 passed, 96.23% domain coverage</td>
                    <td>—</td>
                    <td>₹0.0000</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p style={{ fontSize: 13, color: "var(--ink-faint)", marginTop: 10 }}>
              Note: Live probe total for all 7 services was under ₹0.90. Setting Judge reasoning
              effort to <code>none</code> resolved the observed truncation. The earlier Judge scored 8 of 15 answers in range against a target of 13. The revised rubric awaits live validation.
            </p>
          </section>

          <section id="local">
            <h2>Running it on your laptop</h2>
            <p>
              For a guided, beginner-friendly walkthrough with reference visuals and one-click copy
              buttons, open the{" "}
              <button
                type="button"
                className="docs-inline-link"
                onClick={() => onNavigate("/quest")}
              >
                Setup Quest →
              </button>
              . Once your local server is running, open{" "}
              <a
                className="docs-inline-link"
                href="http://127.0.0.1:8000/app"
                target="_blank"
                rel="noopener noreferrer"
              >
                http://127.0.0.1:8000/app
              </a>{" "}
              or switch to the{" "}
              <button
                type="button"
                className="docs-inline-link"
                onClick={() => onNavigate("/app")}
              >
                Reading Room
              </button>
              .
            </p>
          </section>
        </article>
      </div>
    </main>
  );
}
