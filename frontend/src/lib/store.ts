"use client";

import { create } from "zustand";
import type { AgentErrorReason, Citation, Id } from "@/lib/contract";
import { DEFAULT_THEME, THEME_KEY, type ThemeId } from "@/lib/themes";

/** What the right-hand context panel is showing. */
export type PanelState =
  | { kind: "citation"; citation: Citation }
  | { kind: "thread"; channelId: Id; rootId: Id }
  | { kind: "search"; query: string }
  | { kind: "explain"; messageId: Id; where: "channel" | "private" }
  | { kind: "catch-up"; of: "channel" | "repository"; id: Id; name: string }
  | null;


interface UiState {
  panel: PanelState;
  openPanel: (p: Exclude<PanelState, null>) => void;
  closePanel: () => void;

  /** The channel open in the main pane, so live messages there don't count as unread. */
  activeChannelId: Id | null;
  setActiveChannelId: (id: Id | null) => void;

  mobileNavOpen: boolean;
  setMobileNavOpen: (open: boolean) => void;

  theme: ThemeId;
  setTheme: (theme: ThemeId) => void;

  /** Who is typing where: channelId -> userId -> time it expires (ms). */
  typing: Record<Id, Record<Id, number>>;
  markTyping: (channelId: Id, userId: Id) => void;
  clearTyping: (channelId: Id, userId: Id) => void;

  /** Why the AI could not write up a decision, shown on the Decisions page. */
  decisionError: string | null;
  setDecisionError: (detail: string | null) => void;

  /** Agent errors from the socket, by message id, so the reply can show them. */
  agentErrors: Record<Id, { reason: AgentErrorReason; detail: string }>;
  setAgentError: (id: Id, e: { reason: AgentErrorReason; detail: string } | null) => void;
}

export const useUi = create<UiState>((set) => ({
  panel: null,
  openPanel: (panel) => set({ panel }),
  closePanel: () => set({ panel: null }),

  activeChannelId: null,
  setActiveChannelId: (activeChannelId) => set({ activeChannelId }),

  mobileNavOpen: false,
  setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),

  theme: DEFAULT_THEME,
  setTheme: (theme) => {
    if (typeof document !== "undefined") {
      document.documentElement.dataset.theme = theme;
      localStorage.setItem(THEME_KEY, theme);
    }
    set({ theme });
  },

  typing: {},
  markTyping: (channelId, userId) =>
    set((s) => ({ typing: { ...s.typing, [channelId]: { ...s.typing[channelId], [userId]: Date.now() + 6000 } } })),
  clearTyping: (channelId, userId) =>
    set((s) => {
      if (!s.typing[channelId]?.[userId]) return s;
      const ch = { ...s.typing[channelId] };
      delete ch[userId];
      return { typing: { ...s.typing, [channelId]: ch } };
    }),

  decisionError: null,
  setDecisionError: (decisionError) => set({ decisionError }),

  agentErrors: {},
  setAgentError: (id, e) =>
    set((s) => {
      const next = { ...s.agentErrors };
      if (e) next[id] = e;
      else delete next[id];
      return { agentErrors: next };
    }),
}));
