import type { Id, MemoryMap, Message, Page, Share, SharePreview, UsageReport, User } from "@/lib/contract";
import { realtimeSubscriptions } from "@/lib/realtime";
import { ApiRequestError, type ApiClient } from "./client";
import { getSocketToken, refreshSession, req, setAccessToken } from "./session";
import {
  memberUser,
  toCatchUp,
  toChannel,
  toConversation,
  toDecision,
  toExplanation,
  toInvite,
  toKey,
  toMessage,
  toPrivateMessage,
  toReactions,
  toRepository,
  toSearchResult,
  toUser,
  toWorkspace,
  type WireCatchUp,
  type WireChannel,
  type WireConversation,
  type WireDecision,
  type WireExplanation,
  type WireKey,
  type WireMember,
  type WireMessage,
  type WireReaction,
  type WireRepository,
  type WireSearchHit,
  type WireUnread,
  type WireUser,
  type WireWorkspace,
} from "./wire";

/** ApiClient for the real backend: calls its routes and maps the results to contract.ts. */

const qs = (o: Record<string, string | number | boolean | undefined>) => {
  const p = new URLSearchParams();
  Object.entries(o).forEach(([k, v]) => v !== undefined && p.set(k, String(v)));
  const s = p.toString();
  return s ? `?${s}` : "";
};

// ---------- What the backend leaves out of its answers ----------
let myId: Id | null = null;
/** People by workspace: messages only carry an author id. */
const people = new Map<Id, Promise<Map<Id, User>>>();
/** Loaded messages by id: reactions need the channel, and return the whole message. */
const known = new Map<Id, Message>();

function resetSession() {
  setAccessToken(null);
  myId = null;
  people.clear();
  known.clear();
}

const fetchMembers = (ws: Id) => req<WireMember[]>("GET", `/workspaces/${ws}/members`);

function loadPeople(ws: Id): Promise<Map<Id, User>> {
  const loading = fetchMembers(ws).then((l) => new Map(l.map((m) => [m.user_id, memberUser(m)])));
  people.set(ws, loading);
  loading.catch(() => people.delete(ws));
  return loading;
}

/** Authors for these messages; reloads the member list once if someone new appears. */
async function peopleFor(ws: Id, messages: WireMessage[]): Promise<Map<Id, User>> {
  const cached = people.get(ws);
  const users = await (cached ?? loadPeople(ws));
  const isMissing = messages.some((m) => m.author_type === "user" && !users.has(m.author_id));
  if (!cached || !isMissing) return users;
  const fresh = await loadPeople(ws);
  // Remember people who left, so they don't trigger a reload each time.
  messages.forEach((m) => {
    if (m.author_type === "user" && !fresh.has(m.author_id)) {
      fresh.set(m.author_id, { id: m.author_id, email: "", displayName: "Former member", avatarUrl: null, githubLogin: null });
    }
  });
  return fresh;
}

/** Maps messages from REST or the live connection, with their authors. */
export async function readMessages(list: WireMessage[]): Promise<Message[]> {
  const first = list[0];
  if (!first) return [];
  const users = await peopleFor(first.workspace_id, list);
  const mapped = list.map((m) => toMessage(m, users));
  mapped.forEach((m) => known.set(m.id, m));
  return mapped;
}

const readOne = async (m: WireMessage) => (await readMessages([m]))[0]!;

async function signedIn(r: { access_token: string; user: WireUser }): Promise<User> {
  resetSession();
  setAccessToken(r.access_token);
  myId = r.user.id;
  return toUser(r.user);
}

async function getWorkspace(id: Id) {
  return toWorkspace(await req<WireWorkspace>("GET", `/workspaces/${id}`));
}

async function createChannel(ws: Id, body: { name: string; visibility: "public" | "restricted" }) {
  const channel = toChannel(await req<WireChannel>("POST", `/workspaces/${ws}/channels`, body));
  await realtimeSubscriptions.ensure([channel.id]);
  return channel;
}

const reactionPath = (m: Message, emoji = "") =>
  `/channels/${m.channelId}/messages/${m.id}/reactions${emoji && `/${encodeURIComponent(emoji)}`}`;

