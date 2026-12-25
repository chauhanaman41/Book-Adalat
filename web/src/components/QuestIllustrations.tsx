/**
 * Artist-crafted editorial reference cards & storybook illustrations
 * rendered cleanly at any DPI inside the Setup Quest.
 */

export function QuestInvitationArt() {
  return (
    <div className="q-shot">
      <div className="q-shot-frame q-parchment-scene">
        <svg viewBox="0 0 420 280" width="100%" height="100%" aria-hidden="true">
          <rect width="420" height="280" rx="14" fill="#F2EADC" />
          <circle cx="328" cy="70" r="46" fill="#F5D67A" opacity="0.22" />
          {/* Open clothbound book */}
          <path d="M52 178C92 162 138 164 172 184V232C138 214 92 212 52 228V178Z" fill="#FFFDF8" stroke="#231B16" strokeWidth="1.6" />
          <path d="M172 184C206 164 252 162 292 178V228C252 212 206 214 172 232V184Z" fill="#FCF8F0" stroke="#231B16" strokeWidth="1.6" />
          <path d="M72 192H142M72 204H136M196 192H266M196 204H250" stroke="#C5BAA9" strokeWidth="2" strokeLinecap="round" />
          {/* Crimson envelope */}
          <g transform="rotate(-7 220 120)">
            <rect x="118" y="64" width="194" height="122" rx="8" fill="#FFFDF8" stroke="#231B16" strokeWidth="1.8" />
            <path d="M118 68L215 134L312 68" fill="#F6F2EA" stroke="#231B16" strokeWidth="1.6" />
            <circle cx="215" cy="134" r="21" fill="#B8323B" />
            <circle cx="215" cy="134" r="15" fill="none" stroke="#F5D67A" strokeWidth="1.2" opacity="0.85" />
            <path d="M208 130C211 128 215 129 215 133C215 129 219 128 222 130V139C219 138 215 139 215 141C215 139 211 138 208 139V130Z" fill="#FFFDF8" />
          </g>
          {/* Brass compass */}
          <g transform="translate(332 196)">
            <circle r="30" fill="#FFFDF8" stroke="#8B6D3F" strokeWidth="3.5" />
            <circle r="22" fill="none" stroke="#D9B65B" strokeWidth="1" />
            <path d="M0 -18L5 0L0 18L-5 0Z" fill="#B8323B" />
            <path d="M0 0L5 0L0 18L-5 0Z" fill="#231B16" />
          </g>
          {/* Tiny stars */}
          <path d="M68 62L71 70L79 73L71 76L68 84L65 76L57 73L65 70Z" fill="#D9B65B" />
          <circle cx="102" cy="96" r="3" fill="#B8323B" opacity="0.45" />
          <circle cx="352" cy="128" r="3" fill="#8B6D3F" opacity="0.55" />
        </svg>
        <div className="q-shot-pointer" style={{ bottom: 18, right: 20 }}>
          your journey begins here ↗
        </div>
      </div>
      <div className="q-shot-caption">Reference · Your personal reading room awaits</div>
    </div>
  );
}

export function QuestGithubShot() {
  return (
    <div className="q-shot">
      <div className="q-shot-frame">
        <div className="q-mock-bar">
          <span className="q-dot" />
          <span className="q-dot" />
          <span className="q-dot" />
          <div className="q-url">github.com/chauhanaman41/Book-Adalat</div>
        </div>
        <div className="q-mock-body">
          <div className="q-gh-head">
            <div>
              <strong>chauhanaman41 / Book-Adalat</strong>
              <span className="q-gh-badge">Public</span>
            </div>
            <div className="q-gh-code-btn q-callout-ring">
              &lt;&gt; Code ▾
              <span className="q-hand-tag">click here!</span>
            </div>
          </div>
          <div className="q-gh-menu">
            <div className="q-gh-menu-title">Clone with HTTPS</div>
            <div className="q-gh-url-box">
              https://github.com/chauhanaman41/Book-Adalat.git
            </div>
            <div className="q-gh-hint">Or click “Download ZIP” if you don’t use Git</div>
          </div>
        </div>
      </div>
      <div className="q-shot-caption">Reference · Where to copy or download the project</div>
    </div>
  );
}

export function QuestToolsShot() {
  return (
    <div className="q-shot">
      <div className="q-shot-frame">
        <div className="q-mock-bar dark">
          <span className="q-dot" />
          <span className="q-dot" />
          <span className="q-dot" />
          <div className="q-url dark">Terminal · Check your tools</div>
        </div>
        <div className="q-term-body">
          <div>
            <span className="q-prompt">$</span> git --version
          </div>
          <div className="q-ok">✓ git ready</div>
          <div style={{ marginTop: 8 }}>
            <span className="q-prompt">$</span> uv --version
          </div>
          <div className="q-ok">✓ Python helper (uv) ready</div>
          <div style={{ marginTop: 8 }}>
            <span className="q-prompt">$</span> node --version
          </div>
          <div className="q-ok">✓ Node.js ready</div>
          <div style={{ marginTop: 8 }}>
            <span className="q-prompt">$</span> ffmpeg -version
          </div>
          <div className="q-ok q-highlight-line">✓ Voice recorder helper (ffmpeg) ready</div>
        </div>
      </div>
      <div className="q-shot-caption">Reference · Each tool replies with a version number</div>
    </div>
  );
}

