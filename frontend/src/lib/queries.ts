"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, realtime } from "@/lib/api";
import type { Channel, Id, Member, Message, PrivateMessage, ServerEvent } from "@/lib/contract";
import type { RealtimeStatus } from "@/lib/realtime";
import { useUi } from "@/lib/store";

/** Query keys in one place so cache updates stay consistent. */
export const qk = {
  me: ["me"] as const,
  workspaces: ["workspaces"] as const,
  workspace: (id: Id) => ["workspace", id] as const,
  members: (ws: Id) => ["members", ws] as const,
  channels: (ws: Id) => ["channels", ws] as const,
  messages: (ch: Id) => ["messages", ch] as const,
  conversations: (ws: Id) => ["conversations", ws] as const,
  privateMessages: (conv: Id) => ["private-messages", conv] as const,
  thread: (ch: Id, root: Id) => ["thread", ch, root] as const,
  decisions: (ws: Id) => ["decisions", ws] as const,
  memoryMap: (ws: Id) => ["memory-map", ws] as const,
  repos: (ws: Id) => ["repos", ws] as const,
  myKeys: ["my-keys"] as const,
};

export const useMe = () => useQuery({ queryKey: qk.me, queryFn: () => api.me() });
export const useWorkspaces = () => useQuery({ queryKey: qk.workspaces, queryFn: () => api.listWorkspaces() });
export const useWorkspace = (id: Id) => useQuery({ queryKey: qk.workspace(id), queryFn: () => api.getWorkspace(id) });
export const useMembers = (ws: Id) => useQuery({ queryKey: qk.members(ws), queryFn: () => api.listMembers(ws) });
export const useChannels = (ws: Id) => useQuery({ queryKey: qk.channels(ws), queryFn: () => api.listChannels(ws) });
export const useConversations = (ws: Id) =>
  useQuery({ queryKey: qk.conversations(ws), queryFn: () => api.listPrivateConversations(ws) });
/** Checks again every few seconds while a repository is still being read. */
export const useRepos = (ws: Id) =>
  useQuery({
    queryKey: qk.repos(ws),
    queryFn: () => api.listRepositories(ws),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "indexing" || r.status === "queued") ? 5000 : false),
  });
export const useDecisions = (ws: Id) => useQuery({ queryKey: qk.decisions(ws), queryFn: () => api.listDecisions(ws) });
export const useMyKeys = () => useQuery({ queryKey: qk.myKeys, queryFn: () => api.listMyKeys() });

const PAGE = 30;

/** Loaded messages of a channel, oldest first (top-level and thread replies). */
export function useMessages(ch: Id) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: qk.messages(ch),
    queryFn: async () => {
      const page = await api.listMessages(ch, { limit: PAGE });
      qc.setQueryData(["messages-cursor", ch], page.nextCursor);
      return page.items;
    },
  });
}

/**
 * One thread: its first message, then the replies. Fetched on its own, because old
 * threads are not in the channel's loaded page. Opening a reply opens its whole thread.
 */
export function useThread(ch: Id, messageId: Id) {
  const { data: live } = useMessages(ch);
  const thread = useQuery({
    queryKey: qk.thread(ch, messageId),
    queryFn: async () => {
      const list = await api.listThread(ch, messageId);
      const parent = list[0]?.threadRootId;
      return parent ? api.listThread(ch, parent) : list;
    },
    retry: false,
  });
  // Messages in the channel's page get live updates, so they win over the fetched copy.
  const rootId = thread.data?.[0]?.id ?? messageId;
  const byId = new Map((thread.data ?? []).map((m) => [m.id, m]));
  for (const m of live ?? []) if (m.id === rootId || m.threadRootId === rootId) byId.set(m.id, m);
  const root = byId.get(rootId);
  byId.delete(rootId);
  const replies = [...byId.values()].sort((a, b) => Date.parse(a.createdAt) - Date.parse(b.createdAt));
  return { root, replies, loading: thread.isLoading && !root };
}

