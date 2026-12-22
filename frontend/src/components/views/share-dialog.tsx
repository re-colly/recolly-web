"use client";

import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import type { PrivateMessage, Share, SharePreview } from "@/lib/contract";
import { useChannels, useWorkspace } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/misc";
import { Markdown } from "@/components/chat/markdown";

/**
 * Private to shared flow (F9, U5): pick messages and a target, preview exactly
 * what will be shared (with secrets redacted), confirm, and allow undo.
 */
export function ShareDialog({
  open,
  onClose,
  workspaceId,
  conversationId,
  messages,
}: {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  conversationId: string;
  messages: PrivateMessage[];
}) {
  const { data: channels } = useChannels(workspaceId);
  const { data: ws } = useWorkspace(workspaceId);
  const [selected, setSelected] = useState<Set<string>>(() => new Set(messages.map((m) => m.id)));
  const [target, setTarget] = useState<string>("");
  const [preview, setPreview] = useState<SharePreview | null>(null);
  const [done, setDone] = useState<Share | null>(null);

  const targetBody = () =>
    target === "workspace"
      ? { targetScopeType: "workspace" as const, targetScopeId: workspaceId }
      : { targetScopeType: "channel" as const, targetScopeId: target };
  const ordered = messages.filter((m) => selected.has(m.id)).map((m) => m.id);

  const loadPreview = useMutation({
    mutationFn: () => api.sharePreview(conversationId, { messageIds: ordered, ...targetBody() }),
    onSuccess: setPreview,
  });
  const share = useMutation({
    mutationFn: () => api.share(conversationId, { messageIds: ordered, ...targetBody() }),
    onSuccess: setDone,
  });
  const unshare = useMutation({ mutationFn: (id: string) => api.unshare(id), onSuccess: () => setDone(null) });

  const close = () => {
    setPreview(null);
    setDone(null);
    onClose();
  };
  const targetName = target === "workspace" ? `all of ${ws?.name ?? "the workspace"}` : `#${channels?.find((c) => c.id === target)?.name ?? ""}`;
  const redactions = preview?.messages.reduce((n, m) => n + m.redactions, 0) ?? 0;

  return (
    <Dialog open={open} onClose={close} title={done ? "Shared" : preview ? "Check before sharing" : "Share to team memory"}>
      {done ? (
        <div className="space-y-4">
          <p className="flex items-center gap-2 text-sm">
            <CheckCircle2 size={16} className="text-accent" /> {ordered.length} messages were shared with {targetName}. The agent can now cite them for people who can see {targetName}.
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" loading={unshare.isPending} onClick={() => unshare.mutate(done.id)}>
              Undo share
            </Button>
            <Button onClick={close}>Done</Button>
          </div>
        </div>
      ) : preview ? (
        <div className="space-y-4">
          <p className="text-sm text-muted">
            This is exactly what <strong className="text-ink">{targetName}</strong> will see. Your other private messages stay private.
          </p>
          {redactions > 0 && (
            <Notice tone="warn" className="flex items-center gap-2">
              <ShieldAlert size={14} /> {redactions} possible secret{redactions > 1 ? "s were" : " was"} found and will be replaced with [REDACTED].
            </Notice>
          )}
          <ul className="max-h-72 space-y-2 overflow-y-auto">
            {preview.messages.map((m) => (
              <li key={m.id} className="rounded-lg border border-line bg-canvas p-3">
                <Markdown body={m.body} />
              </li>
            ))}
          </ul>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setPreview(null)}>
              Back
            </Button>
            <Button loading={share.isPending} onClick={() => share.mutate()}>
              Share with {targetName}
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <fieldset>
            <legend className="mb-2 text-sm font-medium">Messages to share</legend>
            <ul className="max-h-56 space-y-1 overflow-y-auto rounded-lg border border-line p-2">
              {messages.map((m) => (
                <li key={m.id}>
                  <label className={cn("flex cursor-pointer gap-2 rounded-md p-2 text-sm hover:bg-surface-2", !selected.has(m.id) && "opacity-60")}>
                    <input
                      type="checkbox"
                      checked={selected.has(m.id)}
                      onChange={() =>
                        setSelected((s) => {
                          const n = new Set(s);
                          if (n.has(m.id)) n.delete(m.id);
                          else n.add(m.id);
                          return n;
                        })
                      }
                      className="mt-0.5 accent-[var(--accent)]"
                    />
                    <span className="line-clamp-2">
                      <strong>{m.role === "agent" ? "Recolly: " : "You: "}</strong>
                      {m.body}
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </fieldset>
          <label className="block space-y-1.5">
            <span className="text-sm font-medium">Share with</span>
            <select value={target} onChange={(e) => setTarget(e.target.value)} className="h-10 w-full rounded-lg border border-line bg-canvas px-3 text-sm">
              <option value="">Choose a channel or the workspace</option>
              {channels?.filter((c) => !c.archivedAt && c.isMember).map((c) => (
                <option key={c.id} value={c.id}>
                  #{c.name}
                  {c.visibility === "restricted" ? " (restricted)" : ""}
                </option>
              ))}
              <option value="workspace">Whole workspace memory</option>
            </select>
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button disabled={!target || ordered.length === 0} loading={loadPreview.isPending} onClick={() => loadPreview.mutate()}>
              Preview
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  );
}
