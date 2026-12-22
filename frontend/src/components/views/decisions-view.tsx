"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Gavel, Plus, Trash2, X } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Decision } from "@/lib/contract";
import { useMentionData } from "@/lib/mentions";
import { qk, useChannels, useDecisions } from "@/lib/queries";
import { useUi } from "@/lib/store";
import { cn, formatTime } from "@/lib/utils";
import { messageUrl, SourceLink } from "@/components/chat/source-link";
import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/input";
import { EmptyState, Notice, Spinner } from "@/components/ui/misc";

function AddDecision({ workspaceId, onDone }: { workspaceId: string; onDone: () => void }) {
  const { data: channels } = useChannels(workspaceId);
  const joined = channels?.filter((c) => c.isMember && !c.archivedAt) ?? [];
  const [channelId, setChannelId] = useState("");
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: () => api.createDecision(channelId || joined[0]!.id, { title: title.trim(), summary: summary.trim() }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.decisions(workspaceId) });
      onDone();
    },
  });
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      {create.error && <Notice tone="danger">{create.error.message}</Notice>}
      <Field label="Decision">
        <Input required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Use Redis for live chat" autoFocus />
      </Field>
      <Field label="Why" hint="A sentence or two, so people remember the reason.">
        <Textarea required rows={3} maxLength={8000} value={summary} onChange={(e) => setSummary(e.target.value)} />
      </Field>
      <Field label="Channel" hint="People who can see this channel can see the decision.">
        <select value={channelId || joined[0]?.id} onChange={(e) => setChannelId(e.target.value)} className="h-10 w-full rounded-lg border border-line bg-canvas px-3 text-sm">
          {joined.map((c) => (
            <option key={c.id} value={c.id}>
              #{c.name}
            </option>
          ))}
        </select>
      </Field>
      <div className="flex justify-end">
        <Button type="submit" loading={create.isPending} disabled={!title.trim() || !summary.trim() || joined.length === 0}>
          Add decision
        </Button>
      </div>
    </form>
  );
}

