"use client";

import { createContext, useContext, type ReactNode } from "react";
import type { Channel, Member, User } from "@/lib/contract";

/**
 * Mentions are stored as <@userId> and <#channelId> (see contract.ts).
 * The composer shows and accepts "@Name" and "#channel"; these helpers convert both ways.
 */
export interface MentionData {
  workspaceId: string;
  me: User | null;
  members: Member[];
  channels: Channel[];
}

const Ctx = createContext<MentionData>({ workspaceId: "", me: null, members: [], channels: [] });
export const MentionProvider = ({ value, children }: { value: MentionData; children: ReactNode }) => (
  <Ctx.Provider value={value}>{children}</Ctx.Provider>
);
export const useMentionData = () => useContext(Ctx);

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Composer text -> stored body: "@Tolu Ade" -> "<@u_tolu>", "#backend" -> "<#ch_backend>". */
export function encodeMentions(text: string, d: MentionData) {
  let out = text;
  const users = [...d.members.map((m) => m.user)].sort((a, b) => b.displayName.length - a.displayName.length);
  for (const u of users) {
    out = out.replace(new RegExp(`(^|[^\\w<])@${escapeRe(u.displayName)}(?![\\w])`, "g"), `$1<@${u.id}>`);
  }
  for (const c of d.channels) {
    out = out.replace(new RegExp(`(^|[^\\w<])#${escapeRe(c.name)}(?![\\w-])`, "g"), `$1<#${c.id}>`);
  }
  return out;
}

/** Stored body -> composer text, for editing a message. */
export function decodeMentions(body: string, d: MentionData) {
  return body
    .replace(/<@([\w-]+)>/g, (all, id: string) => {
      const u = d.members.find((m) => m.user.id === id)?.user;
      return u ? `@${u.displayName}` : all;
    })
    .replace(/<#([\w-]+)>/g, (all, id: string) => {
      const c = d.channels.find((x) => x.id === id);
      return c ? `#${c.name}` : all;
    });
}

/** Stored body -> markdown with special links that the renderer turns into chips. */
export function mentionsToMarkdown(body: string, d: MentionData) {
  return body
    .replace(/<@([\w-]+)>/g, (_, id: string) => {
      const u = d.members.find((m) => m.user.id === id)?.user;
      return `[@${u?.displayName ?? "unknown"}](#mention-user-${id})`;
    })
    .replace(/<#([\w-]+)>/g, (_, id: string) => {
      const c = d.channels.find((x) => x.id === id);
      return c ? `[#${c.name}](/w/${d.workspaceId}/c/${id})` : "#private-channel";
    })
    .replace(/(^|[^\w[])@agent\b/gi, "$1[@agent](#mention-agent)");
}
