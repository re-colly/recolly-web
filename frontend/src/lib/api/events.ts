import type { Id } from "@/lib/contract";
import type { FrameReader } from "@/lib/realtime";
import { readMessages, rememberReactions } from "./http";
import { toCitation, toErrorReason, toReactions, type WireMessage, type WireReaction } from "./wire";

type Frame =
  | { type: "message.created" | "message.updated" | "message.completed"; message: WireMessage }
  | { type: "message.delta"; message_id: Id; delta: string }
  | { type: "message.deleted"; message: { id: Id; channel_id: Id } }
  | { type: "message.reaction"; message_id: Id; reactions: WireReaction[] }
  | { type: "agent.error"; message_id: Id | null; reason: string; detail: string }
  | { type: "typing"; channel_id?: Id; user_id: Id; typing: boolean };

const errorDetail = {
  no_key: "Add a Gemini or Groq key so the agent can answer.",
  key_invalid: "The provider rejected this API key. Check it on the AI keys page.",
  rate_limited: "The AI provider's rate limit was reached. Try again in a minute.",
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
      if (!f.message_id) return null;
      const reason = toErrorReason(f.reason);
      return { type: "agent.error", messageId: f.message_id, reason, detail: errorDetail[reason] };
    }
    case "typing":
      return f.typing && f.channel_id ? { type: "typing", channelId: f.channel_id, userId: f.user_id } : null;
    default:
      return null;
  }
};
