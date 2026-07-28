import type { AgentEvent } from "../api/client";
import type { ChatItem } from "./chatTypes";

export const DEFAULT_ACTIVITY_LABEL = "Agent 正在处理…";
export const STARTUP_ACTIVITY_LABEL = "Agent 正在启动…";
export const IDLE_FALLBACK_LABEL = "仍在运行，请稍候…（模型/工具执行中）";

function planProgressFromItems(items: ChatItem[]): {
  current: number;
  total: number;
  task: string;
} | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const item = items[i];
    if (item.kind !== "agent") continue;
    const ev = item.event;
    if (ev.type === "plan_progress") {
      const meta = ev.metadata || {};
      const total = Number(meta.subtask_total) || 0;
      const done = Number(meta.completed_index) || 0;
      const subtasks = Array.isArray(meta.subtasks) ? (meta.subtasks as string[]) : [];
      const idx = Math.min(Math.max(done, 0), Math.max(subtasks.length - 1, 0));
      const task = subtasks[idx] || "";
      if (!total) return null;
      return { current: Math.min(done + 1, total), total, task };
    }
    if (ev.type === "plan") {
      const meta = ev.metadata || {};
      const subtasks = Array.isArray(meta.subtasks) ? (meta.subtasks as string[]) : [];
      const total = subtasks.length;
      if (!total) return null;
      return { current: 1, total, task: subtasks[0] || "" };
    }
  }
  return null;
}

function formatPlanPrefix(plan: { current: number; total: number; task: string }): string {
  const task = plan.task.length > 40 ? `${plan.task.slice(0, 37)}…` : plan.task;
  return task
    ? `Subtask ${plan.current}/${plan.total}: ${task}`
    : `Subtask ${plan.current}/${plan.total}`;
}

function labelFromEvent(ev: AgentEvent, planPrefix?: string): string | null {
  const meta = ev.metadata || {};
  const prefix = planPrefix ? `${planPrefix} — ` : "";

  if (ev.type === "approval_required") {
    return "等待确认…";
  }
  if (ev.type === "status" && ev.content) {
    return `${prefix}${String(ev.content)}`;
  }
  if (ev.type === "tool_call") {
    const step = meta.step !== undefined ? ` (step ${meta.step})` : "";
    return `${prefix}Running ${ev.content || "tool"}${step}...`;
  }
  if (ev.type === "thought_delta" || ev.type === "thought") {
    const text = String(ev.content || "").trim();
    if (text) {
      const snippet = text.length > 48 ? `${text.slice(0, 45)}…` : text;
      return `${prefix}Thinking: ${snippet}`;
    }
    return `${prefix}Thinking...`;
  }
  if (ev.type === "subagent_start") {
    const role = String(meta.role || "subagent");
    const task = String(ev.content || "").trim();
    return task ? `${prefix}Sub-agent (${role}): ${task}` : `${prefix}Sub-agent (${role}) starting...`;
  }
  if (ev.type === "observe") {
    return `${prefix}Observing results...`;
  }
  if (ev.type === "reflect") {
    const text = String(ev.content || "").trim();
    return text ? `${prefix}Reflecting: ${text.slice(0, 48)}` : `${prefix}Reflecting...`;
  }
  return null;
}

/** Scan all items (including hidden events) for the latest meaningful agent activity. */
export function deriveLiveActivity(items: ChatItem[], streamBusy: boolean): string | null {
  if (!streamBusy || !items.length) return null;

  const plan = planProgressFromItems(items);
  const planPrefix = plan ? formatPlanPrefix(plan) : undefined;

  const priority = [
    "approval_required",
    "status",
    "tool_call",
    "thought_delta",
    "thought",
    "subagent_start",
    "observe",
    "reflect",
  ];
  for (const type of priority) {
    for (let i = items.length - 1; i >= 0; i -= 1) {
      const item = items[i];
      if (item.kind !== "agent" || item.event.type !== type) continue;
      const label = labelFromEvent(item.event, planPrefix);
      if (label) return label;
    }
  }

  if (planPrefix) return `${planPrefix}…`;
  return DEFAULT_ACTIVITY_LABEL;
}

let itemCounter = 0;
export function nextStreamItemId(prefix: string): string {
  itemCounter += 1;
  return `${prefix}-${itemCounter}-${Date.now()}`;
}

export function mergeAgentEventIntoMessages(prev: ChatItem[], ev: AgentEvent): ChatItem[] {
  if (ev.type === "thought_delta") {
    const last = prev[prev.length - 1];
    if (last?.kind === "agent" && last.event.type === "thought_delta") {
      return [
        ...prev.slice(0, -1),
        {
          ...last,
          event: {
            ...last.event,
            content: String(last.event.content || "") + String(ev.content || ""),
            metadata: ev.metadata ?? last.event.metadata,
          },
          at: Date.now(),
        },
      ];
    }
    return [
      ...prev,
      {
        kind: "agent",
        id: nextStreamItemId("stream"),
        event: {
          type: "thought_delta",
          content: String(ev.content || ""),
          metadata: ev.metadata || {},
        },
        at: Date.now(),
      },
    ];
  }
  if (ev.type === "tool_output") {
    const last = prev[prev.length - 1];
    if (last?.kind === "agent" && last.event.type === "tool_output") {
      return [
        ...prev.slice(0, -1),
        {
          ...last,
          event: {
            ...last.event,
            content: String(last.event.content || "") + String(ev.content || ""),
            metadata: ev.metadata ?? last.event.metadata,
          },
          at: Date.now(),
        },
      ];
    }
    return [
      ...prev,
      {
        kind: "agent",
        id: nextStreamItemId("stream"),
        event: {
          type: "tool_output",
          content: String(ev.content || ""),
          metadata: ev.metadata || {},
        },
        at: Date.now(),
      },
    ];
  }
  if (ev.type === "tool_result") {
    // Drop live stdout preview once the final tool_result arrives.
    let end = prev.length;
    while (end > 0) {
      const item = prev[end - 1];
      if (item.kind === "agent" && item.event.type === "tool_output") {
        end -= 1;
        continue;
      }
      break;
    }
    const base = end < prev.length ? prev.slice(0, end) : prev;
    return [
      ...base,
      { kind: "agent", id: nextStreamItemId("agent"), event: ev, at: Date.now() },
    ];
  }
  if (ev.type === "thought") {
    const last = prev[prev.length - 1];
    if (last?.kind === "agent" && last.event.type === "thought_delta") {
      return [
        ...prev.slice(0, -1),
        { kind: "agent", id: nextStreamItemId("agent"), event: ev, at: Date.now() },
      ];
    }
  }
  return [
    ...prev,
    { kind: "agent", id: nextStreamItemId("agent"), event: ev, at: Date.now() },
  ];
}
