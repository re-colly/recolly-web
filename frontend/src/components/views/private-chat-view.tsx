"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Lock, Share2 } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import type { PrivateMessage } from "@/lib/contract";
import { qk, useConversations, useMe, usePrivateMessages } from "@/lib/queries";
import { Button } from "@/components/ui/button";
import { EmptyState, Notice } from "@/components/ui/misc";
import { Composer } from "@/components/chat/composer";
import { MessageList } from "@/components/chat/message-list";
import { fromPrivate } from "@/components/chat/views";
import { PageHeader } from "@/components/shell/app-shell";
import { ShareDialog } from "./share-dialog";

export function PrivateChatView() {
  const { workspaceId, conversationId } = useParams<{ workspaceId: string; conversationId: string }>();
  const { data: me } = useMe();
  const { data: convs } = useConversations(workspaceId);
  const { data: messages, isLoading } = usePrivateMessages(conversationId);
  const [sharing, setSharing] = useState(false);
  const qc = useQueryClient();
  const conv = convs?.find((c) => c.id === conversationId);

  const send = useMutation({
    mutationFn: (body: string) => api.sendPrivateMessage(conversationId, body),
    onSuccess: (m) => {
      qc.setQueryData<PrivateMessage[]>(qk.privateMessages(conversationId), (l) => (l && !l.some((x) => x.id === m.id) ? [...l, m] : l));
      void qc.invalidateQueries({ queryKey: qk.conversations(workspaceId) });
    },
  });

  return (
    <>
      <PageHeader
        title={conv?.title ?? "Private chat"}
        subtitle={
          <span className="inline-flex items-center gap-1">
            <Lock size={11} /> Private chat with the agent
          </span>
        }
        actions={
          <Button variant="secondary" size="sm" onClick={() => setSharing(true)} disabled={!messages?.length}>
            <Share2 size={14} /> Share
          </Button>
        }
      />
      <MessageList
        messages={(messages ?? []).map((m) => fromPrivate(m, me))}
        loading={isLoading}
        header={
          <Notice tone="accent" className="mx-4 mb-3 flex items-center gap-2">
            <Lock size={14} /> Only you can see this chat. It is never added to team memory unless you share it.
          </Notice>
        }
        empty={<EmptyState title="Ask the agent anything" body="It can use team memory you have access to, but nobody else sees this conversation." />}
      />
      <Composer placeholder="Ask Recolly privately" onSend={(b) => send.mutateAsync(b)} agentAlways autoFocus />
      {messages && sharing && (
        <ShareDialog
          open={sharing}
          onClose={() => setSharing(false)}
          workspaceId={workspaceId}
          conversationId={conversationId}
          messages={messages}
        />
      )}
    </>
  );
}
