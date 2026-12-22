"use client";

import { useQuery } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import type { Explanation } from "@/lib/contract";
import { citationIcon } from "@/components/chat/citation-chip";
import { SourceLink } from "@/components/chat/source-link";
import { Badge, EmptyState, Notice, Spinner } from "@/components/ui/misc";

const audienceText: Record<Explanation["audience"], string> = {
  public_channel:
    "Everyone in this workspace can read this channel, so Recolly only looked at things they can all see: public channels, shared chats and connected repositories. It left out private chats and restricted channels.",
  restricted_channel:
    "Recolly only looked at this channel, public channels, shared chats and connected repositories. It left out private chats and every other restricted channel.",
  private_chat: "Only you can see this chat. Recolly looked at chats shared with the whole workspace and connected repositories, not at channel messages.",
};

function Source({ s }: { s: Explanation["sources"][number] }) {
  const Icon = citationIcon[s.kind];
  const external = s.url?.startsWith("http");
  const title = "text-sm font-medium hover:text-accent";
  return (
    <li className="rounded-lg border border-line p-3">
      <div className="flex items-center gap-2">
        <Icon size={13} className="shrink-0 text-muted" />
        <span className="min-w-0 flex-1 truncate">
          {!s.url ? (
            <span className="text-sm font-medium">{s.title}</span>
          ) : external ? (
            <a href={s.url} target="_blank" rel="noreferrer noopener" className={title}>
              {s.title}
            </a>
          ) : (
            <SourceLink href={s.url} className={title}>
              {s.title}
            </SourceLink>
          )}
        </span>
        <span className="font-mono text-[11px] text-accent">{s.ref}</span>
      </div>
      <p className="mt-1 line-clamp-3 text-xs text-muted">{s.snippet}</p>
    </li>
  );
}

/** "Why did it say that?": what the agent looked at for one answer. */
export function ExplainView({ workspaceId, messageId, where }: { workspaceId: string; messageId: string; where: "channel" | "private" }) {
  const { data, error } = useQuery({
    queryKey: ["explanation", messageId],
    queryFn: () => api.explainAnswer(workspaceId, messageId, where),
    retry: false,
  });
  if (error) return <Notice tone="danger" className="m-4">{error.message}</Notice>;
  if (!data) return <div className="flex justify-center p-8"><Spinner /></div>;
  if (!data.recorded) {
    return <EmptyState title="Not recorded" body="Recolly didn't save what it looked at for this answer. New @agent answers will show it." />;
  }
  const used = data.sources.filter((s) => s.used);
  const unused = data.sources.filter((s) => !s.used);
  const found = data.sources.length + data.hiddenSources;
  return (
    <div className="space-y-5 p-4">
      <dl className="grid grid-cols-3 gap-2 text-center">
        {[
          [data.recentMessages, "recent messages read"],
          [found, "memories found"],
          [used.length, "used in the answer"],
        ].map(([n, label]) => (
          <div key={label} className="flex flex-col-reverse rounded-lg border border-line px-1 py-2">
            <dt className="text-[11px] leading-tight text-muted">{label}</dt>
            <dd className="font-display text-xl font-bold">{n}</dd>
          </div>
        ))}
      </dl>
      {found === 0 && (
        <Notice tone="warn">Recolly found nothing in team memory for this question, so check this answer before relying on it.</Notice>
      )}
      {found > 0 && used.length === 0 && (
        <Notice tone="warn">Recolly found memories but the answer doesn&apos;t cite any of them, so check it before relying on it.</Notice>
      )}
      <section>
        <h3 className="mb-1.5 flex items-center gap-1.5 text-sm font-semibold">
          <ShieldCheck size={14} className="text-accent" /> What it was allowed to see
        </h3>
        <p className="text-sm text-muted">{audienceText[data.audience]}</p>
      </section>
      {used.length > 0 && (
        <section>
          <h3 className="mb-2 text-sm font-semibold">Used in the answer</h3>
          <ul className="space-y-2">{used.map((s) => <Source key={s.ref} s={s} />)}</ul>
        </section>
      )}
      {unused.length > 0 && (
        <section>
          <h3 className="mb-2 text-sm font-semibold">Found but not used</h3>
          <ul className="space-y-2">{unused.map((s) => <Source key={s.ref} s={s} />)}</ul>
        </section>
      )}
      {data.hiddenSources > 0 && (
        <p className="text-xs text-muted">
          {data.hiddenSources} more {data.hiddenSources === 1 ? "source is" : "sources are"} in a channel you can&apos;t open.
        </p>
      )}
      {data.model && <p className="text-xs text-muted">Written by <Badge>{data.model}</Badge>. AI answers can be wrong, even with sources.</p>}
    </div>
  );
}
