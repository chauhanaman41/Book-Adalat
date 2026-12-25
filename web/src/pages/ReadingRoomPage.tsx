import { useEffect, useState } from "react";
import { type Capabilities, type CaseSnapshot, type StarterPreview } from "../api.ts";
import { type AppRoute } from "../components/NavBar.tsx";
import { Workbench, type WorkbenchTab } from "../components/Workbench.tsx";

import { BookCourt } from "../components/BookCourt.tsx";
import { books, chapterLink, chapters, localRoom, progress, saveProgress } from "../books.ts";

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

  const chapter = chapters.find(c=>activeCase?.charge?.question===c.question || activeCase?.charge?.question===c.hindi.question);
  const [done,setDone] = useState(progress);
  useEffect(()=>{
    if(chapter && activeCase?.verdict) {
      const updated=Array.from(new Set([...progress(),chapter.id]));
      saveProgress(updated);
      setDone(updated);
    }
  },[chapter,activeCase?.verdict]);
  if(!localRoom || (!backendConnected && connectionError && !import.meta.env.VITE_API_BASE_URL)) return <main className="room-page"><div className="container">
    <header className="room-header">
      <div><div className="eyebrow">The Reading Room · Free demo</div>
      <h1 className="display-serif" style={{fontSize:"clamp(34px, 4vw, 48px)"}}>The court is <em>in session.</em></h1>
      <p className="section-sub">Read the scene, hear the charge and make your case. For a live Sarvam AI Judge, set up the local court.</p></div>
      <button className="btn-pill btn-ghost btn-sm" onClick={()=>onNavigate("/quest")}>Set up Sarvam →</button>
    </header>
    {connectionError && <p role="status">{connectionError} Free demo available below.</p>}
    <BookCourt key={previewStarter?.id ?? "resume"} startId={previewStarter?.id} setup={()=>onNavigate("/quest")}/>
  </div></main>;
  return (
    <main className="room-page">
      <div className="container">
        <div className="room-header">
          <div>
            <div className="eyebrow">your reading room</div>
            <h1 className="display-serif" style={{ fontSize: "clamp(34px, 4vw, 48px)" }}>
              Your local <em>Sarvam courtroom.</em>
            </h1>
            <p className="section-sub" style={{ marginTop: 10, maxWidth: 560 }}>
              {backendConnected
                ? capabilities?.provider_mode === "live"
                  ? capabilities.paid_available
                    ? "Sarvam is connected. Bring a page photo or choose a chapter. Lock the charge to hear Bulbul, then defend aloud with Saaras or type for a Sarvam 105B verdict."
                    : "Live feedback is paused. Your saved work and starter cards are still available."
                  : "Connected to local practice mode. Simulated feedback only. For Sarvam page reading, voices and AI verdicts, complete Setup Quest."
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
            <span className="room-chips-label">Book trials:</span>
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
                {done.includes(card.id) ? "✓ " : ""}{card.title || card.id}
              </button>
            ))}
          </div>
        )}

        {chapter && <div className="court-tools"><strong>{books[chapter.book].title} · Ch. {chapter.index+1} · {done.length}/6 trials</strong>
          <a href={chapterLink(chapter.book,chapter.index)} target="_blank" rel="noopener noreferrer">Full chapter ↗</a>
          {activeCase?.verdict && <><span>{chapter.next}</span>
            <a href={chapterLink(chapter.book,chapter.index+1)} target="_blank" rel="noopener noreferrer">Read next chapter ↗</a>
            <button className="btn-pill btn-dark btn-sm" onClick={()=>{onCaseChange(null);setTab("passage");}}>Choose another trial</button></>}
        </div>}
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
