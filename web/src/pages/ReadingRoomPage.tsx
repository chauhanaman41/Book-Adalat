import { useState } from "react";
import { type Capabilities, type CaseSnapshot, type StarterPreview } from "../api.ts";
import { type AppRoute } from "../components/NavBar.tsx";
import { Workbench, type WorkbenchTab } from "../components/Workbench.tsx";

interface ReadingRoomPageProps {
  capabilities: Capabilities | null;
  backendConnected: boolean;
  connectionError: string;
  starters: StarterPreview[];
  activeCase: CaseSnapshot | null;
  previewStarter: StarterPreview | null;
  onCaseChange: (snap: CaseSnapshot | null) => void;
  onSelectStarter: (card: StarterPreview) => void;
  onClearPreview: () => void;
  onNavigate: (to: AppRoute) => void;
}

export function ReadingRoomPage({
  capabilities,
  backendConnected,
  connectionError,
  starters,
  activeCase,
  previewStarter,
  onCaseChange,
  onSelectStarter,
  onClearPreview,
  onNavigate,
}: ReadingRoomPageProps) {
  const [tab, setTab] = useState<WorkbenchTab>(
    activeCase?.verdict ? "feedback" : activeCase?.charge || previewStarter ? "question" : "passage",
  );

  return (
    <main className="room-page">
      <div className="container">
        <div className="room-header">
          <div>
            <div className="eyebrow">your reading room</div>
            <h1 className="display-serif" style={{ fontSize: "clamp(34px, 4vw, 48px)" }}>
              Calm space for <em>one honest thought.</em>
            </h1>
            <p className="section-sub" style={{ marginTop: 10, maxWidth: 560 }}>
              {backendConnected
                ? capabilities?.provider_mode === "live"
                  ? capabilities.paid_available
                    ? "Connected to your local reading room. Audio plays only when you tap Listen."
                    : "Live feedback is paused. Your saved work and starter cards are still available."
                  : "Connected to local practice mode. Free starter cards and example passages work without using any credits."
                : connectionError || "Connecting to your reading room…"}
            </p>
          </div>
          <div className="wb-row">
            <button
              type="button"
              className="btn-pill btn-ghost btn-sm"
              onClick={() => onNavigate("/quest")}
            >
              Setup Quest
            </button>
            <button
              type="button"
              className="btn-pill btn-ghost btn-sm"
              onClick={() => onNavigate("/docs")}
            >
              Docs
            </button>
            <button
              type="button"
              className="btn-pill btn-ghost btn-sm"
              onClick={() => onNavigate("/")}
            >
              ← Main page
            </button>
          </div>
        </div>

        {capabilities?.provider_mode === "live" && !capabilities.rate_card_expired &&
          Date.parse(capabilities.rate_card_expires_at) - Date.now() < 7 * 86400000 &&
          <p className="wb-alert info">Review provider pricing by {capabilities.rate_card_expires_at.slice(0, 10)} to keep live feedback available.</p>}
        {backendConnected && connectionError && <p className="wb-alert" role="alert">{connectionError}</p>}
        {!activeCase && starters.length > 0 && (
          <div className="room-chips">
            <span className="room-chips-label">Quick starters:</span>
            {starters.map((card) => (
              <button
                key={card.id}
                type="button"
                className="room-chip"
                onClick={() => {
                  onSelectStarter(card);
                  setTab("question");
                }}
              >
                {card.title || card.id}
              </button>
            ))}
          </div>
        )}

        <div className="room-workbench-wrap">
          <Workbench
            key={activeCase?.id ?? "new"}
            capabilities={capabilities}
            backendConnected={backendConnected}
            activeCase={activeCase}
            previewStarter={previewStarter}
            onCaseChange={onCaseChange}
            onClearPreview={onClearPreview}
            activeTab={tab}
            onTabChange={setTab}
            onStepSync={() => {}}
          />
        </div>
      </div>
    </main>
  );
}
