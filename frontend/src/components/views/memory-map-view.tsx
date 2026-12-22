"use client";

import { useQuery } from "@tanstack/react-query";
import { FolderGit2, Gavel, Hash, User, Waypoints, X } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { MapEdge, MapNode, MapNodeKind } from "@/lib/contract";
import { layoutGraph } from "@/lib/graph-layout";
import { qk } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { EmptyState, Notice, Spinner } from "@/components/ui/misc";

const KINDS: Record<MapNodeKind, { label: string; icon: typeof Hash; color: string }> = {
  person: { label: "People", icon: User, color: "var(--accent-2)" },
  channel: { label: "Channels", icon: Hash, color: "var(--accent)" },
  decision: { label: "Decisions", icon: Gavel, color: "var(--warn)" },
  repository: { label: "Repositories", icon: FolderGit2, color: "var(--muted)" },
};

const radius = (n: MapNode) => Math.min(30, 15 + Math.log2(n.weight) * 2.5);
const short = (s: string) => (s.length > 26 ? `${s.slice(0, 25)}…` : s);

/** How a connection reads from the selected thing's side. */
function describe(e: MapEdge, from: MapNode): string {
  const times = `${e.weight} ${e.weight === 1 ? "message" : "messages"}`;
  if (e.kind === "posted") return times;
  if (e.kind === "decided_in") return "decided here";
  if (e.kind === "took_part") return "took part";
  return `cited in ${e.weight} ${e.weight === 1 ? "answer" : "answers"}${from.kind === "repository" ? " here" : ""}`;
}

function hrefFor(n: MapNode, workspaceId: string): string | null {
  const id = n.id.slice(n.kind.length + 1);
  if (n.kind === "channel") return `/w/${workspaceId}/c/${id}`;
  if (n.kind === "decision") return `/w/${workspaceId}/decisions?focus=${id}`;
  if (n.kind === "repository") return `https://github.com/${n.label}`;
  return null;
}

