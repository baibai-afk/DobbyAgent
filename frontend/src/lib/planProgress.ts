import type { TranslateFn } from "../i18n";
import type { ChatItem } from "./chatTypes";

export type PlanNode = {
  id: string;
  task: string;
  deps?: string[];
  status?: string;
};

export type PlanDisplay = {
  activeNodeId?: string;
  stepNumber: number;
  total: number;
  task: string;
  planNodes?: PlanNode[];
  subtasks?: string[];
  reasoning?: string;
  completedIndex?: number;
};

export type PlanStepRow = {
  key: string;
  badge: string;
  task: string;
  status: "done" | "active" | "pending" | "skipped";
};

function parsePlanNodes(raw: unknown): PlanNode[] | undefined {
  if (!Array.isArray(raw)) return undefined;
  const nodes = raw
    .map((entry) => {
      if (!entry || typeof entry !== "object") return null;
      const node = entry as Record<string, unknown>;
      const id = String(node.id || "").trim();
      if (!id) return null;
      return {
        id,
        task: String(node.task || ""),
        deps: Array.isArray(node.deps) ? node.deps.map(String) : undefined,
        status: node.status ? String(node.status) : undefined,
      } as PlanNode;
    })
    .filter((node): node is PlanNode => node !== null);
  return nodes.length ? nodes : undefined;
}

export function topologicalOrder(nodes: PlanNode[]): PlanNode[] {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const indegree = new Map<string, number>();
  for (const node of nodes) indegree.set(node.id, 0);
  for (const node of nodes) {
    for (const dep of node.deps || []) {
      if (byId.has(dep)) indegree.set(node.id, (indegree.get(node.id) || 0) + 1);
    }
  }
  const ready = [...indegree.entries()]
    .filter(([, degree]) => degree === 0)
    .map(([id]) => id)
    .sort();
  const ordered: PlanNode[] = [];
  while (ready.length) {
    const current = ready.shift()!;
    ordered.push(byId.get(current)!);
    for (const node of nodes) {
      if (!(node.deps || []).includes(current)) continue;
      const next = (indegree.get(node.id) || 0) - 1;
      indegree.set(node.id, next);
      if (next === 0) ready.push(node.id);
    }
    ready.sort();
  }
  return ordered.length === nodes.length ? ordered : nodes;
}

function planDisplayFromMetadata(meta: Record<string, unknown>, eventType: string): PlanDisplay | null {
  const planNodes = parsePlanNodes(meta.plan_nodes);
  const subtasks = Array.isArray(meta.subtasks) ? (meta.subtasks as string[]) : [];
  const total =
    Number(meta.subtask_total) || planNodes?.length || subtasks.length || 0;
  if (!total) return null;

  const activeNodeId = meta.active_node_id ? String(meta.active_node_id) : undefined;
  const activeStepNumber =
    meta.active_step_number !== undefined ? Number(meta.active_step_number) : undefined;

  if (planNodes?.length) {
    const ordered = topologicalOrder(planNodes);
    let focus =
      (activeNodeId ? planNodes.find((node) => node.id === activeNodeId) : undefined) ||
      planNodes.find((node) => node.status === "active") ||
      ordered.find((node) => node.status === "pending") ||
      ordered[0];
    let stepNumber = activeStepNumber && activeStepNumber > 0 ? activeStepNumber : 0;
    if (!stepNumber && focus) {
      const idx = ordered.findIndex((node) => node.id === focus!.id);
      stepNumber = idx >= 0 ? idx + 1 : 1;
    }
    if (!stepNumber) {
      const done = planNodes.filter((node) => node.status === "done" || node.status === "skipped").length;
      stepNumber = Math.min(done + 1, total);
    }
    const reasoning = meta.reasoning ? String(meta.reasoning).trim() : undefined;
    return {
      activeNodeId: focus?.id,
      stepNumber,
      total,
      task: focus?.task || "",
      planNodes,
      subtasks: subtasks.length ? subtasks : undefined,
      reasoning: reasoning || undefined,
      completedIndex: Number(meta.completed_index) || 0,
    };
  }

  const done = Number(meta.completed_index) || 0;
  const idx = Math.min(Math.max(done, 0), Math.max(subtasks.length - 1, 0));
  const reasoning = meta.reasoning ? String(meta.reasoning).trim() : undefined;
  return {
    stepNumber: eventType === "plan" ? 1 : Math.min(done + 1, total),
    total,
    task: subtasks[idx] || subtasks[0] || "",
    subtasks: subtasks.length ? subtasks : undefined,
    reasoning: reasoning || undefined,
    completedIndex: done,
  };
}

