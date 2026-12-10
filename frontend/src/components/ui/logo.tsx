import { cn } from "@/lib/utils";

/**
 * The Recolly mark. Each theme has its own drawing; CSS in globals.css shows
 * the one for the current theme, so this renders the same on server and client.
 *  - Recall: a looping "recall" arrow around a dot (spins back on hover / while busy)
 *  - Notebook: a page turning (flips on hover / while busy)
 *  - Signal: a prompt with a blinking cursor
 */
export function LogoMark({ size = 32, busy, className, label }: { size?: number; busy?: boolean; className?: string; label?: string }) {
  const a11y = label ? { role: "img", "aria-label": label } : { "aria-hidden": true as const };
  return (
    <span className={cn("logo inline-block shrink-0", busy && "logo-busy", className)} style={{ width: size, height: size }} {...a11y}>
      <svg className="logo-recall" width={size} height={size} viewBox="0 0 32 32">
        <rect width="32" height="32" rx="9" fill="var(--accent)" />
        <g className="logo-loop">
          <path d="M16 7a9 9 0 1 1-8.5 6" fill="none" stroke="var(--accent-fg)" strokeWidth="3" strokeLinecap="round" />
          <path d="M5 9.5l2.6 3.8 3.8-2.4" fill="none" stroke="var(--accent-fg)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
        </g>
        <circle cx="16" cy="16" r="3" fill="var(--accent-fg)" />
      </svg>
      <svg className="logo-notebook" width={size} height={size} viewBox="0 0 32 32">
        <rect x="3" y="3" width="22" height="26" rx="3" fill="var(--accent)" />
        <g className="logo-page">
          <path d="M9 3h16a3 3 0 0 1 3 3v20a3 3 0 0 1-3 3H9z" fill="var(--canvas)" stroke="var(--accent)" strokeWidth="2" />
        </g>
        <path d="M13 11h10M13 16h10M13 21h6" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" />
      </svg>
      <svg className="logo-signal" width={size} height={size} viewBox="0 0 32 32">
        <rect x="0.5" y="0.5" width="31" height="31" fill="#111" stroke="var(--accent)" />
        <path d="M9 10l5 6-5 6" fill="none" stroke="var(--accent)" strokeWidth="2.6" strokeLinecap="square" />
        <rect className="logo-caret" x="17" y="20" width="7" height="3" fill="var(--accent-2)" />
      </svg>
    </span>
  );
}

/** Mark plus name, for auth pages and headers. */
export function Wordmark({ size = 32, className }: { size?: number; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark size={size} />
      <span className="font-display font-bold tracking-tight" style={{ fontSize: size * 0.62 }}>
        Recolly
      </span>
    </span>
  );
}
