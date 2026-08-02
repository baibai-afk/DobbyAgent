import type { AgentEvent, PausedPayload } from "../api/client";
import type { ChatItem } from "./chatTypes";
import { nextChatItemId } from "./chatItemId";
export function sessionDetailToChatItems(detail: {
  turns: Array<{ role: string; content: string; events?: AgentEvent[] }>;
}): ChatItem[] {
  const items: ChatItem[] = [];
  let at = Date.now() - (detail.turns.length + 1) * 1000;
  for (const turn of detail.turns) {
    at += 1000;
    if (turn.role === "user") {
      items.push({
        kind: "user",
        id: nextChatItemId("user"),
        content: String(turn.content || ""),
        at,
      });
      continue;
    }
    for (const ev of turn.events || []) {
      items.push({
        kind: "agent",
        id: nextChatItemId("agent"),
        event: ev,
        at: (at += 1),
      });
    }
    if (turn.content) {
      const hasFinal = (turn.events || []).some((ev) => ev.type === "final");
      const hasTerminal = (turn.events || []).some((ev) =>
        ["error", "step_limit", "interrupted"].includes(ev.type)
      );
      if (!hasFinal) {
        items.push({
          kind: "agent",
          id: nextChatItemId("agent"),
          event: {
            type: hasTerminal && !turn.content ? "error" : "final",
            content: String(turn.content),
            metadata: { via: "session_detail" },
          },
          at: (at += 1),
        });
      }
    }
  }
  return items;
}

export function pendingToPaused(pending: unknown): PausedPayload | null {
  if (!pending || typeof pending !== "object") return null;
  const p = pending as Record<string, unknown>;
  const kind = p.kind;
  if (kind !== "approval" && kind !== "ask_user" && kind !== "skill_proposal") return null;
  return {
    type: "paused",
    kind,
    tool: typeof p.tool === "string" ? p.tool : undefined,
    arguments:
      p.arguments && typeof p.arguments === "object"
        ? (p.arguments as Record<string, unknown>)
        : undefined,
    question: typeof p.question === "string" ? p.question : undefined,
    warning: typeof p.warning === "string" ? p.warning : p.warning === null ? null : undefined,
  };
}
