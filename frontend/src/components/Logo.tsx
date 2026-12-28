export function BrandMark({ className }: { className?: string }) {
  return (
    <svg
      className={`brand-mark${className ? ` ${className}` : ''}`}
      viewBox="0 0 48 48"
      aria-hidden="true"
      focusable="false"
    >
      <circle className="brand-mark__disc" cx="24" cy="24" r="22" />
      <circle className="brand-mark__ring" cx="24" cy="24" r="17" />
      <text className="brand-mark__text" x="24" y="30.5" textAnchor="middle">
        FV
      </text>
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="wordmark">
      <span className="wordmark__base">Fallback</span>
      <em className="wordmark__accent">Verdict</em>
    </span>
  );
}

export function Brand({ href = '#top' }: { href?: string }) {
  return (
    <a className="brand" href={href} aria-label="FallbackVerdict home">
      <BrandMark />
      <Wordmark />
    </a>
  );
}
