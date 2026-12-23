"use client";

import { useCallback, useEffect, useRef, type ReactNode } from "react";
import { useUi } from "@/lib/store";
import { cn } from "@/lib/utils";
import { DEFAULT_THEME } from "@/lib/themes";

/**
 * A box that "arrives" when it scrolls into view, in the current theme's style:
 *  - signal:   an arrow cursor drags a dashed marquee out, clicks, and the box snaps in
 *  - notebook: a pencil traces the outline, then writes the content in
 *  - recall:   a lime spark runs the outline (the logo's loop) while the content
 *              un-blurs, like a memory coming back into focus
 * Uses the Web Animations API so the paths fit each box's real size.
 * Replays when the theme changes, for boxes that are on screen.
 */
/**
 * Types out every text node inside `root` with a blinking caret, keeping the
 * box at its full height so nothing jumps. Returns a function that stops it
 * and puts all the text back.
 */
function typeOut(root: HTMLElement, height: number, startDelay: number): () => void {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.textContent?.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT),
  });
  const nodes: Text[] = [];
  while (walker.nextNode()) nodes.push(walker.currentNode as Text);
  const originals = nodes.map((n) => n.data);
  const total = originals.reduce((sum, t) => sum + t.length, 0);
  const duration = Math.min(1600, Math.max(450, total * 9));
  const caret = document.createElement("span");
  caret.className = "type-caret";
  let raf = 0;
  let timer = 0;
  let done = false;

  root.style.minHeight = `${height}px`;
  nodes.forEach((n) => (n.data = ""));

  const finish = () => {
    if (done) return;
    done = true;
    cancelAnimationFrame(raf);
    clearTimeout(timer);
    // Put text back, unless React has since replaced it with something new.
    nodes.forEach((n, i) => {
      if (originals[i]!.startsWith(n.data)) n.data = originals[i]!;
    });
    caret.remove();
    root.style.minHeight = "";
  };

  timer = window.setTimeout(() => {
    const start = performance.now();
    const step = (now: number) => {
      let left = Math.floor(((now - start) / duration) * total);
      for (let i = 0; i < nodes.length; i++) {
        const full = originals[i]!;
        const n = nodes[i]!;
        const take = Math.max(0, Math.min(full.length, left));
        if (n.data.length !== take) n.data = full.slice(0, take);
        if (take < full.length || i === nodes.length - 1) {
          if (caret.previousSibling !== n) n.parentNode?.insertBefore(caret, n.nextSibling);
          if (take < full.length) break;
        }
        left -= full.length;
      }
      if (now - start < duration) raf = requestAnimationFrame(step);
      else timer = window.setTimeout(finish, 700); // let the caret blink a moment
    };
    raf = requestAnimationFrame(step);
  }, startDelay);

  return finish;
}

