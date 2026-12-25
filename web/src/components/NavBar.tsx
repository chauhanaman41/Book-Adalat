import { useEffect, useRef, useState } from "react";
import { LogoMark } from "./Icons.tsx";

export type AppRoute = "/" | "/quest" | "/app" | "/docs";

export const GITHUB_URL = "https://github.com/chauhanaman41/Book-Adalat";

interface NavBarProps {
  route: AppRoute;
  onNavigate: (to: AppRoute, hash?: string) => void;
}

export function NavBar({ route, onNavigate }: NavBarProps) {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 16);
      if (menuOpen) setMenuOpen(false);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [menuOpen]);

  useEffect(() => {
    if (!menuOpen) return;
    const onClick = (ev: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(ev.target as Node)) {
        setMenuOpen(false);
      }
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  return (
    <header className={`site-header ${scrolled ? "scrolled" : ""}`}>
      <div className="container nav-inner">
        <a
          href="/"
          className="brand"
          onClick={(e) => {
            e.preventDefault();
            onNavigate("/");
          }}
        >
          <LogoMark size={24} />
          <span>Book Adalat</span>
        </a>

        <nav className="nav-links" aria-label="Main navigation">
          <a
            href="/#starters"
            onClick={(e) => {
              e.preventDefault();
              onNavigate("/", "starters");
            }}
          >
            Free Cards
          </a>
          <a
            href="/#workbench"
            onClick={(e) => {
              e.preventDefault();
              onNavigate("/", "workbench");
            }}
          >
            How It Works
          </a>
          <a
            href="/app"
            className={route === "/app" ? "nav-active" : ""}
            onClick={(e) => {
              e.preventDefault();
              onNavigate("/app");
            }}
          >
            Reading Room
          </a>
          <div className="nav-dropdown" ref={menuRef}>
            <button
              type="button"
              className="nav-dropdown-btn"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((o) => !o)}
            >
              Extras ▾
            </button>
            {menuOpen && (
              <div className="nav-menu">
                <div className="nav-menu-heading">Your reading toolkit</div>
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    onNavigate("/quest");
                  }}
                >
                  <strong>Setup Quest</strong>
                  <span>Step-by-step local adventure guide</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    onNavigate("/app");
                  }}
                >
                  <strong>Local Reading Room</strong>
                  <span>Open your full quiet binder</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    onNavigate("/docs");
                  }}
                >
                  <strong>Docs</strong>
                  <span>Everything we built, clearly explained</span>
                </button>
                <a
                  href={GITHUB_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={() => setMenuOpen(false)}
                >
                  <strong>GitHub ↗</strong>
                  <span>View the Book Adalat repository</span>
                </a>
              </div>
            )}
          </div>
        </nav>

        <div className="nav-actions">
          <a
            href="/docs"
            className="link-subtle"
            onClick={(e) => {
              e.preventDefault();
              onNavigate("/docs");
            }}
          >
            Docs
          </a>
          <button
            type="button"
            className="btn-pill btn-dark btn-sm"
            onClick={() => onNavigate(route === "/quest" ? "/app" : "/quest")}
          >
            {route === "/quest" ? "Open Reading Room →" : "Start reading →"}
          </button>
        </div>
      </div>
    </header>
  );
}
