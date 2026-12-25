import { useEffect, useRef, useState } from "react";
import {
  api,
  ApiClientError,
  type Capabilities,
  type CaseSnapshot,
  type CaseSummary,
  type Locale,
  type MediaKind,
} from "../api.ts";

export type WorkbenchTab = "passage" | "charge" | "defence" | "verdict" | "history";

interface WorkbenchProps {
  capabilities: Capabilities | null;
  activeCase: CaseSnapshot | null;
  onCaseChange: (snap: CaseSnapshot | null) => void;
  activeTab: WorkbenchTab;
  onTabChange: (tab: WorkbenchTab) => void;
  onStepSync: (step: number) => void;
}

const PENDING_PHASES = new Set(["parsing", "charging", "transcribing", "judging"]);

export function Workbench({
  capabilities,
  activeCase,
  onCaseChange,
  activeTab,
  onTabChange,
  onStepSync,
}: WorkbenchProps) {
  const [intakeKind, setIntakeKind] = useState<"quick" | "note" | "text" | "photo">("quick");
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
  const timerRef = useRef<number | null>(null);

  // Sync local draft fields cleanly whenever active case changes.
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

  // Poll pending core jobs or pending media assets cleanly.
  useEffect(() => {
    if (!activeCase) return;
    const needsPoll =
      PENDING_PHASES.has(activeCase.phase) ||
      activeCase.media.charge === "pending" ||
      activeCase.media.verdict === "pending" ||
      activeCase.captions.some((c) => c.status === "pending");
    if (!needsPoll) return;

    const timer = window.setTimeout(async () => {
      try {
        const next = await api.getCase(activeCase.id);
        onCaseChange(next);
        if (next.phase === "charge_review" && activeCase.phase === "charging") {
          onTabChange("charge");
        } else if (next.phase === "evidence_review" && activeCase.phase === "parsing") {
          onTabChange("passage");
        } else if (next.phase === "transcript_review" && activeCase.phase === "transcribing") {
          onTabChange("defence");
        } else if (next.phase === "decided" && activeCase.phase === "judging") {
          onTabChange("verdict");
        }
      } catch (err) {
        setBanner({ kind: "error", text: err instanceof Error ? err.message : "Polling failed." });
      }
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [activeCase]);

  // Clean up object URLs on unmount.
  useEffect(() => {
    return () => {
      Object.values(audioUrls).forEach((u) => {
        if (u) URL.revokeObjectURL(u);
      });
      if (timerRef.current) window.clearInterval(timerRef.current);
    };
  }, []);

  // Load history when tab is opened.
  useEffect(() => {
    if (activeTab === "history") {
      void refreshHistory();
    }
  }, [activeTab, dueOnly]);

  async function refreshHistory() {
    try {
      const list = await api.listCases(dueOnly);
      setCases(list);
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Could not load history." });
    }
  }

  function handleError(err: unknown) {
    if (err instanceof ApiClientError) {
      const resetNote = err.detail.reset_at ? ` Resets at ${err.detail.reset_at}.` : "";
      setBanner({ kind: "error", text: `${err.detail.message}${resetNote}` });
    } else {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Action failed." });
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
        text: "Microphone recording is unavailable in this browser. Type your defence below instead.",
      });
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = async () => {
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
      timerRef.current = window.setInterval(() => {
        setRecordSeconds((prev) => {
          if (prev >= 28) {
            recorder.stop();
            return 28;
          }
          return prev + 1;
        });
      }, 1000);
    } catch {
      setBanner({
        kind: "info",
        text: "Microphone access was denied. You can type your defence directly with zero audio cost.",
      });
    }
  }

  function stopRecording() {
    recorderRef.current?.stop();
  }

  async function playMedia(kind: MediaKind) {
    if (!activeCase) return;
    await runAction(async () => {
      let snap = activeCase;
      if (snap.media[kind] !== "ready") {
        snap = await api.requestMedia(snap.id, snap.version, kind);
        onCaseChange(snap);
      }
      if (snap.media[kind] === "ready") {
        const url = await api.fetchMediaObjectUrl(snap.id, kind);
        setAudioUrls((prev) => ({ ...prev, [kind]: url }));
      } else {
        setBanner({ kind: "info", text: `Preparing ${kind} audio on demand…` });
      }
    });
  }

  async function fetchReadyAudio(kind: MediaKind) {
    if (!activeCase) return;
    await runAction(async () => {
      const url = await api.fetchMediaObjectUrl(activeCase.id, kind);
      setAudioUrls((prev) => ({ ...prev, [kind]: url }));
    });
  }

  return (
    <div className="workbench" role="region" aria-label="Book Adalat courtroom workbench">
      <aside className="wb-sidebar">
        <div>
          <div className="wb-binder-label">Courtroom Binder</div>
          <nav className="wb-nav" aria-label="Workbench sections">
            {(
              [
                ["passage", "PASSAGE", activeCase?.evidence.length ? `${activeCase.evidence.length}` : ""],
                ["charge", "CHARGE", activeCase?.charge ? "●" : ""],
                ["defence", "DEFENCE", activeCase?.transcript ? "●" : ""],
                ["verdict", "VERDICT", activeCase?.verdict ? `${activeCase.verdict.total}/10` : ""],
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
            Mode:{" "}
            <strong>{capabilities?.provider_mode === "live" ? "Live Sarvam" : "Local practice"}</strong>
          </div>
          <div>
            Paid API:{" "}
            <strong>{capabilities?.paid_available ? "Budget open" : "Zero-spend mode"}</strong>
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
                  setAudioUrls({});
                  onTabChange("passage");
                  setBanner({ kind: "info", text: "Case series permanently erased." });
                })
              }
            >
              Delete current series
            </button>
          )}
        </div>
      </aside>

      <div className="wb-main">
        <div className="wb-topbar">
          <div>
            <strong style={{ fontFamily: "var(--font-serif)", fontSize: 20, fontWeight: 500 }}>
              {activeCase
                ? `Case Round ${activeCase.round} · ${activeCase.mode}`
                : "Open a new reading trial"}
            </strong>
            {activeCase?.subject && (
              <span style={{ marginLeft: 10, fontSize: 13, color: "var(--ink-muted)" }}>
                Subject: {activeCase.subject}
              </span>
            )}
          </div>
          <span className={`wb-phase-pill ${activeCase ? "" : "neutral"}`}>
            {activeCase ? activeCase.phase.replace("_", " ") : "ready"}
          </span>
        </div>

        {banner && (
          <div className={`wb-alert ${banner.kind === "info" ? "info" : ""}`} role="alert">
            {banner.text}
          </div>
        )}

        {activeCase?.error && (
          <div className="wb-alert" role="alert">
            <strong>{activeCase.error.code}:</strong> {activeCase.error.message}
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
                Retry step
              </button>
            )}
          </div>
        )}

        {/* PASSAGE / INTAKE */}
        {activeTab === "passage" && (
          <div style={{ display: "grid", gap: 16 }}>
            <div className="wb-intake-tabs" role="tablist" aria-label="Case source">
              {(
                [
                  ["quick", "Starter"],
                  ["note", "My note"],
                  ["text", "Paste text"],
                  ["photo", "Photo OCR"],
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

            {intakeKind === "quick" && (
              <div style={{ display: "grid", gap: 12 }}>
                <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-muted)" }}>
                  Free prepared challenge cards require zero provider calls to open. Choose your
                  courtroom language and step right into the charge.
                </p>
                <div className="wb-row">
                  <select
                    aria-label="Court locale"
                    className="wb-select"
                    style={{ width: 150 }}
                    value={courtLocale}
                    onChange={(e) => setCourtLocale(e.target.value as Locale)}
                  >
                    <option value="en-IN">English (IN)</option>
                    <option value="hi-IN">हिन्दी (IN)</option>
                  </select>
                  <label className="wb-checkbox">
                    <input
                      type="checkbox"
                      checked={scheduled}
                      onChange={(e) => setScheduled(e.target.checked)}
                    />
                    Schedule 1/3/7-day review
                  </label>
                  <button
                    type="button"
                    className="btn-pill btn-dark"
                    disabled={busy}
                    onClick={() =>
                      void runAction(async () => {
                        const snap = await api.createQuick({ court_locale: courtLocale, scheduled });
                        onCaseChange(snap);
                        onTabChange("charge");
                      })
                    }
                  >
                    Open starter trial →
                  </button>
                  <button
                    type="button"
                    className="btn-pill btn-ghost btn-sm"
                    disabled={busy}
                    onClick={() =>
                      void runAction(async () => {
                        const snap = await api.createSample({
                          demo: Boolean(capabilities?.demo_clock_enabled),
                          scheduled: Boolean(capabilities?.demo_clock_enabled),
                        });
                        onCaseChange(snap);
                        onTabChange("charge");
                      })
                    }
                  >
                    Load sample case
                  </button>
                </div>
              </div>
            )}

            {intakeKind === "note" && (
              <div style={{ display: "grid", gap: 12 }}>
                <div className="wb-field">
                  <label htmlFor="wb-note">One personal thought or learning belief (1–1500 chars)</label>
                  <textarea
                    id="wb-note"
                    className="wb-textarea"
                    placeholder="e.g., I learn best when I summarize a chapter aloud after reading it."
                    value={noteInput}
                    onChange={(e) => setNoteInput(e.target.value)}
                  />
                </div>
                <div className="wb-row">
                  <select
                    aria-label="Court locale"
                    className="wb-select"
                    style={{ width: 150 }}
                    value={courtLocale}
                    onChange={(e) => setCourtLocale(e.target.value as Locale)}
                  >
                    <option value="en-IN">English (IN)</option>
                    <option value="hi-IN">हिन्दी (IN)</option>
                  </select>
                  <button
                    type="button"
                    className="btn-pill btn-crimson"
                    disabled={busy || !noteInput.trim()}
                    onClick={() =>
                      void runAction(async () => {
                        const snap = await api.createQuick({
                          note: noteInput,
                          court_locale: courtLocale,
                          scheduled,
                        });
                        onCaseChange(snap);
                        setNoteInput("");
                        onTabChange(snap.phase === "charge_review" ? "charge" : "passage");
                      })
                    }
                  >
                    Put note on trial →
                  </button>
                </div>
              </div>
            )}

            {intakeKind === "text" && (
              <div style={{ display: "grid", gap: 12 }}>
                <div className="wb-row">
                  <select
                    aria-label="Mode"
                    className="wb-select"
                    style={{ width: 140 }}
                    value={mode}
                    onChange={(e) => setMode(e.target.value as "nonfiction" | "fiction")}
                  >
                    <option value="nonfiction">Nonfiction</option>
                    <option value="fiction">Fiction</option>
                  </select>
                  {mode === "fiction" && (
                    <input
                      className="wb-input"
                      style={{ width: 180 }}
                      placeholder="Character / subject"
                      value={subject}
                      onChange={(e) => setSubject(e.target.value)}
                    />
                  )}
                  <select
                    aria-label="Page locale"
                    className="wb-select"
                    style={{ width: 140 }}
                    value={pageLocale}
                    onChange={(e) => setPageLocale(e.target.value as Locale)}
                  >
                    <option value="en-IN">Page: en-IN</option>
                    <option value="hi-IN">Page: hi-IN</option>
                  </select>
                </div>
                <div className="wb-field">
                  <label htmlFor="wb-passage">Paste one page (40–8,000 characters, bypasses OCR)</label>
                  <textarea
                    id="wb-passage"
                    className="wb-textarea"
                    placeholder="Paste a short paragraph from an article, essay, or public-domain chapter…"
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
                  Segment evidence →
                </button>
              </div>
            )}

            {intakeKind === "photo" && (
              <div style={{ display: "grid", gap: 12 }}>
                <p style={{ margin: 0, fontSize: 13, color: "var(--ink-muted)" }}>
                  Upload a JPEG or PNG page (max 8 MB / 16 MP). EXIF metadata is stripped before OCR,
                  and raw uploads are deleted right after handoff.
                </p>
                <div className="wb-row">
                  <input
                    type="file"
                    accept="image/jpeg,image/png"
                    onChange={(e) => setPhotoFile(e.target.files?.[0] ?? null)}
                  />
                  <select
                    className="wb-select"
                    style={{ width: 140 }}
                    value={mode}
                    onChange={(e) => setMode(e.target.value as "nonfiction" | "fiction")}
                  >
                    <option value="nonfiction">Nonfiction</option>
                    <option value="fiction">Fiction</option>
                  </select>
                  {mode === "fiction" && (
                    <input
                      className="wb-input"
                      style={{ width: 170 }}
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
                  I consent to run Parse OCR on this photo (<code>parse=true</code>)
                </label>
                <button
                  type="button"
                  className="btn-pill btn-crimson"
                  style={{ justifySelf: "start" }}
                  disabled={busy || !photoFile || !parseConsent}
                  onClick={() =>
                    photoFile &&
                    void runAction(async () => {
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
                  Parse page &amp; review →
                </button>
              </div>
            )}

            {activeCase?.note && (
              <div className="quote-callout">
                <div style={{ fontSize: 10.5, letterSpacing: "0.14em", textTransform: "uppercase", fontStyle: "normal", color: "var(--crimson)", marginBottom: 4 }}>
                  Private reflection note
                </div>
                {activeCase.note}
              </div>
            )}

            {activeCase && activeCase.evidence.length > 0 && (
              <div style={{ display: "grid", gap: 10, borderTop: "1px solid var(--hairline)", paddingTop: 14 }}>
                <div style={{ fontSize: 12, fontWeight: 600, color: "var(--ink-muted)" }}>
                  Approved Evidence ({activeCase.evidence.length} lines · source: {activeCase.source})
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
                      style={{ minHeight: 72 }}
                      value={evidenceEdit}
                      onChange={(e) => setEvidenceEdit(e.target.value)}
                      aria-label="Edit approved evidence text"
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
                          setBanner({ kind: "info", text: "Evidence saved. Generating charge…" });
                        })
                      }
                    >
                      Confirm evidence &amp; generate charge →
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* CHARGE */}
        {activeTab === "charge" && (
          <div style={{ display: "grid", gap: 16 }}>
            {!activeCase && (
              <p style={{ color: "var(--ink-muted)" }}>Open a starter card or paste a passage first.</p>
            )}
            {activeCase?.phase === "charging" && (
              <div className="wb-alert info">Prosecutor is framing one fair question…</div>
            )}
            {activeCase?.charge && (
              <>
                {activeCase.charge.quote && (
                  <div className="quote-callout">
                    <div style={{ fontSize: 11, fontStyle: "normal", color: "var(--crimson)", marginBottom: 4 }}>
                      Pinned {activeCase.charge.line_id}
                    </div>
                    “{activeCase.charge.quote}”
                  </div>
                )}
                <div style={{ fontFamily: "var(--font-serif)", fontSize: 25, lineHeight: 1.32 }}>
                  {activeCase.charge.question}
                </div>

                {activeCase.allowed_actions.includes("charge") && (
                  <div style={{ display: "grid", gap: 10, padding: 14, borderRadius: 12, background: "var(--bg-paper)" }}>
                    <div className="wb-row">
                      {activeCase.mode !== "reflection" && (
                        <select
                          aria-label="Pinned line"
                          className="wb-select"
                          style={{ width: 110 }}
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
                        aria-label="Amend charge question"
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
                        Amend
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
                          onTabChange("defence");
                        })
                      }
                    >
                      Lock question for voice/typed defence →
                    </button>
                  )}
                  {["awaiting_defence", "transcribing", "transcript_review", "judging", "decided"].includes(
                    activeCase.phase,
                  ) && (
                    <>
                      <button
                        type="button"
                        className="btn-pill btn-ghost btn-sm"
                        disabled={busy}
                        onClick={() => void playMedia("charge")}
                      >
                        {activeCase.media.charge === "pending"
                          ? "Synthesizing…"
                          : "Play charge audio (on demand)"}
                      </button>
                      {activeCase.media.charge === "ready" && !audioUrls.charge && (
                        <button
                          type="button"
                          className="btn-pill btn-ghost btn-sm"
                          onClick={() => void fetchReadyAudio("charge")}
                        >
                          Load WAV
                        </button>
                      )}
                      {audioUrls.charge && (
                        <audio className="audio-player" controls src={audioUrls.charge} />
                      )}
                    </>
                  )}
                </div>

                {activeCase.allowed_actions.includes("answer") && (
                  <div style={{ display: "grid", gap: 10, borderTop: "1px solid var(--hairline)", paddingTop: 14 }}>
                    <label htmlFor="wb-quick-ans" style={{ fontSize: 12, fontWeight: 600, color: "var(--ink-muted)" }}>
                      Quick typed defence (locks question &amp; submits immediately)
                    </label>
                    <textarea
                      id="wb-quick-ans"
                      className="wb-textarea"
                      placeholder="Write your grounded answer referencing the passage lines or a testable experiment…"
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
                          Optional Prism relevance check
                        </label>
                      )}
                      <button
                        type="button"
                        className="btn-pill btn-crimson"
                        disabled={busy || !defenceText.trim()}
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
                            onTabChange("verdict");
                          })
                        }
                      >
                        Submit final answer →
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* DEFENCE */}
        {activeTab === "defence" && (
          <div style={{ display: "grid", gap: 16 }}>
            {!activeCase && (
              <p style={{ color: "var(--ink-muted)" }}>Start a case and lock its question first.</p>
            )}
            {activeCase?.phase === "transcribing" && (
              <div className="wb-alert info">Transcribing your voice note with Saaras v4…</div>
            )}
            {activeCase && activeCase.allowed_actions.includes("defences") && (
              <div style={{ display: "grid", gap: 12 }}>
                <div className="wb-row">
                  <button
                    type="button"
                    className={`btn-pill ${recording ? "btn-crimson" : "btn-dark"}`}
                    onClick={() => (recording ? stopRecording() : void startRecording())}
                    disabled={busy}
                  >
                    {recording ? `Stop recording (${recordSeconds}s / 29s)` : "Record voice defence (<29s)"}
                  </button>
                  <span style={{ fontSize: 12, color: "var(--ink-faint)" }}>
                    Or type below — zero STT credits used.
                  </span>
                </div>
                <textarea
                  className="wb-textarea"
                  placeholder="Type your defence instead of speaking…"
                  value={defenceText}
                  onChange={(e) => setDefenceText(e.target.value)}
                />
                <button
                  type="button"
                  className="btn-pill btn-ghost"
                  style={{ justifySelf: "start" }}
                  disabled={busy || !defenceText.trim()}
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
                  Review typed transcript →
                </button>
              </div>
            )}

            {activeCase?.phase === "transcript_review" && (
              <div style={{ display: "grid", gap: 10, borderTop: "1px solid var(--hairline)", paddingTop: 14 }}>
                <label htmlFor="wb-tr" style={{ fontSize: 12, fontWeight: 600, color: "var(--ink-muted)" }}>
                  Review &amp; edit transcript before judging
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
                      Optional Prism reaction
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
                        onTabChange("verdict");
                      })
                    }
                  >
                    Confirm &amp; send to Judge →
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* VERDICT */}
        {activeTab === "verdict" && (
          <div style={{ display: "grid", gap: 16 }}>
            {!activeCase && (
              <p style={{ color: "var(--ink-muted)" }}>Your rubric verdict will appear here.</p>
            )}
            {activeCase?.phase === "judging" && (
              <div className="wb-alert info">Judge is grading your defence against the rubric…</div>
            )}
            {activeCase?.verdict && (
              <>
                <div className="wb-row" style={{ justifyContent: "space-between" }}>
                  <span style={{ fontSize: 12, color: "var(--ink-faint)", textTransform: "uppercase", letterSpacing: "0.1em" }}>
                    Rubric: {activeCase.verdict.rubric}
                  </span>
                  {activeCase.reaction && (
                    <span className="wb-phase-pill neutral">Prism: {activeCase.reaction}</span>
                  )}
                </div>

                <div className="verdict-grid">
                  <div className="score-tile">
                    <span>Relevance</span>
                    <strong>{activeCase.verdict.relevance}/4</strong>
                  </div>
                  <div className="score-tile">
                    <span>{activeCase.verdict.rubric === "reflection_v1" ? "Specificity" : "Evidence"}</span>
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
                    <strong>Strength:</strong> {activeCase.verdict.strength}
                  </div>
                  {activeCase.verdict.missed_quote && (
                    <div className="quote-callout">
                      <div style={{ fontSize: 11, fontStyle: "normal", color: "var(--crimson)", marginBottom: 4 }}>
                        Missed line ({activeCase.verdict.missed_id})
                      </div>
                      “{activeCase.verdict.missed_quote}”
                    </div>
                  )}
                  <div>
                    <strong>Feedback:</strong> {activeCase.verdict.feedback}
                  </div>
                  <div>
                    <strong>
                      {activeCase.verdict.rubric === "reflection_v1" ? "Next experiment:" : "Next read:"}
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
                      ? "Synthesizing verdict…"
                      : "Listen to verdict (on demand)"}
                  </button>
                  {activeCase.media.verdict === "ready" && !audioUrls.verdict && (
                    <button
                      type="button"
                      className="btn-pill btn-ghost btn-sm"
                      onClick={() => void fetchReadyAudio("verdict")}
                    >
                      Load WAV
                    </button>
                  )}
                  {audioUrls.verdict && (
                    <audio className="audio-player" controls src={audioUrls.verdict} />
                  )}
                  <button
                    type="button"
                    className="btn-pill btn-ghost btn-sm"
                    disabled={busy}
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
                    Translate / romanize caption
                  </button>
                </div>

                {activeCase.captions.map((c, idx) => (
                  <div key={`${c.kind}-${c.target_locale}-${c.romanize}-${idx}`} className="caption-box">
                    <strong>
                      {c.kind} · {c.target_locale} {c.romanize ? "(Roman)" : ""} [{c.status}]:
                    </strong>{" "}
                    {c.text ?? "Preparing…"}
                  </div>
                ))}

                {activeCase.next_due_at && (
                  <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                    Optional appeal review due: <strong>{activeCase.next_due_at}</strong>{" "}
                    {activeCase.is_due ? "(Due now)" : "(Upcoming)"}
                  </div>
                )}

                <div className="wb-row" style={{ borderTop: "1px solid var(--hairline)", paddingTop: 14 }}>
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
                      Advance demo clock to due date
                    </button>
                  )}
                  {activeCase.allowed_actions.includes("appeals") && (
                    <>
                      {activeCase.mode !== "reflection" && (
                        <input
                          className="wb-input"
                          style={{ maxWidth: 260 }}
                          placeholder="Optional new passage for appeal…"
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
                            onTabChange(snap.phase === "evidence_review" ? "passage" : "charge");
                          })
                        }
                      >
                        Start appeal round {activeCase.round + 1} →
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
            <div className="wb-row" style={{ justifyContent: "space-between" }}>
              <label className="wb-checkbox">
                <input
                  type="checkbox"
                  checked={dueOnly}
                  onChange={(e) => setDueOnly(e.target.checked)}
                />
                Show due for appeal only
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
                No saved cases in this anonymous session yet.
              </p>
            ) : (
              <div className="history-list">
                {cases.map((item) => (
                  <div key={item.id} className="history-row">
                    <div>
                      <strong>
                        {item.mode} · {item.source} · R{item.round}
                      </strong>
                      <div style={{ fontSize: 11.5, color: "var(--ink-faint)" }}>
                        {item.phase} {item.is_due ? "· Due for appeal" : ""}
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
                            onTabChange(snap.verdict ? "verdict" : snap.charge ? "charge" : "passage");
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
          </div>
        )}
      </div>
    </div>
  );
}
