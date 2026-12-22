"use client";

import { LogOut, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, realtime } from "@/lib/api";
import { isDemo, leaveDemo } from "@/lib/api/demo";
import { useMe, useWorkspaces } from "@/lib/queries";
import { cn, initials } from "@/lib/utils";
import { Avatar } from "@/components/ui/avatar";
import { LogoMark } from "@/components/ui/logo";
import { ThemePickerButton } from "@/components/theme-picker";

export function WorkspaceRail({ activeId }: { activeId: string }) {
  const { data: workspaces } = useWorkspaces();
  const { data: me } = useMe();
  const router = useRouter();
  const qc = useQueryClient();

  return (
    <nav aria-label="Workspaces" className="flex w-[72px] shrink-0 flex-col items-center gap-2.5 border-r border-line bg-canvas py-3">
      <Link href="/app" aria-label="Recolly home" title="Recolly">
        <LogoMark size={40} />
      </Link>
      <span aria-hidden className="my-1 h-px w-7 bg-line" />
      {workspaces?.map((w) => (
        <Link
          key={w.id}
          href={`/w/${w.id}`}
          title={w.name}
          aria-current={w.id === activeId ? "page" : undefined}
          className={cn(
            "relative flex h-11 w-11 items-center justify-center font-display text-sm font-semibold transition-all duration-200",
            w.id === activeId
              ? "rounded-xl bg-surface-2 text-ink ring-2 ring-accent"
              : "rounded-[calc(var(--r-xl)*1.6)] bg-surface text-muted hover:rounded-xl hover:bg-surface-2 hover:text-ink",
          )}
        >
          {initials(w.name)}
        </Link>
      ))}
      <Link
        href="/new"
        title="Create a workspace"
        aria-label="Create a workspace"
        className="flex h-11 w-11 items-center justify-center rounded-xl border border-dashed border-line text-muted hover:border-accent hover:text-accent"
      >
        <Plus size={18} />
      </Link>

      <div className="mt-auto flex flex-col items-center gap-2">
        <ThemePickerButton />
        <button
          onClick={async () => {
            if (isDemo()) return leaveDemo();
            await api.logout();
            realtime.disconnect();
            qc.clear();
            router.replace("/login");
          }}
          aria-label="Log out"
          title="Log out"
          className="flex h-9 w-9 items-center justify-center rounded-lg text-muted hover:bg-surface-2 hover:text-ink"
        >
          <LogOut size={16} />
        </button>
        <Link href="/settings/account" title={me?.displayName ?? "Account"} aria-label="Your account">
          <span className="relative block">
            <Avatar name={me?.displayName ?? "?"} size={36} />
            <span aria-hidden className="absolute -right-0.5 -bottom-0.5 h-2.5 w-2.5 rounded-full border-2 border-canvas bg-accent" />
          </span>
        </Link>
      </div>
    </nav>
  );
}