export function planStepsForDisplay(plan: PlanDisplay): PlanStepRow[] {
  if (plan.planNodes?.length) {
    const ordered = topologicalOrder(plan.planNodes);
    const hasDagIds = ordered.some((node) => /^n\d+$/i.test(node.id));
    return ordered.map((node, index) => {
      let status: PlanStepRow["status"] = "pending";
      if (node.status === "done") status = "done";
      else if (node.status === "skipped") status = "skipped";
      else if (node.status === "active" || node.id === plan.activeNodeId) status = "active";
      return {
        key: node.id,
        badge: planNodeBadgeLabel(node, index, hasDagIds),
        task: node.task,
        status,
      };
    });
  }
  const tasks = plan.subtasks || [];
  if (!tasks.length) {
    return [{ key: "1", badge: "1", task: plan.task, status: "active" }];
  }
  const doneCount = plan.completedIndex ?? Math.max(0, plan.stepNumber - 1);
  return tasks.map((task, index) => ({
    key: String(index + 1),
    badge: String(index + 1),
    task,
    status: index < doneCount ? "done" : index === doneCount ? "active" : "pending",
  }));
}

export function itemsSinceLastUser(items: ChatItem[]): ChatItem[] {
  let lastUserIdx = -1;
  for (let i = items.length - 1; i >= 0; i -= 1) {
    if (items[i].kind === "user") {
      lastUserIdx = i;
      break;
    }
  }
  return lastUserIdx >= 0 ? items.slice(lastUserIdx + 1) : items;
}

export type DerivePlanDisplayOptions = {
  currentTurnOnly?: boolean;
  planMode?: boolean;
};

export function derivePlanDisplayFromItems(
  items: ChatItem[],
  options?: DerivePlanDisplayOptions
): PlanDisplay | null {
  const scoped = options?.currentTurnOnly ? itemsSinceLastUser(items) : items;
  for (let i = scoped.length - 1; i >= 0; i -= 1) {
    const item = scoped[i];
    if (item.kind !== "agent") continue;
    const ev = item.event;
    if (ev.type !== "plan_progress" && ev.type !== "plan") continue;
    const display = planDisplayFromMetadata((ev.metadata || {}) as Record<string, unknown>, ev.type);
    if (display) {
      if (options?.planMode === false) {
        const meta = (ev.metadata || {}) as Record<string, unknown>;
        if (!meta.forced) return null;
      }
      return display;
    }
  }
  return null;
}

export function formatPlanActivityPrefix(plan: PlanDisplay, t?: TranslateFn): string {
  const task = plan.task.length > 40 ? `${plan.task.slice(0, 37)}…` : plan.task;
  if (t) {
    if (plan.activeNodeId && task) {
      return t("activity.planWithNodeAndTask", {
        nodeId: plan.activeNodeId,
        current: plan.stepNumber,
        total: plan.total,
        task,
      });
    }
    if (plan.activeNodeId) {
      return t("activity.planWithNode", {
        nodeId: plan.activeNodeId,
        current: plan.stepNumber,
        total: plan.total,
      });
    }
    return task
      ? t("activity.subtaskWithName", {
          current: plan.stepNumber,
          total: plan.total,
          task,
        })
      : t("activity.subtask", { current: plan.stepNumber, total: plan.total });
  }
  if (plan.activeNodeId && task) {
    return `Plan ${plan.activeNodeId} (${plan.stepNumber}/${plan.total}): ${task}`;
  }
  if (plan.activeNodeId) {
    return `Plan ${plan.activeNodeId} (${plan.stepNumber}/${plan.total})`;
  }
  return task
    ? `Subtask ${plan.stepNumber}/${plan.total}: ${task}`
    : `Subtask ${plan.stepNumber}/${plan.total}`;
}

export function formatPlanProgressLabel(plan: PlanDisplay, t: TranslateFn): string {
  if (plan.activeNodeId) {
    return t("chat.planProgress.withNodeId", {
      nodeId: plan.activeNodeId,
      current: plan.stepNumber,
      total: plan.total,
    });
  }
  return t("chat.planProgress.label", { current: plan.stepNumber, total: plan.total });
}

export function planNodeBadgeLabel(node: PlanNode, index: number, hasDagIds: boolean): string {
  if (node.status === "done" || node.status === "skipped") return "✓";
  if (hasDagIds && node.id) return node.id;
  return String(index + 1);
}