export function MemoryMapView() {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const { data, error } = useQuery({ queryKey: qk.memoryMap(workspaceId), queryFn: () => api.getMemoryMap(workspaceId) });
  const [off, setOff] = useState<MapNodeKind[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);

  const layout = useMemo(() => (data ? layoutGraph(data) : new Map()), [data]);
  const nodes = data?.nodes.filter((n) => !off.includes(n.kind)) ?? [];
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const edges = data?.edges.filter((e) => byId.has(e.source) && byId.has(e.target)) ?? [];
  const active = hovered ?? selected;
  const near = new Set(edges.flatMap((e) => (e.source === active || e.target === active ? [e.source, e.target] : [])));
  if (active) near.add(active);

  const xs = [...layout.values()].map((p) => p.x);
  const ys = [...layout.values()].map((p) => p.y);
  const box = xs.length ? { x: Math.min(...xs) - 110, y: Math.min(...ys) - 60, w: Math.max(...xs) - Math.min(...xs) + 220, h: Math.max(...ys) - Math.min(...ys) + 130 } : { x: 0, y: 0, w: 1, h: 1 };

  const node = selected ? byId.get(selected) : undefined;
  const href = node && hrefFor(node, workspaceId);

  return (
    <>
      <PageHeader
        title={<span className="flex items-center gap-2"><Waypoints size={16} className="text-accent" /> Memory map</span>}
        subtitle="How your people, channels, decisions and code connect. It only shows what you can see."
      />
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {error ? (
          <Notice tone="danger" className="m-4">{error.message}</Notice>
        ) : !data ? (
          <div className="flex justify-center p-10"><Spinner /></div>
        ) : data.edges.length === 0 ? (
          <EmptyState title="Nothing to map yet" body="As your team chats and makes decisions, they appear here." />
        ) : (
          <>
            <div role="group" aria-label="Show" className="absolute top-3 left-3 z-10 flex flex-wrap gap-1.5">
              {(Object.keys(KINDS) as MapNodeKind[]).map((k) => {
                const { label, icon: Icon, color } = KINDS[k];
                const on = !off.includes(k);
                return (
                  <button
                    key={k}
                    aria-pressed={on}
                    onClick={() => setOff(on ? [...off, k] : off.filter((x) => x !== k))}
                    className={cn("inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1 text-xs font-medium", !on && "opacity-50 line-through")}
                  >
                    <Icon size={12} style={{ color }} /> {label}
                  </button>
                );
              })}
            </div>
            <svg
              viewBox={`${box.x} ${box.y} ${box.w} ${box.h}`}
              className="h-full w-full"
              role="group"
              aria-label="Memory map"
              onClick={() => setSelected(null)}
            >
              {edges.map((e) => {
                const a = layout.get(e.source)!;
                const b = layout.get(e.target)!;
                const lit = e.source === active || e.target === active;
                return (
                  <line
                    key={`${e.source}${e.target}${e.kind}`}
                    x1={a.x}
                    y1={a.y}
                    x2={b.x}
                    y2={b.y}
                    stroke={lit ? "var(--accent)" : "var(--muted)"}
                    strokeOpacity={active ? (lit ? 0.9 : 0.08) : 0.35}
                    strokeWidth={Math.min(4, 1 + Math.log2(e.weight) * 0.5)}
                    className="transition-[stroke-opacity] duration-200"
                  />
                );
              })}
              {nodes.map((n) => {
                const at = layout.get(n.id)!;
                const { icon: Icon, color, label } = KINDS[n.kind];
                const r = radius(n);
                return (
                  <g
                    key={n.id}
                    transform={`translate(${at.x} ${at.y})`}
                    role="button"
                    tabIndex={0}
                    aria-label={`${n.label} (${label})`}
                    aria-pressed={n.id === selected}
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelected(n.id === selected ? null : n.id);
                    }}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" && e.key !== " ") return;
                      e.preventDefault();
                      setSelected(n.id === selected ? null : n.id);
                    }}
                    onMouseEnter={() => setHovered(n.id)}
                    onMouseLeave={() => setHovered(null)}
                    opacity={active && !near.has(n.id) ? 0.2 : 1}
                    className="cursor-pointer outline-none transition-opacity duration-200 [&:focus-visible>circle]:stroke-[4]"
                  >
                    <circle r={r} fill="var(--surface)" stroke={color} strokeWidth={n.id === selected ? 4 : 2} />
                    <Icon x={-8} y={-8} size={16} style={{ color }} />
                    <text y={r + 15} textAnchor="middle" fontSize={12} fill="var(--ink)" stroke="var(--canvas)" strokeWidth={4} paintOrder="stroke">
                      {short(n.label)}
                    </text>
                  </g>
                );
              })}
            </svg>
            {node && (
              <aside aria-label={node.label} className="menu-in absolute right-3 bottom-3 left-3 max-h-[60%] overflow-y-auto rounded-xl border border-line bg-surface p-4 shadow-xl sm:left-auto sm:w-80">
                <div className="flex items-start gap-2">
                  <h2 className="flex-1 font-display font-bold">{node.kind === "channel" ? `#${node.label}` : node.label}</h2>
                  <Button variant="ghost" size="icon" aria-label="Close" onClick={() => setSelected(null)}><X size={15} /></Button>
                </div>
                {href && (
                  <Link href={href} target={node.kind === "repository" ? "_blank" : undefined} className="text-sm font-medium text-accent hover:underline">
                    {node.kind === "repository" ? "Open on GitHub" : `Open this ${node.kind}`}
                  </Link>
                )}
                <ul className="mt-3 space-y-1 text-sm">
                  {edges
                    .filter((e) => e.source === node.id || e.target === node.id)
                    .map((e) => {
                      const other = byId.get(e.source === node.id ? e.target : e.source)!;
                      const { icon: Icon, color } = KINDS[other.kind];
                      return (
                        <li key={other.id}>
                          <button onClick={() => setSelected(other.id)} className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-surface-2">
                            <Icon size={13} className="shrink-0" style={{ color }} />
                            <span className="min-w-0 flex-1 truncate">{other.label}</span>
                            <span className="shrink-0 text-xs text-muted">{describe(e, node)}</span>
                          </button>
                        </li>
                      );
                    })}
                </ul>
              </aside>
            )}
          </>
        )}
      </div>
    </>
  );
}
