import { useEffect, useRef, useState } from "react";
import {
  api,
  ApiClientError,
  type Capabilities,
  type CaseSnapshot,
  type CaseSummary,
  type Locale,
  type MediaKind,
  type StarterPreview,
} from "../api.ts";

export type WorkbenchTab = "passage" | "question" | "answer" | "feedback" | "history";

interface WorkbenchProps {
  capabilities: Capabilities | null;
  backendConnected: boolean;
  activeCase: CaseSnapshot | null;
  previewStarter: StarterPreview | null;
  onCaseChange: (snap: CaseSnapshot | null) => void;
  onClearPreview: () => void;
  activeTab: WorkbenchTab;
  onTabChange: (tab: WorkbenchTab) => void;
  onStepSync: (step: number) => void;
}

const PENDING_PHASES = new Set(["parsing", "charging", "transcribing", "judging"]);

function friendlyPhase(phase: CaseSnapshot["phase"]): string {
  switch (phase) {
    case "parsing":
      return "Reading photo…";
    case "evidence_review":
      return "Check the page";
    case "charging":
      return "Preparing question…";
    case "charge_review":
      return "Review question";
    case "awaiting_defence":
      return "Ready for your answer";
    case "transcribing":
      return "Listening…";
    case "transcript_review":
      return "Check your words";
    case "judging":
      return "Reading your answer…";
    case "decided":
      return "Feedback ready";
    case "failed":
      return "Needs another try";
  }
}

