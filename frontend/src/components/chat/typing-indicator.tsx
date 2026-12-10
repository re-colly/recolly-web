"use client";

import { useEffect, useState } from "react";
import { useMentionData } from "@/lib/mentions";
import { useUi } from "@/lib/store";

/** "Sam is typing…" for a channel. Entries expire 6 seconds after the last typing event. */
export function TypingIndicator({ channelId }: { channelId: string }) {
  const typing = useUi((s) => s.typing[channelId]);
  const { members } = useMentionData();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    // Tick once a second only while someone is still typing.
    if (!typing || !Object.values(typing).some((until) => until > now)) return;
    const t = setTimeout(() => setNow(Date.now()), 1000);
    return () => clearTimeout(t);
  }, [typing, now]);

  const names = Object.entries(typing ?? {})
    .filter(([, until]) => until > now)
    .map(([id]) => members.find((m) => m.user.id === id)?.user.displayName ?? "Someone");

  return (
    <div aria-live="polite" className="h-4 px-1 text-xs">
      {names.length > 0 && (
        <span className="msg-enter inline-flex items-center gap-1.5">
          <span aria-hidden className="inline-flex gap-0.5">
            {[0, 1, 2].map((i) => (
              <span key={i} className="h-1 w-1 animate-bounce rounded-full bg-accent" style={{ animationDelay: `${i * 120}ms` }} />
            ))}
          </span>
          <span className="shimmer font-medium">
            {names.length === 1 ? `${names[0]} is typing…` : names.length === 2 ? `${names[0]} and ${names[1]} are typing…` : "Several people are typing…"}
          </span>
        </span>
      )}
    </div>
  );
}
