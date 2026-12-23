import type {
  AgentErrorReason,
  CatchUp,
  Channel,
  Citation,
  CitationKind,
  Decision,
  DecisionAlert,
  Explanation,
  Id,
  Invite,
  KeyUsed,
  Message,
  MessageStatus,
  PrivateConversation,
  PrivateMessage,
  Provider,
  ProviderKey,
  Reaction,
  Repository,
  Role,
  SearchResult,
  User,
  Workspace,
} from "@/lib/contract";

/** What the backend sends (backend/app/schemas), and how it maps to contract.ts. */

export interface WireUser {
  id: Id;
  email: string;
  display_name: string | null;
  github_login: string | null;
}
export interface WireMember {
  user_id: Id;
  role: Role;
  email: string | null;
  display_name: string | null;
  github_login: string | null;
  joined_at: string | null;
}
export interface WireSettings {
  allowed_providers: Provider[];
  allow_free_tier_keys: boolean;
  default_share_scope: "channel" | "workspace";
  decision_alerts: boolean;
}
export interface WireWorkspace {
  id: Id;
  name: string;
  role: Role;
  settings: WireSettings;
}
export interface WireChannel {
  id: Id;
  workspace_id: Id;
  name: string;
  visibility: Channel["visibility"];
  archived_at: string | null;
  is_member: boolean;
  member_count: number;
}
export interface WireUnread {
  channel_id: Id;
  unread_count: number;
  last_read_message_id: Id | null;
}
interface WireRepoRef {
  decision_id?: Id;
  title?: string;
  repository?: string;
  document_kind?: string;
  path?: string;
  start_line?: number;
  end_line?: number;
  pr_number?: number;
  issue_number?: number;
  commit_sha?: string;
}
export interface WireCitation {
  id: string;
  source_type: string;
  source_id: string;
  label: string | null;
  snippet?: string;
  scope_type?: string;
  scope_id?: string;
  repo_ref?: WireRepoRef | null;
}
export interface WireReaction {
  emoji: string;
  user_ids: Id[];
}
export interface WireAlert {
  decision_id: Id;
  title: string;
  channel_id: Id;
  source_message_id: Id | null;
  decided_at: string;
  reason: string;
}
export interface WireDecision {
  id: Id;
  channel_id: Id;
  title: string;
  summary: string;
  status: Decision["status"];
  proposed_by: Id | null;
  confirmed_by: Id | null;
  source_message_ids: Id[];
  created_at: string;
  confirmed_at: string | null;
}
export interface WireExplanation {
  recorded: boolean;
  audience: Explanation["audience"];
  recent_messages: number;
  sources: (WireCitation & { used: boolean })[];
  hidden_sources: number;
  provider: Provider | null;
  model: string | null;
}
export interface WireCatchUp {
  body: string;
  citations: WireCitation[];
  source_count: number;
  written_by_ai: boolean;
}
export interface WireMessage {
  id: Id;
  workspace_id: Id;
  channel_id: Id | null;
  conversation_id?: Id | null;
  thread_root_id?: Id | null;
  author_id: Id;
  author_type?: "user" | "agent";
  role?: "user" | "assistant";
  body: string;
  citations: WireCitation[];
  reactions?: WireReaction[];
  status: MessageStatus;
  key_used?: { owner: "user" | "workspace"; provider: Provider } | null;
  my_feedback?: "up" | "down" | null; // only in answers to my own requests
  alert?: WireAlert | null; // not in live events
  created_at: string;
  edited_at?: string | null;
  deleted_at?: string | null;
}
export interface WireConversation {
  id: Id;
  title: string | null;
  created_at: string;
}
export interface WireKey {
  id: Id;
  provider: Provider;
  tier: ProviderKey["tier"];
  masked: string;
  created_at: string;
}
export interface WireRepository {
  id: Id;
  installation_id: number;
  full_name: string;
  default_branch: string;
  status: string;
  documents_read: number;
}
export interface WireSearchHit {
  content: string;
  source_type: string;
  source_id: Id;
  scope_type: string;
  scope_id: Id;
  repo_ref: WireRepoRef | null;
}

/** Events use "2026-12-22 06:12:07+00:00"; Safari only parses the "T" form. */
const time = (t: string) => t.replace(" ", "T");
const timeOrNull = (t: string | null | undefined) => (t ? time(t) : null);
const nameOf = (displayName: string | null, email: string | null) => displayName || email?.split("@")[0] || "Teammate";