function knownMessage(id: Id): Message {
  const m = known.get(id);
  if (!m) throw new ApiRequestError("not_found", "Message not found.");
  return m;
}

/** Records new reactions so the next reaction starts from the right state. */
export function rememberReactions(id: Id, reactions: Message["reactions"]) {
  const m = known.get(id);
  if (m) known.set(id, { ...m, reactions });
}

async function reloadReactions(m: Message): Promise<Message> {
  const reactions = toReactions(await req<WireReaction[]>("GET", reactionPath(m)));
  rememberReactions(m.id, reactions);
  return { ...m, reactions };
}

export const httpApi: ApiClient = {
  me: async () => {
    if (!(await refreshSession())) return null;
    const user = toUser(await req<WireUser>("GET", "/auth/me"));
    myId = user.id;
    return user;
  },
  login: (b) => req<{ access_token: string; user: WireUser }>("POST", "/auth/login", b).then(signedIn),
  signup: (b) =>
    req<{ access_token: string; user: WireUser }>("POST", "/auth/signup", {
      email: b.email,
      password: b.password,
      display_name: b.displayName,
    }).then(signedIn),
  logout: async () => {
    await req("POST", "/auth/logout");
    resetSession();
  },
  githubSignInUrl: () => "/auth/github?redirect=true",
  linkGithubAccount: async () => {
    // /auth/* requests don't renew the access token by themselves.
    await getSocketToken();
    window.location.href = (await req<{ url: string }>("POST", "/auth/github/link")).url;
    return new Promise(() => {}); // the page navigates away
  },

  listWorkspaces: async () => (await req<WireWorkspace[]>("GET", "/workspaces")).map(toWorkspace),
  getWorkspace,
  createWorkspace: async (name) => {
    const ws = toWorkspace(await req<WireWorkspace>("POST", "/workspaces", { name }));
    await createChannel(ws.id, { name: "general", visibility: "public" });
    return ws;
  },
  updateWorkspaceSettings: async (id, patch) =>
    toWorkspace(
      await req<WireWorkspace>("PATCH", `/workspaces/${id}/settings`, {
        allowed_providers: patch.allowedProviders,
        allow_free_tier_keys: patch.allowFreeTierKeys,
        default_share_scope: patch.defaultShareTarget,
        decision_alerts: patch.decisionAlerts,
      }),
    ),
  listMembers: async (ws) => {
    const list = await fetchMembers(ws);
    people.set(ws, Promise.resolve(new Map(list.map((m) => [m.user_id, memberUser(m)]))));
    return list.map((m) => ({ user: memberUser(m), role: m.role, joinedAt: m.joined_at ?? "" }));
  },
  updateMemberRole: async (ws, userId, role) => {
    await req("PATCH", `/workspaces/${ws}/members/${userId}`, { role });
    const m = (await fetchMembers(ws)).find((x) => x.user_id === userId);
    if (!m) throw new ApiRequestError("not_found", "Member not found.");
    return { user: memberUser(m), role: m.role, joinedAt: m.joined_at ?? "" };
  },
  createInvite: async (ws, body) => toInvite(await req("POST", `/workspaces/${ws}/invites`, body), body.email),
  acceptInvite: async (token) => {
    const r = await req<{ workspace_id: Id }>("POST", `/invites/${encodeURIComponent(token)}/accept`);
    return getWorkspace(r.workspace_id);
  },

  listChannels: async (ws) => {
    const [channels, unread] = await Promise.all([
      req<WireChannel[]>("GET", `/workspaces/${ws}/channels`),
      req<WireUnread[]>("GET", `/workspaces/${ws}/unread`),
    ]);
    void realtimeSubscriptions.ensure(channels.map((c) => c.id));
    return channels.map((c) => toChannel(c, unread.find((u) => u.channel_id === c.id)));
  },
  createChannel,
  updateChannel: async (id, patch) =>
    toChannel(
      await req<WireChannel>("PATCH", `/channels/${id}`, {
        name: patch.name,
        visibility: patch.visibility,
        archived: patch.archivedAt === undefined ? undefined : patch.archivedAt !== null,
      }),
    ),
  joinChannel: async (id) => toChannel(await req<WireChannel>("POST", `/channels/${id}/join`)),
  leaveChannel: async (id) => toChannel(await req<WireChannel>("POST", `/channels/${id}/leave`)),

  listMessages: async (ch, o = {}): Promise<Page<Message>> => {
    const limit = o.limit ?? 30;
    // One extra message tells us whether there are older ones.
    const list = await req<WireMessage[]>("GET", `/channels/${ch}/messages${qs({ before: o.before, latest: true, limit: limit + 1 })}`);
    const hasMore = list.length > limit;
    const items = await readMessages(hasMore ? list.slice(1) : list);
    const replies = new Map<Id, number>();
    items.forEach((m) => m.threadRootId && replies.set(m.threadRootId, (replies.get(m.threadRootId) ?? 0) + 1));
    return {
      items: items.map((m) => ({ ...m, replyCount: replies.get(m.id) ?? 0 })),
      nextCursor: hasMore ? items[0]!.id : null,
    };
  },
  sendMessage: async (ch, b) =>
    readOne(
      await req<WireMessage>("POST", `/channels/${ch}/messages`, {
        client_id: b.clientId,
        body: b.body,
        thread_root_id: b.threadRootId,
      }),
    ),
  retryMessage: async (id) => readOne(await req<WireMessage>("POST", `/messages/${id}/retry`)),
  editMessage: async (id, body) => readOne(await req<WireMessage>("PATCH", `/messages/${id}`, { body })),
  deleteMessage: (id) => req("DELETE", `/messages/${id}`),
  addReaction: async (id, emoji) => {
    const m = knownMessage(id);
    // One reaction per person: the new one replaces the old one.
    for (const r of m.reactions) {
      if (r.emoji !== emoji && myId && r.userIds.includes(myId)) await req("DELETE", reactionPath(m, r.emoji));
    }
    await req("POST", reactionPath(m), { emoji });
    return reloadReactions(m);
  },
  removeReaction: async (id, emoji) => {
    const m = knownMessage(id);
    await req("DELETE", reactionPath(m, emoji));
    return reloadReactions(m);
  },
  rateMessage: async (id, rating) => readOne(await req<WireMessage>("PUT", `/messages/${id}/feedback`, { rating })),

  listThread: async (ch, rootId) =>
    readMessages(await req<WireMessage[]>("GET", `/channels/${ch}/messages${qs({ thread_root_id: rootId, include_root: true })}`)),
  dismissAlert: (id) => req("DELETE", `/messages/${id}/alert`),
  explainAnswer: async (ws, id, where) =>
    toExplanation(await req<WireExplanation>("GET", `/${where === "private" ? "private-messages" : "messages"}/${id}/explanation`), ws),

  listDecisions: async (ws) => (await req<WireDecision[]>("GET", `/workspaces/${ws}/decisions`)).map(toDecision),
  proposeDecision: async (ch, messageIds) => {
    await req("POST", `/channels/${ch}/decisions/propose`, { message_ids: messageIds });
  },
  createDecision: async (ch, body) => toDecision(await req<WireDecision>("POST", `/channels/${ch}/decisions`, body)),
  confirmDecision: async (d) => toDecision(await req<WireDecision>("POST", `/channels/${d.channelId}/decisions/${d.id}/confirm`)),
  deleteDecision: (d) => req("DELETE", `/channels/${d.channelId}/decisions/${d.id}`),

  catchUpOnChannel: async (ws, ch, days) => toCatchUp(await req<WireCatchUp>("POST", `/channels/${ch}/catch-up${qs({ days })}`), ws),
  catchUpOnRepository: async (ws, id) => toCatchUp(await req<WireCatchUp>("POST", `/repositories/${id}/catch-up`), ws),
  getMemoryMap: (ws) => req<MemoryMap>("GET", `/workspaces/${ws}/memory-map`),
  transcribe: async (ws, wav) => (await req<{ text: string }>("POST", `/workspaces/${ws}/transcriptions`, wav)).text,

  listPrivateConversations: async (ws) => {
    const list = await req<WireConversation[]>("GET", `/workspaces/${ws}/private-conversations`);
    void realtimeSubscriptions.ensure(list.map((c) => c.id));
    return list.map(toConversation);
  },
  createPrivateConversation: async (ws) => {
    const c = toConversation(await req<WireConversation>("POST", `/workspaces/${ws}/private-conversations`, {}));
    await realtimeSubscriptions.ensure([c.id]);
    return c;
  },
  listPrivateMessages: async (id) => (await req<WireMessage[]>("GET", `/private-conversations/${id}/messages`)).map(toPrivateMessage),
  sendPrivateMessage: async (id, body) => toPrivateMessage(await req<WireMessage>("POST", `/private-conversations/${id}/messages`, { body })),
  sharePreview: async (id, body) => ({
    messages: await req<SharePreview["messages"]>("POST", `/private-conversations/${id}/share/preview`, { message_ids: body.messageIds }),
  }),
  share: async (id, body): Promise<Share> => {
    const s = await req<{ id: Id; target_scope_type: Share["targetScopeType"]; target_scope_id: Id; created_at: string }>(
      "POST",
      `/private-conversations/${id}/share`,
      { message_ids: body.messageIds, target_scope_type: body.targetScopeType, target_scope_id: body.targetScopeId },
    );
    return { id: s.id, targetScopeType: s.target_scope_type, targetScopeId: s.target_scope_id, sharedAt: s.created_at };
  },
  unshare: (id) => req("DELETE", `/shares/${id}`),

  listRepositories: async (ws) => (await req<WireRepository[]>("GET", `/workspaces/${ws}/repositories`)).map(toRepository),
  readRepositoryAgain: async (ws, id) => {
    await req("POST", `/workspaces/${ws}/repositories/${id}/index`);
  },
  removeRepository: (ws, id) => req("DELETE", `/workspaces/${ws}/repositories/${id}`),
  githubInstallUrl: async (ws) => (await req<{ url: string }>("GET", `/workspaces/${ws}/github/install-url`)).url,

  listMyKeys: async () => (await req<WireKey[]>("GET", "/me/keys")).map((k) => toKey(k, "me")),
  addMyKey: async (body) => toKey(await req<WireKey>("POST", "/me/keys", body), "me"),
  deleteMyKey: (id) => req("DELETE", `/me/keys/${id}`),
  listWorkspaceKeys: async (ws) => {
    try {
      return (await req<WireKey[]>("GET", `/workspaces/${ws}/keys`)).map((k) => toKey(k, "workspace"));
    } catch (e) {
      if (!(e instanceof ApiRequestError) || e.code !== "forbidden") throw e;
      // Members only learn which providers they can fall back to.
      const shared = await req<Pick<WireKey, "provider" | "tier">[]>("GET", `/workspaces/${ws}/keys/shared`);
      return shared.map((k, i) => ({ id: `shared-${i}`, provider: k.provider, tier: k.tier, last4: "", createdAt: "", owner: "workspace" as const }));
    }
  },
  addWorkspaceKey: async (ws, body) => toKey(await req<WireKey>("POST", `/workspaces/${ws}/keys`, body), "workspace"),
  deleteWorkspaceKey: (ws, id) => req("DELETE", `/workspaces/${ws}/keys/${id}`),
  getUsage: async (ws): Promise<UsageReport> => {
    const u = await req<{ by_member: { user_id: Id | null; requests: number; input_tokens: number; output_tokens: number }[] }>(
      "GET",
      `/workspaces/${ws}/usage`,
    );
    return {
      byMember: u.by_member.flatMap((m) =>
        m.user_id ? [{ userId: m.user_id, requests: m.requests, inputTokens: m.input_tokens, outputTokens: m.output_tokens }] : [],
      ),
    };
  },

  search: async (ws, q) => (await req<WireSearchHit[]>("GET", `/workspaces/${ws}/search${qs({ q })}`)).map((h) => toSearchResult(h, ws)),
};
