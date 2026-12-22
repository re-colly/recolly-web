"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Copy, FolderGit2, History, KeyRound, RotateCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { api, ApiRequestError, USE_MOCKS } from "@/lib/api";
import { useQuery } from "@tanstack/react-query";
import type { AddKeyBody, KeyTier, Provider, ProviderKey, Repository, Role } from "@/lib/contract";
import { qk, useMe, useMembers, useMyKeys, useRepos, useWorkspace, useWorkspaceKeys } from "@/lib/queries";
import { useUi } from "@/lib/store";
import { useRequireAuth } from "@/components/shell/app-shell";
import { PageHeader } from "@/components/shell/app-shell";
import { Avatar } from "@/components/ui/avatar";
import { AuthCard } from "@/components/views/auth-views";
import { ThemeCards } from "@/components/theme-picker";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { Badge, EmptyState, Notice, Spinner } from "@/components/ui/misc";

function Card({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="msg-enter space-y-4 rounded-2xl border border-line bg-surface p-5">
      <div>
        <h2 className="font-display text-base font-bold tracking-tight">{title}</h2>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      </div>
      {children}
    </section>
  );
}

/** Page frame for settings outside a workspace (account, keys). */
function StandaloneSettings({ title, children }: { title: string; children: ReactNode }) {
  const { ready } = useRequireAuth();
  if (!ready) return <div className="flex h-full items-center justify-center"><Spinner /></div>;
  return (
    <div className="min-h-full bg-canvas">
      <div className="mx-auto max-w-2xl space-y-6 p-4 py-10">
        <Link href="/app" className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink">
          <ArrowLeft size={14} /> Back to workspace
        </Link>
        <h1 className="font-display text-3xl font-bold tracking-tight">{title}</h1>
        {children}
      </div>
    </div>
  );
}

