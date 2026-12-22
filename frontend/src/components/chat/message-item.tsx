"use client";

import { AlertTriangle, CircleQuestionMark, Copy, Gavel, Link2, MessageSquareReply, Pencil, RotateCw, SmilePlus, ThumbsDown, ThumbsUp, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { AgentErrorReason, Citation, DecisionAlert, KeyUsed, MessageStatus, Reaction } from "@/lib/contract";
import { decodeMentions, useMentionData } from "@/lib/mentions";
import { useUi } from "@/lib/store";
import { cn, formatTime } from "@/lib/utils";
import { AgentAvatar, Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Composer } from "./composer";
import { Markdown } from "./markdown";
import { AgentTrail } from "./agent-trail";
import { DecisionAlertNote } from "./decision-alert";

export interface MessageView {
  id: string;
  authorName: string;
  isAgent: boolean;
  body: string;
  status: MessageStatus;
  citations: Citation[];
  createdAt: string;
  replyCount?: number;
  editedAt?: string | null;
  reactions?: Reaction[];
  isMine?: boolean;
  keyUsed?: KeyUsed | null;
  myFeedback?: "up" | "down" | null;
  alert?: DecisionAlert | null;
  where: "channel" | "private";
}

const providerLabel = { gemini: "Gemini", groq: "Groq" } as const;
function keyUsedText(k: KeyUsed, myName?: string) {
  if (k.owner === "workspace") return `Answered with the workspace ${providerLabel[k.provider]} key`;
  const who = k.userName && k.userName === myName ? "your" : `${k.userName ?? "the asker"}'s`;
  return `Answered with ${who} ${providerLabel[k.provider]} key`;
}

const QUICK_EMOJI = ["👍", "❤️", "😂", "🎉", "👀", "✅", "🙏", "🔥"];

const errorText: Record<AgentErrorReason, string> = {
  no_key: "No API key is set up for you or this workspace.",
  key_invalid: "The API key was rejected by the provider.",
  rate_limited: "The provider's rate limit was reached.",
  key_unreadable: "The server can't open the saved AI key.",
  model_unavailable: "The server's AI model is no longer offered by the provider.",
  too_large: "The question and its sources were too long for this key.",
  provider_down: "The AI provider couldn't be reached.",
  provider_error: "The AI provider returned an error.",
};

export function MessageItem({
  m,
  compact,
  onReply,
  onRetry,
  onReact,
  onEdit,
  onDelete,
  onRate,
  onSaveDecision,
  showActions = true,
}: {
  m: MessageView;
  compact?: boolean;
  onReply?: () => void;
  onRetry?: () => void;
  onReact?: (emoji: string, mine: boolean) => void;
  onEdit?: (body: string) => Promise<unknown>;
  onDelete?: () => Promise<unknown>;
  onRate?: (rating: "up" | "down" | null) => void;
  onSaveDecision?: () => void;
  showActions?: boolean;
}) {
  const agentError = useUi((s) => s.agentErrors[m.id]);
  const openPanel = useUi((s) => s.openPanel);
  const mentionData = useMentionData();
  const myId = mentionData.me?.id;
  const [editing, setEditing] = useState(false);
  const [picker, setPicker] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const pickerRef = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    const onDown = (e: MouseEvent) => !menuRef.current?.contains(e.target as Node) && close();
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    window.addEventListener("scroll", close, true);
    requestAnimationFrame(() => menuRef.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus());
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("scroll", close, true);
    };
  }, [menu]);
  const openMenuAt = (x: number, y: number) =>
    setMenu({ x: Math.min(x, window.innerWidth - 230), y: Math.min(y, window.innerHeight - 300) });
  const myReaction = myId ? m.reactions?.find((r) => r.userIds.includes(myId))?.emoji : undefined;
  // Close the emoji picker on Escape or a click outside it.
  useEffect(() => {
    if (!picker) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setPicker(false);
    const onDown = (e: MouseEvent) => !pickerRef.current?.contains(e.target as Node) && setPicker(false);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [picker]);
  const canEdit = m.isMine && onEdit;
  const canDelete = m.isMine && onDelete;

  return (
    <div
      tabIndex={0}
      aria-label={`${m.isAgent ? "Recolly" : m.authorName}: ${m.body.slice(0, 80)}`}
      onContextMenu={(e) => {
        if (editing) return;
        e.preventDefault();
        openMenuAt(e.clientX, e.clientY);
      }}
      onKeyDown={(e) => {
        if (e.target !== e.currentTarget) return;
        if (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) {
          e.preventDefault();
          const r = e.currentTarget.getBoundingClientRect();
          openMenuAt(r.left + 60, r.top + 24);
        }
      }}
      className={cn(
        "group relative flex gap-3 outline-none focus-visible:ring-2 focus-visible:ring-accent/60",
        m.isAgent ? "agent-card agent-enter mx-3 my-2 p-4" : "msg-enter px-4 py-1.5 hover:bg-surface/60",
        compact && !m.isAgent && "py-0.5",
      )}
    >
      {!m.isAgent && <div className="w-9 pt-0.5">{!compact && <Avatar name={m.authorName} size={36} />}</div>}
      <div className="min-w-0 flex-1">
        {m.isAgent ? (
          <div className="mb-2 flex items-center gap-2.5">
            <AgentAvatar size={28} busy={m.status === "streaming"} />
            <span className="font-display text-[15px] font-bold">Recolly</span>
            {m.status === "streaming" ? (
              <span className="shimmer font-mono text-[11px] font-medium">recalling team memory…</span>
            ) : (
              <span className="font-mono text-[11px] text-muted">
                {m.citations.length > 0 ? `recalled ${m.citations.length} source${m.citations.length === 1 ? "" : "s"}` : "no team sources"}
                {" · "}
                <time dateTime={m.createdAt}>{formatTime(m.createdAt)}</time>
              </span>
            )}
          </div>
        ) : (
          !compact && (
            <div className="flex items-baseline gap-2">
              <span className="font-display text-sm font-semibold">{m.authorName}</span>
              <time className="text-xs text-muted" dateTime={m.createdAt}>
                {formatTime(m.createdAt)}
              </time>
            </div>
          )
        )}

        {editing && onEdit ? (
          <div className="-mx-4">
            <Composer
              placeholder="Edit message"
              initialValue={decodeMentions(m.body, mentionData)}
              autoFocus
              submitLabel="Save"
              onCancel={() => setEditing(false)}
              onSend={async (body) => {
                await onEdit(body);
                setEditing(false);
              }}
            />
          </div>
        ) : m.isAgent ? (
          m.status === "streaming" && m.body === "" ? (
            <div className="space-y-2" aria-label="Recolly is thinking">
              <div className="h-2.5 w-3/4 animate-pulse rounded-full bg-surface-2" />
              <div className="h-2.5 w-1/2 animate-pulse rounded-full bg-surface-2 [animation-delay:150ms]" />
            </div>
          ) : (
            <div className={cn("agent-body", m.citations.length > 0 && "has-sources")}>
              <Markdown
                body={m.body}
                citations={m.citations}
                className={cn("text-[15px]", m.status === "streaming" && "stream-caret")}
              />
              {m.citations.length > 0 && m.status !== "streaming" && <AgentTrail citations={m.citations} />}
            </div>
          )
        ) : (
          <div>
            <Markdown body={m.body} citations={m.citations} />
            {m.editedAt && <span className="text-[11px] text-muted">(edited)</span>}
          </div>
        )}

        {(m.reactions?.length ?? 0) > 0 && (
          <div className="mt-1 flex flex-wrap gap-1">
            {m.reactions!.map((r) => {
              const mine = !!myId && r.userIds.includes(myId);
              return (
                <button
                  key={r.emoji}
                  onClick={() => onReact?.(r.emoji, mine)}
                  aria-pressed={mine}
                  title={mine ? "Remove your reaction" : "React"}
                  className={cn(
                    "react-pill inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs transition-colors",
                    mine ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-muted hover:border-accent",
                  )}
                >
                  <span>{r.emoji}</span>
                  <span className="font-medium">{r.userIds.length}</span>
                </button>
              );
            })}
          </div>
        )}

        {m.isAgent && m.status === "complete" && m.body && (
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            {m.keyUsed && <span>{keyUsedText(m.keyUsed, mentionData.me?.displayName)}</span>}
            <button
              onClick={() => openPanel({ kind: "explain", messageId: m.id, where: m.where })}
              className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
            >
              <CircleQuestionMark size={13} /> Why did it say that?
            </button>
            {onRate && (
              <span className="ml-auto flex items-center gap-1">
                <span className="mr-1">Helpful?</span>
                <button
                  onClick={() => onRate(m.myFeedback === "up" ? null : "up")}
                  aria-pressed={m.myFeedback === "up"}
                  aria-label="Helpful"
                  className={cn("rounded-md p-1 hover:bg-surface-2", m.myFeedback === "up" && "text-accent")}
                >
                  <ThumbsUp size={13} />
                </button>
                <button
                  onClick={() => onRate(m.myFeedback === "down" ? null : "down")}
                  aria-pressed={m.myFeedback === "down"}
                  aria-label="Not helpful"
                  className={cn("rounded-md p-1 hover:bg-surface-2", m.myFeedback === "down" && "text-danger")}
                >
                  <ThumbsDown size={13} />
                </button>
              </span>
            )}
          </div>
        )}

        {m.status === "failed" && (
          <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-danger/40 bg-danger-soft px-3 py-2 text-sm">
            <AlertTriangle size={14} className="text-danger" />
            <span>{agentError?.detail ?? errorText[agentError?.reason ?? "provider_error"]}</span>
            {agentError?.reason === "no_key" || agentError?.reason === "key_invalid" ? (
              <Link href={`/w/${mentionData.workspaceId}/settings/keys`} className="font-medium text-accent hover:underline">
                Manage keys
              </Link>
            ) : (
              onRetry && (
                <Button size="sm" variant="secondary" onClick={onRetry}>
                  <RotateCw size={14} /> Retry
                </Button>
              )
            )}
          </div>
        )}

        {m.alert && <DecisionAlertNote messageId={m.id} alert={m.alert} isMine={m.isMine} />}

        {!!m.replyCount && onReply && (
          <button onClick={onReply} className="mt-1 text-xs font-medium text-accent hover:underline">
            {m.replyCount} {m.replyCount === 1 ? "reply" : "replies"}
          </button>
        )}
      </div>

      {showActions && !editing && (onReply || onReact || onSaveDecision || canEdit || canDelete) && (
        <div
          className={cn(
            "absolute -top-3 right-4 rounded-lg border border-line bg-surface shadow-sm group-hover:flex group-focus-within:flex",
            picker ? "flex" : "hidden",
          )}
        >
          {onReact && (
            <div className="relative" ref={pickerRef}>
              <Button variant="ghost" size="icon" onClick={() => setPicker((p) => !p)} aria-label="Add reaction" title="Add reaction">
                <SmilePlus size={15} />
              </Button>
              {picker && (
                <div className="menu-in absolute top-full right-0 z-20 mt-1 flex gap-0.5 rounded-lg border border-line bg-surface p-1 shadow-lg">
                  {QUICK_EMOJI.map((e) => (
                    <button
                      key={e}
                      onClick={() => {
                        const mine = !!myId && !!m.reactions?.find((r) => r.emoji === e)?.userIds.includes(myId);
                        onReact(e, mine);
                        setPicker(false);
                      }}
                      className={cn("rounded p-1 text-base transition-transform hover:scale-125 hover:bg-surface-2", myReaction === e && "bg-accent-soft ring-1 ring-accent")}
                      aria-label={`React with ${e}`}
                    >
                      {e}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
          {onReply && (
            <Button variant="ghost" size="icon" onClick={onReply} aria-label="Reply in thread" title="Reply in thread">
              <MessageSquareReply size={15} />
            </Button>
          )}
          {onSaveDecision && (
            <Button variant="ghost" size="icon" onClick={onSaveDecision} aria-label="Save as decision" title="Save as decision">
              <Gavel size={14} />
            </Button>
          )}
          {canEdit && (
            <Button variant="ghost" size="icon" onClick={() => setEditing(true)} aria-label="Edit message" title="Edit">
              <Pencil size={14} />
            </Button>
          )}
          {canDelete && (
            <Button variant="ghost" size="icon" onClick={() => setConfirmDelete(true)} aria-label="Delete message" title="Delete" className="hover:text-danger">
              <Trash2 size={14} />
            </Button>
          )}
        </div>
      )}
      {menu && createPortal(
        <div
          ref={menuRef}
          role="menu"
          aria-label="Message actions"
          style={{ left: menu.x, top: menu.y }}
          onKeyDown={(e) => {
            const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? []);
            const i = items.indexOf(document.activeElement as HTMLElement);
            if (e.key === "ArrowDown") {
              e.preventDefault();
              items.at((i + 1) % items.length)?.focus();
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              items.at((i - 1 + items.length) % items.length)?.focus();
            }
          }}
          className="menu-in fixed z-50 w-56 overflow-hidden rounded-xl border border-line bg-surface py-1 text-sm shadow-xl"
        >
          {onReact && (
            <div className="flex justify-between border-b border-line px-2 pb-1.5 pt-1">
              {QUICK_EMOJI.slice(0, 6).map((e) => (
                <button
                  key={e}
                  role="menuitem"
                  aria-label={`React with ${e}`}
                  onClick={() => {
                    onReact(e, myReaction === e);
                    setMenu(null);
                  }}
                  className={cn("rounded-md p-1 text-base hover:bg-surface-2 focus:bg-surface-2 focus:outline-none", myReaction === e && "bg-accent-soft")}
                >
                  {e}
                </button>
              ))}
            </div>
          )}
          {(
            [
              onReply && { label: "Reply in thread", icon: MessageSquareReply, run: onReply },
              onSaveDecision && { label: "Save as decision", icon: Gavel, run: onSaveDecision },
              { label: "Copy text", icon: Copy, run: () => void navigator.clipboard.writeText(m.body) },
              { label: "Copy link", icon: Link2, run: () => void navigator.clipboard.writeText(`${location.origin}${location.pathname}?thread=${m.id}`) },
              canEdit && { label: "Edit message", icon: Pencil, run: () => setEditing(true) },
              canDelete && { label: "Delete message", icon: Trash2, run: () => setConfirmDelete(true), danger: true },
            ].filter(Boolean) as { label: string; icon: typeof Copy; run: () => void; danger?: boolean }[]
          ).map((it) => (
            <button
              key={it.label}
              role="menuitem"
              onClick={() => {
                setMenu(null);
                it.run();
              }}
              className={cn(
                "flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-surface-2 focus:bg-surface-2 focus:outline-none",
                it.danger && "text-danger",
              )}
            >
              <it.icon size={14} /> {it.label}
            </button>
          ))}
        </div>,
        document.body,
      )}
      {canDelete && (
        <Dialog open={confirmDelete} onClose={() => setConfirmDelete(false)} title="Delete message?">
          <p className="text-sm text-muted">
            This removes the message for everyone and deletes it from team memory, so the agent can no longer cite it.
          </p>
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setConfirmDelete(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={deleting}
              onClick={async () => {
                setDeleting(true);
                try {
                  await onDelete!();
                } finally {
                  setDeleting(false);
                  setConfirmDelete(false);
                }
              }}
            >
              Delete
            </Button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
