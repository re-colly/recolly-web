"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ExternalLink, Search, X } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import type { Citation } from "@/lib/contract";
import { useMe, useAnswerActions, useChannels, useSaveDecision, useThread } from "@/lib/queries";
import { useUi, type PanelState } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyState, Spinner } from "@/components/ui/misc";
import { citationIcon } from "@/components/chat/citation-chip";
import { Composer } from "@/components/chat/composer";
import { MessageItem } from "@/components/chat/message-item";
import { SourceLink } from "@/components/chat/source-link";
import { fromMessage } from "@/components/chat/views";
import { CatchUpView } from "./catch-up-view";
import { ExplainView } from "./explain-view";

const kindLabel = { message: "Chat message", file: "Code file", pr: "Pull request", issue: "Issue", commit: "Commit", shared_chat: "Shared chat", decision: "Team decision" };

function CitationView({ c }: { c: Citation }) {
  const Icon = citationIcon[c.kind];
  const external = c.url?.startsWith("http");
  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center gap-2 text-xs text-muted">
        <Icon size={14} /> {kindLabel[c.kind]} · source {c.ref}
      </div>
      <h3 className="font-semibold">{c.title}</h3>
      <blockquote
        className={
          c.kind === "file" || c.kind === "commit"
            ? "whitespace-pre-wrap rounded-lg border border-line bg-canvas p-3 font-mono text-[13px]"
            : "rounded-lg border border-line bg-canvas p-3 text-sm"
        }
      >
        {c.snippet}
      </blockquote>
      {c.url &&
        (external ? (
          <a href={c.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-sm font-medium text-accent hover:underline">
            Open on GitHub <ExternalLink size={13} />
          </a>
        ) : (
          <SourceLink href={c.url} className="text-sm font-medium text-accent hover:underline">
            {c.kind === "decision" ? "Open decision" : c.kind === "message" ? "See the original chat" : "Open"}
          </SourceLink>
        ))}
      <p className="text-xs text-muted">The agent only cites sources you are allowed to see.</p>
    </div>
  );
}

function ThreadView({ workspaceId, channelId, rootId }: { workspaceId: string; channelId: string; rootId: string }) {
  const { root, replies, loading } = useThread(channelId, rootId);
  const saveDecision = useSaveDecision(workspaceId, channelId);
  const { data: me } = useMe();
  const answers = useAnswerActions(channelId);
  const { data: channels } = useChannels(workspaceId);
  const canPost = channels?.find((c) => c.id === channelId)?.isMember ?? true;
  const send = useMutation({
    mutationFn: (body: string) => api.sendMessage(channelId, { clientId: crypto.randomUUID(), body, threadRootId: root!.id }),
  });
  const onSaveDecision = canPost && root ? () => void saveDecision(root.id) : undefined;
  if (loading) return <div className="flex justify-center p-8"><Spinner /></div>;
  if (!root) return <EmptyState title="Message not found" body="It was deleted, or it's in a channel you can't open." />;
  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto py-2">
        <MessageItem
          m={fromMessage(root, me)}
          onSaveDecision={onSaveDecision}
          onReact={(e, mine) => void (mine ? api.removeReaction(root.id, e) : api.addReaction(root.id, e))}
        />
        <div className="mx-4 my-2 flex items-center gap-2 text-xs text-muted">
          {replies.length} {replies.length === 1 ? "reply" : "replies"}
          <span className="h-px flex-1 bg-line" />
        </div>
        {replies.map((m) => (
          <MessageItem
            key={m.id}
            m={fromMessage(m, me)}
            onSaveDecision={m.status === "complete" ? onSaveDecision : undefined}
            onRetry={() => void answers.retry(m.id)}
            onRate={(r) => void answers.rate(m.id, r)}
            onReact={(e, mine) => void (mine ? api.removeReaction(m.id, e) : api.addReaction(m.id, e))}
            onEdit={(b) => api.editMessage(m.id, b)}
            onDelete={() => api.deleteMessage(m.id)}
          />
        ))}
      </div>
      {canPost ? (
        <Composer placeholder="Reply in thread" onSend={(b) => send.mutateAsync(b)} autoFocus />
      ) : (
        <p className="border-t border-line px-4 py-3 text-center text-sm text-muted">Join the channel to reply.</p>
      )}
    </div>
  );
}

function SearchView({ workspaceId, initial }: { workspaceId: string; initial: string }) {
  const [q, setQ] = useState(initial);
  const [submitted, setSubmitted] = useState(initial);
  const { data, isFetching } = useQuery({
    queryKey: ["search", workspaceId, submitted],
    queryFn: () => api.search(workspaceId, submitted),
    enabled: submitted.length > 1,
  });
  return (
    <div className="space-y-3 p-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setSubmitted(q.trim());
        }}
        className="relative"
      >
        <Search size={14} className="absolute top-3 left-3 text-muted" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search messages, decisions, code" className="pl-8" autoFocus />
      </form>
      {isFetching && <Spinner />}
      {data && data.length === 0 && <EmptyState title="No results" body="Try different words. Search only covers what you can see." />}
      <ul className="space-y-2">
        {data?.map((r, i) => (
          <li key={i} className="rounded-lg border border-line p-3">
            {r.url ? (
              <SourceLink href={r.url} className="text-sm font-medium hover:text-accent">
                {r.title}
              </SourceLink>
            ) : (
              <p className="text-sm font-medium">{r.title}</p>
            )}
            <p className="mt-1 line-clamp-3 text-xs text-muted">{r.snippet}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

const titles: Record<NonNullable<PanelState>["kind"], string> = {
  citation: "Source",
  thread: "Thread",
  search: "Search memory",
  explain: "Why did it say that?",
  "catch-up": "Catch me up",
};

export function ContextPanel({ workspaceId }: { workspaceId: string }) {
  const panel = useUi((s) => s.panel);
  const close = useUi((s) => s.closePanel);
  if (!panel) return null;
  const title = titles[panel.kind];
  return (
    <aside
      aria-label={title}
      className="fixed inset-0 z-40 flex flex-col bg-surface lg:static lg:z-auto lg:w-[360px] lg:shrink-0 lg:border-l lg:border-line"
    >
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-line px-4">
        <h2 className="font-semibold">{title}</h2>
        <Button variant="ghost" size="icon" onClick={close} aria-label="Close panel">
          <X size={16} />
        </Button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {panel.kind === "citation" && <CitationView c={panel.citation} />}
        {panel.kind === "thread" && <ThreadView workspaceId={workspaceId} key={panel.rootId} channelId={panel.channelId} rootId={panel.rootId} />}
        {panel.kind === "search" && <SearchView workspaceId={workspaceId} initial={panel.query} />}
        {panel.kind === "explain" && <ExplainView key={panel.messageId} workspaceId={workspaceId} messageId={panel.messageId} where={panel.where} />}
        {panel.kind === "catch-up" && <CatchUpView key={panel.id} workspaceId={workspaceId} of={panel.of} id={panel.id} name={panel.name} />}
      </div>
    </aside>
  );
}
