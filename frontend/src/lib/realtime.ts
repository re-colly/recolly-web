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
 * Real WebSocket client with reconnect and backoff.
 * Verify with the backend: the URL, and how the short-lived token is obtained
 * (open question in the spec). Here it calls GET /ws-token and appends ?token=.
 */
export class SocketRealtime implements RealtimeClient {
  private ws: WebSocket | null = null;
  private events = new Emitter<ServerEvent>();
  private statuses = new Emitter<RealtimeStatus>();
  private current: RealtimeStatus = "closed";
  private attempts = 0;
  private stopped = false;

  constructor(
    private wsUrl: string,
    private getToken: () => Promise<string>,
  ) {}

  connect() {
    this.stopped = false;
    void this.open();
  }
  disconnect() {
    this.stopped = true;
    this.ws?.close();
    this.setStatus("closed");
  }
  send(event: ClientEvent) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(event));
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
      const ws = new WebSocket(`${this.wsUrl}?token=${encodeURIComponent(token)}`);
      this.ws = ws;
      ws.onopen = () => {
        this.attempts = 0;
        this.setStatus("open");
      };
      ws.onmessage = (e) => {
        try {
          this.events.emit(JSON.parse(String(e.data)) as ServerEvent);
        } catch {
          // ignore malformed frames
        }
      };
      ws.onclose = () => this.scheduleReconnect();
    } catch {
      this.scheduleReconnect();
    }
  }

  private scheduleReconnect() {
    if (this.stopped) return;
    this.setStatus("reconnecting");
    const delay = Math.min(30_000, 500 * 2 ** this.attempts) * (0.5 + Math.random() / 2);
    this.attempts += 1;
    setTimeout(() => void this.open(), delay);
  }

  private setStatus(s: RealtimeStatus) {
    this.current = s;
    this.statuses.emit(s);
  }
}
