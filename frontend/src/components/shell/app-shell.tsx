"use client";

import { Menu, WifiOff } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { MentionProvider } from "@/lib/mentions";
import { useChannels, useMe, useMembers, useRealtimeStatus, useRealtimeSync } from "@/lib/queries";
import { useUi } from "@/lib/store";
import { cn } from "@/lib/utils";
import { LogoMark } from "@/components/ui/logo";
import { ContextPanel } from "./context-panel";
import { DemoBanner } from "./demo-banner";
import { Sidebar } from "./sidebar";
import { WorkspaceRail } from "./workspace-rail";

/** Redirects to /login when there is no session. */
export function useRequireAuth() {
  const { data: me, isLoading } = useMe();
  const router = useRouter();
  useEffect(() => {
    if (!isLoading && !me) router.replace("/login");
  }, [isLoading, me, router]);
  return { me, ready: !isLoading && !!me };
}

function ConnectionBanner() {
  const status = useRealtimeStatus();
  if (status !== "reconnecting") return null;
  return (
    <div role="status" className="flex items-center justify-center gap-2 bg-warn-soft px-3 py-1 text-xs text-warn">
      <WifiOff size={12} /> Reconnecting… new messages will appear when the connection is back.
    </div>
  );
}

/** Rail + sidebar + main + context panel. On small screens the nav is a drawer. */
export function AppShell({ children }: { children: ReactNode }) {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const { ready, me } = useRequireAuth();
  const { data: members } = useMembers(workspaceId);
  const { data: channels } = useChannels(workspaceId);
  const mobileNavOpen = useUi((s) => s.mobileNavOpen);
  const setMobileNavOpen = useUi((s) => s.setMobileNavOpen);
  const closePanel = useUi((s) => s.closePanel);
  useRealtimeSync();

  useEffect(() => {
    closePanel();
  }, [workspaceId, closePanel]);

  // Ctrl/Cmd + K opens memory search.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        useUi.getState().openPanel({ kind: "search", query: "" });
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  if (!ready) {
    return (
      <div className="flex h-full items-center justify-center">
        <LogoMark size={44} busy label="Loading Recolly" />
      </div>
    );
  }

  return (
    <MentionProvider value={{ workspaceId, me: me ?? null, members: members ?? [], channels: channels ?? [] }}>
    <div className="flex h-full flex-col">
      <DemoBanner />
      <ConnectionBanner />
      <div className="flex min-h-0 flex-1">
        {mobileNavOpen && (
          <button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/50 md:hidden" onClick={() => setMobileNavOpen(false)} />
        )}
        <div
          className={cn(
            "fixed inset-y-0 left-0 z-40 flex transition-transform md:static md:translate-x-0",
            mobileNavOpen ? "translate-x-0" : "-translate-x-full",
          )}
        >
          <WorkspaceRail activeId={workspaceId} />
          <Sidebar workspaceId={workspaceId} />
        </div>
        <main className="flex min-w-0 flex-1 flex-col bg-canvas">{children}</main>
        <ContextPanel workspaceId={workspaceId} />
      </div>
    </div>
    </MentionProvider>
  );
}

/** Header bar used at the top of every main-pane page. */
export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  const setMobileNavOpen = useUi((s) => s.setMobileNavOpen);
  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line px-4">
      <button className="text-muted hover:text-ink md:hidden" onClick={() => setMobileNavOpen(true)} aria-label="Open menu">
        <Menu size={18} />
      </button>
      <div className="min-w-0 flex-1">
        <h1 className="truncate font-display text-[17px] font-bold tracking-tight">{title}</h1>
        {subtitle && <p className="truncate text-xs text-muted">{subtitle}</p>}
      </div>
      {actions}
    </header>
  );
}