/** "Load older messages": fetches the page before the oldest loaded message. */
export function useLoadOlder(ch: Id) {
  const qc = useQueryClient();
  const { data: cursor } = useQuery<string | null>({ queryKey: ["messages-cursor", ch], queryFn: () => null, enabled: false });
  const [loading, setLoading] = useState(false);
  async function loadOlder() {
    if (!cursor || loading) return;
    setLoading(true);
    try {
      const page = await api.listMessages(ch, { before: cursor, limit: PAGE });
      qc.setQueryData<Message[]>(qk.messages(ch), (l) => [...page.items, ...(l ?? []).filter((m) => !page.items.some((x) => x.id === m.id))]);
      qc.setQueryData(["messages-cursor", ch], page.nextCursor);
    } finally {
      setLoading(false);
    }
  }
  return { hasMore: !!cursor, loading, loadOlder };
}

export const useWorkspaceKeys = (ws: Id) =>
  useQuery({ queryKey: ["workspace-keys", ws], queryFn: () => api.listWorkspaceKeys(ws) });

export const usePrivateMessages = (conv: Id) =>
  useQuery({ queryKey: qk.privateMessages(conv), queryFn: () => api.listPrivateMessages(conv) });

type AnyMsg = Message | PrivateMessage;
function patchById<T extends AnyMsg>(list: T[] | undefined, id: Id, fn: (m: T) => T): T[] | undefined {
  if (!list) return list;
  let hit = false;
  const next = list.map((m) => {
    if (m.id !== id) return m;
    hit = true;
    return fn(m);
  });
  return hit ? next : list;
}

/**
 * Connects the socket and applies server events to the query cache.
 * Mount once, in the app shell.
 */
export function useRealtimeSync() {
  const qc = useQueryClient();
  const setAgentError = useUi((s) => s.setAgentError);
  const setDecisionError = useUi((s) => s.setDecisionError);

  useEffect(() => {
    realtime.connect();
    const off = realtime.onEvent((e: ServerEvent) => {
      const patchAll = (id: Id, fn: (m: AnyMsg) => AnyMsg) => {
        qc.setQueriesData<Message[]>({ queryKey: ["messages"] }, (l) => patchById(l, id, fn as (m: Message) => Message));
        qc.setQueriesData<PrivateMessage[]>({ queryKey: ["private-messages"] }, (l) =>
          patchById(l, id, fn as (m: PrivateMessage) => PrivateMessage),
        );
      };
      switch (e.type) {
        case "message.created": {
          const m = e.message;
          if (m.author.type === "user") {
            const { id } = m.author.user;
            useUi.getState().clearTyping(m.channelId, id);
            // Someone who joined after the member list was loaded.
            const lists = qc.getQueriesData<Member[]>({ queryKey: ["members"] });
            if (!lists.some(([, l]) => l?.some((x) => x.user.id === id))) void qc.invalidateQueries({ queryKey: ["members"] });
          }
          qc.setQueryData<Message[]>(qk.messages(m.channelId), (l) => {
            if (!l || l.some((x) => x.id === m.id)) return l;
            let next = [...l, m];
            if (m.threadRootId) {
              next = next.map((x) => (x.id === m.threadRootId ? { ...x, replyCount: x.replyCount + 1 } : x));
            }
            return next;
          });
          // Live unread count for channels that are not open (F10).
          const myId = (qc.getQueryData(qk.me) as { id: Id } | null | undefined)?.id;
          if (m.author.type === "user" && m.author.user.id !== myId && !m.threadRootId && useUi.getState().activeChannelId !== m.channelId) {
            qc.setQueriesData<Channel[]>({ queryKey: ["channels"] }, (l) =>
              l?.map((c) => (c.id === m.channelId ? { ...c, unreadCount: c.unreadCount + 1 } : c)),
            );
          }
          // Private chats: the conversation id arrives as channelId (see mock-api.ts).
          qc.setQueryData<PrivateMessage[]>(qk.privateMessages(m.channelId), (l) => {
            if (!l || l.some((x) => x.id === m.id)) return l;
            return [
              ...l,
              {
                id: m.id,
                conversationId: m.channelId,
                role: m.author.type === "agent" ? "agent" : "user",
                body: m.body,
                status: m.status,
                citations: m.citations,
                createdAt: m.createdAt,
              },
            ];
          });
          break;
        }
        case "message.delta":
          patchAll(e.messageId, (m) => ({ ...m, body: m.body + e.chunk, status: "streaming" }));
          break;
        case "message.completed":
          patchAll(e.messageId, (m) => ({ ...m, body: e.body, citations: e.citations, status: "complete", ...(e.keyUsed && { keyUsed: e.keyUsed }) }));
          break;
        case "message.updated":
          void qc.invalidateQueries({ queryKey: ["thread", e.message.channelId] });
          setAgentError(e.message.id, null);
          qc.setQueryData<Message[]>(qk.messages(e.message.channelId), (l) =>
            patchById(l, e.message.id, (old) => ({ ...e.message, replyCount: Math.max(old.replyCount, e.message.replyCount), myFeedback: e.message.myFeedback === undefined ? old.myFeedback : e.message.myFeedback, alert: e.message.alert === undefined ? old.alert : e.message.alert })),
          );
          break;
        case "message.reactions":
          patchAll(e.messageId, (m) => ({ ...m, reactions: e.reactions }));
          break;
        case "message.alert":
          patchAll(e.messageId, (m) => ({ ...m, alert: e.alert }));
          break;
        case "decision.failed":
          setDecisionError(e.detail);
          void qc.invalidateQueries({ queryKey: ["decisions"] });
          break;
        case "decisions.changed":
          void qc.invalidateQueries({ queryKey: ["decisions"] });
          void qc.invalidateQueries({ queryKey: ["memory-map"] });
          void qc.invalidateQueries({ queryKey: ["members"] }); // a new member may have confirmed it
          break;
        case "message.deleted":
          void qc.invalidateQueries({ queryKey: ["thread", e.channelId] });
          qc.setQueryData<Message[]>(qk.messages(e.channelId), (l) => l?.filter((m) => m.id !== e.messageId));
          break;
        case "agent.error":
          setAgentError(e.messageId, { reason: e.reason, detail: e.detail });
          patchAll(e.messageId, (m) => ({ ...m, status: "failed" }));
          break;
        case "typing": {
          const myId = (qc.getQueryData(qk.me) as { id: Id } | null | undefined)?.id;
          if (e.userId !== myId) useUi.getState().markTyping(e.channelId, e.userId);
          break;
        }
      }
    });
    // Catch up on what was missed while the connection was down.
    let dropped = false;
    const offStatus = realtime.onStatus((s) => {
      if (s === "reconnecting") dropped = true;
      if (s !== "open" || !dropped) return;
      dropped = false;
      for (const key of ["messages", "private-messages", "channels", "conversations", "decisions", "thread"]) void qc.invalidateQueries({ queryKey: [key] });
    });
    return () => {
      off();
      offStatus();
    };
  }, [qc, setAgentError, setDecisionError]);
}

