import type {
  CatchUp,
  Channel,
  Decision,
  Member,
  Message,
  PrivateConversation,
  PrivateMessage,
  ProviderKey,
  Repository,
  User,
  Workspace,
} from "@/lib/contract";

/** Fake data for the mock backend. Names are made up. */

const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

export const seedUsers: User[] = [
  { id: "u_me", email: "you@example.com", displayName: "Demo User", avatarUrl: null, githubLogin: null },
  { id: "u_tolu", email: "tolu@example.com", displayName: "Tolu Ade", avatarUrl: null, githubLogin: "tolu-ade" },
  { id: "u_sam", email: "sam@example.com", displayName: "Sam Kim", avatarUrl: null, githubLogin: "samkim" },
  { id: "u_ife", email: "ife@example.com", displayName: "Ifeoma Nwosu", avatarUrl: null, githubLogin: null },
];
const [me, tolu, sam, ife] = seedUsers as [User, User, User, User];

export const seedWorkspaces: Workspace[] = [
  {
    id: "ws_acme",
    name: "Acme team",
    iconUrl: null,
    myRole: "owner",
    settings: { allowedProviders: ["gemini", "groq"], allowFreeTierKeys: true, defaultShareTarget: "channel", decisionAlerts: true },
  },
  {
    id: "ws_hack",
    name: "Hackathon crew",
    iconUrl: null,
    myRole: "member",
    settings: { allowedProviders: ["groq"], allowFreeTierKeys: true, defaultShareTarget: "channel", decisionAlerts: true },
  },
];

export const seedMembers: Record<string, Member[]> = {
  ws_acme: [
    { user: me, role: "owner", joinedAt: ago(60 * 24 * 30) },
    { user: tolu, role: "admin", joinedAt: ago(60 * 24 * 28) },
    { user: sam, role: "member", joinedAt: ago(60 * 24 * 20) },
    { user: ife, role: "member", joinedAt: ago(60 * 24 * 3) },
  ],
  ws_hack: [
    { user: sam, role: "owner", joinedAt: ago(60 * 24 * 10) },
    { user: me, role: "member", joinedAt: ago(60 * 24 * 9) },
  ],
};

export const seedChannels: Channel[] = [
  { id: "ch_general", workspaceId: "ws_acme", name: "general", visibility: "public", archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: true, memberCount: 4 },
  { id: "ch_backend", workspaceId: "ws_acme", name: "backend", visibility: "public", archivedAt: null, unreadCount: 2, lastReadMessageId: null, isMember: true, memberCount: 3 },
  { id: "ch_frontend", workspaceId: "ws_acme", name: "frontend", visibility: "public", archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: false, memberCount: 2 },
  { id: "ch_random", workspaceId: "ws_acme", name: "random", visibility: "public", archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: false, memberCount: 4 },
  { id: "ch_design", workspaceId: "ws_acme", name: "design", visibility: "restricted", archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: true, memberCount: 2 },
  { id: "ch_leads", workspaceId: "ws_acme", name: "leads", visibility: "restricted", archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: false, memberCount: 2 },
  { id: "ch_lobby", workspaceId: "ws_hack", name: "lobby", visibility: "public", archivedAt: null, unreadCount: 0, lastReadMessageId: null, isMember: true, memberCount: 2 },
];

const msg = (
  id: string,
  channelId: string,
  author: User | "agent",
  body: string,
  minutesAgo: number,
  extra: Partial<Message> = {},
): Message => ({
  id,
  channelId,
  threadRootId: null,
  author: author === "agent" ? { type: "agent" } : { type: "user", user: author },
  body,
  status: "complete",
  citations: [],
  replyCount: 0,
  reactions: [],
  createdAt: ago(minutesAgo),
  editedAt: null,
  deletedAt: null,
  ...extra,
});

// Older filler in #general so "Load older messages" has something to load.
const filler: Message[] = Array.from({ length: 40 }, (_, i) =>
  msg(
    `m_old${i}`,
    "ch_general",
    [tolu, sam, ife, me][i % 4]!,
    [
      "Morning all.",
      "Pushed the fix for the login redirect.",
      "Can someone review my PR when you have a minute?",
      "Lunch break, back in 30.",
      "CI is green again.",
    ][i % 5]!,
    60 * 24 * 20 - i * 60 * 8,
  ),
);

