import type { Message, PrivateMessage, User } from "@/lib/contract";
import type { MessageView } from "./message-item";

export const fromMessage = (m: Message, me?: User | null): MessageView => ({
  id: m.id,
  authorName: m.author.type === "agent" ? "Recolly" : m.author.user.displayName,
  isAgent: m.author.type === "agent",
  body: m.body,
  status: m.status,
  citations: m.citations,
  createdAt: m.createdAt,
  replyCount: m.replyCount,
  editedAt: m.editedAt,
  reactions: m.reactions ?? [],
  isMine: m.author.type === "user" && !!me && m.author.user.id === me.id,
  keyUsed: m.keyUsed ?? null,
  myFeedback: m.myFeedback ?? null,
  alert: m.alert ?? null,
  where: "channel",
});

export const fromPrivate = (m: PrivateMessage, me: User | null | undefined): MessageView => ({
  id: m.id,
  authorName: m.role === "agent" ? "Recolly" : (me?.displayName ?? "You"),
  isAgent: m.role === "agent",
  body: m.body,
  status: m.status,
  citations: m.citations,
  createdAt: m.createdAt,
  where: "private",
});

/** Group consecutive messages by the same author within 5 minutes. */
export function isContinuation(prev: MessageView | undefined, cur: MessageView) {
  if (!prev || prev.isAgent || cur.isAgent) return false;
  return prev.authorName === cur.authorName && Date.parse(cur.createdAt) - Date.parse(prev.createdAt) < 5 * 60_000;
}