/** Retry and rate buttons on agent answers in a channel. */
export function useAnswerActions(ch: Id) {
  const qc = useQueryClient();
  const setAgentError = useUi((s) => s.setAgentError);
  const patch = (id: Id, fn: (m: Message) => Message) => qc.setQueryData<Message[]>(qk.messages(ch), (l) => patchById(l, id, fn));
  return {
    retry: (id: Id) =>
      api.retryMessage(id).then(
        () => undefined, // the live update shows the new answer
        (e: Error) => setAgentError(id, { reason: "provider_error", detail: e.message }),
      ),
    rate: (id: Id, rating: "up" | "down" | null) =>
      api.rateMessage(id, rating).then(
        () => patch(id, (m) => ({ ...m, myFeedback: rating })),
        (e: Error) => console.error("Could not save the rating", e),
      ),
  };
}

/** "Save as decision": the AI writes it up from a message and its thread, then someone confirms it. */
export function useSaveDecision(ws: Id, ch: Id) {
  const router = useRouter();
  const setDecisionError = useUi((s) => s.setDecisionError);
  return async (messageId: Id) => {
    setDecisionError(null);
    router.push(`/w/${ws}/decisions`);
    try {
      const thread = await api.listThread(ch, messageId);
      const ids = thread.filter((m) => m.status === "complete" && !m.deletedAt).map((m) => m.id);
      await api.proposeDecision(ch, ids.slice(0, 100));
    } catch (e) {
      setDecisionError((e as Error).message);
    }
  };
}

export function useRealtimeStatus(): RealtimeStatus {
  const [status, setStatus] = useState<RealtimeStatus>(realtime.status());
  useEffect(() => realtime.onStatus(setStatus), []);
  return status;
}
