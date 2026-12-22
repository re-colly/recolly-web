"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api, ApiRequestError } from "@/lib/api";
import { isDemo, leaveDemo } from "@/lib/api/demo";
import { forgetInvite, invitePathFrom, pendingInvitePath, rememberInvite } from "@/lib/invite";
import { qk, useMe } from "@/lib/queries";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/misc";
import { LogoMark, Wordmark } from "@/components/ui/logo";
import { ThemePickerButton } from "@/components/theme-picker";

function GithubMark() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden fill="currentColor">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
    </svg>
  );
}

/** Where to go after login or sign up. Only same-site paths are allowed. */
function useNextPath(): string | null {
  const next = useSearchParams().get("next");
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

const TRAIL = ["#backend · Dec 5", "PR #18", "publish.ts L1–12"];

/** A tiny Recolly answer with its memory trail: what the product does, in one picture. */
function AnswerDemo() {
  return (
    <div className="agent-card agent-enter space-y-3 p-4" style={{ animationDelay: "200ms" }}>
      <div className="flex items-center gap-2.5">
        <LogoMark size={24} />
        <span className="font-display text-sm font-bold">Recolly</span>
        <span className="font-mono text-[11px] text-muted">recalled 3 sources</span>
      </div>
      <ol className="flex flex-wrap gap-2">
        {TRAIL.map((t, i) => (
          <li key={t} className="msg-enter rounded-full border border-line bg-canvas px-2.5 py-1 font-mono text-[11px]" style={{ animationDelay: `${500 + i * 150}ms` }}>
            {t}
          </li>
        ))}
      </ol>
      <p className="text-sm">
        The team chose <b>Redis pub/sub</b> because the API runs on several instances, and it shipped in PR #18.
      </p>
    </div>
  );
}

/** What happens after sign up, as three cards that slide in one after another. */
function HowItWorks() {
  const steps: [string, string, string][] = [
    ["01", "Chat like you already do", "Channels, threads, mentions and reactions for your whole team."],
    ["02", "Connect your GitHub", "Recolly reads your repos (read only) and remembers what the team decides."],
    ["03", "Ask @agent anything", "Answers come with the sources they came from, and only sources you can see."],
  ];
  return (
    <ol className="space-y-3">
      {steps.map(([n, title, body], i) => (
        <li key={n} className="msg-enter flex gap-4 rounded-2xl border border-line bg-canvas/60 p-4" style={{ animationDelay: `${200 + i * 160}ms` }}>
          <span className="font-mono text-sm font-bold text-accent">{n}</span>
          <span>
            <span className="block font-display font-bold">{title}</span>
            <span className="block text-sm text-muted">{body}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

/** Live preview of the workspace being created. */
function WorkspacePreview({ name }: { name: string }) {
  const shown = name.trim() || "Your team";
  const initials = shown
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
  return (
    <div className="agent-enter flex overflow-hidden rounded-2xl border border-line bg-canvas shadow-2xl" style={{ height: 260 }}>
      <div className="flex w-16 flex-col items-center gap-3 border-r border-line py-4">
        <LogoMark size={30} />
        <span key={initials} className="msg-enter flex h-10 w-10 items-center justify-center rounded-xl bg-surface-2 font-display text-sm font-bold ring-2 ring-accent">
          {initials}
        </span>
      </div>
      <div className="w-48 border-r border-line bg-surface p-4">
        <p className="truncate font-display font-bold">{shown}</p>
        <p className="mt-4 font-mono text-[10px] tracking-widest text-muted uppercase">Channels</p>
        {["general", "random"].map((c, i) => (
          <p key={c} className={i === 0 ? "mt-2 rounded-md bg-surface-2 px-2 py-1 text-sm" : "px-2 py-1 text-sm text-muted"}>
            <span className="text-accent"># </span>
            {c}
          </p>
        ))}
      </div>
      <div className="flex flex-1 flex-col justify-end gap-2 p-4">
        <div className="h-2.5 w-2/3 rounded-full bg-surface-2" />
        <div className="h-2.5 w-1/2 rounded-full bg-surface-2" />
        <div className="mt-2 rounded-xl border border-line px-3 py-2 text-xs text-muted">Message #general</div>
      </div>
    </div>
  );
}

function BrandPanel({ headline, body, showcase }: { headline: ReactNode; body: ReactNode; showcase: ReactNode }) {
  return (
    <div className="relative hidden flex-1 flex-col justify-between overflow-hidden border-r border-line bg-surface p-10 lg:flex">
      <Wordmark size={34} />
      <div className="max-w-lg space-y-6">
        <h2 className="font-display text-4xl leading-tight font-bold tracking-tight">{headline}</h2>
        <p className="text-muted">{body}</p>
        {showcase}
      </div>
      <p className="font-mono text-xs text-muted">Only sources you can see are ever recalled.</p>
    </div>
  );
}

const ONBOARDING_STEPS = ["Account", "AI key", "Workspace"];

/** "Step 2 of 3" with a bar that fills, for the sign up flow. */
function Stepper({ step }: { step: number }) {
  return (
    <div aria-label={`Step ${step} of ${ONBOARDING_STEPS.length}: ${ONBOARDING_STEPS[step - 1]}`}>
      <ol className="flex gap-2">
        {ONBOARDING_STEPS.map((label, i) => (
          <li key={label} className="flex-1">
            <span className="block h-1 overflow-hidden rounded-full bg-surface-2">
              <span
                className="block h-full rounded-full bg-accent transition-[width] duration-700 ease-out"
                style={{ width: i < step ? "100%" : "0%", transitionDelay: `${i * 120}ms` }}
              />
            </span>
            <span className={`mt-1.5 block font-mono text-[10px] tracking-wider uppercase ${i < step ? "text-ink" : "text-muted"}`}>
              {i + 1}. {label}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Why Recolly asks for a key, for the onboarding key step. */
function KeyFacts() {
  const facts: [string, string][] = [
    ["Your key answers your questions", "When you ask @agent, your key is used first. Anyone without a key falls back to the workspace key, if an admin added one."],
    ["Locked away", "Keys are encrypted on the server. Only the last 4 characters are ever shown, to you."],
    ["Free to start", "Groq and Gemini both have free tiers. Free tiers may let the provider use your chats for training."],
  ];
  return (
    <ol className="space-y-3">
      {facts.map(([title, body], i) => (
        <li key={title} className="msg-enter rounded-2xl border border-line bg-canvas/60 p-4" style={{ animationDelay: `${200 + i * 160}ms` }}>
          <span className="block font-display font-bold">{title}</span>
          <span className="block text-sm text-muted">{body}</span>
        </li>
      ))}
    </ol>
  );
}

type Showcase = "answer" | "how" | "key" | { workspace: string };

export function AuthCard({
  title,
  subtitle,
  children,
  step,
  showcase = "answer",
  wide,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
  step?: number;
  showcase?: Showcase;
  wide?: boolean;
}) {
  // Real sign-ins and keys must never be typed into the demo's pretend backend.
  useEffect(() => {
    if (isDemo()) leaveDemo(window.location.href);
  }, []);
  const panel =
    showcase === "key" ? (
      <BrandPanel
        headline={
          <>
            Bring your <span className="text-accent">own AI key.</span>
          </>
        }
        body="Recolly answers with a Gemini or Groq key that you own, so the platform itself stays free."
        showcase={<KeyFacts />}
      />
    ) : showcase === "how" ? (
      <BrandPanel
        headline={
          <>
            Set up in <span className="text-accent">three steps.</span>
          </>
        }
        body="Create your account, add a free AI key, and start a workspace for your team. It takes about two minutes."
        showcase={<HowItWorks />}
      />
    ) : typeof showcase === "object" ? (
      <BrandPanel
        headline={
          <>
            Make a home for <span className="text-accent">your team.</span>
          </>
        }
        body="A workspace holds your channels, connected repos and everything Recolly remembers. You'll invite people next."
        showcase={<WorkspacePreview name={showcase.workspace} />}
      />
    ) : (
      <BrandPanel
        headline={
          <>
            Your team&apos;s memory, <span className="text-accent">on call.</span>
          </>
        }
        body={
          <>
            Chat with your team, ask <span className="font-mono text-accent">@agent</span> anything about your code and decisions, and every answer
            shows where it came from.
          </>
        }
        showcase={<AnswerDemo />}
      />
    );
  return (
    <div className="flex min-h-full bg-canvas">
      {panel}
      <div className="relative flex flex-1 items-center justify-center p-4 py-10">
        <div className="absolute right-4 bottom-4">
          <ThemePickerButton />
        </div>
        <div className={`msg-enter w-full space-y-6 ${wide ? "max-w-md" : "max-w-sm"}`}>
          <Wordmark size={30} className="lg:hidden" />
          {step && <Stepper step={step} />}
          <div>
            <h1 className="font-display text-3xl font-bold tracking-tight">{title}</h1>
            {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
          </div>
          <div className="space-y-4 rounded-2xl border border-line bg-surface p-5">{children}</div>
        </div>
      </div>
    </div>
  );
}

function GithubButton() {
  return (
    <a
      href={api.githubSignInUrl()}
      className="flex h-10 w-full items-center justify-center gap-2 rounded-lg border border-line bg-surface-2 text-sm font-medium hover:border-accent"
    >
      <GithubMark /> Continue with GitHub
    </a>
  );
}

function Divider() {
  return (
    <div className="flex items-center gap-3 text-xs text-muted">
      <span className="h-px flex-1 bg-line" /> or <span className="h-px flex-1 bg-line" />
    </div>
  );
}

export function LoginView() {
  const router = useRouter();
  const next = useNextPath();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () => api.login({ email, password }),
    onSuccess: (user) => {
      qc.setQueryData(qk.me, user);
      router.replace(next ?? "/app");
    },
  });
  const err = login.error instanceof ApiRequestError ? login.error.message : login.error ? "Something went wrong." : null;
  return (
    <AuthCard title="Log in" subtitle="Welcome back to your team's memory.">
      <GithubButton />
      <Divider />
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          login.mutate();
        }}
      >
        {err && <Notice tone="danger">{err}</Notice>}
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Button type="submit" className="w-full justify-center" loading={login.isPending}>
          Log in
        </Button>
      </form>
      <p className="text-center text-sm text-muted">
        New here?{" "}
        <Link href={next ? `/signup?next=${encodeURIComponent(next)}` : "/signup"} className="font-medium text-accent hover:underline">
          Create an account
        </Link>
      </p>
    </AuthCard>
  );
}

export function SignupView() {
  const router = useRouter();
  const next = useNextPath();
  const qc = useQueryClient();
  const [form, setForm] = useState({ displayName: "", email: "", password: "" });
  const signup = useMutation({
    mutationFn: () => api.signup(form),
    onSuccess: (user) => {
      qc.setQueryData(qk.me, user);
      router.replace(next ?? pendingInvitePath() ?? "/settings/keys?onboarding=1");
    },
  });
  const err = signup.error instanceof ApiRequestError ? signup.error : null;
  const tooShort = form.password.length > 0 && form.password.length < 10;
  return (
    <AuthCard title="Create your account" subtitle="Then add an AI key and start a workspace." step={1} showcase="how">
      <GithubButton />
      <Divider />
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!tooShort) signup.mutate();
        }}
      >
        {err && !err.fields && <Notice tone="danger">{err.message}</Notice>}
        <Field label="Your name">
          <Input required autoComplete="name" value={form.displayName} onChange={(e) => setForm({ ...form, displayName: e.target.value })} />
        </Field>
        <Field label="Email" error={err?.fields?.email}>
          <Input type="email" required autoComplete="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} aria-invalid={!!err?.fields?.email} />
        </Field>
        <Field label="Password" error={tooShort ? "Use at least 10 characters" : undefined} hint="At least 10 characters">
          <Input type="password" required autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} aria-invalid={tooShort} />
        </Field>
        <Button type="submit" className="w-full justify-center" loading={signup.isPending}>
          Create account
        </Button>
      </form>
      <p className="text-center text-sm text-muted">
        Have an account?{" "}
        <Link href={next ? `/login?next=${encodeURIComponent(next)}` : "/login"} className="font-medium text-accent hover:underline">
          Log in
        </Link>
      </p>
    </AuthCard>
  );
}

export function NewWorkspaceView() {
  const fromOnboarding = useSearchParams().get("onboarding") === "1";
  const router = useRouter();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [inviteLink, setInviteLink] = useState("");
  const [badLink, setBadLink] = useState(false);
  const create = useMutation({
    mutationFn: () => api.createWorkspace(name.trim()),
    onSuccess: (ws) => {
      void qc.invalidateQueries({ queryKey: qk.workspaces });
      router.push(`/w/${ws.id}/settings/members?welcome=1`);
    },
  });
  return (
    <AuthCard
      title="Create a workspace"
      subtitle="A workspace holds your team's channels, repos and memory."
      step={fromOnboarding ? 3 : undefined}
      showcase={{ workspace: name }}
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        {create.error && <Notice tone="danger">{(create.error as Error).message}</Notice>}
        <Field label="Workspace name" hint="Usually your team or project name. You can change it later.">
          <Input autoFocus required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Acme team" />
        </Field>
        <Button type="submit" className="w-full justify-center" loading={create.isPending}>
          Create and invite people
        </Button>
      </form>
      <form
        className="space-y-2 border-t border-line pt-4"
        onSubmit={(e) => {
          e.preventDefault();
          const path = invitePathFrom(inviteLink);
          if (path) router.push(path);
          else setBadLink(true);
        }}
      >
        <Field label="Invited to a team?" error={badLink ? "That isn't an invite link. Ask your teammate to send it again." : undefined}>
          <Input
            value={inviteLink}
            onChange={(e) => {
              setInviteLink(e.target.value);
              setBadLink(false);
            }}
            placeholder="Paste your invite link"
            aria-invalid={badLink}
          />
        </Field>
        <Button type="submit" variant="secondary" className="w-full justify-center" disabled={!inviteLink.trim()}>
          Join with this link
        </Button>
      </form>
      <Link href="/app" className="block text-center text-sm text-muted hover:text-ink">
        Cancel
      </Link>
    </AuthCard>
  );
}

export function InviteView() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: me, isLoading } = useMe();
  useEffect(() => rememberInvite(token), [token]);
  const accept = useMutation({
    mutationFn: () => api.acceptInvite(token),
    onSettled: forgetInvite,
    onSuccess: (ws) => {
      void qc.invalidateQueries({ queryKey: qk.workspaces });
      router.replace(`/w/${ws.id}`);
    },
  });
  const here = `/invite/${token}`;
  return (
    <AuthCard title="You're invited" subtitle="Join your team's workspace on Recolly.">
      {accept.error && (
        <Notice tone="danger">
          {(accept.error as Error).message}{" "}
          <Link href="/app" className="font-medium underline">
            Open Recolly
          </Link>
        </Notice>
      )}
      <p className="text-sm text-muted">
        When you join, teammates can see what you post in shared channels. Your private agent chats stay private unless you share them.
      </p>
      {isLoading ? null : me ? (
        <Button className="w-full justify-center" loading={accept.isPending} onClick={() => accept.mutate()}>
          Accept invite as {me.displayName}
        </Button>
      ) : (
        <div className="space-y-2">
          <Link
            href={`/signup?next=${encodeURIComponent(here)}`}
            className="flex h-10 w-full items-center justify-center rounded-lg bg-accent text-sm font-medium text-accent-fg hover:opacity-90"
          >
            Create an account to join
          </Link>
          <Link
            href={`/login?next=${encodeURIComponent(here)}`}
            className="flex h-10 w-full items-center justify-center rounded-lg border border-line text-sm font-medium hover:border-accent"
          >
            I already have an account
          </Link>
        </div>
      )}
      <Link href="/app" onClick={forgetInvite} className="block text-center text-sm text-muted hover:text-ink">
        Not now
      </Link>
    </AuthCard>
  );
}
