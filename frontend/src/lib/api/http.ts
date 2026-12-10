import type { ApiError } from "@/lib/contract";
import { ApiRequestError, type ApiClient } from "./client";

/**
 * REST client for the real backend. Routes follow the Technical Design
 * Document plus the "added" routes in src/lib/contract.ts.
 * Assumes a session cookie (credentials: "include"); confirm with the backend.
 */
const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method,
    credentials: "include",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let err: ApiError = { code: "server_error", message: "Something went wrong. Please try again." };
    try {
      err = (await res.json()) as ApiError;
    } catch {
      // keep the default
    }
    throw new ApiRequestError(err.code, err.message, err.fields);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const qs = (o: Record<string, string | number | undefined>) => {
  const p = new URLSearchParams();
  Object.entries(o).forEach(([k, v]) => v !== undefined && p.set(k, String(v)));
  const s = p.toString();
  return s ? `?${s}` : "";
};

export const httpApi: ApiClient = {
  me: () => req<import("@/lib/contract").User>("GET", "/me").catch((e) => (e instanceof ApiRequestError && e.code === "unauthorized" ? null : Promise.reject(e))),
  login: (b) => req<{ user: import("@/lib/contract").User }>("POST", "/auth/login", b).then((r) => r.user),
  signup: (b) => req<{ user: import("@/lib/contract").User }>("POST", "/auth/signup", b).then((r) => r.user),
  logout: () => req("POST", "/auth/logout"),
  githubSignInUrl: () => `${BASE}/auth/github`,
  linkGithubAccount: async () => {
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- external backend URL
    window.location.href = `${BASE}/auth/github?link=1`;
    return new Promise(() => {}); // the page navigates away
  },

  listWorkspaces: () => req("GET", "/workspaces"),
  getWorkspace: (id) => req("GET", `/workspaces/${id}`),
  createWorkspace: (name) => req("POST", "/workspaces", { name }),
  updateWorkspaceSettings: (id, patch) => req("PATCH", `/workspaces/${id}/settings`, patch),
  listMembers: (ws) => req("GET", `/workspaces/${ws}/members`),
  updateMemberRole: (ws, userId, role) => req("PATCH", `/workspaces/${ws}/members/${userId}`, { role }),
  createInvite: (ws, body) => req("POST", `/workspaces/${ws}/invites`, body),
  acceptInvite: (token) => req("POST", `/invites/${token}/accept`),

  listChannels: (ws) => req("GET", `/workspaces/${ws}/channels`),
  createChannel: (ws, body) => req("POST", `/workspaces/${ws}/channels`, body),
  updateChannel: (id, patch) => req("PATCH", `/channels/${id}`, patch),
  joinChannel: (id) => req("POST", `/channels/${id}/join`),
  leaveChannel: (id) => req("POST", `/channels/${id}/leave`),

  listMessages: (ch, o = {}) => req("GET", `/channels/${ch}/messages${qs({ before: o.before, limit: o.limit })}`),
  sendMessage: (ch, body) => req("POST", `/channels/${ch}/messages`, body),
  retryMessage: (id) => req("POST", `/messages/${id}/retry`),
  editMessage: (id, body) => req("PATCH", `/messages/${id}`, { body }),
  deleteMessage: (id) => req("DELETE", `/messages/${id}`),
  addReaction: (id, emoji) => req("PUT", `/messages/${id}/reactions/${encodeURIComponent(emoji)}`),
  rateMessage: (id, rating) => req("PUT", `/messages/${id}/feedback`, { rating }),
  removeReaction: (id, emoji) => req("DELETE", `/messages/${id}/reactions/${encodeURIComponent(emoji)}`),

  listPrivateConversations: (ws) => req("GET", `/workspaces/${ws}/private-conversations`),
  createPrivateConversation: (ws) => req("POST", `/workspaces/${ws}/private-conversations`),
  listPrivateMessages: (id) => req("GET", `/private-conversations/${id}/messages`),
  sendPrivateMessage: (id, body) => req("POST", `/private-conversations/${id}/messages`, { body }),
  sharePreview: (id, body) => req("POST", `/private-conversations/${id}/share/preview`, body),
  share: (id, body) => req("POST", `/private-conversations/${id}/share`, body),
  unshare: (id) => req("DELETE", `/shares/${id}`),

  listRepositories: (ws) => req("GET", `/workspaces/${ws}/repositories`),
  githubInstallUrl: (ws) => req<{ installUrl: string }>("POST", `/workspaces/${ws}/github/install`).then((r) => r.installUrl),

  listMyKeys: () => req("GET", "/me/keys"),
  addMyKey: (body) => req("POST", "/me/keys", body),
  deleteMyKey: (id) => req("DELETE", `/me/keys/${id}`),
  listWorkspaceKeys: (ws) => req("GET", `/workspaces/${ws}/keys`),
  addWorkspaceKey: (ws, body) => req("POST", `/workspaces/${ws}/keys`, body),
  deleteWorkspaceKey: (ws, id) => req("DELETE", `/workspaces/${ws}/keys/${id}`),
  getUsage: (ws) => req("GET", `/workspaces/${ws}/usage`),

  search: (ws, q) => req("GET", `/workspaces/${ws}/search${qs({ q })}`),
};

export async function getSocketToken(): Promise<string> {
  const r = await req<{ token: string }>("GET", "/ws-token");
  return r.token;
}