export function DrawBox({ children, delay = 0, className, radius = "var(--r-2xl)" }: { children: ReactNode; delay?: number; className?: string; radius?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const rect = useRef<SVGRectElement>(null);
  const tool = useRef<HTMLSpanElement>(null);
  const marquee = useRef<HTMLSpanElement>(null);
  const sweep = useRef<HTMLSpanElement>(null);
  const played = useRef(false);
  const running = useRef<Animation[]>([]);
  const stopTyping = useRef<(() => void) | null>(null);
  const theme = useUi((s) => s.theme);

  const play = useCallback((wait: number) => {
    const el = box.current;
    const c = content.current;
    const r = rect.current;
    const t = tool.current;
    const m = marquee.current;
    const s = sweep.current;
    if (!el || !c || !r || !t || !m || !s) return;
    running.current.forEach((a) => a.cancel());
    running.current = [];
    stopTyping.current?.();
    played.current = true;

    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      c.style.opacity = "1";
      return;
    }
    const { width: w, height: h } = el.getBoundingClientRect();
    const mode = document.documentElement.dataset.theme ?? DEFAULT_THEME;
    const go = (target: Element, frames: Keyframe[], opts: KeyframeAnimationOptions) =>
      running.current.push(target.animate(frames, { fill: "both", ...opts, delay: (opts.delay ?? 0) + wait }));
    c.style.opacity = "";

    if (mode === "signal") {
      // Cursor drags a marquee from top-left to bottom-right, clicks, box appears.
      t.dataset.tool = "cursor";
      const at = (x: number, y: number, extra = "") => `translate(${x}px, ${y}px) ${extra}`;
      go(t, [
        { opacity: 0, transform: at(-14, -14) },
        { opacity: 1, transform: at(0, 0), offset: 0.12 },
        { opacity: 1, transform: at(w, h), offset: 0.62, easing: "ease-in-out" },
        { opacity: 1, transform: at(w, h, "scale(0.78)"), offset: 0.7 },
        { opacity: 1, transform: at(w, h, "scale(1)"), offset: 0.78 },
        { opacity: 0, transform: at(w + 14, h + 10) },
      ], { duration: 1400 });
      go(m, [
        { opacity: 1, width: "0px", height: "0px" },
        { opacity: 1, width: "0px", height: "0px", offset: 0.12 },
        { opacity: 1, width: `${w}px`, height: `${h}px`, offset: 0.62, easing: "ease-in-out" },
        { opacity: 1, width: `${w}px`, height: `${h}px`, offset: 0.8 },
        { opacity: 0, width: `${w}px`, height: `${h}px` },
      ], { duration: 1400 });
      // After the click the box appears empty, then its text types itself out.
      go(c, [{ opacity: 0 }, { opacity: 1 }], { duration: 80, delay: 980 });
      stopTyping.current = typeOut(c, h, wait + 1060);
      go(r, [{ opacity: 0 }, { opacity: 0 }], { duration: 1 });
      return;
    }

    if (mode === "notebook") {
      // Pencil traces the outline clockwise, then writes the content left to right.
      t.dataset.tool = "pencil";
      const P = 2 * w + 2 * h;
      const tip = (x: number, y: number) => `translate(${x}px, ${y - 22}px)`;
      go(t, [
        { opacity: 0, transform: tip(-10, -6) },
        { opacity: 1, transform: tip(0, 0), offset: 0.05 },
        { opacity: 1, transform: tip(w, 0), offset: 0.05 + 0.5 * (w / P) },
        { opacity: 1, transform: tip(w, h), offset: 0.05 + 0.5 * ((w + h) / P) },
        { opacity: 1, transform: tip(0, h), offset: 0.05 + 0.5 * ((2 * w + h) / P) },
        { opacity: 1, transform: tip(0, 0), offset: 0.55 },
        { opacity: 1, transform: tip(18, h * 0.35), offset: 0.6 },
        { opacity: 1, transform: tip(w - 24, h * 0.42), offset: 0.75 },
        { opacity: 1, transform: tip(18, h * 0.62), offset: 0.8 },
        { opacity: 1, transform: tip(w - 24, h * 0.7), offset: 0.95 },
        { opacity: 0, transform: `${tip(w + 6, h * 0.6)} rotate(20deg)` },
      ], { duration: 2000, easing: "linear" });
      go(r, [
        { opacity: 1, strokeDashoffset: 1 },
        { opacity: 1, strokeDashoffset: 0, offset: 0.55 },
        { opacity: 1, strokeDashoffset: 0, offset: 0.9 },
        { opacity: 0, strokeDashoffset: 0 },
      ], { duration: 2000 });
      go(c, [
        { opacity: 1, clipPath: "inset(0 100% 0 0)" },
        { opacity: 1, clipPath: "inset(0 0% 0 0)" },
      ], { duration: 900, delay: 1100, easing: "ease-out" });
      return;
    }

    // recall
    t.dataset.tool = "";
    go(r, [
      { opacity: 1, strokeDashoffset: 0 },
      { opacity: 1, strokeDashoffset: -1, offset: 0.85 },
      { opacity: 0, strokeDashoffset: -1.15 },
    ], { duration: 1200, easing: "ease-in-out" });
    go(c, [
      { opacity: 0, filter: "blur(10px)", transform: "scale(0.97)" },
      { opacity: 1, filter: "blur(0px)", transform: "scale(1)" },
    ], { duration: 800, delay: 150, easing: "cubic-bezier(.2,.8,.2,1)" });
    go(s, [
      { opacity: 1, transform: "translateX(-100%)" },
      { opacity: 1, transform: "translateX(100%)", offset: 0.9 },
      { opacity: 0, transform: "translateX(100%)" },
    ], { duration: 900, delay: 400, easing: "ease-in-out" });
  }, []);

  // First play when scrolled into view.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting && !played.current) {
          play(delay);
          io.disconnect();
        }
      },
      { rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [delay, play]);

  // Replay on theme change if it has played and is on screen.
  const lastTheme = useRef(theme);
  useEffect(() => {
    if (lastTheme.current === theme) return;
    lastTheme.current = theme;
    const el = box.current;
    if (!el || !played.current) return;
    const b = el.getBoundingClientRect();
    if (b.bottom > 0 && b.top < window.innerHeight) requestAnimationFrame(() => play(delay / 2));
  }, [theme, delay, play]);

  useEffect(
    () => () => {
      running.current.forEach((a) => a.cancel());
      stopTyping.current?.();
    },
    [],
  );

  return (
    <div ref={box} className={cn("draw-box relative", className)}>
      <div ref={content} className="h-full" style={{ opacity: 0 }}>
        {children}
      </div>
      <span aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden" style={{ borderRadius: radius }}>
        <span ref={sweep} className="absolute inset-0 bg-[linear-gradient(100deg,transparent_20%,var(--accent-soft)_50%,transparent_80%)] opacity-0" />
      </span>
      <svg aria-hidden className="pointer-events-none absolute inset-0 h-full w-full overflow-visible">
        <rect
          ref={rect}
          x="0"
          y="0"
          width="100%"
          height="100%"
          pathLength={1}
          fill="none"
          className="draw-rect"
          style={{ rx: radius, opacity: 0 } as React.CSSProperties}
        />
      </svg>
      <span ref={marquee} aria-hidden className="draw-marquee pointer-events-none absolute top-0 left-0 opacity-0" />
      <span ref={tool} aria-hidden className="draw-tool pointer-events-none absolute top-0 left-0 z-10 opacity-0">
        <svg className="tool-cursor" width="22" height="22" viewBox="0 0 24 24">
          <path d="M3 2l7.5 19 2.6-7.9L21 10.5z" fill="var(--ink)" stroke="var(--canvas)" strokeWidth="1.5" strokeLinejoin="round" />
        </svg>
        <svg className="tool-pencil" width="22" height="22" viewBox="0 0 24 24">
          <path d="M3 21l1.2-4.8L16.5 3.9a2 2 0 0 1 2.8 0l.8.8a2 2 0 0 1 0 2.8L7.8 19.8z" fill="#f3d9a4" stroke="var(--ink)" strokeWidth="1.4" strokeLinejoin="round" />
          <path d="M15 5.4l3.6 3.6" stroke="var(--ink)" strokeWidth="1.4" />
          <path d="M3 21l1.2-4.8 3.6 3.6z" fill="var(--ink)" />
        </svg>
      </span>
    </div>
  );
}
