import { FakeRealtime, SocketRealtime, type RealtimeClient } from "@/lib/realtime";
import { createMockApi } from "@/mocks/mock-api";
import type { ApiClient } from "./client";
import { isDemo } from "./demo";
import { readFrame } from "./events";
import { httpApi } from "./http";
import { getSocketToken } from "./session";

/**
 * Switch between the in-memory mock backend and the real one.
 * NEXT_PUBLIC_USE_MOCKS=false in .env.local uses the real API, except in the demo workspace.
 */
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS !== "false" || isDemo();

let realtimeInstance: RealtimeClient;
let apiInstance: ApiClient;

if (USE_MOCKS) {
  const fake = new FakeRealtime();
  realtimeInstance = fake;
  apiInstance = createMockApi(fake);
} else {
  realtimeInstance = new SocketRealtime(
    process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000/ws",
    getSocketToken,
    readFrame,
  );
  apiInstance = httpApi;
}

export const api = apiInstance;
export const realtime = realtimeInstance;
export { ApiRequestError } from "./client";
