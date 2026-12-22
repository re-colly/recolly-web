/**
 * Recolly API contract.
 *
 * Shared types for the REST API and WebSocket events. This mirrors the
 * "API contract (TypeScript)" section of the frontend spec doc and must be
 * agreed with the backend developer. Routes marked "added" are not in the
 * Technical Design Document yet.
 *
 * Rules: ids are strings, times are ISO 8601 UTC strings, errors are ApiError,
 * growing lists use cursor paging, provider keys are never returned (only last4).
 */

// ---------- Core ----------
export type Id = string;
export type IsoTime = string;
export type Role = "owner" | "admin" | "member";
export type Provider = "gemini" | "groq";
export type KeyTier = "free" | "paid";
export type ScopeType = "user" | "channel" | "workspace";

export interface ApiError {
  code:
    | "unauthorized"
    | "forbidden"
    | "not_found"
    | "validation"
    | "rate_limited"
    | "conflict"
    | "server_error";
  message: string; // safe to show to the user
  fields?: Record<string, string>; // validation errors by field
}

export interface Page<T> {
  items: T[];
  nextCursor: string | null;
}

// ---------- Auth and users (F1) ----------
export interface User {
  id: Id;
  email: string;
  displayName: string;
  avatarUrl: string | null;
  githubLogin: string | null;
}
export interface SignupBody {
  email: string;
  password: string;
  displayName: string;
}
export interface LoginBody {
  email: string;
  password: string;
}
// POST /auth/signup, POST /auth/login -> { user: User } (session in an httpOnly cookie)
// GET  /auth/github/callback -> redirect
// GET  /auth/github?link=1 -> redirect to link GitHub to the signed-in account (added)
// GET  /me -> User (added)

// ---------- Workspaces and members (F2, F4) ----------
export interface WorkspaceSettings {
  allowedProviders: Provider[];
  allowFreeTierKeys: boolean;
  defaultShareTarget: "channel" | "workspace";
  decisionAlerts: boolean; // point out messages that go against a confirmed decision
}
export interface Workspace {
  id: Id;
  name: string;
  iconUrl: string | null;
  myRole: Role;
  settings: WorkspaceSettings;
}
export interface Member {
  user: User;
  role: Role;
  joinedAt: IsoTime;
}
export interface Invite {
  id: Id;
  email: string | null;
  role: Role;
  link: string;
  expiresAt: IsoTime;
}
// GET  /workspaces -> Workspace[] (added)
// POST /workspaces { name } -> Workspace
// GET  /workspaces/:id -> Workspace
// PATCH /workspaces/:id/settings Partial<WorkspaceSettings> -> Workspace
// GET  /workspaces/:id/members -> Member[] (added)
// POST /workspaces/:id/invites { email?, role } -> Invite
// POST /invites/:token/accept -> Workspace
// PATCH /workspaces/:id/members/:userId { role } -> Member

// ---------- Channels (F3) ----------
export interface Channel {
  id: Id;
  workspaceId: Id;
  name: string;
  visibility: "public" | "restricted";
  archivedAt: IsoTime | null;
  unreadCount: number; // F10, P1; 0 until built
  lastReadMessageId: Id | null;
  isMember: boolean; // added: I joined this channel (restricted channels are only listed when true)
  memberCount: number; // added
}
// GET/POST /workspaces/:id/channels, PATCH /channels/:id
// GET /workspaces/:id/channels returns public channels plus restricted ones I'm in.
// POST /channels/:id/join, POST /channels/:id/leave (added). Posting requires membership (403 otherwise).

// ---------- Messages and citations (F5, F6, F8) ----------
export type CitationKind = "message" | "file" | "pr" | "issue" | "commit" | "shared_chat" | "decision";
export interface Citation {
  ref: string; // 'S3', as written in the body
  kind: CitationKind;
  title: string; // '#backend, 3 Dec' or 'src/db.ts L40-72' or 'PR #18'
  url: string | null; // in-app link or GitHub link
  snippet: string; // short preview for the side panel
}
/** One emoji on a message (F10). userIds lets the UI tell if I reacted. Each person has at most one reaction per message. */
export interface Reaction {
  emoji: string;
  userIds: Id[];
}

