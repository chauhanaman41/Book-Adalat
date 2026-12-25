import { GITHUB_URL, type AppRoute } from "../components/NavBar.tsx";

interface DocsPageProps {
  onNavigate: (to: AppRoute) => void;
}

const TOC = [
  ["overview", "Try a case"],
  ["books", "Read the books"],
  ["local", "Use Sarvam AI"],
  ["privacy", "Privacy and costs"],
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
          <h1 className="display-serif">A reader’s guide to court</h1>
          <section id="overview">
            <h2>Your first case</h2>
            <p>Choose a chapter. Read the scene or ask the Clerk to read it aloud. The Prosecutor asks one question. Type a defence in English, Hindi or Hinglish. Stuck? Ask for a clue, then finish the sentence “I think … because …”.</p>
            <p>The free Judge offers a prepared argument for comparison. Find one detail that supports your view. You can disagree with the Judge. Listen buttons use your browser’s available voices, which vary by device.</p>
            <button className="btn-pill btn-crimson" onClick={()=>onNavigate("/app")}>Try a case →</button>
          </section>
          <section id="books"><h2>Follow the story</h2>
            <p>Each case pairs a short quotation with our own retelling in English and Hindi. Read chapters I–III, then follow the link to chapter IV to see what happens next. The full English books are available on Project Gutenberg.</p>
            <ul className="docs-list"><li><a href="https://www.gutenberg.org/ebooks/11">Alice’s Adventures in Wonderland</a> by Lewis Carroll</li>
              <li><a href="https://www.gutenberg.org/ebooks/55">The Wonderful Wizard of Oz</a> by L. Frank Baum</li></ul>
          </section>
          <section id="local"><h2>Give the court a voice with Sarvam AI</h2>
            <p>Install the local Reading Room on a computer. Put your own key and spending limits in its private .env file. Start the server and open the local address shown in the guide. Check for live mode before beginning.</p>
            <p>Paste an excerpt or review a photo read by Sarvam Vision. Lock the question, listen with Bulbul, then type or speak with Saaras. Check the transcript before asking Sarvam 105B for a verdict grounded in the passage.</p>
            <button className="btn-pill btn-dark" onClick={()=>onNavigate("/quest")}>Follow Setup Quest →</button>
          </section>
          <section id="privacy"><h2>What leaves your device?</h2>
            <p>The hosted court stores chapter progress in this browser. Reset bookmarks to clear it. Your typed defence stays on the page. Browser playback may use your device’s speech service for the prepared text.</p>
            <p>Local practice uses a simulator by default. Live mode sends relevant content to Sarvam and can spend your credits. Use excerpts you can share. Set daily and session caps, and switch back to fake mode and restart to disable paid requests. Never paste a key into a passage or answer.</p>
          </section>
        </article>
      </div>
    </main>
  );
}
