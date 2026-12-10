import { LogoMark } from "./logo";
import { cn, initials } from "@/lib/utils";

/** User avatar with initials. Colour is picked from the name so it stays stable. */
export function Avatar({ name, size = 32, className }: { name: string; size?: number; className?: string }) {
  const hues = [168, 200, 260, 320, 20, 45, 90];
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const hue = hues[h % hues.length];
  return (
    <span
      aria-hidden
      className={cn("inline-flex shrink-0 items-center justify-center font-semibold text-white", className)}
      style={{ width: size, height: size, fontSize: size * 0.4, background: `hsl(${hue} 45% 42%)`, borderRadius: "var(--r-avatar)" }}
    >
      {initials(name)}
    </span>
  );
}

/** The agent's avatar is the Recolly mark, so it never looks like a teammate. */
export function AgentAvatar({ size = 32, busy }: { size?: number; busy?: boolean }) {
  return <LogoMark size={size} busy={busy} />;
}