export const toUser = (u: WireUser): User => ({
  id: u.id,
  email: u.email,
  displayName: nameOf(u.display_name, u.email),
  avatarUrl: null,
  githubLogin: u.github_login,
});

export const memberUser = (m: WireMember): User => ({
  id: m.user_id,
  email: m.email ?? "",
  displayName: nameOf(m.display_name, m.email),
  avatarUrl: null,
  githubLogin: m.github_login,
});

export const toWorkspace = (w: WireWorkspace): Workspace => ({
  id: w.id,
  name: w.name,
  iconUrl: null,
  myRole: w.role,
  settings: {
    allowedProviders: w.settings.allowed_providers,
    allowFreeTierKeys: w.settings.allow_free_tier_keys,
    defaultShareTarget: w.settings.default_share_scope,
    decisionAlerts: w.settings.decision_alerts,
  },
});

export const toInvite = (i: { id: Id; link: string; role: Role; expires_at: string }, email?: string): Invite => ({
  id: i.id,
  email: email ?? null,
  role: i.role,
  link: i.link,
  expiresAt: time(i.expires_at),
});

export const toChannel = (c: WireChannel, unread?: WireUnread): Channel => ({
  id: c.id,
  workspaceId: c.workspace_id,
  name: c.name,
  visibility: c.visibility,
  archivedAt: timeOrNull(c.archived_at),
  unreadCount: unread?.unread_count ?? 0,
  lastReadMessageId: unread?.last_read_message_id ?? null,
  isMember: c.is_member,
  memberCount: c.member_count,
});

type Source = { source_type: string; source_id?: string; scope_type?: string; scope_id?: string; repo_ref?: WireRepoRef | null };

function describe(s: Source, workspaceId: Id): { kind: CitationKind; title: string; url: string | null } {
  const ref = s.repo_ref;
  // Chat messages can mention a PR or commit too; only indexed repositories have a "repository".
  if (ref?.repository) {
    const github = `https://github.com/${ref.repository}`;
    if (ref.pr_number && ref.document_kind !== "file") return { kind: "pr", title: `PR #${ref.pr_number}`, url: `${github}/pull/${ref.pr_number}` };
    if (ref.issue_number && ref.document_kind !== "file") return { kind: "issue", title: `Issue #${ref.issue_number}`, url: `${github}/issues/${ref.issue_number}` };
    if (ref.document_kind === "commit" && ref.commit_sha) {
      return { kind: "commit", title: `Commit ${ref.commit_sha.slice(0, 7)}`, url: `${github}/commit/${ref.commit_sha}` };
    }
    const lines = ref.start_line ? ` L${ref.start_line}${ref.end_line ? `-${ref.end_line}` : ""}` : "";
    return { kind: "file", title: `${ref.path ?? ref.repository}${lines}`, url: ref.path ? `${github}/blob/HEAD/${ref.path}` : github };
  }
  const url = s.scope_type === "channel" && s.scope_id ? `/w/${workspaceId}/c/${s.scope_id}` : null;
  if (s.source_type === "share") return { kind: "shared_chat", title: "Shared chat", url };
  if (s.source_type === "decision") {
    return { kind: "decision", title: ref?.title ?? "Team decision", url: `/w/${workspaceId}/decisions${s.source_id ? `?focus=${s.source_id}` : ""}` };
  }
  return { kind: "message", title: "Channel message", url: url && s.source_id ? `${url}?thread=${s.source_id}` : url };
}

export const toCitation = (c: WireCitation, workspaceId: Id): Citation => ({
  ref: c.id,
  ...describe(c, workspaceId),
  snippet: c.snippet ?? "",
});

export const toSearchResult = (h: WireSearchHit, workspaceId: Id): SearchResult => ({
  ...describe(h, workspaceId),
  snippet: h.content,
});

export const toAlert = (a: WireAlert): DecisionAlert => ({
  decisionId: a.decision_id,
  title: a.title,
  channelId: a.channel_id,
  sourceMessageId: a.source_message_id,
  decidedAt: time(a.decided_at),
  reason: a.reason,
});

