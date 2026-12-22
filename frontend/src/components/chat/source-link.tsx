"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useUi } from "@/lib/store";

export const messageUrl = (workspaceId: string, channelId: string, messageId?: string | null) =>
  `/w/${workspaceId}/c/${channelId}${messageId ? `?thread=${messageId}` : ""}`;

/** Link to something in the app. Links to a message also open it when you're already on that page. */
export function SourceLink({ href, className, children }: { href: string; className?: string; children: ReactNode }) {
  const openPanel = useUi((s) => s.openPanel);
  const message = /\/c\/([\w-]+)\?thread=([\w-]+)$/.exec(href);
  return (
    <Link
      href={href}
      onClick={() => message && openPanel({ kind: "thread", channelId: message[1]!, rootId: message[2]! })}
      className={className}
    >
      {children}
    </Link>
  );
}
