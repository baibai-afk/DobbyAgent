import type { AgentEvent } from "../api/client";
import type { ChatItem } from "./chatTypes";
import { nextStreamItemId } from "./chatItemId";

export { nextStreamItemId } from "./chatItemId";

export const DEFAULT_ACTIVITY_LABEL = "Agent 正在处理…";
export const STARTUP_ACTIVITY_LABEL = "Agent 正在启动…";
export const IDLE_FALLBACK_LABEL = "仍在运行，请稍候…";

function lastAgentItemAt(items: ChatItem[]): number | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    if (items[i].kind === "agent") return items[i].at;
  }
  return null;
}

export function formatWaitSuffix(items: ChatItem[], now = Date.now()): string | null {
  const at = lastAgentItemAt(items);
  if (at === null) return null;
  const seconds = Math.max(1, Math.floor((now - at) / 1000));
  return `${seconds}s`;
}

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
  if (ev.type === "tool_output") {
    const tool = String(meta.tool || "run_command");
    const text = String(ev.content || "").trim();
    const lines = text.split("\n").filter(Boolean);
    const tail = lines.length ? lines[lines.length - 1] : "";
    const snippet = tail.length > 40 ? `${tail.slice(0, 37)}…` : tail;
    return snippet ? `${prefix}${tool} 输出: ${snippet}` : `${prefix}正在执行 ${tool}…`;
  }
  if (ev.type === "tool_call") {
    const step = meta.step !== undefined ? ` · 第 ${meta.step} 步` : "";
    return `${prefix}正在调用 ${ev.content || "工具"}${step}…`;
  }
  if (ev.type === "thought_delta" || ev.type === "thought") {
    const text = String(ev.content || "").trim();
    if (text) {
      const snippet = text.length > 48 ? `${text.slice(0, 45)}…` : text;
      return `${prefix}思考中: ${snippet}`;
    }
    return `${prefix}思考中…`;
  }
  if (ev.type === "subagent_start") {
    const role = String(meta.role || "subagent");
    const task = String(ev.content || "").trim();
    return task ? `${prefix}子 Agent (${role}): ${task}` : `${prefix}子 Agent (${role}) 启动中…`;
  }
  if (ev.type === "observe") {
    return `${prefix}分析结果中…`;
  }
  if (ev.type === "reflect") {
    const text = String(ev.content || "").trim();
    return text ? `${prefix}反思: ${text.slice(0, 48)}` : `${prefix}反思中…`;
  }
  return null;
}

export function deriveLiveActivity(
  items: ChatItem[],
  streamBusy: boolean,
  now = Date.now()
): string | null {
  if (!streamBusy || !items.length) return null;

  const plan = planProgressFromItems(items);
  const planPrefix = plan ? formatPlanPrefix(plan) : undefined;

  const priority = [
    "approval_required",
    "status",
    "tool_output",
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
      if (label) {
        const wait = formatWaitSuffix(items, now);
        if (wait && now - item.at >= 4000) {
          return `${label}（已等待 ${wait}）`;
        }
        return label;
      }
    }
  }

  if (planPrefix) return `${planPrefix}…`;
  const wait = formatWaitSuffix(items, now);
  if (wait && wait !== "1s") {
    return `${DEFAULT_ACTIVITY_LABEL}（已等待 ${wait}）`;
  }
  return DEFAULT_ACTIVITY_LABEL;
}

export function mergeAgentEventIntoMessages(prev: ChatItem[], ev: AgentEvent): ChatItem[] {
  if (ev.type === "status") {
    const last = prev[prev.length - 1];
    if (last?.kind === "agent" && last.event.type === "status") {
      return [
        ...prev.slice(0, -1),
        {
          ...last,
          event: ev,
          at: Date.now(),
        },
      ];
    }
  }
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
    let lastUserIdx = -1;
    for (let i = prev.length - 1; i >= 0; i -= 1) {
      if (prev[i].kind === "user") {
        lastUserIdx = i;
        break;
      }
    }
    const kept: ChatItem[] = [];
    for (let i = 0; i < prev.length; i += 1) {
      const item = prev[i];
      if (i > lastUserIdx && item.kind === "agent" && item.event.type === "thought_delta") {
        continue;
      }
      kept.push(item);
    }
    return [
      ...kept,
      { kind: "agent", id: nextStreamItemId("agent"), event: ev, at: Date.now() },
    ];
  }
  if (ev.type === "final") {
    let lastUserIdx = -1;
    for (let i = prev.length - 1; i >= 0; i -= 1) {
      if (prev[i].kind === "user") {
        lastUserIdx = i;
        break;
      }
    }
    const kept: ChatItem[] = [];
    for (let i = 0; i < prev.length; i += 1) {
      const item = prev[i];
      if (i > lastUserIdx && item.kind === "agent" && item.event.type === "final") {
        continue;
      }
      kept.push(item);
    }
    return [
      ...kept,
      { kind: "agent", id: nextStreamItemId("agent"), event: ev, at: Date.now() },
    ];
  }
  return [
    ...prev,
    { kind: "agent", id: nextStreamItemId("agent"), event: ev, at: Date.now() },
  ];
}
