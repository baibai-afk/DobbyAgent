import type { AgentEvent, PausedPayload } from "../api/client";
import type { PlanNode } from "../context/PreviewContext";
import type { ChatItem } from "./chatTypes";
import { nextChatItemId } from "./chatItemId";

function isInternalUserMessage(content: string): boolean {
  const text = content.trim();
  if (!text) return false;
  // Structural marker set by the backend for every agent-injected user turn.
  if (text.startsWith("[agent-internal]")) return true;
  if (text.startsWith("[Goal continuation]")) return true;
  if (text.startsWith("Focus on the CURRENT plan step only:")) return true;
  if (text.startsWith("Consider delegating with sub-agents:")) return true;
  if (text.startsWith("建议用子 Agent 分工：")) return true;
  if (text.startsWith("[stuck]") || text.startsWith("[卡住]")) return true;
  // Legacy sessions: delivery-gate / review nudges stored before the marker existed.
  if (text.startsWith("An independent review of ") && text.includes("found problems before delivery")) {
    return true;
  }
  if (text.includes('Continue remaining work. Call update_goal(status="complete")')) return true;
  if (text.includes("Continue the task using tools until it is fully complete.")) return true;
  return false;
}

/** Prefer local transcript when reload is stale (e.g. still streaming). */
export function mergeSessionChatItems(prev: ChatItem[], loaded: ChatItem[]): ChatItem[] {
  if (!loaded.length) return prev;
  if (!prev.length) return loaded;
  const prevUsers = prev.filter((item) => item.kind === "user").length;
  const loadedUsers = loaded.filter((item) => item.kind === "user").length;
  if (prevUsers > loadedUsers) return prev;
  if (prev.length > loaded.length && prevUsers >= loadedUsers) return prev;
  return loaded;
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

export function extractLatestPlanFromChatItems(items: ChatItem[]): {
  reasoning?: string;
  subtasks?: string[];
  planNodes?: PlanNode[];
} | null {
  for (let i = items.length - 1; i >= 0; i--) {
    const item = items[i];
    if (item.kind !== "agent") continue;
    const ev = item.event;
    if (ev.type !== "plan" && ev.type !== "plan_progress") continue;
    const meta = ev.metadata || {};
    const planNodes = Array.isArray(meta.plan_nodes)
      ? (meta.plan_nodes as PlanNode[])
      : undefined;
    const subtasks = Array.isArray(meta.subtasks) ? (meta.subtasks as string[]) : undefined;
    const reasoning = typeof meta.reasoning === "string" ? meta.reasoning : undefined;
    if (!planNodes?.length && !subtasks?.length && !reasoning) continue;
    return { reasoning, subtasks, planNodes };
  }
  return null;
}

export function pendingToPaused(pending: unknown): PausedPayload | null {
  if (!pending || typeof pending !== "object") return null;
  const p = pending as Record<string, unknown>;
  const kind = p.kind;
  if (kind !== "approval" && kind !== "ask_user" && kind !== "skill_proposal" && kind !== "step_limit") {
    return null;
  }
  const text = (key: string) => (typeof p[key] === "string" ? (p[key] as string) : undefined);
  return {
    type: "paused",
    kind,
    tool: text("tool"),
    arguments:
      p.arguments && typeof p.arguments === "object"
        ? (p.arguments as Record<string, unknown>)
        : undefined,
    question: text("question"),
    warning: typeof p.warning === "string" ? p.warning : p.warning === null ? null : undefined,
    reason: text("reason") ?? null,
    risk: text("risk") ?? null,
    trust_scope: text("trust_scope") ?? null,
  };
}