/**
 * Mentions in message bodies (added): members are written as <@userId> and
 * channels as <#channelId>, so renames don't break old messages. The UI shows
 * them as @Name and #channel. "@agent" stays plain text and triggers the agent.
 */
/** Which key answered an agent reply, shown under the reply. */
export interface KeyUsed {
  owner: "user" | "workspace";
  userName: string | null; // the asker, when their own key was used
  provider: Provider;
}

/** Shown under a message that seems to go against a confirmed decision. */
export interface DecisionAlert {
  decisionId: Id;
  title: string;
  channelId: Id;
  sourceMessageId: Id | null; // where it was decided
  decidedAt: IsoTime;
  reason: string;
}

export type MessageAuthor = { type: "user"; user: User } | { type: "agent" };
export type MessageStatus = "complete" | "streaming" | "failed";
export interface Message {
  id: Id;
  channelId: Id;
  threadRootId: Id | null;
  author: MessageAuthor;
  body: string; // markdown
  status: MessageStatus;
  citations: Citation[];
  replyCount: number;
  reactions: Reaction[]; // added
  keyUsed?: KeyUsed | null; // added: on agent replies, whose key paid for it
  myFeedback?: "up" | "down" | null; // added: my rating of an agent reply
  alert?: DecisionAlert | null;
  createdAt: IsoTime;
  editedAt: IsoTime | null;
  deletedAt: IsoTime | null;
}
export interface SendMessageBody {
  clientId: string;
  body: string;
  threadRootId?: Id;
}
// GET  /channels/:id/messages?after=&before=&limit= -> Page<Message>
// POST /channels/:id/messages SendMessageBody -> Message
// PATCH /messages/:id { body }, DELETE /messages/:id
// POST /messages/:id/retry -> Message (added)
// PUT /messages/:id/reactions/:emoji, DELETE /messages/:id/reactions/:emoji -> Message (added)
// Edits, deletes and reactions are broadcast as message.updated / message.deleted.
// PUT /messages/:id/feedback { rating: "up" | "down" | null } -> Message (added; PRD quality metric)

// DELETE /messages/:id/alert (the author or an admin)

// ---------- Decisions (F19) ----------
export interface Decision {
  id: Id;
  channelId: Id;
  title: string;
  summary: string;
  status: "pending" | "proposed" | "confirmed"; // pending: the AI is still writing it
  proposedBy: Id | null;
  confirmedBy: Id | null;
  sourceMessageIds: Id[];
  createdAt: IsoTime;
  confirmedAt: IsoTime | null;
}
// GET  /workspaces/:id/decisions -> Decision[]
// POST /channels/:id/decisions { title, summary }, POST /channels/:id/decisions/propose { messageIds }
// POST /channels/:id/decisions/:decisionId/confirm, DELETE /channels/:id/decisions/:decisionId

// ---------- How an answer was made ----------
export interface Explanation {
  recorded: boolean; // false for answers from before this was saved
  audience: "public_channel" | "restricted_channel" | "private_chat";
  recentMessages: number;
  sources: (Citation & { used: boolean })[];
  hiddenSources: number; // sources I can't open any more
  provider: Provider | null;
  model: string | null;
}
// GET /messages/:id/explanation, GET /private-messages/:id/explanation

// ---------- Catch-up summaries (F20) ----------
export interface CatchUp {
  body: string; // markdown with citation markers
  citations: Citation[];
  sourceCount: number;
  writtenByAi: boolean; // false: no AI key, so this is a plain list of facts
}
// POST /channels/:id/catch-up?days=, POST /repositories/:id/catch-up

// ---------- Memory map ----------
export type MapNodeKind = "person" | "channel" | "decision" | "repository";
export interface MapNode {
  id: string; // "<kind>:<id>"
  kind: MapNodeKind;
  label: string;
  weight: number;
}
export interface MapEdge {
  source: string;
  target: string;
  kind: "posted" | "decided_in" | "took_part" | "cited";
  weight: number;
}
export interface MemoryMap {
  nodes: MapNode[];
  edges: MapEdge[];
}
// GET /workspaces/:id/memory-map

// ---------- Voice notes ----------
// POST /workspaces/:id/transcriptions (body: a WAV file) -> { text }. The audio is not saved.