function DecisionCard({ d, workspaceId, focused }: { d: Decision; workspaceId: string; focused: boolean }) {
  const { me, members, channels } = useMentionData();
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: qk.decisions(workspaceId) });
  const confirm = useMutation({ mutationFn: () => api.confirmDecision(d), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => api.deleteDecision(d), onSuccess: refresh });
  const [removing, setRemoving] = useState(false);
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (focused) ref.current?.scrollIntoView({ block: "center" });
  }, [focused]);

  const channel = channels.find((c) => c.id === d.channelId);
  const role = members.find((m) => m.user.id === me?.id)?.role;
  const canRemove = d.proposedBy === me?.id || role === "owner" || role === "admin";
  const nameOf = (id: string | null) => members.find((m) => m.user.id === id)?.user.displayName ?? "a former member";
  const error = confirm.error ?? remove.error;
  const open = d.status !== "confirmed";

  return (
    <li ref={ref} className={cn("msg-enter rounded-xl border bg-surface p-4", focused ? "border-accent ring-4 ring-accent/15" : "border-line")}>
      {d.status === "pending" ? (
        <p role="status" className="flex items-center gap-2 text-sm">
          <Spinner className="h-4 w-4" /> <span className="shimmer">Recolly is writing up this decision…</span>
        </p>
      ) : (
        <>
          <h3 className="font-display text-base font-bold">{d.title}</h3>
          <p className="mt-1 whitespace-pre-wrap text-sm">{d.summary}</p>
        </>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted">
        <span>
          {open ? `Suggested by ${nameOf(d.proposedBy)}` : `Confirmed by ${nameOf(d.confirmedBy)}`} · {formatTime(d.confirmedAt ?? d.createdAt)}
          {channel && ` · #${channel.name}`}
        </span>
        {d.sourceMessageIds[0] && (
          <SourceLink href={messageUrl(workspaceId, d.channelId, d.sourceMessageIds[0])} className="font-medium text-accent hover:underline">
            See the original chat
          </SourceLink>
        )}
        <span className="ml-auto flex items-center gap-2">
          {canRemove && !removing && (
            <Button size="sm" variant="ghost" onClick={() => setRemoving(true)}>
              <Trash2 size={13} /> {open ? "Discard" : "Remove"}
            </Button>
          )}
          {removing && (
            <>
              <Button size="sm" variant="ghost" onClick={() => setRemoving(false)}>
                Keep
              </Button>
              <Button size="sm" variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>
                Yes, {open ? "discard" : "remove"}
              </Button>
            </>
          )}
          {d.status === "proposed" && !removing && channel?.isMember && (
            <Button size="sm" loading={confirm.isPending} onClick={() => confirm.mutate()}>
              <Check size={14} /> Confirm
            </Button>
          )}
        </span>
      </div>
      {error && <Notice tone="danger" className="mt-3">{error.message}</Notice>}
    </li>
  );
}

export function DecisionsView() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const focus = useSearchParams().get("focus");
  const { data, isLoading, error } = useDecisions(workspaceId);
  const decisionError = useUi((s) => s.decisionError);
  const setDecisionError = useUi((s) => s.setDecisionError);
  const [adding, setAdding] = useState(false);
  const [q, setQ] = useState("");

  const matches = (data ?? []).filter((d) => `${d.title} ${d.summary}`.toLowerCase().includes(q.trim().toLowerCase()));
  const waiting = matches.filter((d) => d.status !== "confirmed");
  const decided = matches.filter((d) => d.status === "confirmed");
  const list = (items: Decision[]) => (
    <ul className="mt-3 space-y-3">
      {items.map((d) => (
        <DecisionCard key={d.id} d={d} workspaceId={workspaceId} focused={d.id === focus} />
      ))}
    </ul>
  );

  return (
    <>
      <PageHeader
        title={<span className="flex items-center gap-2"><Gavel size={16} className="text-accent" /> Decisions</span>}
        subtitle="What your team agreed, and where. Recolly speaks up when a message goes against one."
        actions={<Button size="sm" onClick={() => setAdding(true)}><Plus size={14} /> Add</Button>}
      />
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-8 p-4 py-6">
          {decisionError && (
            <Notice tone="danger" className="flex items-start gap-2">
              <span className="flex-1">Recolly couldn&apos;t write up that decision. {decisionError}</span>
              <button aria-label="Dismiss" onClick={() => setDecisionError(null)}><X size={15} /></button>
            </Notice>
          )}
          {error && <Notice tone="danger">{error.message}</Notice>}
          {isLoading ? (
            <div className="flex justify-center"><Spinner /></div>
          ) : data?.length === 0 ? (
            <EmptyState
              title="No decisions yet"
              body="Right-click a message where your team agreed on something and choose Save as decision. Recolly writes it up, and someone confirms it."
            />
          ) : (
            data && (
              <>
                <Input aria-label="Search decisions" placeholder="Search decisions" value={q} onChange={(e) => setQ(e.target.value)} />
                {matches.length === 0 && <EmptyState title="No matches" />}
                {waiting.length > 0 && (
                  <section>
                    <h2 className="font-semibold">Waiting for someone to confirm</h2>
                    <p className="text-sm text-muted">Recolly only treats a decision as final after a person confirms it.</p>
                    {list(waiting)}
                  </section>
                )}
                {decided.length > 0 && (
                  <section>
                    <h2 className="font-semibold">Decided</h2>
                    {list(decided)}
                  </section>
                )}
              </>
            )
          )}
        </div>
      </div>
      <Dialog open={adding} onClose={() => setAdding(false)} title="Add a decision">
        <AddDecision workspaceId={workspaceId} onDone={() => setAdding(false)} />
      </Dialog>
    </>
  );
}
