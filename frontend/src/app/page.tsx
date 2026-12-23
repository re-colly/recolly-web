import type { Metadata } from "next";
import Link from "next/link";
import { CircleQuestionMark, EyeOff, FolderGit2, Gavel, GitBranch, History, KeyRound, Lock, MessagesSquare, Mic, Quote, Search, ShieldCheck, Sparkles, Waypoints } from "lucide-react";
import { CtaLink, DemoButton, HeroCtas, LandingNav, Reveal, ThemeShowcase } from "@/components/landing/landing-client";
import { ProductPreview } from "@/components/landing/product-preview";
import { DrawBox } from "@/components/landing/draw-box";
import { LogoMark, Wordmark } from "@/components/ui/logo";

export const metadata: Metadata = {
  title: "Recolly · Your team's memory, on call",
  description:
    "A workspace with a shared AI agent that remembers your decisions and reads your GitHub repos, and shows the source for every answer.",
};

const FEATURES = [
  {
    icon: MessagesSquare,
    title: "Team chat that feels familiar",
    body: "Channels, threads, @mentions, reactions and a right-click menu. Public and restricted channels.",
  },
  {
    icon: Sparkles,
    title: "Ask @agent in any channel",
    body: "Mention @agent and Recolly answers in the conversation, streaming as it writes, with a memory trail of its sources.",
  },
  {
    icon: Quote,
    title: "Every answer shows its sources",
    body: "Messages, files, pull requests and commits are cited inline. Click one to read the source beside the chat.",
  },
  {
    icon: GitBranch,
    title: "Reads your GitHub, read only",
    body: "Connect repositories and Recolly indexes code, PRs and issues. It never writes to your repos.",
  },
  {
    icon: EyeOff,
    title: "Private chats, shared on purpose",
    body: "Think out loud with Recolly alone, then share the useful part. Secrets are redacted before anyone sees it.",
  },
  {
    icon: Search,
    title: "Search everything you can see",
    body: "One search box across the channels and shared chats you can see, with Ctrl K from anywhere in the app.",
  },
  {
    icon: Gavel,
    title: "Speaks up when it was already decided",
    body: "Save a chat as a decision. If a later message goes against it, Recolly points to where your team agreed.",
  },
  {
    icon: CircleQuestionMark,
    title: "Why did it say that?",
    body: "Open any new answer to see what Recolly found, what it used, and what it was allowed to look at.",
  },
  {
    icon: History,
    title: "Catch me up",
    body: "New to a channel or back from a break? Get a short summary with links to the messages behind it.",
  },
  {
    icon: Waypoints,
    title: "A map of your team's memory",
    body: "See how people, channels, decisions and code connect, and follow any link back to its source.",
  },
  {
    icon: Mic,
    title: "Say it instead",
    body: "Record a voice note and Recolly writes it out. Check the words, send it, and it's searchable like any message.",
  },
  {
    icon: Lock,
    title: "People have the last word",
    body: "The AI can suggest a decision, but it only counts once someone on your team confirms it.",
  },
];

const STEPS = [
  { n: "01", title: "Create a workspace", body: "Sign up, name your workspace and invite your team with a link." },
  { n: "02", title: "Add an AI key", body: "Paste a Gemini or Groq key. Admins can add a workspace key for everyone else." },
  { n: "03", title: "Connect GitHub", body: "Pick the repositories Recolly should read. Indexing runs in the background." },
  { n: "04", title: "Ask @agent", body: "Ask why something was built a certain way, and get an answer with sources." },
];

const TRUST = [
  { icon: Lock, title: "Only what you can see", body: "Recolly never recalls a restricted channel or a private chat you don't have access to." },
  { icon: KeyRound, title: "Your keys stay yours", body: "Keys are encrypted on the server. Only the last 4 characters are ever shown." },
  { icon: FolderGit2, title: "Read-only GitHub", body: "Repository access is read only. Recolly can't push, merge or comment." },
  { icon: ShieldCheck, title: "Redaction before sharing", body: "Anything that looks like a secret is removed before a private chat is shared." },
];

function SectionHead({ kicker, title, body }: { kicker: string; title: React.ReactNode; body?: string }) {
  return (
    <Reveal className="mx-auto max-w-2xl text-center">
      <p className="font-mono text-xs tracking-[0.2em] text-accent uppercase">{kicker}</p>
      <h2 className="mt-3 font-display text-3xl font-bold tracking-tight sm:text-4xl">{title}</h2>
      {body && <p className="mt-4 text-muted">{body}</p>}
    </Reveal>
  );
}

