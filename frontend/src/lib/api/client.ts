import type {
  AddKeyBody,
  CatchUp,
  Channel,
  Decision,
  Explanation,
  Id,
  Invite,
  LoginBody,
  Member,
  MemoryMap,
  Message,
  Page,
  PrivateConversation,
  PrivateMessage,
  ProviderKey,
  Repository,
  Role,
  SearchResult,
  SendMessageBody,
  Share,
  ShareBody,
  SharePreview,
  SignupBody,
  UsageReport,
  User,
  Workspace,
  WorkspaceSettings,
} from "@/lib/contract";

/**
 * Everything the UI needs from the backend. Two implementations exist:
 * - mockApi (src/mocks/mock-api.ts): in-memory, used while the backend is built
 * - httpApi (src/lib/api/http.ts): calls the real REST API
 * Pick one with NEXT_PUBLIC_USE_MOCKS (see src/lib/api/index.ts).
 */
export interface ApiClient {
  // Auth (F1)
  me(): Promise<User | null>;
  login(body: LoginBody): Promise<User>;
  signup(body: SignupBody): Promise<User>;
  logout(): Promise<void>;
  githubSignInUrl(): string;
  linkGithubAccount(): Promise<User>; // real backend: a redirect; mock: links at once

  // Workspaces and members (F2, F4)
  listWorkspaces(): Promise<Workspace[]>;
  getWorkspace(id: Id): Promise<Workspace>;
  createWorkspace(name: string): Promise<Workspace>;
  updateWorkspaceSettings(id: Id, patch: Partial<WorkspaceSettings>): Promise<Workspace>;
  listMembers(workspaceId: Id): Promise<Member[]>;
  updateMemberRole(workspaceId: Id, userId: Id, role: Role): Promise<Member>;
  createInvite(workspaceId: Id, body: { email?: string; role: Role }): Promise<Invite>;
  acceptInvite(token: string): Promise<Workspace>;

  // Channels (F3)
  listChannels(workspaceId: Id): Promise<Channel[]>;
  createChannel(workspaceId: Id, body: { name: string; visibility: Channel["visibility"] }): Promise<Channel>;
  updateChannel(id: Id, patch: Partial<Pick<Channel, "name" | "visibility" | "archivedAt">>): Promise<Channel>;
  joinChannel(id: Id): Promise<Channel>;
  leaveChannel(id: Id): Promise<Channel>;

  // Messages (F5, F6)
  listMessages(channelId: Id, opts?: { before?: Id; limit?: number }): Promise<Page<Message>>;
  sendMessage(channelId: Id, body: SendMessageBody): Promise<Message>;
  retryMessage(id: Id): Promise<Message>;
  editMessage(id: Id, body: string): Promise<Message>;
  deleteMessage(id: Id): Promise<void>;
  addReaction(id: Id, emoji: string): Promise<Message>;
  removeReaction(id: Id, emoji: string): Promise<Message>;
  rateMessage(id: Id, rating: "up" | "down" | null): Promise<Message>;

  /** A thread's first message and its replies, however old it is. */
  listThread(channelId: Id, rootId: Id): Promise<Message[]>;
  dismissAlert(messageId: Id): Promise<void>;
  explainAnswer(workspaceId: Id, messageId: Id, where: "channel" | "private"): Promise<Explanation>;

  // Decisions (F19)
  listDecisions(workspaceId: Id): Promise<Decision[]>;
  /** The AI writes a decision from these messages. It arrives as a decisions.changed event. */
  proposeDecision(channelId: Id, messageIds: Id[]): Promise<void>;
  createDecision(channelId: Id, body: { title: string; summary: string }): Promise<Decision>;
  confirmDecision(d: Decision): Promise<Decision>;
  deleteDecision(d: Decision): Promise<void>;

  // Catch-up, memory map, voice notes
  catchUpOnChannel(workspaceId: Id, channelId: Id, days?: number): Promise<CatchUp>;
  catchUpOnRepository(workspaceId: Id, repositoryId: Id): Promise<CatchUp>;
  getMemoryMap(workspaceId: Id): Promise<MemoryMap>;
  transcribe(workspaceId: Id, wav: Blob): Promise<string>;

  // Private chat and sharing (F7, F9)
  listPrivateConversations(workspaceId: Id): Promise<PrivateConversation[]>;
  createPrivateConversation(workspaceId: Id): Promise<PrivateConversation>;
  listPrivateMessages(conversationId: Id): Promise<PrivateMessage[]>;
  sendPrivateMessage(conversationId: Id, body: string): Promise<PrivateMessage>;
  sharePreview(conversationId: Id, body: ShareBody): Promise<SharePreview>;
  share(conversationId: Id, body: ShareBody): Promise<Share>;
  unshare(shareId: Id): Promise<void>;

  // GitHub (F11, F12)
  listRepositories(workspaceId: Id): Promise<Repository[]>;
  readRepositoryAgain(workspaceId: Id, repositoryId: Id): Promise<void>;
  removeRepository(workspaceId: Id, repositoryId: Id): Promise<{ uninstalled: boolean | null }>;
  githubInstallUrl(workspaceId: Id): Promise<string>;

  // Keys (F21)
  listMyKeys(): Promise<ProviderKey[]>;
  addMyKey(body: AddKeyBody): Promise<ProviderKey>;
  deleteMyKey(id: Id): Promise<void>;
  listWorkspaceKeys(workspaceId: Id): Promise<ProviderKey[]>;
  addWorkspaceKey(workspaceId: Id, body: AddKeyBody): Promise<ProviderKey>;
  deleteWorkspaceKey(workspaceId: Id, keyId: Id): Promise<void>;

  // Usage (F26)
  getUsage(workspaceId: Id): Promise<UsageReport>;

  // Search (F18)
  search(workspaceId: Id, q: string): Promise<SearchResult[]>;
}

/** Thrown by both implementations so the UI can show ApiError.message. */
export class ApiRequestError extends Error {
  constructor(
    public code: import("@/lib/contract").ApiError["code"],
    message: string,
    public fields?: Record<string, string>,
  ) {
    super(message);
  }
}
