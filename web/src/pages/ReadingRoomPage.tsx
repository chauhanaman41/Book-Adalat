import { useState } from "react";
import { type Capabilities, type CaseSnapshot, type StarterPreview } from "../api.ts";
import { type AppRoute } from "../components/NavBar.tsx";
import { Workbench, type WorkbenchTab } from "../components/Workbench.tsx";

interface ReadingRoomPageProps {
  capabilities: Capabilities | null;
  backendConnected: boolean;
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
                  ? "Connected to your local reading room with live feedback ready. Audio plays only when you tap Listen."
                  : "Connected to local practice mode. Free starter cards and example passages work without using any credits."
                : "Running in preview mode right now. Follow the Setup Quest to connect your laptop server and unlock full feedback."}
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