export const seedMessages: Message[] = [
  ...filler,
  msg("m_g1", "ch_general", tolu, "Welcome to the Acme workspace! Use <#ch_backend> for API work and <#ch_design> for UI.", 60 * 24 * 7, {
    reactions: [{ emoji: "🎉", userIds: ["u_sam", "u_ife"] }],
  }),
  msg("m_g2", "ch_general", ife, "Hi all, I joined this week. Where should I start? <@u_tolu>", 60 * 24 * 2),
  msg("m_g3", "ch_general", sam, "Should we ship every Thursday, so Friday is free for fixes?", 60 * 26, {
    replyCount: 1,
    reactions: [{ emoji: "👍", userIds: ["u_tolu", "u_ife"] }],
  }),
  msg("m_g3r1", "ch_general", tolu, "Works for me. Thursday it is.", 60 * 25, { threadRootId: "m_g3" }),
  msg("m_b01", "ch_backend", ife, "Where should the web app keep the login session?", 60 * 24 * 9),
  msg("m_b02", "ch_backend", tolu, "In an httpOnly cookie set by the API. Never in localStorage, because any script on the page could read it there.", 60 * 24 * 9 - 12, {
    reactions: [{ emoji: "👍", userIds: ["u_sam", "u_me"] }],
  }),
  msg("m_b1", "ch_backend", sam, "Should we use Redis or Postgres LISTEN/NOTIFY for chat fan-out?", 60 * 24 * 5),
  msg(
    "m_b2",
    "ch_backend",
    tolu,
    "Redis pub/sub. We'll run several API instances and LISTEN/NOTIFY gets awkward with pooled connections. Decision: **Redis**.",
    60 * 24 * 5 - 10,
    { replyCount: 2, reactions: [{ emoji: "👍", userIds: ["u_sam", "u_me"] }, { emoji: "✅", userIds: ["u_ife"] }] },
  ),
  msg("m_b2r1", "ch_backend", sam, "Agreed. I'll open a PR for it.", 60 * 24 * 5 - 15, { threadRootId: "m_b2" }),
  msg("m_b2r2", "ch_backend", tolu, "PR #18 is up.", 60 * 24 * 4, { threadRootId: "m_b2" }),
  msg(
    "m_b3",
    "ch_backend",
    sam,
    "Here is the publish helper from the PR:\n\n```ts\nexport async function publish(channelId: string, event: ServerEvent) {\n  await redis.publish(`ws:${channelId}`, JSON.stringify(event));\n}\n```",
    60 * 3,
  ),
  msg("m_b4", "ch_backend", ife, "@agent why did we pick Redis for real-time?", 30),
  msg(
    "m_b5",
    "ch_backend",
    "agent",
    "The team chose **Redis pub/sub** for chat fan-out because the API runs on several instances, and Postgres LISTEN/NOTIFY is awkward with pooled connections [S1]. The change landed in PR #18 [S2].",
    29,
    {
      citations: [
        { ref: "S1", kind: "message", title: "#backend, Tolu Ade", url: "/w/ws_acme/c/ch_backend?thread=m_b2", snippet: "Redis pub/sub. We'll run several API instances and LISTEN/NOTIFY gets awkward with pooled connections." },
        { ref: "S2", kind: "pr", title: "PR #18: Add Redis pub/sub fan-out", url: "https://github.com/acme/api/pull/18", snippet: "Adds a Redis publisher in the API and a subscriber per instance. Messages are saved to Postgres first, then published." },
      ],
      keyUsed: { owner: "user", userName: "Ifeoma Nwosu", provider: "groq" },
    },
  ),
  msg("m_d1", "ch_design", tolu, "Restricted channel for the design review. Only invited members see this.", 60 * 24),
  msg("m_l1", "ch_lobby", sam, "Hackathon starts Friday!", 60 * 5),
  msg("m_f1", "ch_frontend", sam, "Should the composer support slash commands?", 60 * 6),
  msg("m_r1", "ch_random", ife, "Anyone up for lunch?", 60 * 2),
  msg("m_x1", "ch_leads", tolu, "Hiring plan draft is in the doc.", 60 * 24),
];

export const seedDecisions: Record<string, Decision[]> = {
  ws_acme: [
    {
      id: "d_thursday", channelId: "ch_general", title: "Ship every Thursday",
      summary: "The team releases every Thursday, so Friday is free to fix anything that breaks.",
      status: "proposed", proposedBy: "u_sam", confirmedBy: null, sourceMessageIds: ["m_g3", "m_g3r1"], createdAt: ago(60 * 24), confirmedAt: null,
    },
    {
      id: "d_redis", channelId: "ch_backend", title: "Use Redis for live chat, not Postgres",
      summary: "Live chat goes through Redis pub/sub. The API runs on several instances, and Postgres LISTEN/NOTIFY is awkward with pooled connections.",
      status: "confirmed", proposedBy: "u_tolu", confirmedBy: "u_sam", sourceMessageIds: ["m_b2", "m_b2r1", "m_b2r2"], createdAt: ago(60 * 24 * 4), confirmedAt: ago(60 * 24 * 4),
    },
    {
      id: "d_cookies", channelId: "ch_backend", title: "Keep login sessions in httpOnly cookies",
      summary: "The API sets the session in an httpOnly cookie. Sessions never go in localStorage, because any script on the page could read them there.",
      status: "confirmed", proposedBy: "u_ife", confirmedBy: "u_tolu", sourceMessageIds: ["m_b02"], createdAt: ago(60 * 24 * 9 - 20), confirmedAt: ago(60 * 24 * 9 - 30),
    },
  ],
  ws_hack: [],
};

