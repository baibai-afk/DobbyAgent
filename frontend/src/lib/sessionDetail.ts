import type { AgentEvent, PausedPayload } from "../api/client";
import type { ChatItem } from "./chatTypes";
import { nextChatItemId } from "./chatItemId";

function isInternalUserMessage(content: string): boolean {
  const text = content.trim();
  if (!text) return false;
  if (text.startsWith("[Goal continuation]")) return true;
  if (text.startsWith("Focus on the CURRENT plan step only:")) return true;
  if (text.includes('Continue remaining work. Call update_goal(status="complete")')) return true;
  if (text.includes("Continue the task using tools until it is fully complete.")) return true;
  return false;
}

export function sessionDetailToChatItems(detail: {
  turns: Array<{ role: string; content: string; events?: AgentEvent[] }>;
}): ChatItem[] {
  const items: ChatItem[] = [];
  let at = Date.now() - (detail.turns.length + 1) * 1000;
  for (const turn of detail.turns) {
    at += 1000;
    if (turn.role === "user") {
      const content = String(turn.content || "");
      if (isInternalUserMessage(content)) continue;
      items.push({
        kind: "user",
        id: nextChatItemId("user"),
        content,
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
      const events = turn.events || [];
      const hasFinal = events.some((ev) => ev.type === "final");
      const hasTerminal = events.some((ev) =>
        ["error", "step_limit", "interrupted"].includes(ev.type)
      );
      const finalFromEvents = events.find((ev) => ev.type === "final")?.content;
      const content = String(turn.content || finalFromEvents || "");
      if (!hasFinal && content) {
        items.push({
          kind: "agent",
          id: nextChatItemId("agent"),
          event: {
            type: hasTerminal && !content ? "error" : "final",
            content,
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