export default function LandingPage() {
  return (
    <div className="min-h-full overflow-x-clip">
      <LandingNav />

      <main>
        {/* Hero */}
        <section className="relative mx-auto grid max-w-6xl items-center gap-14 px-5 pt-14 pb-24 lg:grid-cols-[1fr_1.15fr] lg:pt-24">
          <div className="msg-enter space-y-7">
            <p className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 font-mono text-xs text-muted">
              <span className="pulse-ring h-1.5 w-1.5 rounded-full bg-accent" /> Team chat + an AI that remembers
            </p>
            <h1 className="font-display text-5xl leading-[1.05] font-bold tracking-tight sm:text-6xl">
              Your team&apos;s memory, <span className="whitespace-nowrap text-accent">on call.</span>
            </h1>
            <p className="max-w-lg text-lg text-muted">
              Recolly is a workspace with a shared AI agent. It remembers what your team decided, reads your GitHub repos, and shows you
              exactly where every answer came from.
            </p>
            <HeroCtas />
            <p className="font-mono text-xs text-muted">The demo needs no account or AI key. For your own team, bring a Gemini or Groq key.</p>
          </div>
          <div className="msg-enter" style={{ animationDelay: "150ms" }}>
            <ProductPreview />
          </div>
        </section>

        {/* Features */}
        <section id="features" className="scroll-mt-20 border-t border-line bg-surface/50 py-24">
          <div className="mx-auto max-w-6xl px-5">
            <SectionHead
              kicker="Features"
              title={
                <>
                  Chat, then <span className="text-accent">recall.</span>
                </>
              }
              body="Everything your team says and ships becomes something you can ask about later, with proof."
            />
            <div className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((f, i) => (
                <DrawBox key={f.title} delay={(i % 3) * 220} className="h-full">
                  <div className="group h-full rounded-2xl border border-line bg-canvas p-6 transition-all duration-300 hover:-translate-y-1 hover:border-accent/60">
                    <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-accent-soft text-accent transition-transform duration-300 group-hover:scale-110 group-hover:rotate-[-6deg]">
                      <f.icon size={18} />
                    </span>
                    <h3 className="mt-4 font-display text-lg font-bold">{f.title}</h3>
                    <p className="mt-1.5 text-sm text-muted">{f.body}</p>
                  </div>
                </DrawBox>
              ))}
            </div>
          </div>
        </section>

        {/* How it works */}
        <section id="how" className="scroll-mt-20 py-24">
          <div className="mx-auto max-w-6xl px-5">
            <SectionHead kicker="How it works" title="Up and running in four steps" />
            <ol className="relative mt-14 grid gap-6 md:grid-cols-4">
              <span aria-hidden className="absolute top-6 right-[12%] left-[12%] hidden h-px border-t border-dashed border-accent/50 md:block" />
              {STEPS.map((s, i) => (
                <li key={s.n}>
                  <Reveal delay={i * 120} className="relative text-center md:text-left">
                    <DrawBox delay={i * 250} className="mx-auto h-12 w-12 md:mx-0">
                      <span className="relative flex h-12 w-12 items-center justify-center rounded-2xl border border-accent bg-canvas font-mono text-sm font-bold text-accent">
                        {s.n}
                      </span>
                    </DrawBox>
                    <h3 className="mt-4 font-display text-lg font-bold">{s.title}</h3>
                    <p className="mt-1 text-sm text-muted">{s.body}</p>
                  </Reveal>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Themes */}
        <section id="themes" className="scroll-mt-20 border-t border-line bg-surface/50 py-24">
          <div className="mx-auto max-w-6xl px-5">
            <SectionHead
              kicker="Make it yours"
              title="Three looks, one app"
              body="Pick the one your team likes. Click a card to switch this whole page, then keep it in the app."
            />
            <Reveal className="mt-14">
              <ThemeShowcase />
            </Reveal>
          </div>
        </section>

        {/* Trust */}
        <section id="trust" className="scroll-mt-20 py-24">
          <div className="mx-auto grid max-w-6xl items-start gap-12 px-5 lg:grid-cols-[1fr_1.4fr]">
            <Reveal>
              <p className="font-mono text-xs tracking-[0.2em] text-accent uppercase">Privacy</p>
              <h2 className="mt-3 font-display text-3xl font-bold tracking-tight sm:text-4xl">Memory with manners</h2>
              <p className="mt-4 text-muted">
                A shared AI is only useful if people trust it. Recolly follows the same permissions your team already has, and tells you
                which key paid for every answer.
              </p>
            </Reveal>
            <div className="grid gap-4 sm:grid-cols-2">
              {TRUST.map((t, i) => (
                <DrawBox key={t.title} delay={i * 220} className="h-full">
                  <div className="h-full rounded-2xl border border-line p-5">
                    <t.icon size={18} className="text-accent" />
                    <h3 className="mt-3 font-display font-bold">{t.title}</h3>
                    <p className="mt-1 text-sm text-muted">{t.body}</p>
                  </div>
                </DrawBox>
              ))}
            </div>
          </div>
        </section>

        {/* Final CTA */}
        <section className="px-5 pb-24">
          <DrawBox className="mx-auto max-w-6xl">
            <div className="agent-card relative overflow-hidden px-6 py-14 text-center sm:px-12">
              <div aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(50%_80%_at_50%_0%,var(--accent-soft),transparent)]" />
              <LogoMark size={56} className="float relative mx-auto block" />
              <h2 className="relative mt-6 font-display text-3xl font-bold tracking-tight sm:text-4xl">Stop asking &ldquo;why did we do this?&rdquo;</h2>
              <p className="relative mx-auto mt-3 max-w-xl text-muted">Ask Recolly instead, and get the answer with the message, PR or file it came from.</p>
              <div className="relative mt-8 flex flex-wrap justify-center gap-3">
                <CtaLink href="/signup" big>
                  Start your workspace
                </CtaLink>
                <DemoButton />
              </div>
            </div>
          </DrawBox>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-5 py-8 text-sm text-muted">
          <Wordmark size={24} />
          <span className="font-mono text-xs">Your team&apos;s memory, on call.</span>
          <span className="ml-auto flex gap-5">
            <Link href="/login" className="hover:text-ink">Log in</Link>
            <Link href="/signup" className="hover:text-ink">Sign up</Link>
          </span>
        </div>
      </footer>
    </div>
  );
}
