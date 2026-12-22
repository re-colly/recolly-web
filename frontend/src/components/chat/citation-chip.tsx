"use client";

import { FileCode2, GitCommitHorizontal, GitPullRequest, MessageSquare, CircleDot, Gavel, Share2 } from "lucide-react";
import type { Citation, CitationKind } from "@/lib/contract";
import { useUi } from "@/lib/store";

export const citationIcon: Record<CitationKind, typeof FileCode2> = {
  message: MessageSquare,
  file: FileCode2,
  pr: GitPullRequest,
  issue: CircleDot,
  commit: GitCommitHorizontal,
  shared_chat: Share2,
  decision: Gavel,
};

/** A source chip on an agent reply. Opens the source in the context panel. */
export function CitationChip({ citation }: { citation: Citation }) {
  const openPanel = useUi((s) => s.openPanel);
  const Icon = citationIcon[citation.kind];
  return (
    <button
      type="button"
      onClick={() => openPanel({ kind: "citation", citation })}
      title={citation.title}
      className="mx-0.5 inline-flex translate-y-[-1px] items-center gap-1 rounded-full border border-accent/40 bg-accent-soft px-1.5 py-px align-middle font-mono text-[11px] font-medium text-accent transition-transform hover:-translate-y-0.5 hover:border-accent"
    >
      <Icon size={11} />
      {citation.ref}
    </button>
  );
}
