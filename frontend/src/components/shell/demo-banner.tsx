"use client";

import { ChevronDown, FlaskConical } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { isDemo, isTourSeen, leaveDemo, markTourSeen } from "@/lib/api/demo";
import { useUi } from "@/lib/store";

/** Says that this is sample data, and walks a visitor through what Recolly does. */
export function DemoBanner() {
  const router = useRouter();
  const openPanel = useUi((s) => s.openPanel);
  const closePanel = useUi((s) => s.closePanel);
  // Opens by itself once, on the first visit.
  const [open, setOpen] = useState(() => !isTourSeen());
  useEffect(markTourSeen, []);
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
  if (!isDemo()) return null;

  const base = "/w/ws_acme";
  const backend = `${base}/c/ch_backend`;
  const post = (body: string) => {
    router.push(backend);
    void api.sendMessage("ch_backend", { clientId: crypto.randomUUID(), body });
  };
  const stops: { title: string; body: string; go: () => void }[] = [
    {
      title: "Ask the team's memory",
      body: "Asks @agent why the team chose Redis.",
      go: () => post("@agent why did we pick Redis?"),
    },
    {
      title: "Why did it say that?",
      body: "Opens what one answer was based on.",
      go: () => {
        router.push(backend);
        openPanel({ kind: "explain", messageId: "m_b5", where: "channel" });
      },
    },
    {
      title: "Go against a decision",
      body: "Posts a message that the team already ruled out.",
      go: () => post("Let's use Postgres LISTEN/NOTIFY for live chat, it's one less service to run."),
    },
    { title: "See what was decided", body: "One decision is waiting for you to confirm.", go: () => router.push(`${base}/decisions`) },
    {
      title: "Catch up on a channel",
      body: "What you missed in #backend.",
      go: () => {
        router.push(backend);
        openPanel({ kind: "catch-up", of: "channel", id: "ch_backend", name: "backend" });
      },
    },
    { title: "Explore the memory map", body: "People, decisions, channels and code.", go: () => router.push(`${base}/map`) },
  ];

  return (
    <div ref={ref} className="relative z-50 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-line bg-accent-soft px-3 py-1.5 text-xs">
      <span className="flex items-center gap-1.5">
        <FlaskConical size={13} className="shrink-0 text-accent" />
        <span>
          <b>Demo workspace.</b> Sample data and scripted AI answers. Nothing you do here is saved or sent.
        </span>
      </span>
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="inline-flex items-center gap-1 font-semibold text-accent hover:underline">
        Show me around <ChevronDown size={12} className={open ? "rotate-180" : undefined} />
      </button>
      <button onClick={() => leaveDemo("/")} className="text-muted hover:text-ink hover:underline">
        Leave demo
      </button>
      {open && (
        <div className="menu-in absolute top-full left-1/2 mt-2 w-[min(20rem,calc(100vw-1.5rem))] -translate-x-1/2 rounded-xl border border-line bg-surface p-2 text-sm shadow-xl">
          <p className="px-2 pt-1 pb-1.5 font-display font-bold">Six things to try</p>
          <ol>
            {stops.map((s, i) => (
              <li key={s.title}>
                <button
                  onClick={() => {
                    setOpen(false);
                    closePanel();
                    s.go();
                  }}
                  className="flex w-full gap-3 rounded-lg px-2 py-1.5 text-left hover:bg-surface-2"
                >
                  <span className="font-mono text-xs leading-5 font-bold text-accent">{i + 1}</span>
                  <span>
                    <span className="block font-medium">{s.title}</span>
                    <span className="block text-xs text-muted">{s.body}</span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
