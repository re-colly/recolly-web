import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { LogoMark } from "./logo";

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: "neutral" | "accent" | "warn" | "danger";
  className?: string;
}) {
  const tones = {
    neutral: "bg-surface-2 text-muted border-line",
    accent: "bg-accent-soft text-accent border-accent/30",
    warn: "bg-warn-soft text-warn border-warn/30",
    danger: "bg-danger-soft text-danger border-danger/30",
  };
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium", tones[tone], className)}>
      {children}
    </span>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      role="status"
      aria-label="Loading"
      className={cn("inline-block h-5 w-5 animate-spin rounded-full border-2 border-muted border-t-transparent", className)}
    />
  );
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="msg-enter mx-auto flex max-w-sm flex-col items-center gap-2 py-16 text-center">
      <LogoMark size={40} className="mb-2 opacity-90" />
      <p className="font-display text-lg font-bold text-ink">{title}</p>
      {body && <p className="text-sm text-muted">{body}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Notice({
  tone = "warn",
  children,
  className,
}: {
  tone?: "warn" | "danger" | "accent";
  children: ReactNode;
  className?: string;
}) {
  const tones = {
    warn: "border-warn/40 bg-warn-soft text-ink",
    danger: "border-danger/40 bg-danger-soft text-ink",
    accent: "border-accent/40 bg-accent-soft text-ink",
  };
  return <div className={cn("rounded-lg border px-3 py-2 text-sm", tones[tone], className)}>{children}</div>;
}
