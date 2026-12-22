"use client";

import { useQuery } from "@tanstack/react-query";
import { RotateCw } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Markdown } from "@/components/chat/markdown";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/components/ui/logo";
import { Notice } from "@/components/ui/misc";

const PERIODS = [
  { label: "Last day", days: 1 },
  { label: "Last week", days: 7 },
  { label: "I'm new here", days: undefined },
];

export function CatchUpView({ workspaceId, of, id, name }: { workspaceId: string; of: "channel" | "repository"; id: string; name: string }) {
  const [days, setDays] = useState<number | undefined>(7);
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ["catch-up", of, id, of === "channel" ? (days ?? "all") : "all"],
    queryFn: () => (of === "channel" ? api.catchUpOnChannel(workspaceId, id, days) : api.catchUpOnRepository(workspaceId, id)),
    // Each summary costs an AI request, so only write a new one when asked.
    staleTime: 10 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  });
  return (
    <div className="space-y-4 p-4">
      <h3 className="font-display text-lg font-bold">{of === "channel" ? `#${name}` : name}</h3>
      {of === "channel" && (
        <div role="group" aria-label="Period" className="flex flex-wrap gap-1.5">
          {PERIODS.map((p) => (
            <button
              key={p.label}
              aria-pressed={days === p.days}
              onClick={() => setDays(p.days)}
              className={cn(
                "rounded-full border px-3 py-1 text-xs font-medium",
                days === p.days ? "border-accent bg-accent-soft text-accent" : "border-line text-muted hover:text-ink",
              )}
            >
              {p.label}
            </button>
          ))}
        </div>
      )}
      {isFetching ? (
        <p role="status" className="flex items-center gap-2.5 py-6 text-sm">
          <LogoMark size={24} busy /> <span className="shimmer">Reading {of === "channel" ? "the channel" : "the repository"}…</span>
        </p>
      ) : error ? (
        <Notice tone="danger">{error.message}</Notice>
      ) : (
        data && (
          <>
            {!data.writtenByAi && data.sourceCount > 0 && (
              <Notice tone="warn">This is a plain list, not an AI summary. That needs a Gemini or Groq key.</Notice>
            )}
            <Markdown body={data.body} citations={data.citations} />
            {data.writtenByAi && (
              <p className="text-xs text-muted">
                Written by AI from {data.sourceCount} {data.sourceCount === 1 ? "source" : "sources"}. Open a source chip to check it.
              </p>
            )}
          </>
        )
      )}
      {!isFetching && (
        <Button size="sm" variant="secondary" onClick={() => void refetch()}>
          <RotateCw size={13} /> Write it again
        </Button>
      )}
    </div>
  );
}
