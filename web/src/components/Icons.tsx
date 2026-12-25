export function LogoMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" fill="none" aria-hidden="true">
      <path
        d="M3.5 6.8C6.6 5.4 10.6 5.7 14 7.7C17.4 5.7 21.4 5.4 24.5 6.8V21.5C21.4 20.1 17.4 20.4 14 22.4C10.6 20.4 6.6 20.1 3.5 21.5V6.8Z"
        stroke="#B8323B"
        strokeWidth="1.9"
        strokeLinejoin="round"
        fill="#FFFDF8"
      />
      <path d="M14 7.7V22.4" stroke="#B8323B" strokeWidth="1.5" />
      <path d="M7.5 11H11.2" stroke="#B8323B" strokeWidth="1.2" strokeLinecap="round" opacity="0.6" />
      <path d="M16.8 11H20.5" stroke="#B8323B" strokeWidth="1.2" strokeLinecap="round" opacity="0.6" />
    </svg>
  );
}

export function MarginArrow() {
  return (
    <svg className="margin-arrow" width="56" height="32" viewBox="0 0 56 32" fill="none" aria-hidden="true">
      <path
        d="M52 5C39 4 23 11 8 25M8 25L18 23M8 25L11 16"
        stroke="#B8323B"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function TeacupSvg() {
  return (
    <svg className="shelf-teacup" width="66" height="72" viewBox="0 0 66 72" fill="none" aria-hidden="true">
      <path className="steam steam-1" d="M24 22C22 17 26 14 24 8" stroke="#CBBFAE" strokeWidth="1.6" strokeLinecap="round" />
      <path className="steam steam-2" d="M33 20C31 15 35 12 33 6" stroke="#CBBFAE" strokeWidth="1.6" strokeLinecap="round" />
      <path className="steam steam-3" d="M42 22C40 17 44 14 42 8" stroke="#CBBFAE" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M14 31H47V49C47 57 40 62 30.5 62C21 62 14 57 14 49V31Z" fill="#FFFDF8" stroke="#DDD3C5" strokeWidth="1.6" />
      <path d="M47 36H51C55.5 36 58 39 58 43C58 47 55.5 50 51 50H47" stroke="#DDD3C5" strokeWidth="1.8" />
      <ellipse cx="30.5" cy="31" rx="16.5" ry="3.6" fill="#6F4C36" />
      <path d="M10 64H52C52 67 45 69 31 69C17 69 10 67 10 64Z" fill="#E8E0D2" stroke="#D2C8B9" strokeWidth="1.2" />
    </svg>
  );
}

export function InkwellSvg() {
  return (
    <svg className="shelf-inkwell" width="76" height="76" viewBox="0 0 76 76" fill="none" aria-hidden="true">
      <path d="M42 42L62 12C53 16 44 27 40 41L42 42Z" fill="#FFFDF8" stroke="#8C8075" strokeWidth="1.4" strokeLinejoin="round" />
      <path d="M41 42L52 24" stroke="#B8323B" strokeWidth="1.1" opacity="0.65" />
      <rect x="20" y="42" width="32" height="22" rx="6" fill="#2E2621" />
      <rect x="26" y="36" width="20" height="8" rx="2" fill="#463A32" />
      <rect x="25" y="48" width="22" height="8" rx="2" fill="#F6F2EA" opacity="0.88" />
      <circle cx="36" cy="52" r="1.5" fill="#B8323B" />
    </svg>
  );
}

export function CrescentMoonSvg() {
  return (
    <svg className="footer-moon" width="58" height="58" viewBox="0 0 58 58" fill="none" aria-hidden="true">
      <path
        d="M36 9C24.5 11.2 16 21.3 16 33.4C16 40.4 18.8 46.7 23.4 51.3C14.7 48.9 8.5 41 8.5 31.6C8.5 20.1 17.8 10.8 29.3 10.8C31.6 10.8 33.9 10.2 36 9Z"
        fill="#F5D67A"
        opacity="0.86"
      />
      <circle cx="43" cy="18" r="1.5" fill="#F5D67A" opacity="0.7" />
      <circle cx="49" cy="29" r="1.1" fill="#F5D67A" opacity="0.55" />
    </svg>
  );
}

export function PendantLampSvg() {
  return (
    <svg className="footer-lamp" width="380" height="250" viewBox="0 0 380 250" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="lampCone" x1="190" y1="78" x2="190" y2="250" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#F5D67A" stopOpacity="0.36" />
          <stop offset="55%" stopColor="#E9C261" stopOpacity="0.11" />
          <stop offset="100%" stopColor="#241D18" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d="M168 78L16 250H364L212 78H168Z" fill="url(#lampCone)" />
      <line x1="190" y1="0" x2="190" y2="44" stroke="#6E5F52" strokeWidth="2" />
      <rect x="181" y="40" width="18" height="8" rx="3" fill="#4A3F36" />
      <path d="M150 78C150 53 168 45 190 45C212 45 230 53 230 78H150Z" fill="#B8323B" />
      <ellipse cx="190" cy="78" rx="40" ry="6" fill="#F5D67A" fillOpacity="0.86" />
    </svg>
  );
}