// ---------- Shared key list + form (used for my keys and the workspace key) ----------
function KeyManager({
  keys,
  loading,
  onAdd,
  onDelete,
  emptyText,
  afterAdd,
}: {
  keys: ProviderKey[] | undefined;
  loading: boolean;
  onAdd: (body: AddKeyBody) => Promise<unknown>;
  onDelete: (id: string) => Promise<unknown>;
  emptyText: string;
  afterAdd?: ReactNode;
}) {
  const [provider, setProvider] = useState<Provider>("groq");
  const [tier, setTier] = useState<KeyTier>("free");
  const [key, setKey] = useState("");
  const add = useMutation({ mutationFn: () => onAdd({ provider, tier, key }), onSuccess: () => setKey("") });
  const del = useMutation({ mutationFn: onDelete });
  const err = add.error instanceof ApiRequestError ? add.error : null;
  return (
    <div className="space-y-5">
      {loading ? (
        <Spinner />
      ) : keys?.length === 0 ? (
        <p className="text-sm text-muted">{emptyText}</p>
      ) : (
        <ul className="divide-y divide-line">
          {keys?.map((k) => (
            <li key={k.id} className="flex items-center gap-3 py-3">
              <KeyRound size={16} className="text-muted" />
              <span className="font-mono text-sm">
                {k.provider === "groq" ? "Groq" : "Gemini"} ••••{k.last4}
              </span>
              <Badge tone={k.tier === "free" ? "warn" : "neutral"}>{k.tier === "free" ? "Free tier" : "Paid"}</Badge>
              <Button variant="ghost" size="icon" className="ml-auto" aria-label="Remove key" onClick={() => del.mutate(k.id)}>
                <Trash2 size={15} />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form
        className="space-y-4 border-t border-line pt-4"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Provider">
            <select value={provider} onChange={(e) => setProvider(e.target.value as Provider)} className="h-10 w-full rounded-lg border border-line bg-canvas px-3 text-sm">
              <option value="groq">Groq</option>
              <option value="gemini">Gemini</option>
            </select>
          </Field>
          <Field label="Plan">
            <select value={tier} onChange={(e) => setTier(e.target.value as KeyTier)} className="h-10 w-full rounded-lg border border-line bg-canvas px-3 text-sm">
              <option value="free">Free tier</option>
              <option value="paid">Paid</option>
            </select>
          </Field>
        </div>
        {tier === "free" && (
          <Notice tone="warn">
            On free tiers, the provider may use your chats to improve its products. For private code, we recommend a paid key. Check your provider&apos;s current terms.
          </Notice>
        )}
        <Field label="API key" error={err?.fields?.key ?? err?.message} hint="We make one small test call to check the key before saving it.">
          <Input type="password" autoComplete="off" spellCheck={false} required value={key} onChange={(e) => setKey(e.target.value)} className="font-mono" aria-invalid={!!err} />
        </Field>
        <div className="flex items-center justify-end gap-2">
          {afterAdd}
          <Button type="submit" loading={add.isPending} disabled={!key.trim()}>
            Test and save
          </Button>
        </div>
      </form>
    </div>
  );
}

// ---------- My API keys (F21, F22, PRD 6.3) ----------
export function KeysView() {
  const onboarding = useSearchParams().get("onboarding") === "1";
  useRequireAuth();
  const { data: keys, isLoading } = useMyKeys();
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: qk.myKeys });

  const manager = (
    <KeyManager
      keys={keys}
      loading={isLoading}
      emptyText="No keys yet. The agent can't answer you until you add one or your workspace has one."
      onAdd={(b) => api.addMyKey(b).then(refresh)}
      onDelete={(id) => api.deleteMyKey(id).then(refresh)}
      afterAdd={
        onboarding ? (
          <Link href="/new?onboarding=1" className="inline-flex h-10 items-center px-4 text-sm text-muted hover:text-ink">
            {keys?.length ? "Continue →" : "Skip for now"}
          </Link>
        ) : undefined
      }
    />
  );

  if (onboarding) {
    return (
      <AuthCard title="Add an AI key" subtitle="Paste a Gemini or Groq key. You can skip this and add one later." step={2} showcase="key" wide>
        {manager}
      </AuthCard>
    );
  }

  return (
    <StandaloneSettings title="My API keys">
      <Card title="Your keys" description="Keys are encrypted on the server and never shown again. Only the last 4 characters are kept for display.">
        {manager}
      </Card>
    </StandaloneSettings>
  );
}

// ---------- Account ----------
export function AccountView() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const githubResult = useSearchParams().get("github");
  const link = useMutation({ mutationFn: () => api.linkGithubAccount(), onSuccess: (u) => qc.setQueryData(qk.me, u) });
  return (
    <StandaloneSettings title="Account">
      <Card title="Profile">
        {me && (
          <div className="flex items-center gap-3">
            <Avatar name={me.displayName} size={48} />
            <div>
              <p className="font-medium">{me.displayName}</p>
              <p className="text-sm text-muted">{me.email}</p>
              <p className="text-sm text-muted">{me.githubLogin ? `GitHub: ${me.githubLogin}` : "GitHub not linked"}</p>
            </div>
          </div>
        )}
      </Card>
      <Card
        title="GitHub account"
        description="Link your GitHub account to sign in with it and to show your name on commits and pull requests the agent cites. This is separate from connecting a workspace's repositories, which an admin does under GitHub in the workspace."
      >
        {githubResult === "taken" && (
          <Notice tone="danger" className="mb-3">That GitHub account is already linked to another Recolly account.</Notice>
        )}
        {link.error && <Notice tone="danger" className="mb-3">{link.error.message}</Notice>}
        {me?.githubLogin ? (
          <p className="flex items-center gap-2 text-sm">
            <Badge tone="accent">Linked</Badge> Signed in to GitHub as <b>@{me.githubLogin}</b>
          </p>
        ) : (
          <Button onClick={() => link.mutate()} loading={link.isPending}>
            Link GitHub account
          </Button>
        )}
      </Card>
      <Card title="Appearance" description="Pick a theme. It is saved on this device.">
        <ThemeCards />
      </Card>
      <Card title="AI keys" description="Your Gemini or Groq key, and how the workspace key is used as a fallback.">
        <Link href="/app" className="text-sm font-medium text-accent hover:underline">
          Open AI keys in your workspace settings →
        </Link>
      </Card>
    </StandaloneSettings>
  );
}

// ---------- Members and invites (F2) ----------
export function MembersView() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const welcome = useSearchParams().get("welcome") === "1";
  const { data: ws } = useWorkspace(workspaceId);
  const { data: members, isLoading } = useMembers(workspaceId);
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [copied, setCopied] = useState(false);
  const canManage = ws?.myRole === "owner" || ws?.myRole === "admin";
  const invite = useMutation({ mutationFn: (withEmail: boolean) => api.createInvite(workspaceId, { email: withEmail ? email : undefined, role }) });
  const setMemberRole = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: Role }) => api.updateMemberRole(workspaceId, userId, role),
    onSettled: () => void qc.invalidateQueries({ queryKey: qk.members(workspaceId) }),
  });

  return (
    <>
      <PageHeader title="Members" subtitle={ws?.name} />
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 p-4 py-6">
          {welcome && <Notice tone="accent">Your workspace is ready. Invite your team so the agent can learn from your shared discussions.</Notice>}
          {canManage && (
            <Card title="Invite people" description="Create a link and send it to your teammate yourself, because Recolly doesn't send emails. Each link works once and expires after 7 days.">
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input type="email" placeholder="teammate@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
                <select value={role} onChange={(e) => setRole(e.target.value as Role)} className="h-10 rounded-lg border border-line bg-canvas px-3 text-sm">
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                </select>
                <Button className="shrink-0" onClick={() => invite.mutate(true)} disabled={!email} loading={invite.isPending && invite.variables}>
                  Create link
                </Button>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="secondary" size="sm" onClick={() => invite.mutate(false)} loading={invite.isPending && !invite.variables}>
                  Create a link without an email
                </Button>
                {invite.data && (
                  <>
                    <code className="max-w-full truncate rounded bg-canvas px-2 py-1 text-xs">{invite.data.link}</code>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        void navigator.clipboard.writeText(invite.data!.link);
                        setCopied(true);
                        setTimeout(() => setCopied(false), 1500);
                      }}
                    >
                      <Copy size={13} /> {copied ? "Copied" : "Copy"}
                    </Button>
                  </>
                )}
              </div>
              {invite.isSuccess && invite.data.email && <p className="text-sm text-accent">Send this link to {invite.data.email}. Only an account with that email can use it.</p>}
            </Card>
          )}
          <Card title={`Members (${members?.length ?? 0})`}>
            {setMemberRole.error && <Notice tone="danger">{(setMemberRole.error as Error).message}</Notice>}
            {isLoading ? (
              <Spinner />
            ) : (
              <ul className="divide-y divide-line">
                {members?.map((m) => (
                  <li key={m.user.id} className="flex items-center gap-3 py-3">
                    <Avatar name={m.user.displayName} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{m.user.displayName}</p>
                      <p className="truncate text-xs text-muted">{m.user.email}</p>
                    </div>
                    {canManage ? (
                      <select
                        aria-label={`Role for ${m.user.displayName}`}
                        value={m.role}
                        onChange={(e) => setMemberRole.mutate({ userId: m.user.id, role: e.target.value as Role })}
                        className="h-8 rounded-lg border border-line bg-canvas px-2 text-sm"
                      >
                        <option value="owner">Owner</option>
                        <option value="admin">Admin</option>
                        <option value="member">Member</option>
                      </select>
                    ) : (
                      <Badge>{m.role}</Badge>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

function repoProgress(r: Repository) {
  const items = `${r.documentsRead.toLocaleString()} ${r.documentsRead === 1 ? "item" : "items"} read`;
  if (r.status === "failed") {
    if (r.failure === "setup") return `${items}. The server's GitHub App settings are missing or wrong. Whoever runs it needs to fix them.`;
    if (r.failure === "access") return `${items}. GitHub didn't let Recolly read this repository. Check that the app is still installed on it.`;
    return `stopped after an error, ${items}. Try "Read again", then check the server's logs.`;
  }
  return r.status === "ready" ? items : `reading now, ${items} so far`;
}

// ---------- GitHub repositories (F11, F12, F15) ----------
export function ReposView() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const { data: repos, isLoading } = useRepos(workspaceId);
  const openPanel = useUi((s) => s.openPanel);
  const result = useSearchParams().get("github"); // set when GitHub sends the admin back here
  const install = useMutation({
    mutationFn: () => api.githubInstallUrl(workspaceId),
    onSuccess: (url) => {
      if (USE_MOCKS) alertMock(url);
      else window.location.href = url;
    },
  });
  const { data: ws } = useWorkspace(workspaceId);
  const isAdmin = ws?.myRole === "owner" || ws?.myRole === "admin";
  const qc = useQueryClient();
  const reread = useMutation({
    mutationFn: (id: string) => api.readRepositoryAgain(workspaceId, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.repos(workspaceId) }),
  });
  const [removing, setRemoving] = useState<Repository | null>(null);
  const remove = useMutation({
    mutationFn: (id: string) => api.removeRepository(workspaceId, id),
    onSuccess: () => {
      setRemoving(null);
      return qc.invalidateQueries({ queryKey: qk.repos(workspaceId) });
    },
  });
  const isLast = removing && !repos?.some((r) => r.id !== removing.id && r.installationId === removing.installationId);
  const isReading = repos?.some((r) => r.status === "indexing" || r.status === "queued");
  const statusTone = { ready: "accent", indexing: "warn", queued: "neutral", failed: "danger" } as const;

  return (
    <>
      <PageHeader title="GitHub" subtitle="Read-only access to the repositories you choose" />
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 p-4 py-6">
          {result === "connected" && isReading && <Notice tone="accent">GitHub is connected. Recolly is reading your repositories now.</Notice>}
          {result === "taken" && <Notice tone="danger">That GitHub account is already connected to another Recolly workspace.</Notice>}
          {result === "failed" && <Notice tone="danger">Recolly couldn&apos;t connect to GitHub. Please try again.</Notice>}
          <Card
            title="Connected repositories"
            description="Recolly can read code, READMEs, issues, pull requests and commit messages. It can never write, commit or open pull requests."
          >
            {isLoading ? (
              <Spinner />
            ) : repos?.length === 0 ? (
              <EmptyState title="No repositories yet" body="Connect GitHub and pick the repos the agent may read." />
            ) : (
              <ul className="divide-y divide-line">
                {repos?.map((r) => (
                  <li key={r.id} className="flex items-center gap-3 py-3">
                    <FolderGit2 size={16} className="text-muted" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-mono text-sm">{r.fullName}</p>
                      <p className="text-xs text-muted">
                        {r.defaultBranch} · {repoProgress(r)}
                      </p>
                    </div>
                    {isAdmin && r.status !== "queued" && (
                      <Button size="sm" variant="ghost" loading={reread.isPending && reread.variables === r.id} onClick={() => reread.mutate(r.id)}>
                        <RotateCw size={13} /> Read again
                      </Button>
                    )}
                    {r.status === "ready" && (
                      <Button size="sm" variant="secondary" onClick={() => openPanel({ kind: "catch-up", of: "repository", id: r.id, name: r.fullName })}>
                        <History size={13} /> Catch me up
                      </Button>
                    )}
                    <Badge tone={statusTone[r.status]}>{r.status}</Badge>
                    {isAdmin && (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Remove ${r.fullName}`}
                        title="Remove from Recolly"
                        onClick={() => {
                          remove.reset();
                          setRemoving(r);
                        }}
                      >
                        <Trash2 size={13} />
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {reread.error && <Notice tone="danger">{reread.error.message}</Notice>}
            {remove.data?.uninstalled === true && <Notice tone="accent">Removed, and the Recolly app is uninstalled from GitHub.</Notice>}
            {remove.data?.uninstalled === false && (
              <Notice tone="danger">Removed here, but GitHub didn&apos;t uninstall the Recolly app. Uninstall it in your GitHub settings, under Applications.</Notice>
            )}
            {install.error && <Notice tone="danger">{install.error.message}</Notice>}
            <Button onClick={() => install.mutate()} loading={install.isPending}>
              {repos?.length ? "Add or remove repositories" : "Connect GitHub"}
            </Button>
          </Card>
          <Dialog open={!!removing} onClose={() => setRemoving(null)} title="Remove this repository?">
            <p className="text-sm text-muted">
              Recolly will forget everything it read from <span className="font-mono text-ink">{removing?.fullName}</span>. Your code on GitHub is never touched.{" "}
              {isLast
                ? "It is the last repository from this GitHub account, so the Recolly app is also uninstalled there."
                : "To end Recolly's access as well, use \"Add or remove repositories\"."}
            </p>
            {remove.error && <Notice tone="danger">{remove.error.message}</Notice>}
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setRemoving(null)}>Cancel</Button>
              <Button variant="danger" loading={remove.isPending} onClick={() => removing && remove.mutate(removing.id)}>Remove</Button>
            </div>
          </Dialog>
          <Card title="Never indexed" description="These files are skipped, plus anything in .gitignore. Secrets found in other files are redacted before storage.">
            <p className="font-mono text-xs text-muted">.env* · *.pem · *.key · id_rsa* · lock files · node_modules/ · build output · binaries · files over 1 MB</p>
          </Card>
        </div>
      </div>
    </>
  );
}

function alertMock(url: string) {
  // In mock mode there is no GitHub App, so just log where we would go.
  console.info(`[mock] Would redirect to GitHub App install page: ${url}`);
}

// ---------- Workspace settings (F4, F24) ----------
export function WorkspaceSettingsView() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const { data: ws } = useWorkspace(workspaceId);
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: (patch: Parameters<typeof api.updateWorkspaceSettings>[1]) => api.updateWorkspaceSettings(workspaceId, patch),
    onSuccess: (w) => qc.setQueryData(qk.workspace(workspaceId), w),
  });
  if (!ws) return <div className="flex flex-1 items-center justify-center"><Spinner /></div>;
  const s = ws.settings;
  const toggleProvider = (p: Provider) =>
    save.mutate({ allowedProviders: s.allowedProviders.includes(p) ? s.allowedProviders.filter((x) => x !== p) : [...s.allowedProviders, p] });

  return (
    <>
      <PageHeader title="Workspace settings" subtitle={ws.name} />
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 p-4 py-6">
          <Card title="AI providers" description="Which providers members may use for answers in this workspace.">
            {(["groq", "gemini"] as const).map((p) => (
              <label key={p} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={s.allowedProviders.includes(p)} onChange={() => toggleProvider(p)} className="accent-[var(--accent)]" />
                {p === "groq" ? "Groq" : "Gemini"}
              </label>
            ))}
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={!s.allowFreeTierKeys} onChange={() => save.mutate({ allowFreeTierKeys: !s.allowFreeTierKeys })} className="mt-0.5 accent-[var(--accent)]" />
              <span>
                Block free tier keys
                <span className="block text-xs text-muted">Recommended for private repositories, because free tier providers may use chats for training.</span>
              </span>
            </label>
          </Card>
          <Card title="Decision reminders">
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={s.decisionAlerts} onChange={() => save.mutate({ decisionAlerts: !s.decisionAlerts })} className="mt-0.5 accent-[var(--accent)]" />
              <span>
                Point out messages that go against a decision
                <span className="block text-xs text-muted">
                  Recolly compares new messages with your confirmed decisions. This uses the workspace key, or the writer&apos;s own key if there isn&apos;t one.
                </span>
              </span>
            </label>
          </Card>
          <Card title="Default sharing">
            <Field label="When members share a private chat, suggest sharing to">
              <select
                value={s.defaultShareTarget}
                onChange={(e) => save.mutate({ defaultShareTarget: e.target.value as "channel" | "workspace" })}
                className="h-10 w-full rounded-lg border border-line bg-canvas px-3 text-sm"
              >
                <option value="channel">A channel</option>
                <option value="workspace">The whole workspace</option>
              </select>
            </Field>
          </Card>
          {save.isPending && <p className="text-xs text-muted">Saving…</p>}
        </div>
      </div>
    </>
  );
}

// ---------- Usage dashboard (F26) ----------
export function UsageView() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const { data: members } = useMembers(workspaceId);
  const { data, isLoading } = useQuery({ queryKey: ["usage", workspaceId], queryFn: () => api.getUsage(workspaceId) });
  const rows = (data?.byMember ?? [])
    .map((r) => ({ ...r, name: members?.find((m) => m.user.id === r.userId)?.user.displayName ?? "Former member", total: r.inputTokens + r.outputTokens }))
    .sort((a, b) => b.total - a.total);
  const max = Math.max(1, ...rows.map((r) => r.total));
  const sum = (k: "requests" | "inputTokens" | "outputTokens") => rows.reduce((n, r) => n + r[k], 0);
  const fmt = (n: number) => n.toLocaleString();

  return (
    <>
      <PageHeader title="Usage" subtitle="Agent requests and tokens in this workspace" />
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 p-4 py-6">
          {isLoading ? (
            <Spinner />
          ) : rows.length === 0 ? (
            <EmptyState title="No usage yet" body="Usage appears here once members start asking the agent." />
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-3">
                {(
                  [
                    ["Requests", sum("requests")],
                    ["Input tokens", sum("inputTokens")],
                    ["Output tokens", sum("outputTokens")],
                  ] as const
                ).map(([label, n]) => (
                  <div key={label} className="rounded-xl border border-line bg-surface p-4">
                    <p className="text-xs text-muted">{label}</p>
                    <p className="mt-1 text-2xl font-semibold tabular-nums">{fmt(n)}</p>
                  </div>
                ))}
              </div>
              <Card title="By member" description="Total tokens (input plus output). Each member's own key pays for their requests unless the workspace key was used.">
                <ul className="space-y-3">
                  {rows.map((r) => (
                    <li key={r.userId} className="grid grid-cols-[140px_1fr_auto] items-center gap-3 text-sm">
                      <span className="truncate">{r.name}</span>
                      <span className="h-2.5 rounded-full bg-surface-2">
                        <span className="block h-full rounded-full bg-accent" style={{ width: `${(r.total / max) * 100}%` }} />
                      </span>
                      <span className="text-right text-xs tabular-nums text-muted">
                        {fmt(r.total)} tokens · {fmt(r.requests)} req
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            </>
          )}
        </div>
      </div>
    </>
  );
}

// ---------- AI keys, in one place (F21, F24) ----------
export function WorkspaceKeysView() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const { data: ws } = useWorkspace(workspaceId);
  const { data: mine, isLoading: mineLoading } = useMyKeys();
  const { data: wsKeys, isLoading: wsLoading } = useWorkspaceKeys(workspaceId);
  const qc = useQueryClient();
  const isAdmin = ws?.myRole === "owner" || ws?.myRole === "admin";
  const refreshMine = () => qc.invalidateQueries({ queryKey: qk.myKeys });
  const refreshWs = () => qc.invalidateQueries({ queryKey: ["workspace-keys", workspaceId] });
  const myKey = mine?.[0];
  const teamKey = wsKeys?.[0];
  const name = { groq: "Groq", gemini: "Gemini" } as const;

  return (
    <>
      <PageHeader title="AI keys" subtitle="Which key pays when Recolly answers" />
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 p-4 py-6">
          <section className="rounded-xl border border-line bg-surface p-5">
            <h2 className="font-semibold">How it works</h2>
            <p className="mt-1 text-sm text-muted">
              Every answer is paid for by the person who asked. Channels don&apos;t have their own keys.
            </p>
            <ol className="mt-4 grid gap-3 sm:grid-cols-2">
              <li className="rounded-lg border border-line bg-canvas p-4">
                <p className="text-xs font-semibold tracking-wider text-muted">FIRST</p>
                <p className="mt-1 font-medium">Your own key</p>
                <p className="mt-1 text-sm text-muted">
                  {myKey ? `${name[myKey.provider]} ••••${myKey.last4} (${myKey.tier === "free" ? "free tier" : "paid"})` : "Not set"}
                </p>
              </li>
              <li className="rounded-lg border border-line bg-canvas p-4">
                <p className="text-xs font-semibold tracking-wider text-muted">IF YOU HAVE NONE, OR IT HITS A LIMIT</p>
                <p className="mt-1 font-medium">The {ws?.name ?? "workspace"} key</p>
                <p className="mt-1 text-sm text-muted">
                  {teamKey ? `${name[teamKey.provider]}${teamKey.last4 && ` ••••${teamKey.last4}`}, set by an admin` : "Not set"}
                </p>
              </li>
            </ol>
            {!myKey && !teamKey && (
              <Notice tone="danger" className="mt-4">
                Neither key is set, so Recolly can&apos;t answer you yet. Add your own key below.
              </Notice>
            )}
          </section>

          <Card title="Your key" description="Only you use it. Encrypted on the server; we only keep the last 4 characters for display.">
            <KeyManager
              keys={mine}
              loading={mineLoading}
              emptyText="You haven't added a key."
              onAdd={(b) => api.addMyKey(b).then(refreshMine)}
              onDelete={(id) => api.deleteMyKey(id).then(refreshMine)}
            />
          </Card>

          <Card
            title="Workspace key"
            description="Shared fallback for everyone in this workspace. Answers it pays for show in Usage."
          >
            {isAdmin ? (
              <KeyManager
                keys={wsKeys}
                loading={wsLoading}
                emptyText="No workspace key. Members without their own key can't use the agent."
                onAdd={(b) => api.addWorkspaceKey(workspaceId, b).then(refreshWs)}
                onDelete={(id) => api.deleteWorkspaceKey(workspaceId, id).then(refreshWs)}
              />
            ) : (
              <p className="text-sm text-muted">{teamKey ? "An admin has set one." : "None yet. Ask a workspace admin to add one."}</p>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