export const toDecision = (d: WireDecision): Decision => ({
  id: d.id,
  channelId: d.channel_id,
  title: d.title,
  summary: d.summary,
  status: d.status,
  proposedBy: d.proposed_by,
  confirmedBy: d.confirmed_by,
  sourceMessageIds: d.source_message_ids,
  createdAt: time(d.created_at),
  confirmedAt: timeOrNull(d.confirmed_at),
});

export const toExplanation = (e: WireExplanation, workspaceId: Id): Explanation => ({
  recorded: e.recorded,
  audience: e.audience,
  recentMessages: e.recent_messages,
  sources: e.sources.map((s) => ({ ...toCitation(s, workspaceId), used: s.used })),
  hiddenSources: e.hidden_sources,
  provider: e.provider,
  model: e.model,
});

export const toCatchUp = (c: WireCatchUp, workspaceId: Id): CatchUp => ({
  body: c.body,
  citations: c.citations.map((x) => toCitation(x, workspaceId)),
  sourceCount: c.source_count,
  writtenByAi: c.written_by_ai,
});

export const toReactions = (list: WireReaction[] | undefined): Reaction[] =>
  (list ?? []).map((r) => ({ emoji: r.emoji, userIds: r.user_ids }));

const unknownUser = (id: Id): User => ({ id, email: "", displayName: "Former member", avatarUrl: null, githubLogin: null });

/** An agent reply's author_id is the person who asked. */
const toKeyUsed = (m: WireMessage, users: Map<Id, User>): KeyUsed | null =>
  m.key_used ? { ...m.key_used, userName: m.key_used.owner === "user" ? (users.get(m.author_id)?.displayName ?? null) : null } : null;

/** Private messages use the conversation id as channelId, as queries.ts expects. */
export function toMessage(m: WireMessage, users: Map<Id, User>): Message {
  const isAgent = m.role ? m.role === "assistant" : m.author_type === "agent";
  return {
    id: m.id,
    channelId: (m.channel_id ?? m.conversation_id)!,
    threadRootId: m.thread_root_id ?? null,
    author: isAgent ? { type: "agent" } : { type: "user", user: users.get(m.author_id) ?? unknownUser(m.author_id) },
    body: m.body,
    status: m.status,
    citations: m.citations.map((c) => toCitation(c, m.workspace_id)),
    replyCount: 0,
    reactions: toReactions(m.reactions),
    keyUsed: toKeyUsed(m, users),
    myFeedback: m.my_feedback,
    alert: m.alert && toAlert(m.alert),
    createdAt: time(m.created_at),
    editedAt: timeOrNull(m.edited_at),
    deletedAt: timeOrNull(m.deleted_at),
  };
}

export const toPrivateMessage = (m: WireMessage): PrivateMessage => ({
  id: m.id,
  conversationId: m.conversation_id!,
  role: m.role === "assistant" ? "agent" : "user",
  body: m.body,
  status: m.status,
  citations: m.citations.map((c) => toCitation(c, m.workspace_id)),
  createdAt: time(m.created_at),
});

export const toConversation = (c: WireConversation): PrivateConversation => ({
  id: c.id,
  title: c.title || "Private chat",
  createdAt: time(c.created_at),
  lastMessageAt: time(c.created_at),
});

export const toKey = (k: WireKey, owner: ProviderKey["owner"]): ProviderKey => ({
  id: k.id,
  provider: k.provider,
  tier: k.tier,
  last4: k.masked.slice(-4),
  createdAt: time(k.created_at),
  owner,
});

export const toRepository = (r: WireRepository): Repository => ({
  id: r.id,
  installationId: r.installation_id,
  fullName: r.full_name,
  defaultBranch: r.default_branch,
  status: r.status === "indexed" ? "ready" : r.status.startsWith("failed") ? "failed" : r.status === "indexing" ? "indexing" : "queued",
  failure: r.status === "failed_setup" ? "setup" : r.status === "failed_access" ? "access" : r.status === "failed" ? "other" : undefined,
  documentsRead: r.documents_read,
});

export function toErrorReason(reason: string): AgentErrorReason {
  if (reason === "no_key") return "no_key";
  if (reason === "auth_failed") return "key_invalid";
  if (reason === "rate_limited" || reason === "quota_exhausted") return "rate_limited";
  if (reason === "transient") return "provider_down";
  if (reason === "key_unreadable" || reason === "model_unavailable" || reason === "too_large") return reason;
  return "provider_error";
}
