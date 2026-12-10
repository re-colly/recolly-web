import { ApiRequestError, type ApiClient } from "@/lib/api/client";
import type { Citation, Message, PrivateMessage, User } from "@/lib/contract";
import type { FakeRealtime } from "@/lib/realtime";
import * as seed from "./seed";

/**
 * In-memory backend. Data resets on page reload, except the signed-in flag.
 * Try these in the UI:
 * - mention @agent in a channel to see a streamed reply with citations
 * - include "rate limit" in the question to see the rate-limit error
 * - delete all your keys, then mention @agent, to see the no-key error
 * - log in with wrong@example.com to see a login error
 */
export function createMockApi(rt: FakeRealtime): ApiClient {
  const db = {
    users: [...seed.seedUsers],
    workspaces: structuredClone(seed.seedWorkspaces),
    members: structuredClone(seed.seedMembers),
    channels: structuredClone(seed.seedChannels),
    messages: structuredClone(seed.seedMessages),
    conversations: structuredClone(seed.seedConversations),
    privateMessages: structuredClone(seed.seedPrivateMessages),
    repos: structuredClone(seed.seedRepos),
    keys: structuredClone(seed.seedKeys),
    workspaceKeys: {} as Record<string, import("@/lib/contract").ProviderKey[]>,
  };
  const me = db.users[0] as User;
  let seq = 1000;
  const id = (p: string) => `${p}_${++seq}`;
  const now = () => new Date().toISOString();
  const wait = (ms = 200) => new Promise((r) => setTimeout(r, ms));
  const AUTH_KEY = "recolly-mock-signed-out";
  const signedIn = () => typeof window === "undefined" || localStorage.getItem(AUTH_KEY) !== "1";
  const notFound = (what: string) => new ApiRequestError("not_found", `${what} not found.`);

  // ---------- Fake agent ----------
  function draftAnswer(question: string): { body: string; citations: Citation[] } {
    const q = question.toLowerCase();
    if (q.includes("redis")) {
      return {
        body: "The team picked **Redis pub/sub** because the API runs on several instances and Postgres LISTEN/NOTIFY is awkward with pooled connections [S1]. It was added in PR #18 [S2].",
        citations: [
          { ref: "S1", kind: "message", title: "#backend, Tolu Ade", url: "/w/ws_acme/c/ch_backend?thread=m_b2", snippet: "Redis pub/sub. We'll run several API instances and LISTEN/NOTIFY gets awkward with pooled connections." },
          { ref: "S2", kind: "pr", title: "PR #18: Add Redis pub/sub fan-out", url: "https://github.com/acme/api/pull/18", snippet: "Adds a Redis publisher in the API and a subscriber per instance." },
        ],
      };
    }
    if (q.includes("code") || q.includes("publish") || q.includes("function")) {
      return {
        body: "Messages are published after they are saved [S1]:\n\n```ts\nawait redis.publish(`ws:${channelId}`, JSON.stringify(event));\n```\n\nEach API instance forwards the event to its connected sockets.",
        citations: [
          { ref: "S1", kind: "file", title: "src/realtime/publish.ts L1-12", url: "https://github.com/acme/api/blob/main/src/realtime/publish.ts", snippet: "export async function publish(channelId, event) { … }" },
        ],
      };
    }
    return {
      body: "I couldn't find anything in team memory that answers this directly. Here is a general answer, without sources: start from the channel's pinned decisions and the README of the repo you're working in.",
      citations: [],
    };
  }

  async function streamAgent(
    targetId: string,
    channelOrConversationId: string,
    question: string,
    apply: (patch: Partial<Message & PrivateMessage>) => void,
  ) {
    const wsId =
      db.channels.find((c) => c.id === channelOrConversationId)?.workspaceId ??
      Object.entries(db.conversations).find(([, l]) => l.some((c) => c.id === channelOrConversationId))?.[0];
    const hasKey = db.keys.length > 0 || (wsId ? (db.workspaceKeys[wsId]?.length ?? 0) > 0 : false);
    await wait(500);
    if (!hasKey) {
      apply({ status: "failed" });
      rt.push({ type: "agent.error", messageId: targetId, reason: "no_key", detail: "No API key is set up. Add a Gemini or Groq key in Settings → API keys." });
      return;
    }
    if (question.toLowerCase().includes("rate limit")) {
      apply({ status: "failed" });
      rt.push({ type: "agent.error", messageId: targetId, reason: "rate_limited", detail: "Your Groq key hit its rate limit. Try again in a minute, or add a workspace key." });
      return;
    }
    const { body, citations } = draftAnswer(question);
    const mine = db.keys[0];
    const wsKey = wsId ? db.workspaceKeys[wsId]?.[0] : undefined;
    const keyUsed = mine
      ? { owner: "user" as const, userName: me.displayName, provider: mine.provider }
      : { owner: "workspace" as const, userName: null, provider: wsKey!.provider };
    const words = body.split(/(\s+)/);
    let text = "";
    for (const w of words) {
      await wait(25);
      text += w;
      apply({ body: text });
      rt.push({ type: "message.delta", messageId: targetId, chunk: w });
    }
    apply({ body, citations, status: "complete", keyUsed } as Partial<Message & PrivateMessage>);
    rt.push({ type: "message.completed", messageId: targetId, body, citations });
    const full = db.messages.find((x) => x.id === targetId);
    if (full) rt.push({ type: "message.updated", message: structuredClone(full) });
  }

  const api: ApiClient = {
    // ---------- Auth ----------
    async me() {
      await wait(100);
      return signedIn() ? me : null;
    },
    async login({ email }) {
      await wait(400);
      if (email.toLowerCase() === "wrong@example.com") {
        throw new ApiRequestError("unauthorized", "That email and password don't match.");
      }
      localStorage.removeItem(AUTH_KEY);
      return me;
    },
    async signup({ email, displayName }) {
      await wait(400);
      if (db.users.some((u) => u.email === email && u.id !== me.id)) {
        throw new ApiRequestError("conflict", "An account with this email already exists.", { email: "Already in use" });
      }
      me.displayName = displayName || me.displayName;
      me.email = email;
      localStorage.removeItem(AUTH_KEY);
      return me;
    },
    async logout() {
      localStorage.setItem(AUTH_KEY, "1");
    },
    githubSignInUrl: () => "/login?github=mock",
    async linkGithubAccount() {
      await wait(500);
      me.githubLogin = "demo-user";
      return me;
    },

    // ---------- Workspaces ----------
    async listWorkspaces() {
      await wait();
      return db.workspaces;
    },
    async getWorkspace(wsId) {
      await wait(80);
      const ws = db.workspaces.find((w) => w.id === wsId);
      if (!ws) throw notFound("Workspace");
      return ws;
    },
    async createWorkspace(name) {
      await wait(300);
      const ws = { id: id("ws"), name, iconUrl: null, myRole: "owner" as const, settings: { allowedProviders: ["gemini" as const, "groq" as const], allowFreeTierKeys: true, defaultShareTarget: "channel" as const } };
      db.workspaces.push(ws);
      db.members[ws.id] = [{ user: me, role: "owner", joinedAt: now() }];
      db.channels.push({ id: id("ch"), workspaceId: ws.id, name: "general", visibility: "public", archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: true, memberCount: 1 });
      db.conversations[ws.id] = [];
      db.repos[ws.id] = [];
      return ws;
    },
    async updateWorkspaceSettings(wsId, patch) {
      await wait();
      const ws = db.workspaces.find((w) => w.id === wsId);
      if (!ws) throw notFound("Workspace");
      ws.settings = { ...ws.settings, ...patch };
      return ws;
    },
    async listMembers(wsId) {
      await wait();
      return db.members[wsId] ?? [];
    },
    async updateMemberRole(wsId, userId, role) {
      await wait();
      const list = db.members[wsId] ?? [];
      const m = list.find((x) => x.user.id === userId);
      if (!m) throw notFound("Member");
      if (m.role === "owner" && role !== "owner" && list.filter((x) => x.role === "owner").length === 1) {
        throw new ApiRequestError("conflict", "A workspace needs at least one owner.");
      }
      m.role = role;
      return m;
    },
    async createInvite(wsId, body) {
      await wait(300);
      const token = id("inv");
      return { id: token, email: body.email ?? null, role: body.role, link: `${location.origin}/invite/${token}?ws=${wsId}`, expiresAt: new Date(Date.now() + 7 * 864e5).toISOString() };
    },
    async acceptInvite(token) {
      await wait(300);
      if (token === "expired") throw new ApiRequestError("not_found", "This invite has expired. Ask for a new link.");
      return db.workspaces[0]!;
    },

    // ---------- Channels ----------
    async listChannels(wsId) {
      await wait();
      return db.channels.filter((c) => c.workspaceId === wsId && (c.visibility === "public" || c.isMember));
    },
    async joinChannel(chId) {
      await wait();
      const ch = db.channels.find((c) => c.id === chId);
      if (!ch || (ch.visibility === "restricted" && !ch.isMember)) throw notFound("Channel");
      if (!ch.isMember) Object.assign(ch, { isMember: true, memberCount: ch.memberCount + 1 });
      return ch;
    },
    async leaveChannel(chId) {
      await wait();
      const ch = db.channels.find((c) => c.id === chId);
      if (!ch) throw notFound("Channel");
      if (ch.isMember) Object.assign(ch, { isMember: false, memberCount: Math.max(0, ch.memberCount - 1) });
      return ch;
    },
    async createChannel(wsId, body) {
      await wait();
      const name = body.name.trim().toLowerCase().replace(/\s+/g, "-");
      if (db.channels.some((c) => c.workspaceId === wsId && c.name === name)) {
        throw new ApiRequestError("conflict", "A channel with that name already exists.", { name: "Already taken" });
      }
      const ch = { id: id("ch"), workspaceId: wsId, name, visibility: body.visibility, archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: true, memberCount: 1 };
      db.channels.push(ch);
      return ch;
    },
    async updateChannel(chId, patch) {
      await wait();
      const ch = db.channels.find((c) => c.id === chId);
      if (!ch) throw notFound("Channel");
      Object.assign(ch, patch);
      return ch;
    },

    // ---------- Messages ----------
    async listMessages(chId, opts = {}) {
      await wait();
      const all = db.messages
        .filter((m) => m.channelId === chId)
        .sort((a, b) => a.createdAt.localeCompare(b.createdAt));
      const end = opts.before ? all.findIndex((m) => m.id === opts.before) : all.length;
      const limit = opts.limit ?? 30;
      const start = Math.max(0, end - limit);
      return { items: all.slice(start, end), nextCursor: start > 0 ? all[start]!.id : null };
    },
    async sendMessage(chId, body) {
      await wait(120);
      const target = db.channels.find((c) => c.id === chId);
      if (!target?.isMember) throw new ApiRequestError("forbidden", "Join this channel to post in it.");
      const m: Message = {
        id: id("m"),
        channelId: chId,
        threadRootId: body.threadRootId ?? null,
        author: { type: "user", user: me },
        body: body.body,
        status: "complete",
        citations: [],
        replyCount: 0,
        reactions: [],
        createdAt: now(),
        editedAt: null,
        deletedAt: null,
      };
      db.messages.push(m);
      if (m.threadRootId) {
        const root = db.messages.find((x) => x.id === m.threadRootId);
        if (root) root.replyCount += 1;
      }
      rt.push({ type: "message.created", message: { ...m } });
      if (/@agent\b/i.test(body.body)) {
        const reply: Message = { ...m, id: id("m"), author: { type: "agent" }, body: "", status: "streaming", createdAt: now() };
        db.messages.push(reply);
        setTimeout(() => rt.push({ type: "message.created", message: { ...reply } }), 150);
        void streamAgent(reply.id, chId, body.body, (p) => Object.assign(reply, p));
      }
      return m;
    },
    async retryMessage(msgId) {
      await wait();
      const m = db.messages.find((x) => x.id === msgId);
      if (!m) throw notFound("Message");
      const question = [...db.messages].reverse().find((x) => x.channelId === m.channelId && x.author.type === "user" && x.createdAt <= m.createdAt)?.body ?? "";
      Object.assign(m, { status: "streaming", body: "" });
      rt.push({ type: "message.updated", message: { ...m } });
      void streamAgent(m.id, m.channelId, question.replace(/rate limit/gi, ""), (p) => Object.assign(m, p));
      return m;
    },

    async editMessage(msgId, body) {
      await wait();
      const m = db.messages.find((x) => x.id === msgId);
      if (!m) throw notFound("Message");
      if (m.author.type !== "user" || m.author.user.id !== me.id) throw new ApiRequestError("forbidden", "You can only edit your own messages.");
      Object.assign(m, { body, editedAt: now() });
      rt.push({ type: "message.updated", message: structuredClone(m) });
      return m;
    },
    async deleteMessage(msgId) {
      await wait();
      const m = db.messages.find((x) => x.id === msgId);
      if (!m) throw notFound("Message");
      if (m.author.type !== "user" || m.author.user.id !== me.id) throw new ApiRequestError("forbidden", "You can only delete your own messages.");
      db.messages = db.messages.filter((x) => x.id !== msgId);
      rt.push({ type: "message.deleted", messageId: msgId, channelId: m.channelId });
    },
    async addReaction(msgId, emoji) {
      await wait(80);
      const m = db.messages.find((x) => x.id === msgId);
      if (!m) throw notFound("Message");
      // One reaction per person: picking a new emoji replaces your old one.
      m.reactions = m.reactions.map((r) => ({ ...r, userIds: r.userIds.filter((u) => u !== me.id) })).filter((r) => r.userIds.length > 0);
      const r = m.reactions.find((x) => x.emoji === emoji);
      if (r) r.userIds.push(me.id);
      else m.reactions.push({ emoji, userIds: [me.id] });
      rt.push({ type: "message.updated", message: structuredClone(m) });
      return m;
    },
    async removeReaction(msgId, emoji) {
      await wait(80);
      const m = db.messages.find((x) => x.id === msgId);
      if (!m) throw notFound("Message");
      m.reactions = m.reactions
        .map((r) => (r.emoji === emoji ? { ...r, userIds: r.userIds.filter((u) => u !== me.id) } : r))
        .filter((r) => r.userIds.length > 0);
      rt.push({ type: "message.updated", message: structuredClone(m) });
      return m;
    },

    async rateMessage(msgId, rating) {
      await wait(80);
      const m = db.messages.find((x) => x.id === msgId);
      if (!m) throw notFound("Message");
      m.myFeedback = rating;
      rt.push({ type: "message.updated", message: structuredClone(m) });
      return m;
    },

    // ---------- Private chat ----------
    async listPrivateConversations(wsId) {
      await wait();
      return db.conversations[wsId] ?? [];
    },
    async createPrivateConversation(wsId) {
      await wait();
      const c = { id: id("pc"), title: "New chat", createdAt: now(), lastMessageAt: now() };
      (db.conversations[wsId] ??= []).unshift(c);
      return c;
    },
    async listPrivateMessages(convId) {
      await wait();
      return db.privateMessages.filter((m) => m.conversationId === convId);
    },
    async sendPrivateMessage(convId, body) {
      await wait(120);
      const m: PrivateMessage = { id: id("pm"), conversationId: convId, role: "user", body, status: "complete", citations: [], createdAt: now() };
      db.privateMessages.push(m);
      for (const list of Object.values(db.conversations)) {
        const c = list.find((x) => x.id === convId);
        if (c) {
          c.lastMessageAt = now();
          if (c.title === "New chat") c.title = body.slice(0, 40);
        }
      }
      const reply: PrivateMessage = { ...m, id: id("pm"), role: "agent", body: "", status: "streaming", createdAt: now() };
      db.privateMessages.push(reply);
      // Private agent replies reuse the channel events with channelId = conversation id.
      // The design doc does not define private-chat events yet (open question).
      setTimeout(
        () =>
          rt.push({
            type: "message.created",
            message: { id: reply.id, channelId: convId, threadRootId: null, author: { type: "agent" }, body: "", status: "streaming", citations: [], replyCount: 0, reactions: [], createdAt: reply.createdAt, editedAt: null, deletedAt: null },
          }),
        150,
      );
      void streamAgent(reply.id, convId, body, (p) => Object.assign(reply, p));
      return m;
    },
    async sharePreview(_convId, body) {
      await wait(300);
      return {
        messages: body.messageIds.map((mid) => {
          const m = db.privateMessages.find((x) => x.id === mid);
          const text = m?.body ?? "";
          const redacted = text.replace(/(sk|gsk|AIza)[A-Za-z0-9_-]{8,}/g, "[REDACTED]");
          return { id: mid, body: redacted, redactions: redacted === text ? 0 : 1 };
        }),
      };
    },
    async share(_convId, body) {
      await wait(400);
      return { id: id("sh"), targetScopeType: body.targetScopeType, targetScopeId: body.targetScopeId, sharedAt: now() };
    },
    async unshare() {
      await wait();
    },

    // ---------- GitHub ----------
    async listRepositories(wsId) {
      await wait();
      return db.repos[wsId] ?? [];
    },
    async githubInstallUrl() {
      await wait();
      return "https://github.com/apps/your-recolly-app/installations/new";
    },

    // ---------- Keys ----------
    async listMyKeys() {
      await wait();
      return db.keys;
    },
    async addMyKey(body) {
      await wait(700); // the real backend makes one test call to the provider
      if (body.key.trim().length < 12) {
        throw new ApiRequestError("validation", "That key didn't work. Check it and try again.", { key: "Key test failed" });
      }
      const k = { id: id("k"), provider: body.provider, tier: body.tier, last4: body.key.trim().slice(-4), createdAt: now(), owner: "me" as const };
      db.keys.push(k);
      return k;
    },
    async deleteMyKey(keyId) {
      await wait();
      db.keys = db.keys.filter((k) => k.id !== keyId);
    },

    async listWorkspaceKeys(wsId) {
      await wait();
      return db.workspaceKeys[wsId] ?? [];
    },
    async addWorkspaceKey(wsId, body) {
      await wait(700);
      if (body.key.trim().length < 12) {
        throw new ApiRequestError("validation", "That key didn't work. Check it and try again.", { key: "Key test failed" });
      }
      const k = { id: id("wk"), provider: body.provider, tier: body.tier, last4: body.key.trim().slice(-4), createdAt: now(), owner: "workspace" as const };
      (db.workspaceKeys[wsId] ??= []).push(k);
      return k;
    },
    async deleteWorkspaceKey(wsId, keyId) {
      await wait();
      db.workspaceKeys[wsId] = (db.workspaceKeys[wsId] ?? []).filter((k) => k.id !== keyId);
    },
    async getUsage(wsId) {
      await wait(300);
      const members = db.members[wsId] ?? [];
      const fake = [[142, 210_400, 61_200], [96, 150_900, 40_100], [51, 70_300, 22_800], [12, 15_200, 4_900]];
      return {
        byMember: members.map((m, i) => {
          const [requests, inputTokens, outputTokens] = fake[i % fake.length]!;
          return { userId: m.user.id, requests: requests!, inputTokens: inputTokens!, outputTokens: outputTokens! };
        }),
      };
    },

    // ---------- Search ----------
    async search(wsId, q) {
      await wait(250);
      const needle = q.toLowerCase();
      const chIds = new Set(db.channels.filter((c) => c.workspaceId === wsId && (c.visibility === "public" || c.isMember)).map((c) => c.id));
      return db.messages
        .filter((m) => chIds.has(m.channelId) && m.body.toLowerCase().includes(needle))
        .slice(0, 20)
        .map((m) => ({
          kind: "message" as const,
          title: `#${db.channels.find((c) => c.id === m.channelId)?.name}, ${m.author.type === "agent" ? "Recolly" : m.author.user.displayName}`,
          snippet: m.body.slice(0, 160),
          url: `/w/${wsId}/c/${m.channelId}`,
        }));
    },
  };

  // A teammate posts a little after load, to show live messages and unread counts.
  if (typeof window !== "undefined") {
    for (const ms of [7_000, 9_500]) setTimeout(() => rt.push({ type: "typing", channelId: "ch_general", userId: "u_sam" }), ms);
    setTimeout(() => {
      const sam = db.users.find((u) => u.id === "u_sam")!;
      const m: Message = {
        id: id("m"), channelId: "ch_general", threadRootId: null, author: { type: "user", user: sam },
        body: "Standup in 10 minutes, <@u_me> can you share the frontend update?", status: "complete",
        citations: [], replyCount: 0, reactions: [], createdAt: now(), editedAt: null, deletedAt: null,
      };
      db.messages.push(m);
      rt.push({ type: "message.created", message: structuredClone(m) });
    }, 12_000);
  }

  // Return copies so the UI cache never shares objects with the fake database.
  return new Proxy(api, {
    get(target, prop, receiver) {
      const value = Reflect.get(target, prop, receiver);
      if (typeof value !== "function") return value;
      return (...args: unknown[]) => {
        const result = (value as (...a: unknown[]) => unknown).apply(target, args);
        return result instanceof Promise ? result.then((r) => (r === undefined ? r : structuredClone(r))) : result;
      };
    },
  });
}
