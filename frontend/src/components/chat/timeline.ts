import type { AgentEvent } from "../../api/client";
import type { ChatItem } from "../../lib/chatTypes";
import type { TranslateFn } from "../../i18n";
import { roleDescription, roleDisplayName } from "../../i18n/toolLabels";
import type { SubagentCardState } from "../SubagentSpawnCard";
import { shouldPromoteThoughtToFinal } from "../../lib/userVisibleReply";

const SPAWN_TOOLS = new Set(["spawn_subagent", "spawn_subagents"]);

const HIDDEN_EVENT_TYPES = new Set(["usage", "checkpoint", "approval_required", "plan_progress"]);

/** Events that describe the *process* of a turn — merged into one compact timeline. */
const STEP_EVENT_TYPES = new Set([
  "thought",
  "thought_delta",
  "tool_call",
  "tool_result",
  "tool_output",
  "status",
  "observe",
  "reflect",
  "replan",
]);

function cardKey(role: string, runId?: string, task?: string): string {
  if (runId) return runId;
  return `${role}:${task || ""}`;
}

function findCardKey(
  cards: Map<string, SubagentCardState>,
  opts: { role: string; runId?: string; task?: string; runningOnly?: boolean }
): string | undefined {
  const { role, runId, task, runningOnly = false } = opts;

  if (runId) {
    if (cards.has(runId)) return runId;
    for (const [key, card] of cards) {
      if (card.runId === runId) return key;
    }
  }

  if (task) {
    const taskKey = cardKey(role, undefined, task);
    if (cards.has(taskKey)) {
      const card = cards.get(taskKey)!;
      if (!runningOnly || card.status === "running") return taskKey;
    }
  }

  let lastMatch: string | undefined;
  for (const [key, card] of cards) {
    if (card.role !== role) continue;
    if (runningOnly && card.status !== "running") continue;
    lastMatch = key;
  }
  return lastMatch;
}

function applySubagentEvent(
  cards: Map<string, SubagentCardState>,
  ev: AgentEvent,
  inserted: Set<string>,
  render: TimelineRenderItem[],
  t: TranslateFn,
): void {
  const meta = (ev.metadata || {}) as Record<string, unknown>;

  const insertCard = (key: string) => {
    if (!inserted.has(key) && cards.has(key)) {
      inserted.add(key);
      render.push({ type: "subagent", cardKey: key });
    }
  };

  const rekeyCard = (oldKey: string, newKey: string) => {
    if (oldKey === newKey || !cards.has(oldKey)) return;
    const card = cards.get(oldKey);
    if (!card) return;
    cards.delete(oldKey);
    cards.set(newKey, { ...card, key: newKey });
    if (inserted.has(oldKey)) {
      inserted.delete(oldKey);
      inserted.add(newKey);
      for (const node of render) {
        if (node.type === "subagent" && node.cardKey === oldKey) {
          node.cardKey = newKey;
        }
      }
    }
  };

  if (ev.type === "tool_call" && SPAWN_TOOLS.has(ev.content)) {
    const args = (meta.arguments || {}) as Record<string, unknown>;
    if (ev.content === "spawn_subagent") {
      const role = String(args.role || "general");
      const task = String(args.task || "");
      const key = cardKey(role, undefined, task);
      if (!cards.has(key)) {
        cards.set(key, {
          key,
          role,
          displayName: roleDisplayName(role, t),
          roleDescription: roleDescription(role, t),
          task,
          status: "running",
          steps: [],
        });
      }
      insertCard(key);
    } else if (ev.content === "spawn_subagents") {
      const tasks = Array.isArray(args.tasks) ? args.tasks : [];
      for (const item of tasks) {
        if (!item || typeof item !== "object") continue;
        const spec = item as Record<string, unknown>;
        const role = String(spec.role || "general");
        const task = String(spec.task || "");
        const key = cardKey(role, undefined, task);
        if (!cards.has(key)) {
          cards.set(key, {
            key,
            role,
            displayName: roleDisplayName(role, t),
            roleDescription: roleDescription(role, t),
            task,
            status: "running",
            steps: [],
          });
        }
        insertCard(key);
      }
    }
    return;
  }

  if (ev.type === "subagent_start") {
    const role = String(meta.role || "general");
    const runId = meta.run_id ? String(meta.run_id) : undefined;
    const task = ev.content;
    const placeholderKey = cardKey(role, undefined, task);
    const key = cardKey(role, runId, task);
    const placeholder = placeholderKey !== key ? cards.get(placeholderKey) : undefined;
    if (placeholder) {
      cards.delete(placeholderKey);
      rekeyCard(placeholderKey, key);
    }
    cards.set(key, {
      key,
      role,
      displayName: roleDisplayName(role, t),
      roleDescription: roleDescription(role, t),
      task,
      status: "running",
      runId,
      steps: placeholder?.steps || cards.get(key)?.steps || [],
    });
    insertCard(key);
    return;
  }

  if (ev.type === "subagent_done") {
    const role = String(meta.role || "general");
    const runId = meta.run_id ? String(meta.run_id) : undefined;
    const key =
      findCardKey(cards, { role, runId, task: ev.content, runningOnly: true }) ||
      findCardKey(cards, { role, runId, task: ev.content }) ||
      cardKey(role, runId, ev.content);
    const existing = cards.get(key);
    const success = meta.success !== false;
    cards.set(key, {
      key,
      role,
      displayName: existing?.displayName || roleDisplayName(role, t),
      roleDescription: existing?.roleDescription || roleDescription(role, t),
      task: existing?.task || ev.content,
      status: success ? "done" : "failed",
      runId: runId || existing?.runId,
      steps: existing?.steps || [],
    });
    if (!inserted.has(key)) {
      insertCard(key);
    }
    return;
  }

  if (ev.type === "subagent_step") {
    const role = String(meta.role || "general");
    const runId = meta.run_id ? String(meta.run_id) : undefined;
    const key = findCardKey(cards, { role, runId, runningOnly: true });
    if (!key) return;
    const existing = cards.get(key);
    if (!existing) return;
    existing.steps.push({
      content: ev.content,
      subType: meta.sub_type ? String(meta.sub_type) : undefined,
    });
    cards.set(key, existing);
  }
}

