import type { ClientEvent, ServerEvent } from "@/lib/contract";

export type RealtimeStatus = "connecting" | "open" | "reconnecting" | "closed";

/** The live connection. The UI only talks to this interface. */
export interface RealtimeClient {
  connect(): void;
  disconnect(): void;
  send(event: ClientEvent): void;
  onEvent(listener: (event: ServerEvent) => void): () => void;
  onStatus(listener: (status: RealtimeStatus) => void): () => void;
  status(): RealtimeStatus;
}

class Emitter<T> {
  private listeners = new Set<(value: T) => void>();
  on(fn: (value: T) => void) {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  }
  emit(value: T) {
    this.listeners.forEach((fn) => fn(value));
  }
}

/**
 * In-browser fake used with the mock API. The mock API calls `push` to
 * deliver events, exactly as the server would over the socket.
 */
export class FakeRealtime implements RealtimeClient {
  private events = new Emitter<ServerEvent>();
  private statuses = new Emitter<RealtimeStatus>();
  private current: RealtimeStatus = "closed";

  connect() {
    if (this.current === "open") return;
    this.setStatus("connecting");
    setTimeout(() => this.setStatus("open"), 150);
  }
  disconnect() {
    this.setStatus("closed");
  }
  send(event: ClientEvent) {
    void event; // the fake has nothing to tell; the real socket forwards it
  }
  onEvent(listener: (event: ServerEvent) => void) {
    return this.events.on(listener);
  }
  onStatus(listener: (status: RealtimeStatus) => void) {
    return this.statuses.on(listener);
  }
  status() {
    return this.current;
  }
  /** Used by the mock API only. */
  push(event: ServerEvent) {
    this.events.emit(event);
  }
  private setStatus(s: RealtimeStatus) {
    this.current = s;
    this.statuses.emit(s);
  }
}

/**
 * Which channels and private chats the server sends us events for. It fixes the
 * list when we connect, so new ones have to be asked for.
 */
class Subscriptions {
  private ids = new Set<string>();
  private waiting = new Set<() => void>();
  resubscribe: () => boolean = () => false;

  set(ids: string[]) {
    this.ids = new Set(ids);
    this.waiting.forEach((done) => done());
    this.waiting.clear();
  }
  /** Resolves once events for these ids are on, or after 2 seconds. */
  async ensure(ids: string[]): Promise<void> {
    if (ids.every((id) => this.ids.has(id)) || !this.resubscribe()) return;
    await new Promise<void>((resolve) => {
      this.waiting.add(resolve);
      setTimeout(resolve, 2000);
    });
  }
}
export const realtimeSubscriptions = new Subscriptions();

/** Turns a frame from the server into the app's event, or null to ignore it. */
export type FrameReader = (frame: { type: string }) => Promise<ServerEvent | null>;

const toFrame = (e: ClientEvent) =>
  e.type === "typing"
    ? { type: "typing", channel_id: e.channelId }
    : { type: "read.ack", channel_id: e.channelId, last_read_id: e.lastReadId };

/** Real WebSocket client with reconnect and backoff. The first frame carries the access token. */
export class SocketRealtime implements RealtimeClient {
  private ws: WebSocket | null = null;
  private events = new Emitter<ServerEvent>();
  private statuses = new Emitter<RealtimeStatus>();
  private current: RealtimeStatus = "closed";
  private attempts = 0;
  private stopped = true;
  private timer: ReturnType<typeof setTimeout> | undefined;
  /** Frames are read one after the other, so events keep their order. */
  private queue: Promise<void> = Promise.resolve();

  constructor(
    private wsUrl: string,
    private getToken: () => Promise<string>,
    private readFrame: FrameReader,
  ) {
    realtimeSubscriptions.resubscribe = () => {
      if (this.current !== "open") return false;
      this.ws?.send(JSON.stringify({ type: "resubscribe" }));
      return true;
    };
  }

  connect() {
    if (!this.stopped) return;
    this.stopped = false;
    this.attempts = 0;
    void this.open();
  }
  disconnect() {
    this.stopped = true;
    clearTimeout(this.timer);
    this.ws?.close();
    this.ws = null;
    realtimeSubscriptions.set([]);
    this.setStatus("closed");
  }
  send(event: ClientEvent) {
    if (this.current === "open") this.ws?.send(JSON.stringify(toFrame(event)));
  }
  onEvent(listener: (event: ServerEvent) => void) {
    return this.events.on(listener);
  }
  onStatus(listener: (status: RealtimeStatus) => void) {
    return this.statuses.on(listener);
  }
  status() {
    return this.current;
  }

  private async open() {
    this.setStatus(this.attempts === 0 ? "connecting" : "reconnecting");
    try {
      const token = await this.getToken();
      if (this.stopped) return;
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token }));
      ws.onmessage = (e) => {
        if (this.ws === ws) this.receive(String(e.data));
      };
      ws.onclose = () => {
        if (this.ws === ws) this.scheduleReconnect();
      };
    } catch {
      this.scheduleReconnect();
    }
  }

  private receive(data: string) {
    let frame: { type: string; channels?: string[]; private_conversations?: string[] };
    try {
      frame = JSON.parse(data);
    } catch {
      return; // ignore malformed frames
    }
    if (frame.type === "ready") {
      this.attempts = 0;
      this.setStatus("open");
      realtimeSubscriptions.set([...(frame.channels ?? []), ...(frame.private_conversations ?? [])]);
      return;
    }
    this.queue = this.queue
      .then(() => this.readFrame(frame))
      .then((event) => {
        if (event) this.events.emit(event);
      })
      .catch((e) => console.error("Could not read a live update", e));
  }

  private scheduleReconnect() {
    if (this.stopped) return;
    this.setStatus("reconnecting");
    const delay = Math.min(30_000, 500 * 2 ** this.attempts) * (0.5 + Math.random() / 2);
    this.attempts += 1;
    this.timer = setTimeout(() => void this.open(), delay);
  }

  private setStatus(s: RealtimeStatus) {
    if (s === this.current) return;
    this.current = s;
    this.statuses.emit(s);
  }
}
