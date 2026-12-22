"use client";

import { Play } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { startDemo } from "@/lib/api/demo";
import { useMe } from "@/lib/queries";
import { useUi } from "@/lib/store";
import { THEMES } from "@/lib/themes";
import { cn } from "@/lib/utils";
import { Wordmark } from "@/components/ui/logo";
import { ThemePickerButton } from "@/components/theme-picker";
import { DrawBox } from "./draw-box";

/** Top bar. Shows "Open the app" when there is a session, otherwise log in and sign up. */
export function LandingNav() {
  const { data: me, isLoading } = useMe();
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={cn(
        "sticky top-0 z-40 transition-[background-color,border-color,backdrop-filter] duration-300",
        scrolled ? "border-b border-line bg-canvas/80 backdrop-blur-md" : "border-b border-transparent",
      )}
    >
      <nav aria-label="Main" className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-5">
        <Link href="/" aria-label="Recolly home">
          <Wordmark size={30} />
        </Link>
        <div className="hidden items-center gap-5 text-sm text-muted md:flex">
          <a href="#features" className="hover:text-ink">Features</a>
          <a href="#how" className="hover:text-ink">How it works</a>
          <a href="#themes" className="hover:text-ink">Themes</a>
          <a href="#trust" className="hover:text-ink">Privacy</a>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <div className="[&_[role=menu]]:top-full [&_[role=menu]]:right-0 [&_[role=menu]]:bottom-auto [&_[role=menu]]:left-auto [&_[role=menu]]:mt-2 [&_[role=menu]]:ml-0">
            <ThemePickerButton />
          </div>
          {isLoading ? (
            <span className="h-9 w-28" />
          ) : me ? (
            <CtaLink href="/app">Open the app</CtaLink>
          ) : (
            <>
              <Link href="/login" className="hidden h-9 items-center rounded-lg px-3 text-sm font-medium text-muted hover:text-ink sm:inline-flex">
                Log in
              </Link>
              <CtaLink href="/signup">Get started</CtaLink>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}

export function CtaLink({ href, children, big, ghost }: { href: string; children: ReactNode; big?: boolean; ghost?: boolean }) {
  return (
    <Link
      href={href}
      className={cn(
        "group inline-flex items-center gap-2 rounded-lg font-semibold transition-all duration-200 active:scale-95",
        big ? "h-12 px-6 text-base" : "h-9 px-4 text-sm",
        ghost
          ? "border border-line text-ink hover:border-accent hover:text-accent"
          : "bg-accent text-accent-fg shadow-[0_0_0_0_var(--accent-soft)] hover:shadow-[0_0_0_6px_var(--accent-soft)]",
      )}
    >
      {children}
      {!ghost && <span aria-hidden className="transition-transform duration-200 group-hover:translate-x-0.5">→</span>}
    </Link>
  );
}

/** Fades and lifts its children in when they scroll into view. */
export function Reveal({ children, delay = 0, className }: { children: ReactNode; delay?: number; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting) {
          setShown(true);
          io.disconnect();
        }
      },
      { rootMargin: "0px 0px -10% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <div
      ref={ref}
      className={cn("transition-[opacity,transform] duration-700 ease-out motion-reduce:transition-none", shown ? "translate-y-0 opacity-100" : "translate-y-6 opacity-0", className)}
      style={{ transitionDelay: `${delay}ms` }}
    >
      {children}
    </div>
  );
}

/** Big theme cards: clicking one restyles the whole page, so people can try it here. */
export function ThemeShowcase() {
  const theme = useUi((s) => s.theme);
  const setTheme = useUi((s) => s.setTheme);
  return (
    <div role="radiogroup" aria-label="Theme" className="grid gap-4 md:grid-cols-3">
      {THEMES.map((t, i) => {
        const [bg, accent, accent2] = t.swatch;
        const active = theme === t.id;
        return (
          <DrawBox key={t.id} delay={i * 220} className="h-full">
          <button
            role="radio"
            aria-checked={active}
            onClick={() => setTheme(t.id)}
            className={cn(
              "group h-full w-full overflow-hidden rounded-2xl border text-left transition-all duration-300 hover:-translate-y-1",
              active ? "border-accent ring-4 ring-accent/20" : "border-line hover:border-accent/60",
            )}
          >
            <span aria-hidden className="block p-5" style={{ background: bg }}>
              <span className="flex items-center gap-2">
                <span className="h-6 w-6 rounded-md" style={{ background: accent }} />
                <span className="h-2 w-16 rounded-full" style={{ background: accent2, opacity: 0.7 }} />
              </span>
              <span className="mt-4 block space-y-2 rounded-lg border p-3" style={{ borderColor: `${accent}55` }}>
                <span className="block h-2 w-4/5 rounded-full" style={{ background: accent2, opacity: 0.45 }} />
                <span className="block h-2 w-3/5 rounded-full" style={{ background: accent2, opacity: 0.3 }} />
                <span className="flex gap-1.5 pt-1">
                  <span className="h-4 w-12 rounded-full border" style={{ borderColor: accent }} />
                  <span className="h-4 w-10 rounded-full border" style={{ borderColor: accent }} />
                </span>
              </span>
            </span>
            <span className="flex items-center justify-between gap-2 p-4">
              <span>
                <span className="block font-display text-lg font-bold">{t.name}</span>
                <span className="block text-sm text-muted">{t.blurb}</span>
              </span>
              <span
                className={cn(
                  "rounded-full border px-2.5 py-1 font-mono text-[11px] transition-colors",
                  active ? "border-accent bg-accent text-accent-fg" : "border-line text-muted group-hover:text-ink",
                )}
              >
                {active ? "On" : "Try it"}
              </span>
            </span>
          </button>
          </DrawBox>
        );
      })}
    </div>
  );
}

/** Opens a sample workspace: no account or AI key needed. */
export function DemoButton() {
  const [starting, setStarting] = useState(false);
  return (
    <button
      onClick={() => {
        setStarting(true);
        startDemo();
      }}
      disabled={starting}
      className="inline-flex h-12 items-center gap-2 rounded-lg border border-accent px-6 text-base font-semibold text-accent transition-all duration-200 hover:bg-accent-soft active:scale-95"
    >
      <Play size={16} fill="currentColor" /> {starting ? "Opening the demo…" : "Try the demo"}
    </button>
  );
}

/** Hero CTA that knows if you're signed in. */
export function HeroCtas() {
  const { data: me } = useMe();
  return (
    <div className="flex flex-wrap items-center gap-3">
      {me ? <CtaLink href="/app" big>Open the app</CtaLink> : <CtaLink href="/signup" big>Start your workspace</CtaLink>}
      <DemoButton />
    </div>
  );
}
