import type { AgentEvent } from "../api/client";
import type { MessageKey, TranslateFn } from "../i18n";
import { roleDisplayName, toolLabel } from "../i18n/toolLabels";
import {
  derivePlanDisplayFromItems,
  formatPlanActivityPrefix,
  itemsSinceLastUser,
} from "./planProgress";
import type { ChatItem } from "./chatTypes";
import { nextStreamItemId } from "./chatItemId";
import { mergeFinalWithTurnThought, turnThoughtBeforeIndex } from "./userVisibleReply";

export { nextStreamItemId } from "./chatItemId";

export const ACTIVITY_LABEL_KEYS = {
  default: "activity.default",
  startup: "activity.startup",
  idleFallback: "activity.idleFallback",
} as const satisfies Record<string, MessageKey>;

/** @deprecated use ACTIVITY_LABEL_KEYS with translate */
export const DEFAULT_ACTIVITY_LABEL = "Agent is working…";
/** @deprecated use ACTIVITY_LABEL_KEYS with translate */
export const STARTUP_ACTIVITY_LABEL = "Agent is starting…";
/** @deprecated use ACTIVITY_LABEL_KEYS with translate */
export const IDLE_FALLBACK_LABEL = "Still running, please wait…";

const NO_WAIT_SUFFIX_TYPES = new Set([
  "status",
  "tool_call",
  "tool_output",
  "subagent_start",
  "approval_required",
]);

function lastAgentItemAt(items: ChatItem[]): number | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    if (items[i].kind === "agent") return items[i].at;
  }
  return null;
}

/** After this many seconds without any agent event, the run is probably wedged. */
export const STUCK_HINT_AFTER_SECONDS = 600;