/** Pretend AI summaries. Anything not listed here gets a plain list of facts. */
export const seedCatchUps: Record<string, CatchUp> = {
  ch_backend: {
    body: "**Decided**\n\n- Live chat uses Redis pub/sub instead of Postgres LISTEN/NOTIFY, because the API runs on several instances [S1].\n\n**What happened**\n\n- PR #18 adds the Redis publisher, and Sam shared its publish helper [S2] [S3].\n- Ifeoma asked why Redis was picked, and Recolly answered from the original chat.\n\n**Still open**\n\n- Nothing is waiting for an answer.",
    citations: [
      { ref: "S1", kind: "decision", title: "Use Redis for live chat, not Postgres", url: "/w/ws_acme/decisions?focus=d_redis", snippet: "Live chat goes through Redis pub/sub." },
      { ref: "S2", kind: "message", title: "#backend, Tolu Ade", url: "/w/ws_acme/c/ch_backend?thread=m_b2r2", snippet: "PR #18 is up." },
      { ref: "S3", kind: "message", title: "#backend, Sam Kim", url: "/w/ws_acme/c/ch_backend?thread=m_b3", snippet: "Here is the publish helper from the PR" },
    ],
    sourceCount: 7,
    writtenByAi: true,
  },
  ch_general: {
    body: "**What happened**\n\n- Ifeoma joined and asked where to start [S1].\n- Sam suggested shipping every Thursday, and Tolu agreed [S2].\n\n**Still open**\n\n- The Thursday release day still needs someone to confirm it.\n- Nobody has answered Ifeoma yet.",
    citations: [
      { ref: "S1", kind: "message", title: "#general, Ifeoma Nwosu", url: "/w/ws_acme/c/ch_general?thread=m_g2", snippet: "Hi all, I joined this week. Where should I start?" },
      { ref: "S2", kind: "message", title: "#general, Sam Kim", url: "/w/ws_acme/c/ch_general?thread=m_g3", snippet: "Should we ship every Thursday, so Friday is free for fixes?" },
    ],
    sourceCount: 5,
    writtenByAi: true,
  },
  r_api: {
    body: "**What it does**\n\n- The API behind the Acme chat app. It saves messages, then sends them to everyone online [S1].\n\n**Recent work**\n\n- PR #18 moved live updates to Redis [S2].\n\n**Start here**\n\n- Read `src/realtime/publish.ts` to see how a message reaches other people [S1].",
    citations: [
      { ref: "S1", kind: "file", title: "src/realtime/publish.ts L1-12", url: "https://github.com/acme/api/blob/main/src/realtime/publish.ts", snippet: "export async function publish(channelId, event) { … }" },
      { ref: "S2", kind: "pr", title: "PR #18: Add Redis pub/sub fan-out", url: "https://github.com/acme/api/pull/18", snippet: "Adds a Redis publisher in the API and a subscriber per instance." },
    ],
    sourceCount: 14,
    writtenByAi: true,
  },
};

export const seedConversations: Record<string, PrivateConversation[]> = {
  ws_acme: [
    { id: "pc_1", title: "Auth refactor ideas", createdAt: ago(60 * 24), lastMessageAt: ago(60 * 23) },
  ],
  ws_hack: [],
};

export const seedPrivateMessages: PrivateMessage[] = [
  { id: "pm_1", conversationId: "pc_1", role: "user", body: "What's a safe way to store session tokens in the browser?", status: "complete", citations: [], createdAt: ago(60 * 24) },
  {
    id: "pm_2",
    conversationId: "pc_1",
    role: "agent",
    body: "Prefer an **httpOnly, Secure, SameSite** cookie set by the server, so page scripts cannot read the token. Avoid localStorage for long-lived tokens.",
    status: "complete",
    citations: [],
    createdAt: ago(60 * 23),
  },
];

export const seedRepos: Record<string, Repository[]> = {
  ws_acme: [
    { id: "r_api", installationId: 1, fullName: "acme/api", defaultBranch: "main", status: "ready", documentsRead: 214 },
    { id: "r_web", installationId: 1, fullName: "acme/web", defaultBranch: "main", status: "indexing", documentsRead: 60 },
  ],
  ws_hack: [],
};

export const seedKeys: ProviderKey[] = [
  { id: "k_1", provider: "groq", tier: "free", last4: "a9f2", createdAt: ago(60 * 24 * 30), owner: "me" },
];
