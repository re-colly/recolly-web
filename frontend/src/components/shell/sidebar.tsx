"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Compass, FolderGit2, Gavel, Hash, KeyRound, Lock, MessageCircle, Plus, Search, Settings, Users, Waypoints } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { qk, useChannels, useConversations, useDecisions, useRepos, useWorkspace } from "@/lib/queries";
import { useUi } from "@/lib/store";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { BrowseChannelsDialog } from "./browse-channels-dialog";
import { CreateChannelDialog } from "./create-channel-dialog";

function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <div className="mt-4">
      <div className="flex items-center justify-between px-3 pb-1">
        <h3 className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.12em] text-muted">{title}</h3>
        {action}
      </div>
      <ul className="space-y-0.5">{children}</ul>
    </div>
  );
}

function Item({ href, active, icon, children, trailing }: { href: string; active: boolean; icon: ReactNode; children: ReactNode; trailing?: ReactNode }) {
  const close = useUi((s) => s.setMobileNavOpen);
  return (
    <li>
      <Link
        href={href}
        onClick={() => close(false)}
        aria-current={active ? "page" : undefined}
        className={cn(
          "relative mx-2 flex items-center gap-2 rounded-md px-2 py-1.5 text-sm transition-colors",
          "before:absolute before:top-1.5 before:bottom-1.5 before:-left-2 before:w-[3px] before:rounded-r before:bg-accent before:transition-transform before:duration-200",
          active ? "bg-surface-2 font-medium text-ink before:scale-y-100 [&>span:first-child]:text-accent" : "text-muted before:scale-y-0 hover:bg-surface-2 hover:text-ink",
        )}
      >
        <span className="shrink-0 opacity-80">{icon}</span>
        <span className="truncate">{children}</span>
        {trailing && <span className="ml-auto">{trailing}</span>}
      </Link>
    </li>
  );
}