/** Human-readable duration: 42s, 12m30s, 20h19m — never a bare "73163s". */
export function formatWaitDuration(seconds: number): string {
  const s = Math.max(1, Math.floor(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const remS = s % 60;
  if (m < 60) return remS ? `${m}m${remS}s` : `${m}m`;
  const h = Math.floor(m / 60);
  const remM = m % 60;
  return remM ? `${h}h${remM}m` : `${h}h`;
}

export function lastAgentWaitSeconds(items: ChatItem[], now = Date.now()): number | null {
  const at = lastAgentItemAt(items);
  if (at === null) return null;
  return Math.max(1, Math.floor((now - at) / 1000));
}

export function formatWaitSuffix(
  items: ChatItem[],
  t?: TranslateFn,
  now = Date.now(),
): string | null {
  const seconds = lastAgentWaitSeconds(items, now);
  if (seconds === null) return null;
  const duration = formatWaitDuration(seconds);
  const base = t ? t("activity.waiting", { seconds: duration }) : `(${duration})`;
  if (seconds >= STUCK_HINT_AFTER_SECONDS) {
    const stuck = t ? t("activity.stuckHint") : "seems stuck — try stopping and resending";
    return `${base} · ${stuck}`;
  }
  return base;
}

export type DeriveLiveActivityOptions = {
  awaitingApproval?: boolean;
  planMode?: boolean;
};

function planProgressFromItems(items: ChatItem[], planMode?: boolean) {
  return derivePlanDisplayFromItems(items, { currentTurnOnly: true, planMode });
}

function labelFromEvent(ev: AgentEvent, t?: TranslateFn, planPrefix?: string): string | null {
  const meta = ev.metadata || {};
  const prefix = planPrefix ? `${planPrefix} — ` : "";

  if (ev.type === "approval_required") {
    return t ? t("activity.waitingForApproval") : "Waiting for approval…";
  }
  if (ev.type === "status" && ev.content) {
    return `${prefix}${String(ev.content)}`;
  }
  if (ev.type === "tool_output") {
    const tool = toolLabel(String(meta.tool || "run_command"), t);
    const text = String(ev.content || "").trim();
    const lines = text.split("\n").filter(Boolean);
    const tail = lines.length ? lines[lines.length - 1] : "";
    const snippet = tail.length > 40 ? `${tail.slice(0, 37)}…` : tail;
    if (snippet) {
      return t
        ? `${prefix}${t("activity.toolOutput", { tool, snippet })}`
        : `${prefix}${tool} output: ${snippet}`;
    }
    return t ? `${prefix}${t("activity.runningTool", { tool })}` : `${prefix}Running ${tool}…`;
  }
  if (ev.type === "tool_call") {
    const rawTool = String(ev.content || "tool");
    const tool = toolLabel(rawTool, t);
    const step = meta.step !== undefined ? ` · step ${meta.step}` : "";
    if (t && meta.step !== undefined) {
      return `${prefix}${t("activity.callingToolStep", {
        tool,
        step: Number(meta.step),
      })}`;
    }
    return t
      ? `${prefix}${t("activity.callingTool", { tool })}`
      : `${prefix}Calling ${rawTool}${step}…`;
  }
  if (ev.type === "thought_delta" || ev.type === "thought") {
    const text = String(ev.content || "").trim();
    if (text) {
      const snippet = text.length > 48 ? `${text.slice(0, 45)}…` : text;
      return t
        ? `${prefix}${t("activity.thinkingSnippet", { snippet })}`
        : `${prefix}Thinking: ${snippet}`;
    }
    return t ? `${prefix}${t("activity.thinking")}` : `${prefix}Thinking…`;
  }
  if (ev.type === "subagent_start") {
    const roleKey = String(meta.role || "general");
    const role = t ? roleDisplayName(roleKey, t) : roleKey;
    const task = String(ev.content || "").trim();
    if (task) {
      return t
        ? `${prefix}${t("activity.subagentTask", { role, task })}`
        : `${prefix}Sub-agent (${role}): ${task}`;
    }
    return t
      ? `${prefix}${t("activity.subagentStarting", { role })}`
      : `${prefix}Sub-agent (${role}) starting…`;
  }
  if (ev.type === "observe") {
    return t ? `${prefix}${t("activity.analyzing")}` : `${prefix}Analyzing results…`;
  }
  if (ev.type === "reflect") {
    const text = String(ev.content || "").trim();
    if (text) {
      return t
        ? `${prefix}${t("activity.reflectingSnippet", { snippet: text.slice(0, 48) })}`
        : `${prefix}Reflecting: ${text.slice(0, 48)}`;
    }
    return t ? `${prefix}${t("activity.reflecting")}` : `${prefix}Reflecting…`;
  }
  return null;
}

export function deriveLiveActivity(
  items: ChatItem[],
  streamBusy: boolean,
  t?: TranslateFn,
  now = Date.now(),
  options?: DeriveLiveActivityOptions,
): string | null {
  if (!streamBusy || !items.length) return null;

  const scopedItems = itemsSinceLastUser(items);
  const plan = planProgressFromItems(items, options?.planMode);
  const planPrefix = plan ? formatPlanActivityPrefix(plan, t) : undefined;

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
    if (type === "approval_required" && !options?.awaitingApproval) continue;
    for (let i = scopedItems.length - 1; i >= 0; i -= 1) {
      const item = scopedItems[i];
      if (item.kind !== "agent" || item.event.type !== type) continue;
      // Progress pings ("waiting for the model…", "tool still running…") only describe what is
      // happening *right now*, so they count only while they are the newest event. Otherwise a
      // stale ping would keep the live line frozen on an already finished tool.
      if (
        type === "status" &&
        item.event.metadata?.transient === true &&
        i !== scopedItems.length - 1
      ) {
        continue;
      }
      const label = labelFromEvent(item.event, t, planPrefix);
      if (label) {
        if (!NO_WAIT_SUFFIX_TYPES.has(type)) {
          const wait = formatWaitSuffix(items, t, now);
          if (wait && now - item.at >= 4000) {
            return `${label} ${wait}`;
          }
        }
        return label;
      }
    }
  }

  if (planPrefix) return `${planPrefix}…`;
  const wait = formatWaitSuffix(items, t, now);
  const defaultLabel = t ? t(ACTIVITY_LABEL_KEYS.default) : DEFAULT_ACTIVITY_LABEL;
  if (wait && wait !== t?.("activity.waiting", { seconds: "1s" }) && wait !== "(1s)") {
    return `${defaultLabel} ${wait}`;
  }
  return defaultLabel;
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
  if (ev.type === "plan_progress") {
    const last = prev[prev.length - 1];
    if (last?.kind === "agent" && last.event.type === "plan_progress") {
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
  if (ev.type === "final") {
    let lastUserIdx = -1;
    for (let i = prev.length - 1; i >= 0; i -= 1) {
      if (prev[i].kind === "user") {
        lastUserIdx = i;
        break;
      }
    }
    const thought = turnThoughtBeforeIndex(prev, prev.length);
    const mergedContent = mergeFinalWithTurnThought(String(ev.content ?? ""), thought);
    const finalEv: AgentEvent =
      mergedContent !== String(ev.content ?? "").trim()
        ? {
            ...ev,
            content: mergedContent,
            metadata: { ...(ev.metadata || {}), promoted_from_thought: true },
          }
        : ev;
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
      { kind: "agent", id: nextStreamItemId("agent"), event: finalEv, at: Date.now() },
    ];
  }
  return [
    ...prev,
    { kind: "agent", id: nextStreamItemId("agent"), event: ev, at: Date.now() },
  ];
}