export function Workbench({
  capabilities,
  backendConnected,
  activeCase,
  previewStarter,
  onCaseChange: publish,
  onClearPreview,
  activeTab,
  onTabChange,
  onStepSync,
}: WorkbenchProps) {
  const [intakeKind, setIntakeKind] = useState<"starter" | "note" | "text" | "photo">("starter");
  const [mode, setMode] = useState<"nonfiction" | "fiction">("nonfiction");
  const [subject, setSubject] = useState("");
  const [pageLocale, setPageLocale] = useState<Locale>("en-IN");
  const [courtLocale, setCourtLocale] = useState<Locale>("en-IN");
  const [noteInput, setNoteInput] = useState("");
  const [passageInput, setPassageInput] = useState("");
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [parseConsent, setParseConsent] = useState(false);
  const [scheduled, setScheduled] = useState(false);

  const [evidenceEdit, setEvidenceEdit] = useState("");
  const [chargeQuestion, setChargeQuestion] = useState("");
  const [chargeLineId, setChargeLineId] = useState<string>("");
  const [defenceText, setDefenceText] = useState("");
  const [transcriptEdit, setTranscriptEdit] = useState("");
  const [reactionConsent, setReactionConsent] = useState(false);
  const [appealText, setAppealText] = useState("");

  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [dueOnly, setDueOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<{ kind: "error" | "info"; text: string } | null>(null);

  const [audioUrls, setAudioUrls] = useState<Partial<Record<MediaKind, string>>>({});
  const [recording, setRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const alive = useRef(true);
  const requestId = useRef(0);
  const streamRef = useRef<MediaStream | null>(null);
  const urls = useRef<Partial<Record<MediaKind, string>>>({});
  const [pollSequence, setPollSequence] = useState(0);
  const [pollPaused, setPollPaused] = useState(false);
  const live = capabilities?.provider_mode === "live";
  const paidPaused = live && !capabilities.paid_available;
  function onCaseChange(next: CaseSnapshot | null) {
    if (alive.current) publish(next);
  }
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (!activeCase) return;
    if (activeCase.evidence.length > 0) {
      setEvidenceEdit(activeCase.evidence.map((l) => l.text).join(" "));
    }
    if (activeCase.charge) {
      setChargeQuestion(activeCase.charge.question);
      setChargeLineId(activeCase.charge.line_id ?? "");
    }
    if (activeCase.transcript) {
      setTranscriptEdit(activeCase.transcript);
    }
    if (activeCase.phase === "parsing" || activeCase.phase === "evidence_review") {
      onStepSync(0);
    } else if (activeCase.phase === "charging" || activeCase.phase === "charge_review") {
      onStepSync(1);
    } else if (
      activeCase.phase === "awaiting_defence" ||
      activeCase.phase === "transcribing" ||
      activeCase.phase === "transcript_review"
    ) {
      onStepSync(2);
    } else if (activeCase.phase === "judging" || activeCase.phase === "decided") {
      onStepSync(3);
    }
  }, [activeCase?.id, activeCase?.version, activeCase?.phase]);

  useEffect(() => {
    if (!activeCase) return;
    const needsPoll =
      PENDING_PHASES.has(activeCase.phase) ||
      activeCase.media.charge === "pending" ||
      activeCase.media.verdict === "pending" ||
      activeCase.captions.some((c) => c.status === "pending");
    if (!needsPoll) return;

    let cancelled = false;
    let retries = 0;
    let timer: number;
    async function poll(current: CaseSnapshot) {
      try {
        const next = await api.getCase(current.id);
        if (cancelled || !alive.current || next.id !== current.id || next.version < current.version) return;
        setPollPaused(false);
        onCaseChange(next);
        if (next.phase !== current.phase) {
          if (next.phase === "charge_review") onTabChange("question");
          if (next.phase === "evidence_review") onTabChange("passage");
          if (next.phase === "transcript_review") onTabChange("answer");
          if (next.phase === "decided") onTabChange("feedback");
        }
      } catch (err) {
        if (cancelled || !alive.current) return;
        if (retries < 3 && (!(err instanceof ApiClientError) || err.detail.retryable || err.status === 429)) {
          const seconds = err instanceof ApiClientError ? err.detail.retry_after_seconds : null;
          timer = window.setTimeout(() => void poll(current), 1000 * Math.max(seconds ?? 0, 2 ** ++retries));
        } else {
          handleError(err);
          setPollPaused(true);
        }
      }
    }
    timer = window.setTimeout(() => void poll(activeCase), 1000);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [activeCase, pollSequence]);

  function discardRecording() {
    requestId.current++;
    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (timerRef.current !== null) window.clearInterval(timerRef.current);
    if (recorder) {
      recorder.onstop = null;
      recorder.ondataavailable = null;
      if (recorder.state !== "inactive") recorder.stop();
    }
    streamRef.current?.getTracks().forEach(track => track.stop());
    streamRef.current = null;
    chunksRef.current = [];
    setRecording(false);
  }

  // Both parents key the workbench by case ID. No clip or recorder survives a switch.
  useEffect(() => {
    alive.current = true;
    window.addEventListener("pagehide", discardRecording);
    return () => {
      alive.current = false;
      window.removeEventListener("pagehide", discardRecording);
      discardRecording();
      Object.values(urls.current).forEach(url => { if (url) URL.revokeObjectURL(url); });
      urls.current = {};
    };
  }, []);

  useEffect(() => {
    if (activeTab !== "answer") discardRecording();
  }, [activeTab]);

  function keepAudio(kind: MediaKind, url: string) {
    if (!alive.current) { URL.revokeObjectURL(url); return; }
    const previous = urls.current[kind];
    if (previous) URL.revokeObjectURL(previous);
    urls.current[kind] = url;
    setAudioUrls({ ...urls.current });
  }

  useEffect(() => {
    if (activeTab === "history" && backendConnected) {
      void refreshHistory();
    }
  }, [activeTab, dueOnly, backendConnected]);

  async function refreshHistory() {
    try {
      const list = await api.listCases(dueOnly);
      setCases(list);
    } catch (err) {
      handleError(err);
    }
  }

  function handleError(err: unknown) {
    if (err instanceof ApiClientError) {
      if (err.detail.code === "backend_offline") {
        setBanner({ kind: "info", text: err.detail.message });
        return;
      }
      const resetNote = err.detail.reset_at ? " You can try again after the reset." : "";
      setBanner({ kind: "error", text: `${err.detail.message}${resetNote}` });
    } else {
      setBanner({ kind: "info", text: "Please try again in a moment." });
    }
  }

  async function runAction(fn: () => Promise<void>) {
    setBusy(true);
    setBanner(null);
    try {
      await fn();
    } catch (err) {
      handleError(err);
    } finally {
      setBusy(false);
    }
  }

  async function startRecording() {
    setBanner(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setBanner({
        kind: "info",
        text: "Voice recording isn’t available in this browser. You can simply type your answer below.",
      });
      return;
    }
    if (recorderRef.current) return;
    const id = ++requestId.current;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!alive.current || id !== requestId.current) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      streamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onerror = () => {
        discardRecording();
        setBanner({ kind: "error", text: "Recording interrupted. Try again or type your answer." });
      };
      recorder.onstop = async () => {
        if (id !== requestId.current || !alive.current) return;
        recorderRef.current = null;
        streamRef.current = null;
        stream.getTracks().forEach((t) => t.stop());
        if (timerRef.current) window.clearInterval(timerRef.current);
        setRecording(false);
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        if (!activeCase || blob.size === 0) return;
        await runAction(async () => {
          const snap = await api.submitAudioDefence(activeCase.id, activeCase.version, blob);
          onCaseChange(snap);
        });
      };
      recorderRef.current = recorder;
      setRecordSeconds(0);
      setRecording(true);
      recorder.start();
      let elapsed = 0;
      timerRef.current = window.setInterval(() => {
        setRecordSeconds(++elapsed);
        if (elapsed >= 29 && recorder.state === "recording") recorder.stop();
      }, 1000);
    } catch {
      if (id !== requestId.current) return;
      discardRecording();
      setBanner({
        kind: "info",
        text: "Microphone permission wasn’t granted. No problem — just type your answer below.",
      });
    }
  }

  async function playMedia(kind: MediaKind) {
    if (!activeCase) return;
    const role = kind === "charge" ? "prosecutor" : "judge";
    if (live && activeCase.media[kind] !== "ready" && !capabilities.speech_voices_configured[activeCase.court_locale]?.[role]) {
      setBanner({kind: "info", text: "Add a verified " + activeCase.court_locale + " " + role + " speaker in .env and restart to listen."});
      return;
    }
    await runAction(async () => {
      let snap = activeCase;
      if (snap.media[kind] !== "ready") {
        snap = await api.requestMedia(snap.id, snap.version, kind);
        onCaseChange(snap);
      }
      if (snap.media[kind] === "ready") {
        const url = await api.fetchMediaObjectUrl(snap.id, kind);
        keepAudio(kind, url);
      } else {
        setBanner({ kind: "info", text: "Preparing audio for you…" });
      }
    });
  }

  async function fetchReadyAudio(kind: MediaKind) {
    if (!activeCase) return;
    await runAction(async () => {
      const url = await api.fetchMediaObjectUrl(activeCase.id, kind);
      keepAudio(kind, url);
    });
  }

  const displayTitle = activeCase
    ? `Round ${activeCase.round + 1} · ${activeCase.mode === "reflection" ? "Personal note" : activeCase.mode === "fiction" ? "Story excerpt" : "Reading passage"}`
    : previewStarter
      ? previewStarter.title || "Starter card"
      : "Your reading binder";

  return (
    <div className="workbench" role="region" aria-label="Interactive reading binder">
      <aside className="wb-sidebar">
        <div>
          <div className="wb-binder-label">Reading Binder</div>
          <nav className="wb-nav" aria-label="Binder sections">
            {(
              [
                ["passage", "PASSAGE", activeCase?.evidence.length ? `${activeCase.evidence.length}` : ""],
                ["question", "QUESTION", activeCase?.charge || previewStarter ? "●" : ""],
                ["answer", "ANSWER", activeCase?.transcript ? "●" : ""],
                ["feedback", "FEEDBACK", activeCase?.verdict ? `${activeCase.verdict.total}/10` : ""],
                ["history", "HISTORY", ""],
              ] as [WorkbenchTab, string, string][]
            ).map(([key, label, badge]) => (
              <button
                key={key}
                type="button"
                className={`wb-tab ${activeTab === key ? "active" : ""}`}
                onClick={() => onTabChange(key)}
              >
                <span>{label}</span>
                {badge && <span className="wb-tab-badge">{badge}</span>}
              </button>
            ))}
          </nav>
        </div>

        <div className="wb-side-foot">
          <div>
            Status:{" "}
            <strong>
              {!backendConnected
                ? "Preview mode"
                : capabilities?.provider_mode === "live"
                  ? paidPaused ? "Live feedback paused" : "Live reading coach"
                  : "Practice mode"}
            </strong>
          </div>
          <div>
            Audio: <strong>Only when you click play</strong>
          </div>
          {activeCase && (
            <button
              type="button"
              className="link-subtle"
              style={{ padding: 0, textAlign: "left", color: "var(--crimson)", fontSize: 11.5 }}
              onClick={() =>
                void runAction(async () => {
                  await api.deleteSeries(activeCase.series_id);
                  onCaseChange(null);
                  discardRecording();
                  onTabChange("passage");
                  setBanner({ kind: "info", text: "This reading was removed from your notebook." });
                })
              }
            >
              Delete this reading
            </button>
          )}
        </div>
      </aside>

      <div className="wb-main">
        <div className="wb-topbar">
          <div>
            <strong style={{ fontFamily: "var(--font-serif)", fontSize: 21, fontWeight: 500 }}>
              {displayTitle}
            </strong>
            {(activeCase?.subject || previewStarter?.subject) && (
              <span style={{ marginLeft: 10, fontSize: 13, color: "var(--ink-muted)" }}>
                About {activeCase?.subject || previewStarter?.subject}
              </span>
            )}
          </div>
          <span className={`wb-phase-pill ${activeCase ? "" : "neutral"}`}>
            {activeCase ? friendlyPhase(activeCase.phase) : previewStarter ? "Starter card" : "Ready"}
          </span>
        </div>

        {!backendConnected && !banner && (
          <div className="wb-alert info">
            You’re browsing the preview right now. Pick any starter card to read it here — feedback
            on your own answers unlocks once the reading service is connected.
          </div>
        )}

        {pollPaused && <button className="btn-pill btn-ghost btn-sm" type="button" onClick={() => {
          setPollPaused(false); setBanner(null); setPollSequence(n => n + 1);
        }}>Resume checking</button>}
        {paidPaused && <div className="wb-alert info" role="status">
          {capabilities.rate_card_expired ? "Pricing has expired. Verify current rates before renewing the rate card."
            : !capabilities.budgets_configured ? "Live feedback needs positive DAILY_BUDGET_INR and SESSION_BUDGET_INR in .env. Restart the local server after editing."
            : "Your usage limit has been reached. You can still read starter cards and saved cases."}
        </div>}
        {banner && (
          <div className={`wb-alert ${banner.kind === "info" ? "info" : ""}`} role="alert">
            {banner.text}
          </div>
        )}

        {activeCase?.error && (
          <div className="wb-alert" role="alert">
            {activeCase.error.message}
            {activeCase.allowed_actions.includes("retry") && (
              <button
                type="button"
                className="btn-pill btn-crimson btn-sm"
                style={{ marginLeft: 12 }}
                disabled={busy}
                onClick={() =>
                  void runAction(async () => {
                    const snap = await api.retryCase(activeCase.id, activeCase.version);
                    onCaseChange(snap);
                  })
                }
              >
                Try again
              </button>
            )}
          </div>
        )}

        {/* PASSAGE / START */}
        {activeTab === "passage" && (
          <div style={{ display: "grid", gap: 16 }}>
            <div className="wb-intake-tabs" role="tablist" aria-label="Choose what to bring">
              {(
                [
                  ["starter", "Starter card"],
                  ["note", "My note"],
                  ["text", "Paste text"],
                  ["photo", "Book photo"],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  role="tab"
                  aria-selected={intakeKind === k}
                  className={intakeKind === k ? "active" : ""}
                  onClick={() => setIntakeKind(k)}
                >
                  {label}
                </button>
              ))}
            </div>

            {intakeKind === "starter" && (
              <div style={{ display: "grid", gap: 12 }}>
                <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-muted)" }}>
                  Open a short, ready-made reading card in English or Hindi. No upload needed.
                </p>
                <div className="wb-row">
                  <select
                    aria-label="Language"
                    className="wb-select"
                    style={{ width: 150 }}
                    value={courtLocale}
                    onChange={(e) => setCourtLocale(e.target.value as Locale)}
                  >
                    <option value="en-IN">English</option>
                    <option value="hi-IN">हिन्दी</option>
                  </select>
                  <label className="wb-checkbox">
                    <input
                      type="checkbox"
                      checked={scheduled}
                      onChange={(e) => setScheduled(e.target.checked)}
                    />
                    Remind me to revisit in 1, 3, and 7 days
                  </label>
                  <button
                    type="button"
                    className="btn-pill btn-dark"
                    disabled={busy}
                    onClick={() =>
                      void runAction(async () => {
                        onClearPreview();
                        const snap = await api.createQuick({ court_locale: courtLocale, scheduled });
                        onCaseChange(snap);
                        onTabChange("question");
                      })
                    }
                  >
                    Open starter card →
                  </button>
                  <button
                    type="button"
                    className="btn-pill btn-ghost btn-sm"
                    disabled={busy}
                    onClick={() =>
                      void runAction(async () => {
                        onClearPreview();
                        const snap = await api.createSample({
                          demo: Boolean(capabilities?.demo_clock_enabled),
                          scheduled: Boolean(capabilities?.demo_clock_enabled),
                        });
                        onCaseChange(snap);
                        onTabChange("question");
                      })
                    }
                  >
                    Try example passage
                  </button>
                </div>
              </div>
            )}

            {intakeKind === "note" && (
              <div style={{ display: "grid", gap: 12 }}>
                <div className="wb-field">
                  <label htmlFor="wb-note">Write one thought, belief, or study habit</label>
                  <textarea
                    id="wb-note"
                    className="wb-textarea"
                    placeholder="For example: I remember a chapter much better when I explain it aloud."
                    value={noteInput}
                    onChange={(e) => setNoteInput(e.target.value)}
                  />
                </div>
                <div className="wb-row">
                  <select
                    aria-label="Language"
                    className="wb-select"
                    style={{ width: 150 }}
                    value={courtLocale}
                    onChange={(e) => setCourtLocale(e.target.value as Locale)}
                  >
                    <option value="en-IN">English</option>
                    <option value="hi-IN">हिन्दी</option>
                  </select>
                  <button
                    type="button"
                    className="btn-pill btn-crimson"
                    disabled={busy || !noteInput.trim()}
                    onClick={() =>
                      void runAction(async () => {
                        onClearPreview();
                        const snap = await api.createQuick({
                          note: noteInput,
                          court_locale: courtLocale,
                          scheduled,
                        });
                        onCaseChange(snap);
                        setNoteInput("");
                        onTabChange(snap.phase === "charge_review" ? "question" : "passage");
                      })
                    }
                  >
                    Test this thought →
                  </button>
                </div>
              </div>
            )}

            {intakeKind === "text" && (
              <div style={{ display: "grid", gap: 12 }}>
                <div className="wb-row">
                  <select
                    aria-label="Type of reading"
                    className="wb-select"
                    style={{ width: 165 }}
                    value={mode}
                    onChange={(e) => setMode(e.target.value as "nonfiction" | "fiction")}
                  >
                    <option value="nonfiction">Article or essay</option>
                    <option value="fiction">Story or novel</option>
                  </select>
                  {mode === "fiction" && (
                    <input
                      className="wb-input"
                      style={{ width: 190 }}
                      placeholder="Character name (e.g. Mira)"
                      value={subject}
                      onChange={(e) => setSubject(e.target.value)}
                    />
                  )}
                  <select
                    aria-label="Passage language"
                    className="wb-select"
                    style={{ width: 140 }}
                    value={pageLocale}
                    onChange={(e) => setPageLocale(e.target.value as Locale)}
                  >
                    <option value="en-IN">English</option>
                    <option value="hi-IN">हिन्दी</option>
                  </select>
                </div>
                <div className="wb-field">
                  <label htmlFor="wb-passage">Paste a short paragraph (40 to 8,000 characters)</label>
                  <textarea
                    id="wb-passage"
                    className="wb-textarea"
                    placeholder="Paste one paragraph from an article, essay, or story…"
                    value={passageInput}
                    onChange={(e) => setPassageInput(e.target.value)}
                  />
                </div>
                <button
                  type="button"
                  className="btn-pill btn-dark"
                  style={{ justifySelf: "start" }}
                  disabled={busy || passageInput.trim().length < 40}
                  onClick={() =>
                    void runAction(async () => {
                      onClearPreview();
                      const snap = await api.createTextCase({
                        text: passageInput,
                        mode,
                        page_locale: pageLocale,
                        court_locale: courtLocale,
                        subject,
                        scheduled,
                      });
                      onCaseChange(snap);
                      setPassageInput("");
                    })
                  }
                >
                  Prepare passage →
                </button>
              </div>
            )}

            {intakeKind === "photo" && (
              <div style={{ display: "grid", gap: 12 }}>
                <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-muted)" }}>
                  Add a clear JPEG or PNG photo of one page. Personal camera details are stripped
                  automatically, and the photo is deleted right after we read its text.
                </p>
                <div className="wb-row">
                  <input
                    type="file"
                    accept="image/jpeg,image/png"
                    onChange={(e) => setPhotoFile(e.target.files?.[0] ?? null)}
                  />
                  <select
                    aria-label="Type of reading"
                    className="wb-select"
                    style={{ width: 165 }}
                    value={mode}
                    onChange={(e) => setMode(e.target.value as "nonfiction" | "fiction")}
                  >
                    <option value="nonfiction">Article or essay</option>
                    <option value="fiction">Story or novel</option>
                  </select>
                  {mode === "fiction" && (
                    <input
                      className="wb-input"
                      style={{ width: 180 }}
                      placeholder="Character name"
                      value={subject}
                      onChange={(e) => setSubject(e.target.value)}
                    />
                  )}
                </div>
                <label className="wb-checkbox">
                  <input
                    type="checkbox"
                    checked={parseConsent}
                    onChange={(e) => setParseConsent(e.target.checked)}
                  />
                  Yes, read the words from this photo
                </label>
                <button
                  type="button"
                  className="btn-pill btn-crimson"
                  style={{ justifySelf: "start" }}
                  disabled={busy || !photoFile || !parseConsent}
                  onClick={() =>
                    photoFile &&
                    void runAction(async () => {
                      onClearPreview();
                      const snap = await api.createPhotoCase({
                        file: photoFile,
                        parse: parseConsent,
                        mode,
                        page_locale: pageLocale,
                        court_locale: courtLocale,
                        subject,
                        scheduled,
                      });
                      onCaseChange(snap);
                    })
                  }
                >
                  Read page &amp; continue →
                </button>
              </div>
            )}

            {activeCase?.note && (
              <div className="quote-callout">
                <div
                  style={{
                    fontSize: 11,
                    fontStyle: "normal",
                    color: "var(--crimson)",
                    marginBottom: 4,
                  }}
                >
                  Your note
                </div>
                {activeCase.note}
              </div>
            )}

            {!activeCase && previewStarter && (
              <div className="quote-callout">
                <div
                  style={{
                    fontSize: 11,
                    fontStyle: "normal",
                    color: "var(--crimson)",
                    marginBottom: 4,
                  }}
                >
                  Selected starter card
                </div>
                {previewStarter.text}
              </div>
            )}

            {activeCase && activeCase.evidence.length > 0 && (
              <div
                style={{
                  display: "grid",
                  gap: 10,
                  borderTop: "1px solid var(--hairline)",
                  paddingTop: 14,
                }}
              >
                <div style={{ fontSize: 12.5, fontWeight: 600, color: "var(--ink-muted)" }}>
                  Your passage ({activeCase.evidence.length} short lines)
                </div>
                <div className="evidence-list">
                  {activeCase.evidence.map((line) => (
                    <div
                      key={line.id}
                      className={`evidence-line ${activeCase.charge?.line_id === line.id ? "pinned" : ""}`}
                    >
                      <span className="evidence-id">{line.id}</span>
                      <span>{line.text}</span>
                    </div>
                  ))}
                </div>

                {activeCase.allowed_actions.includes("evidence") && (
                  <div style={{ display: "grid", gap: 8 }}>
                    <textarea
                      className="wb-textarea"
                      style={{ minHeight: 70 }}
                      value={evidenceEdit}
                      onChange={(e) => setEvidenceEdit(e.target.value)}
                      aria-label="Edit passage text"
                    />
                    <button
                      type="button"
                      className="btn-pill btn-dark btn-sm"
                      style={{ justifySelf: "start" }}
                      disabled={busy}
                      onClick={() =>
                        void runAction(async () => {
                          const snap = await api.replaceEvidence(
                            activeCase.id,
                            activeCase.version,
                            evidenceEdit,
                          );
                          onCaseChange(snap);
                          setBanner({ kind: "info", text: "Saved. Preparing one question for you…" });
                        })
                      }
                    >
                      Save passage &amp; get question →
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* QUESTION */}
        {activeTab === "question" && (
          <div style={{ display: "grid", gap: 16 }}>
            {!activeCase && previewStarter && (
              <>
                <div className="quote-callout">{previewStarter.text}</div>
                <div style={{ fontFamily: "var(--font-serif)", fontSize: 25, lineHeight: 1.32 }}>
                  {previewStarter.question}
                </div>
                <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-muted)" }}>
                  Think about how you’d answer using the exact sentences above. Connect the reading
                  service whenever you’re ready for feedback.
                </p>
              </>
            )}

            {!activeCase && !previewStarter && (
              <p style={{ color: "var(--ink-muted)" }}>
                Choose a starter card or paste a passage first, and your question will appear here.
              </p>
            )}

            {activeCase?.phase === "charging" && (
              <div className="wb-alert info">Reading carefully to ask one fair question…</div>
            )}

            {activeCase?.charge && (
              <>
                {activeCase.charge.quote && (
                  <div className="quote-callout">
                    <div
                      style={{
                        fontSize: 11,
                        fontStyle: "normal",
                        color: "var(--crimson)",
                        marginBottom: 4,
                      }}
                    >
                      From line {activeCase.charge.line_id}
                    </div>
                    “{activeCase.charge.quote}”
                  </div>
                )}
                <div style={{ fontFamily: "var(--font-serif)", fontSize: 25, lineHeight: 1.32 }}>
                  {activeCase.charge.question}
                </div>

                {activeCase.allowed_actions.includes("charge") && (
                  <div
                    style={{
                      display: "grid",
                      gap: 10,
                      padding: 14,
                      borderRadius: 12,
                      background: "var(--bg-paper)",
                    }}
                  >
                    <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                      Want to focus on a different line or rephrase the question?
                    </div>
                    <div className="wb-row">
                      {activeCase.mode !== "reflection" && (
                        <select
                          aria-label="Choose line"
                          className="wb-select"
                          style={{ width: 96 }}
                          value={chargeLineId}
                          onChange={(e) => setChargeLineId(e.target.value)}
                        >
                          {activeCase.evidence.map((line) => (
                            <option key={line.id} value={line.id}>
                              {line.id}
                            </option>
                          ))}
                        </select>
                      )}
                      <input
                        className="wb-input"
                        style={{ flex: 1 }}
                        value={chargeQuestion}
                        onChange={(e) => setChargeQuestion(e.target.value)}
                        aria-label="Edit question"
                      />
                      <button
                        type="button"
                        className="btn-pill btn-ghost btn-sm"
                        disabled={busy}
                        onClick={() =>
                          void runAction(async () => {
                            const snap = await api.editCharge(
                              activeCase.id,
                              activeCase.version,
                              chargeQuestion,
                              activeCase.mode === "reflection" ? null : chargeLineId,
                            );
                            onCaseChange(snap);
                          })
                        }
                      >
                        Update
                      </button>
                    </div>
                  </div>
                )}

                <div className="wb-row">
                  {activeCase.allowed_actions.includes("lock") && (
                    <button
                      type="button"
                      className="btn-pill btn-dark"
                      disabled={busy}
                      onClick={() =>
                        void runAction(async () => {
                          const snap = await api.lockCharge(activeCase.id, activeCase.version);
                          onCaseChange(snap);
                          onTabChange("answer");
                        })
                      }
                    >
                      Answer by voice or typing →
                    </button>
                  )}
                  {[
                    "awaiting_defence",
                    "transcribing",
                    "transcript_review",
                    "judging",
                    "decided",
                  ].includes(activeCase.phase) && (
                    <>
                      <button
                        type="button"
                        className="btn-pill btn-ghost btn-sm"
                        disabled={busy}
                        onClick={() => void playMedia("charge")}
                      >
                        {activeCase.media.charge === "pending"
                          ? "Preparing audio…"
                          : "Listen to question"}
                      </button>
                      {activeCase.media.charge === "ready" && !audioUrls.charge && (
                        <button
                          type="button"
                          className="btn-pill btn-ghost btn-sm"
                          onClick={() => void fetchReadyAudio("charge")}
                        >
                          Play audio
                        </button>
                      )}
                      {audioUrls.charge && (
                        <audio className="audio-player" controls src={audioUrls.charge} />
                      )}
                    </>
                  )}
                </div>

                {activeCase.allowed_actions.includes("answer") && (
                  <div
                    style={{
                      display: "grid",
                      gap: 10,
                      borderTop: "1px solid var(--hairline)",
                      paddingTop: 14,
                    }}
                  >
                    <label
                      htmlFor="wb-quick-ans"
                      style={{ fontSize: 12.5, fontWeight: 600, color: "var(--ink-muted)" }}
                    >
                      Or write your answer right here
                    </label>
                    <textarea
                      id="wb-quick-ans"
                      className="wb-textarea"
                      placeholder="Explain your answer in your own words…"
                      value={defenceText}
                      onChange={(e) => setDefenceText(e.target.value)}
                    />
                    <div className="wb-row">
                      {capabilities?.prism_enabled && (
                        <label className="wb-checkbox">
                          <input
                            type="checkbox"
                            checked={reactionConsent}
                            onChange={(e) => setReactionConsent(e.target.checked)}
                          />
                          Also check if my answer stayed on topic
                        </label>
                      )}
                      <button
                        type="button"
                        className="btn-pill btn-crimson"
                        disabled={busy || recording || !defenceText.trim()}
                        onClick={() =>
                          void runAction(async () => {
                            const snap = await api.submitAnswer(
                              activeCase.id,
                              activeCase.version,
                              defenceText,
                              reactionConsent,
                            );
                            onCaseChange(snap);
                            setDefenceText("");
                            onTabChange("feedback");
                          })
                        }
                      >
                        Get feedback →
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* ANSWER */}
        {activeTab === "answer" && (
          <div style={{ display: "grid", gap: 16 }}>
            {!activeCase && (
              <p style={{ color: "var(--ink-muted)" }}>
                Pick a question first, then record a short voice note or type your answer here.
              </p>
            )}
            {activeCase?.phase === "transcribing" && (
              <div className="wb-alert info">Turning your voice note into text…</div>
            )}
            {activeCase && activeCase.allowed_actions.includes("defences") && (
              <div style={{ display: "grid", gap: 12 }}>
                <div className="wb-row">
                  <button
                    type="button"
                    className={`btn-pill ${recording ? "btn-crimson" : "btn-dark"}`}
                    onClick={() => (recording ? recorderRef.current?.stop() : void startRecording())}
                    disabled={busy || capabilities?.recording_available === false}
                  >
                    {recording
                      ? `Stop recording (${recordSeconds}s / 29s)`
                      : capabilities?.recording_available === false ? "Install FFmpeg to record" : "Record a short answer"}
                  </button>
                  <span style={{ fontSize: 12.5, color: "var(--ink-faint)" }}>
                    Up to 29 seconds, or type below.
                  </span>
                </div>
                <textarea
                  className="wb-textarea"
                  placeholder="Type your answer in English, Hindi, or Hinglish…"
                  value={defenceText}
                  onChange={(e) => setDefenceText(e.target.value)}
                />
                <button
                  type="button"
                  className="btn-pill btn-ghost"
                  style={{ justifySelf: "start" }}
                  disabled={busy || recording || !defenceText.trim()}
                  onClick={() =>
                    void runAction(async () => {
                      const snap = await api.submitTextDefence(
                        activeCase.id,
                        activeCase.version,
                        defenceText,
                      );
                      onCaseChange(snap);
                      setDefenceText("");
                    })
                  }
                >
                  Review my answer →
                </button>
              </div>
            )}

            {activeCase?.phase === "transcript_review" && (
              <div
                style={{
                  display: "grid",
                  gap: 10,
                  borderTop: "1px solid var(--hairline)",
                  paddingTop: 14,
                }}
              >
                <label
                  htmlFor="wb-tr"
                  style={{ fontSize: 12.5, fontWeight: 600, color: "var(--ink-muted)" }}
                >
                  Make any quick fixes before we read your answer
                </label>
                <textarea
                  id="wb-tr"
                  className="wb-textarea"
                  value={transcriptEdit}
                  onChange={(e) => setTranscriptEdit(e.target.value)}
                />
                <div className="wb-row">
                  {capabilities?.prism_enabled && (
                    <label className="wb-checkbox">
                      <input
                        type="checkbox"
                        checked={reactionConsent}
                        onChange={(e) => setReactionConsent(e.target.checked)}
                      />
                      Also check if I stayed on topic
                    </label>
                  )}
                  <button
                    type="button"
                    className="btn-pill btn-crimson"
                    disabled={busy || !transcriptEdit.trim()}
                    onClick={() =>
                      void runAction(async () => {
                        const snap = await api.confirmTranscript(
                          activeCase.id,
                          activeCase.version,
                          transcriptEdit,
                          reactionConsent,
                        );
                        onCaseChange(snap);
                        onTabChange("feedback");
                      })
                    }
                  >
                    Submit &amp; see feedback →
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* FEEDBACK */}
        {activeTab === "feedback" && (
          <div style={{ display: "grid", gap: 16 }}>
            {!activeCase && (
              <p style={{ color: "var(--ink-muted)" }}>
                Once you share an answer, clear feedback and your next step will appear here.
              </p>
            )}
            {activeCase?.phase === "judging" && (
              <div className="wb-alert info">Reading your answer carefully…</div>
            )}
            {activeCase?.verdict && (
              <>
                <div className="wb-row" style={{ justifyContent: "space-between" }}>
                  <span
                    style={{
                      fontSize: 12,
                      color: "var(--ink-faint)",
                      letterSpacing: "0.06em",
                      textTransform: "uppercase",
                    }}
                  >
                    {activeCase.verdict.rubric === "reflection_v1"
                      ? "Personal reflection"
                      : "Passage check"}
                  </span>
                  {activeCase.reaction && (
                    <span className="wb-phase-pill neutral">
                      {activeCase.reaction === "addressed"
                        ? "Stayed on topic"
                        : "Could be more direct"}
                    </span>
                  )}
                </div>

                <div className="verdict-grid">
                  <div className="score-tile">
                    <span>Focus</span>
                    <strong>{activeCase.verdict.relevance}/4</strong>
                  </div>
                  <div className="score-tile">
                    <span>
                      {activeCase.verdict.rubric === "reflection_v1" ? "Concrete" : "Details"}
                    </span>
                    <strong>
                      {activeCase.verdict.rubric === "reflection_v1"
                        ? activeCase.verdict.specificity
                        : activeCase.verdict.evidence}
                      /3
                    </strong>
                  </div>
                  <div className="score-tile">
                    <span>Reasoning</span>
                    <strong>{activeCase.verdict.reasoning}/3</strong>
                  </div>
                  <div className="score-tile total">
                    <span>Total</span>
                    <strong>{activeCase.verdict.total}/10</strong>
                  </div>
                </div>

                <div style={{ display: "grid", gap: 10, fontSize: 14 }}>
                  <div>
                    <strong>What worked well:</strong> {activeCase.verdict.strength}
                  </div>
                  {activeCase.verdict.missed_quote && (
                    <div className="quote-callout">
                      <div
                        style={{
                          fontSize: 11,
                          fontStyle: "normal",
                          color: "var(--crimson)",
                          marginBottom: 4,
                        }}
                      >
                        One line you missed ({activeCase.verdict.missed_id})
                      </div>
                      “{activeCase.verdict.missed_quote}”
                    </div>
                  )}
                  <div>
                    <strong>Suggestion:</strong> {activeCase.verdict.feedback}
                  </div>
                  <div>
                    <strong>
                      {activeCase.verdict.rubric === "reflection_v1"
                        ? "Try this next:"
                        : "What to look for next:"}
                    </strong>{" "}
                    {activeCase.verdict.next_read}
                  </div>
                </div>

                <div className="wb-row">
                  <button
                    type="button"
                    className="btn-pill btn-ghost btn-sm"
                    disabled={busy}
                    onClick={() => void playMedia("verdict")}
                  >
                    {activeCase.media.verdict === "pending"
                      ? "Preparing audio…"
                      : "Listen to feedback"}
                  </button>
                  {activeCase.media.verdict === "ready" && !audioUrls.verdict && (
                    <button
                      type="button"
                      className="btn-pill btn-ghost btn-sm"
                      onClick={() => void fetchReadyAudio("verdict")}
                    >
                      Play audio
                    </button>
                  )}
                  {audioUrls.verdict && (
                    <audio className="audio-player" controls src={audioUrls.verdict} />
                  )}
                  <button
                    type="button"
                    className="btn-pill btn-ghost btn-sm"
                    disabled={busy || !capabilities?.captions_enabled}
                    title={capabilities?.captions_enabled ? undefined : "Set CAPTIONS_ENABLED=true to translate"}
                    onClick={() =>
                      void runAction(async () => {
                        const target: Locale =
                          activeCase.court_locale === "en-IN" ? "hi-IN" : "en-IN";
                        const snap = await api.requestCaptions(
                          activeCase.id,
                          activeCase.version,
                          "verdict",
                          target,
                          target === "hi-IN",
                        );
                        onCaseChange(snap);
                      })
                    }
                  >
                    {activeCase.court_locale === "en-IN" ? "Read in Hinglish" : "Read in English"}
                  </button>
                </div>

                {activeCase.captions.map((c, idx) => (
                  <div
                    key={`${c.kind}-${c.target_locale}-${c.romanize}-${idx}`}
                    className="caption-box"
                  >
                    <strong>
                      {c.target_locale === "hi-IN"
                        ? c.romanize
                          ? "Hinglish"
                          : "हिन्दी"
                        : "English"}
                      :
                    </strong>{" "}
                    {c.text ?? "Preparing translation…"}
                  </div>
                ))}

                {activeCase.next_due_at && (
                  <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                    Suggested revisit:{" "}
                    <strong>{new Date(activeCase.next_due_at).toLocaleDateString()}</strong>{" "}
                    {activeCase.is_due ? "(Ready now)" : "(Coming up)"}
                  </div>
                )}

                <div
                  className="wb-row"
                  style={{ borderTop: "1px solid var(--hairline)", paddingTop: 14 }}
                >
                  {activeCase.allowed_actions.includes("advance") && (
                    <button
                      type="button"
                      className="btn-pill btn-ghost btn-sm"
                      disabled={busy}
                      onClick={() =>
                        void runAction(async () => {
                          const snap = await api.advanceDemo(activeCase.id, activeCase.version);
                          onCaseChange(snap);
                        })
                      }
                    >
                      Skip ahead to revisit day
                    </button>
                  )}
                  {activeCase.allowed_actions.includes("appeals") && (
                    <>
                      {activeCase.mode !== "reflection" && (
                        <input
                          className="wb-input"
                          style={{ maxWidth: 250 }}
                          placeholder="Optional new paragraph…"
                          value={appealText}
                          onChange={(e) => setAppealText(e.target.value)}
                        />
                      )}
                      <button
                        type="button"
                        className="btn-pill btn-dark btn-sm"
                        disabled={busy}
                        onClick={() =>
                          void runAction(async () => {
                            const snap = await api.createAppeal(
                              activeCase.id,
                              activeCase.version,
                              appealText.trim() || undefined,
                            );
                            onCaseChange(snap);
                            setAppealText("");
                            onTabChange(snap.phase === "evidence_review" ? "passage" : "question");
                          })
                        }
                      >
                        Try round {activeCase.round + 2} →
                      </button>
                    </>
                  )}
                </div>
              </>
            )}
          </div>
        )}

        {/* HISTORY */}
        {activeTab === "history" && (
          <div style={{ display: "grid", gap: 14 }}>
            {!backendConnected ? (
              <p style={{ color: "var(--ink-muted)", fontSize: 14 }}>
                Your saved readings will appear here once the reading service is connected. Nothing
                is shared publicly.
              </p>
            ) : (
              <>
                <div className="wb-row" style={{ justifyContent: "space-between" }}>
                  <label className="wb-checkbox">
                    <input
                      type="checkbox"
                      checked={dueOnly}
                      onChange={(e) => setDueOnly(e.target.checked)}
                    />
                    Ready to revisit only
                  </label>
                  <button
                    type="button"
                    className="btn-pill btn-ghost btn-sm"
                    onClick={() => void refreshHistory()}
                  >
                    Refresh
                  </button>
                </div>
                {cases.length === 0 ? (
                  <p style={{ color: "var(--ink-muted)", fontSize: 14 }}>
                    No readings saved yet. Start with any free card above!
                  </p>
                ) : (
                  <div className="history-list">
                    {cases.map((item) => (
                      <div key={item.id} className="history-row">
                        <div>
                          <strong>
                            {item.mode === "reflection"
                              ? "Personal note"
                              : item.mode === "fiction"
                                ? "Story"
                                : "Article"}{" "}
                            · Round {item.round + 1}
                          </strong>
                          <div style={{ fontSize: 11.5, color: "var(--ink-faint)" }}>
                            {friendlyPhase(item.phase as CaseSnapshot["phase"])}
                            {item.is_due ? " · Ready to revisit" : ""}
                          </div>
                        </div>
                        <div className="wb-row">
                          <button
                            type="button"
                            className="btn-pill btn-ghost btn-sm"
                            onClick={() =>
                              void runAction(async () => {
                                const snap = await api.getCase(item.id);
                                onCaseChange(snap);
                                onTabChange(
                                  snap.verdict ? "feedback" : snap.charge ? "question" : "passage",
                                );
                              })
                            }
                          >
                            Open
                          </button>
                          <button
                            type="button"
                            className="btn-pill btn-ghost btn-sm"
                            style={{ color: "var(--crimson)" }}
                            onClick={() =>
                              void runAction(async () => {
                                await api.deleteSeries(item.series_id);
                                if (activeCase?.series_id === item.series_id) onCaseChange(null);
                                await refreshHistory();
                              })
                            }
                          >
                            Delete
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
