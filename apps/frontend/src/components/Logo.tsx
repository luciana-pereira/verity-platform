// Escudo VERITY (marca do produto, não a mascote): azul-petróleo com contorno laranja e marca de verificação.
export function ShieldMark({ size = 40 }: { size?: number }) {
  return (
    <svg className="shield-mark" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <path d="M24 3 6 9v13c0 11.2 7.6 19.6 18 23 10.4-3.4 18-11.8 18-23V9L24 3Z" className="shield-outer" />
      <path d="M24 8.5 11 13v9.2c0 8.3 5.4 14.6 13 17.4 7.6-2.8 13-9.1 13-17.4V13L24 8.5Z" className="shield-inner" />
      <path d="m17 24.5 5 5 9.5-10" className="shield-check" fill="none" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Brand() {
  return (
    <a className="brand" href="#inicio" aria-label="VERITY, início">
      <ShieldMark />
      <span className="brand-text">
        <span className="brand-name">VERITY</span>
        <span className="brand-sub">by OneMind</span>
      </span>
    </a>
  );
}