export function Sidebar({ workspaceId }: { workspaceId: string }) {
  const pathname = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: ws } = useWorkspace(workspaceId);
  const { data: channels } = useChannels(workspaceId);
  const { data: convs } = useConversations(workspaceId);
  const { data: repos } = useRepos(workspaceId);
  const { data: decisions } = useDecisions(workspaceId);
  const toConfirm = decisions?.filter((d) => d.status === "proposed").length ?? 0;
  const openPanel = useUi((s) => s.openPanel);
  const [creating, setCreating] = useState(false);
  const [browsing, setBrowsing] = useState(false);
  const base = `/w/${workspaceId}`;
  const isAdmin = ws?.myRole === "owner" || ws?.myRole === "admin";

  const newChat = useMutation({
    mutationFn: () => api.createPrivateConversation(workspaceId),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: qk.conversations(workspaceId) });
      router.push(`${base}/p/${c.id}`);
    },
  });

  return (
    <aside aria-label="Workspace navigation" className="flex w-64 shrink-0 flex-col border-r border-line bg-surface">
      <div className="flex h-14 items-center border-b border-line px-4">
        <h2 className="truncate font-display text-[17px] font-bold tracking-tight">{ws?.name ?? " "}</h2>
      </div>
      <div className="px-3 pt-3">
        <button
          onClick={() => openPanel({ kind: "search", query: "" })}
          className="flex w-full items-center gap-2 rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-muted transition-colors hover:border-accent hover:text-ink"
        >
          <Search size={14} className="shrink-0" /> <span className="truncate">Search memory</span>
          <kbd className="ml-auto shrink-0 whitespace-nowrap font-mono text-[10px] text-muted">Ctrl K</kbd>
        </button>
      </div>

      <div className="flex-1 overflow-y-auto pb-4">
        <Section title="Team memory">
          <Item
            href={`${base}/decisions`}
            active={pathname === `${base}/decisions`}
            icon={<Gavel size={14} />}
            trailing={toConfirm > 0 && <span className="rounded-full bg-warn-soft px-1.5 text-[10px] font-bold text-warn" title="Waiting for someone to confirm">{toConfirm}</span>}
          >
            Decisions
          </Item>
          <Item href={`${base}/map`} active={pathname === `${base}/map`} icon={<Waypoints size={14} />}>
            Memory map
          </Item>
        </Section>
        <Section
          title="Channels"
          action={
            <Button variant="ghost" size="icon" className="h-6 w-6" onClick={() => setCreating(true)} aria-label="Create channel">
              <Plus size={14} />
            </Button>
          }
        >
          {channels
            ?.filter((c) => !c.archivedAt && c.isMember)
            .map((c) => (
              <Item
                key={c.id}
                href={`${base}/c/${c.id}`}
                active={pathname === `${base}/c/${c.id}`}
                icon={c.visibility === "restricted" ? <Lock size={14} /> : <Hash size={14} />}
                trailing={
                  c.unreadCount > 0 ? (
                    <span key={c.unreadCount} className="msg-enter inline-block rounded-full bg-accent px-1.5 text-[10px] font-bold text-accent-fg">{c.unreadCount}</span>
                  ) : undefined
                }
              >
                {c.name}
              </Item>
            ))}
          <li>
            <button onClick={() => setBrowsing(true)} className="mx-2 flex w-[calc(100%-16px)] items-center gap-2 rounded-md px-2 py-1.5 text-sm text-muted hover:bg-surface-2 hover:text-ink">
              <Compass size={14} /> Browse channels
            </button>
          </li>
        </Section>

        <Section
          title="Private agent chats"
          action={
            <Button variant="ghost" size="icon" className="h-6 w-6" onClick={() => newChat.mutate()} aria-label="New private chat">
              <Plus size={14} />
            </Button>
          }
        >
          {convs?.length === 0 && <li className="px-5 py-1 text-xs text-muted">Only you can see these.</li>}
          {convs?.map((c) => (
            <Item key={c.id} href={`${base}/p/${c.id}`} active={pathname === `${base}/p/${c.id}`} icon={<MessageCircle size={14} />}>
              {c.title}
            </Item>
          ))}
        </Section>

        <Section title="Repositories">
          {repos?.length === 0 && (
            <li className="px-5 py-1 text-xs text-muted">{isAdmin ? "Connect GitHub in settings." : "No repos connected yet."}</li>
          )}
          {repos?.map((r) => (
            <Item
              key={r.id}
              href={`${base}/settings/repos`}
              active={false}
              icon={<FolderGit2 size={14} />}
              trailing={
                r.status === "ready" ? (
                  <span aria-label="Indexed" className="block h-1.5 w-1.5 rounded-full bg-accent" />
                ) : r.status === "failed" ? (
                  <span className="font-mono text-[10px] text-danger">failed</span>
                ) : (
                  <span className="shimmer font-mono text-[10px]">{r.status}</span>
                )
              }
            >
              {r.fullName}
            </Item>
          ))}
        </Section>

        <Section title="Settings">
          <Item href={`${base}/settings/members`} active={pathname.startsWith(`${base}/settings/members`)} icon={<Users size={14} />}>
            Members
          </Item>
          {isAdmin && (
            <Item href={`${base}/settings/repos`} active={pathname.startsWith(`${base}/settings/repos`)} icon={<FolderGit2 size={14} />}>
              GitHub
            </Item>
          )}
          {isAdmin && (
            <Item href={`${base}/settings/general`} active={pathname.startsWith(`${base}/settings/general`)} icon={<Settings size={14} />}>
              Workspace
            </Item>
          )}
          {isAdmin && (
            <Item href={`${base}/settings/usage`} active={pathname.startsWith(`${base}/settings/usage`)} icon={<BarChart3 size={14} />}>
              Usage
            </Item>
          )}
          <Item href={`${base}/settings/keys`} active={pathname.startsWith(`${base}/settings/keys`)} icon={<KeyRound size={14} />}>
            AI keys
          </Item>
        </Section>
      </div>
      <CreateChannelDialog workspaceId={workspaceId} open={creating} onClose={() => setCreating(false)} />
      <BrowseChannelsDialog workspaceId={workspaceId} open={browsing} onClose={() => setBrowsing(false)} />
    </aside>
  );
}
