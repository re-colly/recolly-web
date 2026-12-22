import type { ApiError } from "@/lib/contract";
import { ApiRequestError } from "./client";

/**
 * Requests and sign-in state for the real backend.
 *
 * The backend returns a 15-minute access token (kept in memory only) and sets an
 * httpOnly refresh cookie. /auth/* goes through this site (see next.config.ts) so
 * the cookie is first-party; everything else calls the API directly.
 */
const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;

export const setAccessToken = (token: string | null) => {
  accessToken = token;
};

const codes: Record<number, ApiError["code"]> = {
  400: "validation",
  401: "unauthorized",
  403: "forbidden",
  404: "not_found",
  409: "conflict",
  410: "not_found",
  422: "validation",
  429: "rate_limited",
};

const camel = (s: string) => s.replace(/_(\w)/g, (_, c: string) => c.toUpperCase());

/** FastAPI errors are { detail: string } or { detail: [{ loc, msg }] }. */
async function toError(res: Response): Promise<ApiRequestError> {
  const code = codes[res.status] ?? "server_error";
  const detail = await res.json().then(
    (body: { detail?: unknown }) => body?.detail,
    () => undefined,
  );
  if (typeof detail === "string" && code !== "server_error") {
    return new ApiRequestError(code, detail.charAt(0).toUpperCase() + detail.slice(1));
  }
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {};
    for (const item of detail as { loc?: unknown[]; msg?: string }[]) {
      const name = item.loc?.at(-1);
      if (typeof name === "string" && item.msg) fields[camel(name)] = item.msg;
    }
    const first = Object.values(fields)[0];
    return new ApiRequestError(code, first ?? "Check the details and try again.", fields);
  }
  return new ApiRequestError(code, "Something went wrong. Please try again.");
}

async function rotate(): Promise<boolean> {
  const res = await fetch("/auth/refresh", { method: "POST" });
  if (res.ok) {
    accessToken = ((await res.json()) as { access_token: string }).access_token;
    return true;
  }
  if (res.status === 401) {
    accessToken = null;
    return false;
  }
  throw await toError(res);
}

/** Gets a new access token from the refresh cookie. False when signed out. */
export function refreshSession(): Promise<boolean> {
  // Refresh cookies work once, so tabs take turns.
  if (refreshing) return refreshing;
  const run = async () => (navigator.locks ? await navigator.locks.request("recolly-refresh", rotate) : await rotate());
  const current = run().finally(() => {
    refreshing = null;
  });
  refreshing = current;
  return current;
}

export async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const isAuth = path.startsWith("/auth/");
  const call = () => {
    const headers: Record<string, string> = {};
    const isFile = body instanceof Blob;
    if (body !== undefined) headers["Content-Type"] = isFile ? body.type : "application/json";
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    return fetch(isAuth ? path : `${BASE}${path}`, {
      method,
      headers,
      body: body === undefined || isFile ? body : JSON.stringify(body),
    });
  };
  if (!isAuth && !accessToken) await refreshSession();
  let res = await call();
  if (res.status === 401 && !isAuth && (await refreshSession())) res = await call();
  if (!res.ok) throw await toError(res);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

function expiresSoon(token: string): boolean {
  try {
    const part = token.split(".")[1]!.replace(/-/g, "+").replace(/_/g, "/");
    return (JSON.parse(atob(part)) as { exp: number }).exp * 1000 < Date.now() + 30_000;
  } catch {
    return true;
  }
}

/** Token for the first frame on the live connection. */
export async function getSocketToken(): Promise<string> {
  if (!accessToken || expiresSoon(accessToken)) await refreshSession();
  if (!accessToken) throw new ApiRequestError("unauthorized", "Please log in again.");
  return accessToken;
}
