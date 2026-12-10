"use client";

import { Fragment } from "react";
import type { Citation } from "@/lib/contract";
import { useUi } from "@/lib/store";
import { citationIcon } from "./citation-chip";

/**
 * The "memory trail" under an agent answer: every source it recalled, in order.
 * Recall shows a connected trail above the answer, Notebook shows side notes,
 * Signal shows a source list (layout is in globals.css).
 */
export function AgentTrail({ citations }: { citations: Citation[] }) {
  const openPanel = useUi((s) => s.openPanel);
  return (
    <nav aria-label="Sources" className="agent-trail">
      <p className="trail-label mb-1 font-mono text-[11px] uppercase tracking-wider text-muted">Sources</p>
      <ol className="trail-list">
        {citations.map((c, i) => {
          const Icon = citationIcon[c.kind];
          return (
            <Fragment key={c.ref}>
              {i > 0 && (
                <li aria-hidden className="trail-connector">
                  <svg width="100%" height="2" preserveAspectRatio="none" viewBox="0 0 28 2">
                    <path className="trail-line" d="M0 1H28" stroke="var(--accent)" strokeWidth="1.5" />
                  </svg>
                </li>
              )}
              <li className="msg-enter" style={{ animationDelay: `${i * 90}ms` }}>
                <button
                  type="button"
                  onClick={() => openPanel({ kind: "citation", citation: c })}
                  className="trail-chip inline-flex max-w-[16rem] items-center gap-1.5 rounded-full border border-line bg-canvas px-2.5 py-1 font-mono text-[11px] text-ink transition-colors hover:border-accent hover:text-accent"
                  title={c.title}
                >
                  <Icon size={12} className="shrink-0 opacity-70" />
                  <span className="truncate">{c.title}</span>
                  <span className="text-accent">{c.ref}</span>
                </button>
              </li>
            </Fragment>
          );
        })}
      </ol>
    </nav>
  );
}
