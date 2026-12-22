import type { Id } from "@/lib/contract";
import type { FrameReader } from "@/lib/realtime";
import { readMessages, rememberReactions } from "./http";
import { toAlert, toCitation, toErrorReason, toReactions, type WireAlert, type WireMessage, type WireReaction } from "./wire";

type Frame =
  | { type: "message.created" | "message.updated" | "message.completed"; message: WireMessage }
  | { type: "message.delta"; message_id: Id; delta: string }
  | { type: "message.deleted"; message: { id: Id; channel_id: Id } }
  | { type: "message.reaction"; message_id: Id; reactions: WireReaction[] }
  | { type: "agent.error"; message_id?: Id | null; decision_id?: Id; reason: string; detail: string }
  | { type: "message.alert"; message_id: Id; alert: WireAlert | null }
  | { type: "decision.proposed" | "decision.confirmed" | "decision.deleted" }
  | { type: "typing"; channel_id?: Id; user_id: Id; typing: boolean };

const errorDetail = {
  no_key: "Add a Gemini or Groq key so the agent can answer.",
  key_invalid: "The provider rejected this API key. Check it on the AI keys page.",
  rate_limited: "The AI provider's rate limit was reached. Try again in a minute.",
  key_unreadable: "The server can't open your saved AI key. Its worker needs the same KEK_MASTER_KEY as the api.",
  model_unavailable: "The server is set to an AI model that the provider no longer offers. Whoever runs it needs to update the model name.",
  too_large: "That was too much for this key's limits. Ask something shorter or more specific.",
  provider_down: "The AI provider couldn't be reached. Try again in a minute.",
  provider_error: "The AI provider could not answer. Please ask again.",
} as const;

/** Maps the backend's live events (backend/app/api/ws.py) to contract.ts. */
export const readFrame: FrameReader = async (raw) => {
  const f = raw as Frame;
  switch (f.type) {
    case "message.created":
    case "message.updated":
      return { type: f.type, message: (await readMessages([f.message]))[0]! };
    case "message.delta":
      return { type: "message.delta", messageId: f.message_id, chunk: f.delta };
    case "message.completed": {
      const [message] = await readMessages([f.message]);
      return {
        type: "message.completed",
        messageId: f.message.id,
        body: f.message.body,
        citations: f.message.citations.map((c) => toCitation(c, f.message.workspace_id)),
        keyUsed: message!.keyUsed,
      };
    }
    case "message.deleted":
      return { type: "message.deleted", messageId: f.message.id, channelId: f.message.channel_id };
    case "message.reaction": {
      const reactions = toReactions(f.reactions);
      rememberReactions(f.message_id, reactions);
      return { type: "message.reactions", messageId: f.message_id, reactions };
    }
    case "agent.error": {
      const reason = toErrorReason(f.reason);
      if (f.decision_id) return { type: "decision.failed", reason, detail: errorDetail[reason] };
      if (!f.message_id) return null;
      return { type: "agent.error", messageId: f.message_id, reason, detail: errorDetail[reason] };
    }
    case "message.alert":
      return { type: "message.alert", messageId: f.message_id, alert: f.alert && toAlert(f.alert) };
    case "decision.proposed":
    case "decision.confirmed":
    case "decision.deleted":
      return { type: "decisions.changed" };
    case "typing":
      return f.typing && f.channel_id ? { type: "typing", channelId: f.channel_id, userId: f.user_id } : null;
    default:
      return null;
  }
};
