"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Hash, History, Lock, Settings2 } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, realtime } from "@/lib/api";
import { qk, useAnswerActions, useChannels, useLoadOlder, useMe, useMessages, useSaveDecision } from "@/lib/queries";
import type { Channel, Message } from "@/lib/contract";
import { useUi } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/misc";
import { Composer } from "@/components/chat/composer";
import { TypingIndicator } from "@/components/chat/typing-indicator";
import { MessageList } from "@/components/chat/message-list";
import { fromMessage } from "@/components/chat/views";
import { PageHeader } from "@/components/shell/app-shell";
import { ChannelSettingsDialog } from "./channel-settings-dialog";

export function ChannelView() {
  const { workspaceId, channelId } = useParams<{ workspaceId: string; channelId: string }>();
  const search = useSearchParams();
  const { data: channels } = useChannels(workspaceId);
  const { data: messages, isLoading } = useMessages(channelId);
  const { data: me } = useMe();
  const answers = useAnswerActions(channelId);
  const older = useLoadOlder(channelId);
  const saveDecision = useSaveDecision(workspaceId, channelId);
  const setActiveChannelId = useUi((s) => s.setActiveChannelId);
  useEffect(() => {
    setActiveChannelId(channelId);
    return () => setActiveChannelId(null);
  }, [channelId, setActiveChannelId]);
  const openPanel = useUi((s) => s.openPanel);
  const qc = useQueryClient();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const channel = channels?.find((c) => c.id === channelId);

  // Mark the channel read when it is open (F10): clear the badge and tell the server.
  const lastId = messages?.at(-1)?.id;
  useEffect(() => {
    if (!lastId) return;
    qc.setQueryData<Channel[]>(qk.channels(workspaceId), (l) =>
      l?.map((c) => (c.id === channelId && c.unreadCount ? { ...c, unreadCount: 0, lastReadMessageId: lastId } : c)),
    );
    realtime.send({ type: "read.ack", channelId, lastReadId: lastId });
  }, [lastId, channelId, workspaceId, qc]);

  // Deep link: ?thread=<id> opens that thread (used by citation links).
  const threadParam = search.get("thread");
  useEffect(() => {
    if (threadParam) openPanel({ kind: "thread", channelId, rootId: threadParam });
  }, [threadParam, channelId, openPanel]);

  const send = useMutation({
    mutationFn: (body: string) => api.sendMessage(channelId, { clientId: crypto.randomUUID(), body }),
    // The socket also delivers it; this keeps the UI right if the socket is slow. Duplicates are skipped by id.
    onSuccess: (m) => qc.setQueryData<Message[]>(qk.messages(channelId), (l) => (l && !l.some((x) => x.id === m.id) ? [...l, m] : l)),
  });

  const join = useMutation({
    mutationFn: () => api.joinChannel(channelId),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.channels(workspaceId) }),
  });

  const topLevel = (messages ?? []).filter((m) => !m.threadRootId).map((m) => fromMessage(m, me));
  const archived = !!channel?.archivedAt;

  return (
    <>
      <PageHeader
        title={
          <span className="flex items-center gap-1.5">
            {channel?.visibility === "restricted" ? <Lock size={15} className="text-accent" /> : <Hash size={16} className="text-accent" />}
            {channel?.name ?? " "}
          </span>
        }
        subtitle={
          (channel?.visibility === "restricted"
            ? "Restricted: only channel members can see this or get answers from it"
            : "Visible to everyone in the workspace") + (channel ? ` · ${channel.memberCount} member${channel.memberCount === 1 ? "" : "s"}` : "")
        }
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              aria-label="Catch me up"
              onClick={() => channel && openPanel({ kind: "catch-up", of: "channel", id: channelId, name: channel.name })}
            >
              <History size={14} /> <span className="hidden sm:inline">Catch me up</span>
            </Button>
            <Button variant="ghost" size="icon" onClick={() => setSettingsOpen(true)} aria-label="Channel settings">
              <Settings2 size={16} />
            </Button>
          </>
        }
      />
      <MessageList
        messages={topLevel}
        loading={isLoading}
        empty={<EmptyState title={`This is the start of #${channel?.name ?? ""}`} body="Say hello, or mention @agent to ask a question about your team's code and decisions." />}
        onReply={(id) => openPanel({ kind: "thread", channelId, rootId: id })}
        onRetry={(id) => void answers.retry(id)}
        onReact={(id, emoji, mine) => void (mine ? api.removeReaction(id, emoji) : api.addReaction(id, emoji))}
        onEdit={(id, body) => api.editMessage(id, body)}
        onDelete={(id) => api.deleteMessage(id)}
        onSaveDecision={channel?.isMember && !archived ? (id) => void saveDecision(id) : undefined}
        onRate={(id, r) => void answers.rate(id, r)}
        hasMore={older.hasMore}
        onLoadOlder={older.loadOlder}
      />
      {archived ? (
        <p className="border-t border-line px-4 py-3 text-center text-sm text-muted">This channel is archived and read only.</p>
      ) : channel && !channel.isMember ? (
        <div className="flex flex-wrap items-center justify-center gap-3 border-t border-line px-4 py-4 text-sm">
          <span className="text-muted">You&apos;re previewing #{channel.name}. Join to post and get notified.</span>
          <Button loading={join.isPending} onClick={() => join.mutate()}>
            Join #{channel.name}
          </Button>
        </div>
      ) : (
        <Composer
          placeholder={`Message #${channel?.name ?? ""}`}
          onSend={(b) => send.mutateAsync(b)}
          onTyping={() => realtime.send({ type: "typing", channelId })}
          above={<TypingIndicator channelId={channelId} />}
        />
      )}
      {channel && <ChannelSettingsDialog channel={channel} open={settingsOpen} onClose={() => setSettingsOpen(false)} />}
    </>
  );
}
