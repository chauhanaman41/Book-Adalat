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
    <svg className="margin-arrow" width="54" height="30" viewBox="0 0 54 30" fill="none" aria-hidden="true">
      <path
        d="M50 4C37 3 22 10 8 24M8 24L17 22M8 24L10 15"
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
      <path className="steam steam-1" d="M24 22C22 17 26 14 24 8" stroke="#D5CBC0" strokeWidth="1.6" strokeLinecap="round" />
      <path className="steam steam-2" d="M33 20C31 15 35 12 33 6" stroke="#D5CBC0" strokeWidth="1.6" strokeLinecap="round" />
      <path className="steam steam-3" d="M42 22C40 17 44 14 42 8" stroke="#D5CBC0" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M14 31H47V49C47 57 40 62 30.5 62C21 62 14 57 14 49V31Z" fill="#FFFDF8" stroke="#DDD3C5" strokeWidth="1.6" />
      <path d="M47 36H51C55.5 36 58 39 58 43C58 47 55.5 50 51 50H47" stroke="#DDD3C5" strokeWidth="1.8" />
      <ellipse cx="30.5" cy="31" rx="16.5" ry="3.6" fill="#6F4C36" />
      <path d="M10 64H52C52 67 45 69 31 69C17 69 10 67 10 64Z" fill="#E8E0D2" stroke="#D2C8B9" strokeWidth="1.2" />
    </svg>
  );
}

export function PendantLampSvg() {
  return (
    <svg className="footer-lamp" width="320" height="230" viewBox="0 0 320 230" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="lampCone" x1="160" y1="74" x2="160" y2="230" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#F5D67A" stopOpacity="0.34" />
          <stop offset="55%" stopColor="#E9C261" stopOpacity="0.11" />
          <stop offset="100%" stopColor="#241D18" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d="M143 74L18 230H302L177 74H143Z" fill="url(#lampCone)" />
      <line x1="160" y1="0" x2="160" y2="42" stroke="#6E5F52" strokeWidth="2" />
      <rect x="152" y="38" width="16" height="8" rx="3" fill="#4A3F36" />
      <path d="M126 74C126 52 141 44 160 44C179 44 194 52 194 74H126Z" fill="#B8323B" />
      <ellipse cx="160" cy="74" rx="34" ry="5" fill="#F5D67A" fillOpacity="0.82" />
    </svg>
  );
}