export type TimelineRenderItem =
  | { type: "user"; id: string; content: string }
  | { type: "agent"; id: string; event: AgentEvent }
  | { type: "activity"; id: string; steps: { id: string; event: AgentEvent }[] }
  | { type: "subagent"; cardKey: string };

export function buildTimeline(items: ChatItem[], t: TranslateFn): {
  render: TimelineRenderItem[];
  cards: Map<string, SubagentCardState>;
} {
  const cards = new Map<string, SubagentCardState>();
  const inserted = new Set<string>();
  const render: TimelineRenderItem[] = [];
  let pendingSteps: { id: string; event: AgentEvent }[] = [];

  const flushSteps = () => {
    if (!pendingSteps.length) return;
    render.push({
      type: "activity",
      id: `activity-${pendingSteps[0].id}`,
      steps: pendingSteps,
    });
    pendingSteps = [];
  };

  for (let index = 0; index < items.length; index += 1) {
    const item = items[index];
    if (item.kind === "user") {
      flushSteps();
      render.push({ type: "user", id: item.id, content: item.content });
      continue;
    }

    const ev = item.event;
    const isStep = STEP_EVENT_TYPES.has(ev.type) && !shouldSkipAgentEvent(ev);
    const createsCard =
      ev.type === "subagent_start" ||
      ev.type === "subagent_done" ||
      ev.type === "subagent_step" ||
      (ev.type === "tool_call" && SPAWN_TOOLS.has(ev.content));

    // Anything that is not part of the run-process rail ends the current cluster.
    if (!isStep && (createsCard || !shouldSkipAgentEvent(ev))) flushSteps();

    applySubagentEvent(cards, ev, inserted, render, t);

    if (shouldHideThoughtForFinal(items, index)) continue;
    if (isStep) {
      pendingSteps.push({ id: item.id, event: ev });
      continue;
    }
    if (!shouldSkipAgentEvent(ev)) {
      render.push({ type: "agent", id: item.id, event: ev });
    }
  }

  flushSteps();

  return { render, cards };
}

export function shouldSkipAgentEvent(ev: AgentEvent): boolean {
  if (HIDDEN_EVENT_TYPES.has(ev.type)) return true;
  // Progress pings (waiting for the model, tool still running…) only feed the live
  // activity line. Rendering them as rows produced a stream of duplicated, ticking lines.
  if (ev.type === "status" && ev.metadata?.transient === true) return true;
  if (ev.type === "subagent_start" || ev.type === "subagent_done" || ev.type === "subagent_step") {
    return true;
  }
  if (ev.type === "tool_call" && SPAWN_TOOLS.has(ev.content)) return true;
  if (ev.type === "plan") return true;
  if (ev.type === "plan_progress") return true;
  return false;
}

/** Hide thought bubbles once a substantial final answer exists in the same turn. */
function shouldHideThoughtForFinal(items: ChatItem[], index: number): boolean {
  const item = items[index];
  if (item.kind !== "agent") return false;
  const t = item.event.type;
  if (t !== "thought" && t !== "thought_delta") return false;
  const thoughtText = String(item.event.content ?? "").trim();
  for (let i = index + 1; i < items.length; i += 1) {
    const next = items[i];
    if (next.kind === "user") break;
    if (next.kind === "agent" && next.event.type === "final") {
      const finalText = String(next.event.content ?? "").trim();
      if (next.event.metadata?.promoted_from_thought) return true;
      if (shouldPromoteThoughtToFinal(finalText, thoughtText)) return true;
      if (finalText.length >= 120) return true;
      return false;
    }
  }
  return false;
}