// ---------- Private chat and sharing (F7, F9) ----------
export interface PrivateConversation {
  id: Id;
  title: string;
  createdAt: IsoTime;
  lastMessageAt: IsoTime;
}
export interface PrivateMessage {
  id: Id;
  conversationId: Id;
  role: "user" | "agent";
  body: string;
  status: MessageStatus;
  citations: Citation[];
  createdAt: IsoTime;
}
export interface ShareBody {
  messageIds: Id[];
  targetScopeType: "channel" | "workspace";
  targetScopeId: Id;
}
export interface SharePreview {
  messages: { id: Id; body: string; redactions: number }[];
}
export interface Share {
  id: Id;
  targetScopeType: "channel" | "workspace";
  targetScopeId: Id;
  sharedAt: IsoTime;
}
// GET/POST /workspaces/:id/private-conversations
// GET/POST /private-conversations/:id/messages
// POST /private-conversations/:id/share/preview ShareBody -> SharePreview (added)
// POST /private-conversations/:id/share ShareBody -> Share
// DELETE /shares/:id

// ---------- GitHub (F11, F12) ----------
export interface Repository {
  id: Id;
  /** The GitHub App installation it came from. */
  installationId: number;
  fullName: string;
  defaultBranch: string;
  status: "queued" | "indexing" | "ready" | "failed";
  /** Only when failed: the server's GitHub App settings, access on GitHub, or anything else. */
  failure?: "setup" | "access" | "other";
  /** Files, issues, pull requests and commits saved so far. */
  documentsRead: number;
}
// POST /workspaces/:id/repositories/:repositoryId/index -> Repository (admins: read it again)
// DELETE /workspaces/:id/repositories/:repositoryId -> { uninstalled } (admins: remove it and what was read;
//   the last one of an installation also uninstalls the GitHub App, null when others are left)
// POST /workspaces/:id/github/install -> { installUrl: string }
// GET  /workspaces/:id/repositories -> Repository[]

// ---------- Keys and usage (F21, F24, F26) ----------
export interface ProviderKey {
  id: Id;
  provider: Provider;
  tier: KeyTier;
  last4: string;
  createdAt: IsoTime;
  owner: "me" | "workspace";
}
export interface AddKeyBody {
  provider: Provider;
  tier: KeyTier;
  key: string; // sent once, never returned
}
export interface UsageReport {
  byMember: { userId: Id; requests: number; inputTokens: number; outputTokens: number }[];
}
// GET/POST /me/keys, DELETE /me/keys/:id
// GET /workspaces/:id/keys -> ProviderKey[] (added), POST /workspaces/:id/keys AddKeyBody, DELETE /workspaces/:id/keys/:keyId
// GET /workspaces/:id/usage -> UsageReport

// ---------- Search (F18) ----------
export interface SearchResult {
  kind: CitationKind;
  title: string;
  snippet: string;
  url: string | null;
}
// GET /workspaces/:id/search?q= -> SearchResult[]

// ---------- WebSocket events ----------
export type AgentErrorReason = "rate_limited" | "no_key" | "key_invalid" | "key_unreadable" | "model_unavailable" | "too_large" | "provider_down" | "provider_error";

export type ServerEvent =
  | { type: "message.created"; message: Message }
  | { type: "message.delta"; messageId: Id; chunk: string }
  | { type: "message.completed"; messageId: Id; body: string; citations: Citation[]; keyUsed?: KeyUsed | null }
  | { type: "message.updated"; message: Message }
  | { type: "message.deleted"; messageId: Id; channelId: Id }
  | { type: "message.reactions"; messageId: Id; reactions: Reaction[] }
  | { type: "message.alert"; messageId: Id; alert: DecisionAlert | null }
  | { type: "decisions.changed" }
  | { type: "decision.failed"; reason: AgentErrorReason; detail: string }
  | { type: "agent.error"; messageId: Id; reason: AgentErrorReason; detail: string }
  | { type: "typing"; channelId: Id; userId: Id }; // added

export type ClientEvent =
  | { type: "typing"; channelId: Id }
  | { type: "read.ack"; channelId: Id; lastReadId: Id };
