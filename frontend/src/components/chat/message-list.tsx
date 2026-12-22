"use client";

import { useEffect, useRef, useState } from "react";
import { Spinner } from "@/components/ui/misc";
import { MessageItem, type MessageView } from "./message-item";
import { isContinuation } from "./views";

/** Scrollable list that sticks to the bottom while new messages or tokens arrive. */
export function MessageList({
  messages,
  loading,
  empty,
  onReply,
  onRetry,
  onReact,
  onEdit,
  onDelete,
  onRate,
  onSaveDecision,
  header,
  hasMore,
  onLoadOlder,
}: {
  messages: MessageView[];
  loading?: boolean;
  empty?: React.ReactNode;
  onReply?: (id: string) => void;
  onRetry?: (id: string) => void;
  onReact?: (id: string, emoji: string, mine: boolean) => void;
  onEdit?: (id: string, body: string) => Promise<unknown>;
  onDelete?: (id: string) => Promise<unknown>;
  onRate?: (id: string, rating: "up" | "down" | null) => void;
  onSaveDecision?: (id: string) => void;
  header?: React.ReactNode;
  hasMore?: boolean;
  onLoadOlder?: () => Promise<void>;
}) {
  const [loadingOlder, setLoadingOlder] = useState(false);
  async function loadOlder() {
    const el = ref.current;
    if (!el || !onLoadOlder) return;
    const before = el.scrollHeight;
    setLoadingOlder(true);
    try {
      await onLoadOlder();
    } finally {
      setLoadingOlder(false);
    }
    // Keep the same messages in view after older ones are added above.
    requestAnimationFrame(() => {
      el.scrollTop += el.scrollHeight - before;
    });
  }
  const ref = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const last = messages.at(-1);
  const lastLen = `${last?.id}:${last?.body.length}:${messages.length > 0}:${!!last?.alert}`;

  useEffect(() => {
    const el = ref.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [lastLen]);

  return (
    <div
      ref={ref}
      onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
      }}
      className="flex-1 overflow-y-auto py-3"
      role="log"
      aria-live="polite"
    >
      {header}
      {hasMore && !loading && (
        <div className="flex justify-center pb-2">
          <button onClick={() => void loadOlder()} disabled={loadingOlder} className="rounded-full border border-line px-3 py-1 text-xs text-muted hover:border-accent hover:text-ink">
            {loadingOlder ? "Loading…" : "Load older messages"}
          </button>
        </div>
      )}
      {loading ? (
        <div className="flex justify-center py-10">
          <Spinner />
        </div>
      ) : messages.length === 0 ? (
        empty
      ) : (
        messages.map((m, i) => (
          <MessageItem
            key={m.id}
            m={m}
            compact={isContinuation(messages[i - 1], m)}
            onReply={onReply ? () => onReply(m.id) : undefined}
            onRetry={onRetry && m.isAgent ? () => onRetry(m.id) : undefined}
            onReact={onReact ? (e, mine) => onReact(m.id, e, mine) : undefined}
            onEdit={onEdit ? (b) => onEdit(m.id, b) : undefined}
            onDelete={onDelete ? () => onDelete(m.id) : undefined}
            onRate={onRate && m.isAgent ? (r) => onRate(m.id, r) : undefined}
            onSaveDecision={onSaveDecision && m.status === "complete" ? () => onSaveDecision(m.id) : undefined}
          />
        ))
      )}
    </div>
  );
}
