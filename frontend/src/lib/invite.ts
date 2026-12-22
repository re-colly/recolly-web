const KEY = "recolly-invite";

/** Remember an opened invite, because signing up or in with GitHub leaves the site and comes back at /app. */
export function rememberInvite(token: string) {
  try {
    localStorage.setItem(KEY, token);
  } catch {
    // Without storage the person can open the link again.
  }
}

export function forgetInvite() {
  try {
    localStorage.removeItem(KEY);
  } catch {}
}

export function pendingInvitePath(): string | null {
  try {
    const token = localStorage.getItem(KEY);
    return token && `/invite/${encodeURIComponent(token)}`;
  } catch {
    return null;
  }
}

/** The path of a pasted invite link, or null when it isn't one. */
export function invitePathFrom(link: string): string | null {
  const token = link.match(/\/invite\/([\w-]+)/)?.[1];
  return token ? `/invite/${token}` : null;
}
