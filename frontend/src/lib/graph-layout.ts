import type { MemoryMap } from "@/lib/contract";

export interface Point {
  x: number;
  y: number;
}

/** Places connected things near each other. The same map always gets the same layout. */
export function layoutGraph({ nodes, edges }: MemoryMap): Map<string, Point> {
  const rings = { channel: 60, decision: 170, person: 260, repository: 260 };
  const p = nodes.map((n, i) => {
    const angle = i * 2.39996; // the golden angle spreads points evenly
    return { x: Math.cos(angle) * rings[n.kind], y: Math.sin(angle) * rings[n.kind], vx: 0, vy: 0 };
  });
  const index = new Map(nodes.map((n, i) => [n.id, i]));
  const links = edges.map((e) => [index.get(e.source)!, index.get(e.target)!] as const);

  const STEPS = 260;
  for (let step = 0; step < STEPS; step++) {
    const heat = 1 - step / STEPS;
    for (let i = 0; i < p.length; i++) {
      const a = p[i]!;
      for (let j = i + 1; j < p.length; j++) {
        const b = p[j]!;
        const dx = a.x - b.x || 0.1;
        const dy = a.y - b.y || 0.1;
        const push = (16000 * heat) / Math.max(dx * dx + dy * dy, 400);
        const d = Math.hypot(dx, dy);
        a.vx += (dx / d) * push;
        a.vy += (dy / d) * push;
        b.vx -= (dx / d) * push;
        b.vy -= (dy / d) * push;
      }
      a.vx -= a.x * 0.02 * heat;
      a.vy -= a.y * 0.028 * heat; // a little wider than tall, like the screen
    }
    for (const [s, t] of links) {
      const a = p[s]!;
      const b = p[t]!;
      const d = Math.hypot(b.x - a.x, b.y - a.y) || 1;
      const pull = ((d - 120) / d) * 0.06 * heat;
      a.vx += (b.x - a.x) * pull;
      a.vy += (b.y - a.y) * pull;
      b.vx -= (b.x - a.x) * pull;
      b.vy -= (b.y - a.y) * pull;
    }
    for (const n of p) {
      n.vx *= 0.6;
      n.vy *= 0.6;
      n.x += n.vx;
      n.y += n.vy;
    }
  }
  // Give every label room: no two things closer than 130 across and 78 down.
  for (let pass = 0; pass < 150; pass++) {
    for (let i = 0; i < p.length; i++) {
      for (let j = i + 1; j < p.length; j++) {
        const a = p[i]!;
        const b = p[j]!;
        const dx = (b.x - a.x) / 130 || 0.01;
        const dy = (b.y - a.y) / 78 || 0.01;
        const d = Math.hypot(dx, dy);
        if (d >= 1) continue;
        const move = (1 - d) / d / 2;
        a.x -= dx * 130 * move;
        a.y -= dy * 78 * move;
        b.x += dx * 130 * move;
        b.y += dy * 78 * move;
      }
    }
  }
  return new Map(nodes.map((n, i) => [n.id, { x: p[i]!.x, y: p[i]!.y }]));
}
