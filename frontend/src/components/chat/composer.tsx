"use client";

import { Hash, KeyRound, SendHorizontal } from "lucide-react";
import Link from "next/link";
import { useId, useLayoutEffect, useRef, useState } from "react";
import { encodeMentions, useMentionData } from "@/lib/mentions";
import { useMyKeys, useWorkspaceKeys } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { AgentAvatar, Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";

const providerName = { gemini: "Gemini", groq: "Groq" } as const;

/** Shows which key the agent will use (PRD 6.3). Amber for free tier, red for none. */
export function KeyLine({ agentAlways }: { agentAlways?: boolean }) {
  const { data: keys } = useMyKeys();
  const { workspaceId } = useMentionData();
  const { data: wsKeys } = useWorkspaceKeys(workspaceId);
  if (!keys) return <div className="h-5" />;
  const mine = keys.find((k) => k.owner === "me");
  const prefix = agentAlways ? "Replies use" : "@agent answers use";
  const wsKey = wsKeys?.[0];
  if (!mine && wsKey) {
    return (
      <p className={cn("flex items-center gap-1.5 text-xs", wsKey.tier === "free" ? "text-warn" : "text-muted")}>
        <KeyRound size={12} />
        {prefix} the workspace {providerName[wsKey.provider]} key{wsKey.last4 && ` ••••${wsKey.last4}`}
        {wsKey.tier === "free" && " (free tier)"}
      </p>
    );
  }
  if (!mine) {
    return (
      <p className="flex items-center gap-1.5 text-xs text-danger">
        <KeyRound size={12} /> No API key yet, so the agent can&apos;t answer.{" "}
        <Link href={`/w/${workspaceId}/settings/keys`} className="font-medium underline">
          Add a key
        </Link>
      </p>
    );
  }
  return (
    <p className={cn("flex items-center gap-1.5 text-xs", mine.tier === "free" ? "text-warn" : "text-muted")}>
      <KeyRound size={12} />
      {prefix} your {providerName[mine.provider]} key ••••{mine.last4}
      {mine.tier === "free" && " (free tier: the provider may use these chats for training)"}
    </p>
  );
}

type Suggestion = { key: string; label: string; insert: string; hint?: string; agent?: boolean };

/** Finds an @ or # being typed just before the caret. */
function activeTrigger(text: string, caret: number) {
  const m = /(^|\s)([@#])([\w-]*(?: [\w-]*)?)$/.exec(text.slice(0, caret));
  if (!m) return null;
  return { char: m[2] as "@" | "#", query: m[3]!.toLowerCase(), start: caret - m[3]!.length - 1 };
}

export function Composer({
  placeholder,
  onSend,
  disabled,
  agentAlways,
  autoFocus,
  initialValue = "",
  onCancel,
  submitLabel,
  onTyping,
  above,
}: {
  placeholder: string;
  onSend: (body: string) => Promise<unknown> | void;
  disabled?: boolean;
  agentAlways?: boolean;
  autoFocus?: boolean;
  initialValue?: string;
  onCancel?: () => void;
  submitLabel?: string;
  /** Called while the person types (throttled to once every 3 seconds). */
  onTyping?: () => void;
  /** Shown just above the box, e.g. who is typing. */
  above?: React.ReactNode;
}) {
  const lastTyping = useRef(0);
  const mentionData = useMentionData();
  const [value, setValue] = useState(initialValue);
  const [caret, setCaret] = useState(initialValue.length);
  const [sending, setSending] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const [dismissed, setDismissed] = useState<number | null>(null);
  const ref = useRef<HTMLTextAreaElement>(null);
  const listId = useId();
  const pendingCaret = useRef<number | null>(null);

  // Put the caret right after an inserted mention, in the same frame as the new value.
  useLayoutEffect(() => {
    if (pendingCaret.current === null || !ref.current) return;
    const pos = pendingCaret.current;
    pendingCaret.current = null;
    ref.current.focus();
    ref.current.setSelectionRange(pos, pos);
  }, [value]);

  const trigger = activeTrigger(value, caret);
  const suggestions: Suggestion[] = [];
  if (trigger && dismissed !== trigger.start) {
    if (trigger.char === "@") {
      if (!agentAlways && "agent".startsWith(trigger.query)) {
        suggestions.push({ key: "agent", label: "agent", insert: "@agent", hint: "Ask Recolly", agent: true });
      }
      for (const m of mentionData.members) {
        if (m.user.displayName.toLowerCase().includes(trigger.query) && m.user.id !== mentionData.me?.id) {
          suggestions.push({ key: m.user.id, label: m.user.displayName, insert: `@${m.user.displayName}`, hint: m.user.email });
        }
      }
    } else {
      for (const c of mentionData.channels) {
        if (!c.archivedAt && c.name.includes(trigger.query)) {
          suggestions.push({ key: c.id, label: `#${c.name}`, insert: `#${c.name}`, hint: c.visibility === "restricted" ? "restricted" : undefined });
        }
      }
    }
  }
  const shown = suggestions.slice(0, 8);
  const open = shown.length > 0;

  function pick(sg: Suggestion) {
    if (!trigger) return;
    const before = value.slice(0, trigger.start);
    const after = value.slice(caret);
    const next = `${before}${sg.insert} ${after}`;
    const pos = before.length + sg.insert.length + 1;
    pendingCaret.current = pos;
    setValue(next);
    setCaret(pos);
    setHighlight(0);
  }

  async function submit() {
    const body = value.trim();
    if (!body || sending) return;
    setSending(true);
    try {
      await onSend(encodeMentions(body, mentionData));
      setValue("");
      setCaret(0);
    } finally {
      setSending(false);
      ref.current?.focus();
    }
  }

  return (
    <div className="space-y-1.5 px-4 pb-3 pt-2">
      {above}
      <div className="relative">
        {open && (
          <ul
            id={listId}
            role="listbox"
            aria-label={trigger?.char === "@" ? "People" : "Channels"}
            className="menu-in absolute bottom-full left-0 z-20 mb-2 w-72 overflow-hidden rounded-xl border border-line bg-surface py-1 shadow-lg"
          >
            {shown.map((sg, i) => (
              <li key={sg.key} role="option" aria-selected={i === highlight}>
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    pick(sg);
                  }}
                  onMouseEnter={() => setHighlight(i)}
                  className={cn("flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm", i === highlight && "bg-accent-soft")}
                >
                  {trigger?.char === "@" ? (
                    sg.agent ? <AgentAvatar size={22} /> : <Avatar name={sg.label} size={22} />
                  ) : (
                    <Hash size={14} className="text-muted" />
                  )}
                  <span className="truncate font-medium">{trigger?.char === "@" ? sg.label : sg.label.slice(1)}</span>
                  {sg.hint && <span className="ml-auto truncate text-xs text-muted">{sg.hint}</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="flex items-end gap-2 rounded-2xl border border-line bg-surface px-3.5 py-2.5 transition-[border-color,box-shadow] duration-200 focus-within:border-accent focus-within:shadow-[0_0_0_4px_var(--accent-soft)]">
          <textarea
            ref={ref}
            rows={1}
            value={value}
            autoFocus={autoFocus}
            disabled={disabled}
            role="combobox"
            aria-expanded={open}
            aria-controls={listId}
            aria-autocomplete="list"
            onChange={(e) => {
              setValue(e.target.value);
              if (onTyping && e.target.value && Date.now() - lastTyping.current > 3000) {
                lastTyping.current = Date.now();
                onTyping();
              }
              setCaret(e.target.selectionStart);
              setHighlight(0);
              setDismissed(null);
              e.target.style.height = "auto";
              e.target.style.height = `${Math.min(e.target.scrollHeight, 200)}px`;
            }}
            onSelect={(e) => setCaret(e.currentTarget.selectionStart)}
            onKeyDown={(e) => {
              if (open) {
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setHighlight((h) => (h + 1) % shown.length);
                  return;
                }
                if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setHighlight((h) => (h - 1 + shown.length) % shown.length);
                  return;
                }
                if (e.key === "Enter" || e.key === "Tab") {
                  e.preventDefault();
                  pick(shown[highlight] ?? shown[0]!);
                  return;
                }
                if (e.key === "Escape") {
                  e.preventDefault();
                  setDismissed(trigger!.start);
                  return;
                }
              }
              if (e.key === "Escape" && onCancel) {
                e.preventDefault();
                onCancel();
                return;
              }
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void submit();
              }
            }}
            placeholder={placeholder}
            aria-label={placeholder}
            className="max-h-[200px] min-h-6 flex-1 resize-none bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
          />
          {onCancel && (
            <Button size="sm" variant="ghost" onClick={onCancel}>
              Cancel
            </Button>
          )}
          {submitLabel ? (
            <Button size="sm" onClick={() => void submit()} disabled={!value.trim()} loading={sending}>
              {submitLabel}
            </Button>
          ) : (
            <Button size="icon" className="h-9 w-9 transition-transform active:scale-90" onClick={() => void submit()} disabled={!value.trim()} loading={sending} aria-label="Send">
              {!sending && <SendHorizontal size={15} />}
            </Button>
          )}
        </div>
      </div>
      {!onCancel && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <KeyLine agentAlways={agentAlways} />
          {!agentAlways && (
            <p className="font-mono text-[11px] text-muted">
              <kbd className="text-accent">@</kbd> mention · <kbd className="text-accent">#</kbd> channel · <kbd className="text-accent">@agent</kbd> ask Recolly
            </p>
          )}
        </div>
      )}
    </div>
  );
}
