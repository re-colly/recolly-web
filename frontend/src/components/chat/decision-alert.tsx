"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Gavel } from "lucide-react";
import { api } from "@/lib/api";
import type { DecisionAlert, Message } from "@/lib/contract";
import { useMentionData } from "@/lib/mentions";
import { formatTime } from "@/lib/utils";
import { messageUrl, SourceLink } from "./source-link";

/** "You already decided this", shown under a message that goes against a decision. */
export function DecisionAlertNote({ messageId, alert, isMine }: { messageId: string; alert: DecisionAlert; isMine?: boolean }) {
  const { workspaceId, me, members, channels } = useMentionData();
  const role = members.find((m) => m.user.id === me?.id)?.role;
  const canDismiss = isMine || role === "owner" || role === "admin";
  const qc = useQueryClient();
  const dismiss = useMutation({
    mutationFn: () => api.dismissAlert(messageId),
    onSuccess: () => {
      for (const key of ["messages", "thread"]) {
        qc.setQueriesData<Message[]>({ queryKey: [key] }, (l) => l?.map((m) => (m.id === messageId ? { ...m, alert: null } : m)));
      }
    },
  });
  const channel = channels.find((c) => c.id === alert.channelId)?.name;
  const link = "font-medium text-accent hover:underline";
  return (
    <aside aria-label="Earlier decision" className="msg-enter mt-2 max-w-xl rounded-xl border border-warn/40 bg-warn-soft px-3.5 py-2.5 text-sm">
      <p className="flex items-center gap-1.5 font-medium">
        <Gavel size={14} className="shrink-0 text-warn" /> This may go against a team decision
      </p>
      <p className="mt-1">
        <span className="font-medium">{alert.title}.</span> {alert.reason}
      </p>
      <p className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
        <span>
          Decided {formatTime(alert.decidedAt)}
          {channel && ` in #${channel}`}
        </span>
        {alert.sourceMessageId && (
          <SourceLink href={messageUrl(workspaceId, alert.channelId, alert.sourceMessageId)} className={link}>
            See the original chat
          </SourceLink>
        )}
        <SourceLink href={`/w/${workspaceId}/decisions?focus=${alert.decisionId}`} className={link}>
          Open decision
        </SourceLink>
        {canDismiss && (
          <button onClick={() => dismiss.mutate()} disabled={dismiss.isPending} className="hover:text-ink hover:underline">
            Dismiss
          </button>
        )}
      </p>
      {dismiss.error && <p className="mt-1 text-xs text-danger">{dismiss.error.message}</p>}
    </aside>
  );
}
