import { FileCode2, GitPullRequest, Hash, Lock, MessageSquare } from "lucide-react";
import { LogoMark } from "@/components/ui/logo";

/** Initials avatar that follows the theme's avatar shape. */
function Av({ name, hue }: { name: string; hue: number }) {
  return (
    <span
      aria-hidden
      className="inline-flex h-8 w-8 shrink-0 items-center justify-center text-xs font-semibold text-white"
      style={{ background: `hsl(${hue} 45% 42%)`, borderRadius: "var(--r-avatar)" }}
    >
      {name}
    </span>
  );
}

const d = (ms: number) => ({ animationDelay: `${ms}ms` });

/**
 * A non-interactive picture of the app, drawn with the real theme tokens, that
 * plays one short story on load: a question, Recolly recalling, then an answer
 * with its memory trail. Pure CSS animation, so it renders on the server.
 */
export function ProductPreview() {
  return (
    <div role="img" aria-label="Recolly app: a teammate asks @agent why the team picked Redis, and Recolly answers with three sources" className="relative">
      <div aria-hidden className="pointer-events-none absolute -inset-6 -z-10 rounded-full bg-accent/10 blur-3xl" />
      <div className="overflow-hidden rounded-2xl border border-line bg-canvas shadow-2xl">
        {/* window bar */}
        <div className="flex items-center gap-1.5 border-b border-line bg-surface px-4 py-2.5">
          <span className="h-2.5 w-2.5 rounded-full bg-line" />
          <span className="h-2.5 w-2.5 rounded-full bg-line" />
          <span className="h-2.5 w-2.5 rounded-full bg-line" />
          <span className="ml-3 font-mono text-[11px] text-muted">recolly.app/acme/backend</span>
        </div>
        <div className="flex h-[500px]">
          {/* sidebar */}
          <div className="hidden w-48 shrink-0 flex-col gap-1 border-r border-line bg-surface p-3 text-sm sm:flex">
            <p className="mb-2 font-display font-bold">Acme team</p>
            <p className="font-mono text-[10px] tracking-widest text-muted uppercase">Channels</p>
            <p className="flex items-center gap-1.5 px-1.5 py-1 text-muted">
              <Hash size={13} /> general
              <span className="ml-auto rounded-full bg-accent px-1.5 text-[10px] font-bold text-accent-fg">3</span>
            </p>
            <p className="flex items-center gap-1.5 rounded-md bg-surface-2 px-1.5 py-1 font-medium">
              <Hash size={13} className="text-accent" /> backend
            </p>
            <p className="flex items-center gap-1.5 px-1.5 py-1 text-muted">
              <Lock size={13} /> design
            </p>
            <p className="mt-3 font-mono text-[10px] tracking-widest text-muted uppercase">Repositories</p>
            <p className="flex items-center justify-between px-1.5 py-1 font-mono text-xs text-muted">
              acme/api <span className="h-1.5 w-1.5 rounded-full bg-accent" />
            </p>
            <p className="flex items-center justify-between px-1.5 py-1 font-mono text-xs text-muted">
              acme/web <span className="shimmer text-[10px]">indexing</span>
            </p>
          </div>
          {/* messages */}
          <div className="flex min-w-0 flex-1 flex-col">
            <div className="flex items-center gap-1.5 border-b border-line px-4 py-3 font-display font-bold">
              <Hash size={15} className="text-accent" /> backend
            </div>
            <div className="flex flex-1 flex-col justify-end gap-3 overflow-hidden p-4 text-sm">
              <div className="flex gap-3">
                <Av name="TA" hue={20} />
                <div>
                  <p className="font-display font-semibold">
                    Tolu Ade <span className="font-sans text-xs font-normal text-muted">Dec 5</span>
                  </p>
                  <p>
                    Redis pub/sub. LISTEN/NOTIFY gets awkward with pooled connections. Decision: <b>Redis</b>.
                  </p>
                </div>
              </div>
              <div className="msg-enter flex gap-3" style={d(600)}>
                <Av name="IN" hue={200} />
                <div>
                  <p className="font-display font-semibold">
                    Ifeoma Nwosu <span className="font-sans text-xs font-normal text-muted">now</span>
                  </p>
                  <p>
                    <span className="rounded bg-accent-soft px-0.5 font-medium text-accent">@agent</span> why did we pick Redis for real time?
                  </p>
                </div>
              </div>
              <div className="agent-card agent-enter p-4" style={d(1400)}>
                <div className="mb-2 flex items-center gap-2.5">
                  <LogoMark size={24} />
                  <span className="font-display font-bold">Recolly</span>
                  <span className="relative font-mono text-[11px] text-muted">
                    <span className="landing-swap-out shimmer absolute left-0 whitespace-nowrap" style={d(1400)}>
                      recalling team memory…
                    </span>
                    <span className="landing-swap-in whitespace-nowrap" style={d(3000)}>
                      recalled 3 sources
                    </span>
                  </span>
                </div>
                <ol className="mb-2 flex flex-wrap items-center gap-1.5">
                  {[
                    { icon: MessageSquare, t: "#backend · Dec 5" },
                    { icon: GitPullRequest, t: "PR #18" },
                    { icon: FileCode2, t: "publish.ts L1–12" },
                  ].map((s, i) => (
                    <li key={s.t} className="msg-enter" style={d(3000 + i * 180)}>
                      <span className="trail-chip inline-flex items-center gap-1.5 rounded-full border border-line bg-canvas px-2.5 py-1 font-mono text-[11px]">
                        <s.icon size={12} className="opacity-70" /> {s.t}
                      </span>
                    </li>
                  ))}
                </ol>
                <p className="landing-type text-[15px] leading-relaxed" style={d(3400)}>
                  The team chose <b>Redis pub/sub</b> because the API runs on several instances and LISTEN/NOTIFY is awkward with pooled
                  connections. It shipped in PR #18.
                </p>
              </div>
              <p className="msg-enter flex items-center gap-1.5 text-xs" style={d(5200)}>
                <span className="shimmer font-medium">Sam Kim is typing…</span>
              </p>
            </div>
            <div className="px-4 pb-4">
              <div className="rounded-2xl border border-line bg-surface px-3.5 py-2.5 text-sm text-muted">Message #backend</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
