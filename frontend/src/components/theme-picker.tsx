"use client";

import { Check, Palette } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useUi } from "@/lib/store";
import { THEMES } from "@/lib/themes";
import { cn } from "@/lib/utils";

function Swatch({ colors, size = 18 }: { colors: [string, string, string]; size?: number }) {
  return (
    <span aria-hidden className="inline-flex overflow-hidden rounded-md border border-line" style={{ height: size }}>
      {colors.map((c) => (
        <span key={c} style={{ background: c, width: size * 0.6 }} />
      ))}
    </span>
  );
}

/** Small popover in the workspace rail. */
export function ThemePickerButton() {
  const theme = useUi((s) => s.theme);
  const setTheme = useUi((s) => s.setTheme);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const onDown = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [open]);

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-label="Change theme"
        aria-expanded={open}
        title="Theme"
        className="flex h-9 w-9 items-center justify-center rounded-lg text-muted transition-colors hover:bg-surface-2 hover:text-accent"
      >
        <Palette size={16} />
      </button>
      {open && (
        <div role="menu" aria-label="Theme" className="menu-in absolute bottom-0 left-full z-50 ml-2 w-60 rounded-xl border border-line bg-surface p-1.5 shadow-xl">
          {THEMES.map((t) => (
            <button
              key={t.id}
              role="menuitemradio"
              aria-checked={theme === t.id}
              onClick={() => {
                setTheme(t.id);
                setOpen(false);
              }}
              className={cn(
                "flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left hover:bg-surface-2",
                theme === t.id && "bg-accent-soft",
              )}
            >
              <Swatch colors={t.swatch} />
              <span className="min-w-0 flex-1">
                <span className="block font-display text-sm font-semibold">{t.name}</span>
                <span className="block truncate text-xs text-muted">{t.blurb}</span>
              </span>
              {theme === t.id && <Check size={14} className="text-accent" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Larger cards for the account page. */
export function ThemeCards() {
  const theme = useUi((s) => s.theme);
  const setTheme = useUi((s) => s.setTheme);
  return (
    <div role="radiogroup" aria-label="Theme" className="grid gap-3 sm:grid-cols-3">
      {THEMES.map((t) => {
        const [bg, accent, accent2] = t.swatch;
        return (
          <button
            key={t.id}
            role="radio"
            aria-checked={theme === t.id}
            onClick={() => setTheme(t.id)}
            className={cn(
              "overflow-hidden rounded-xl border text-left transition-all hover:-translate-y-0.5",
              theme === t.id ? "border-accent ring-2 ring-accent/40" : "border-line",
            )}
          >
            <span aria-hidden className="flex h-20 flex-col justify-end gap-1.5 p-3" style={{ background: bg }}>
              <span className="h-2 w-3/4 rounded-full" style={{ background: accent2, opacity: 0.6 }} />
              <span className="h-2 w-1/2 rounded-full" style={{ background: accent }} />
            </span>
            <span className="block p-3">
              <span className="flex items-center justify-between font-display text-sm font-semibold">
                {t.name} {theme === t.id && <Check size={14} className="text-accent" />}
              </span>
              <span className="block text-xs text-muted">{t.blurb}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