export function QuestInstallShot() {
  return (
    <div className="q-shot">
      <div className="q-shot-frame">
        <div className="q-mock-bar dark">
          <span className="q-dot" />
          <span className="q-dot" />
          <span className="q-dot" />
          <div className="q-url dark">Inside the Book-Adalat folder</div>
        </div>
        <div className="q-term-body">
          <div>
            <span className="q-prompt">$</span> uv sync --python 3.12
          </div>
          <div className="q-dim">Prepared 46 packages in a few seconds</div>
          <div className="q-ok">✓ Virtual room created (.venv)</div>
          <div style={{ marginTop: 10 }}>
            <span className="q-prompt">$</span> uv run alembic upgrade head
          </div>
          <div className="q-ok q-highlight-line">
            ✓ Private notebook ready (14 tables)
          </div>
        </div>
      </div>
      <div className="q-shot-caption">Reference · Safe local setup inside the project folder</div>
    </div>
  );
}

export function QuestEnvShot() {
  return (
    <div className="q-shot">
      <div className="q-shot-frame">
        <div className="q-mock-bar">
          <span className="q-dot" />
          <span className="q-dot" />
          <span className="q-dot" />
          <div className="q-url">.env (private — never share!)</div>
        </div>
        <div className="q-env-body">
          <div className="q-env-row">APP_ENV=local</div>
          <div className="q-env-row q-env-focus">
            PROVIDER_MODE=live <span className="q-hand-inline">← switch to live</span>
          </div>
          <div className="q-env-row q-env-focus">
            SARVAM_API_KEY=your_private_key_here
          </div>
          <div className="q-env-row">DAILY_BUDGET_INR=5.00</div>
          <div className="q-env-row">SESSION_BUDGET_INR=2.00</div>
          <div className="q-env-row q-env-dim">
            # Keep .env on your laptop — never push to GitHub
          </div>
        </div>
      </div>
      <div className="q-shot-caption">Reference · Paste your own key in the private .env file</div>
    </div>
  );
}

export function QuestLaunchShot() {
  return (
    <div className="q-shot">
      <div className="q-shot-frame">
        <div className="q-mock-bar">
          <span className="q-dot" />
          <span className="q-dot" />
          <span className="q-dot" />
          <div className="q-url q-url-focus">http://127.0.0.1:8000/app</div>
        </div>
        <div className="q-mock-body" style={{ textAlign: "center", padding: "26px 18px" }}>
          <div className="q-mini-pill">● Connected to your laptop</div>
          <div
            style={{
              fontFamily: "var(--font-serif)",
              fontSize: 24,
              margin: "12px 0 8px",
              color: "var(--ink)",
            }}
          >
            Your Reading Room is awake
          </div>
          <div style={{ fontSize: 12.5, color: "var(--ink-muted)", marginBottom: 14 }}>
            Paste any page, record a short thought, or open a starter card.
          </div>
          <div className="q-mini-binder">
            <span>PASSAGE</span>
            <span>QUESTION</span>
            <span>ANSWER</span>
            <span>FEEDBACK</span>
          </div>
        </div>
      </div>
      <div className="q-shot-caption">Reference · Open this address in your browser</div>
    </div>
  );
}

export function QuestThresholdArt() {
  return (
    <div className="q-shot">
      <div className="q-shot-frame q-parchment-scene">
        <svg viewBox="0 0 420 280" width="100%" height="100%" aria-hidden="true">
          <rect width="420" height="280" rx="14" fill="#241D18" />
          <defs>
            <radialGradient id="archGlow" cx="50%" cy="62%" r="48%">
              <stop offset="0%" stopColor="#F5D67A" stopOpacity="0.68" />
              <stop offset="100%" stopColor="#241D18" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="210" cy="170" r="145" fill="url(#archGlow)" />
          {/* Warm archway */}
          <path d="M126 250V132C126 84 164 46 210 46C256 46 294 84 294 132V250H126Z" fill="#F6F2EA" stroke="#D9B65B" strokeWidth="4" />
          {/* Shelves inside archway */}
          <rect x="148" y="136" width="14" height="52" rx="2" fill="#7D202A" />
          <rect x="165" y="128" width="16" height="60" rx="2" fill="#2F4F3E" />
          <rect x="184" y="138" width="14" height="50" rx="2" fill="#283850" />
          <rect x="201" y="124" width="16" height="64" rx="2" fill="#8B6D3F" />
          <rect x="220" y="134" width="15" height="54" rx="2" fill="#2D5858" />
          <rect x="238" y="129" width="16" height="59" rx="2" fill="#9A4638" />
          <rect x="257" y="139" width="14" height="49" rx="2" fill="#52444D" />
          <rect x="142" y="188" width="136" height="8" rx="2" fill="#6D4C30" />
          {/* Hanging lantern */}
          <line x1="210" y1="48" x2="210" y2="74" stroke="#6D4C30" strokeWidth="2" />
          <path d="M196 86C196 76 202 72 210 72C218 72 224 76 224 86H196Z" fill="#B8323B" />
          <ellipse cx="210" cy="86" rx="14" ry="3.5" fill="#F5D67A" />
          {/* Stars */}
          <circle cx="74" cy="64" r="2.2" fill="#F5D67A" opacity="0.8" />
          <circle cx="348" cy="78" r="2.5" fill="#F5D67A" opacity="0.7" />
          <circle cx="332" cy="144" r="1.8" fill="#F5D67A" opacity="0.6" />
          <circle cx="88" cy="158" r="1.6" fill="#F5D67A" opacity="0.6" />
        </svg>
      </div>
      <div className="q-shot-caption">Quest complete · The doors are open</div>
    </div>
  );
}
