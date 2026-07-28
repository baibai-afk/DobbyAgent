import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { AgentEvent, PausedPayload } from "../api/client";
import { SubagentSpawnCard, type SubagentCardState } from "./SubagentSpawnCard";
import { DEFAULT_ACTIVITY_LABEL, deriveLiveActivity } from "../lib/chatActivity";
import type { ChatItem } from "../lib/chatTypes";

export type { ChatItem } from "../lib/chatTypes";

const TYPE_LABEL: Record<string, string> = {
  thought: "思考",
  thought_delta: "思考中",
  tool_call: "工具",
  tool_result: "结果",
  tool_output: "输出",
  final: "完成",
  error: "错误",
  status: "状态",
  observe: "观察",
  reflect: "反思",
  replan: "重规划",
  goal_status: "Goal 状态",
  goal_resume: "Goal 继续",
  plan: "计划",
  subagent_start: "子 Agent",
  subagent_done: "子 Agent",
  subagent_step: "子 Agent 步骤",
  interrupted: "已中断",
};

const SPAWN_TOOLS = new Set(["spawn_subagent", "spawn_subagents"]);

const HIDDEN_EVENT_TYPES = new Set(["usage", "checkpoint", "approval_required", "plan_progress"]);

function derivePlanProgress(items: ChatItem[]): {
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

function PlanProgressBar({
  current,
  total,
  task,
}: {
  current: number;
  total: number;
  task: string;
}) {
  const label = task.length > 40 ? `${task.slice(0, 37)}…` : task;
  return (
    <div className="rounded-lg border border-violet-200 bg-violet-50/70 px-3 py-2 text-xs text-violet-900">
      <span className="font-medium">
        Plan {current}/{total}
      </span>
      {label ? <span className="text-violet-700"> · 当前：{label}</span> : null}
    </div>
  );
}

const COLLAPSIBLE_EVENT_TYPES = new Set([
  "thought",
  "thought_delta",
  "tool_call",
  "tool_result",
  "tool_output",
  "status",
]);

const ROLE_DESCRIPTIONS: Record<string, string> = {
  explorer: "调研与只读探索：查找文件、阅读代码、收集事实。",
  coder: "实现：编辑文件、运行命令与 Python。",
  reviewer: "审查：阅读文件并提供反馈，不做修改。",
  planner: "规划：阅读代码结构并输出步骤计划。",
  general: "通用执行，除嵌套子 Agent 外可用大多数工具。",
  retriever: "检索：搜索工作区与知识库，收集带引用的证据。",
  validator: "验证：交叉核对结论，标记冲突。",
  creative: "创意：头脑风暴、草稿与多媒体方案。",
  ops: "运维：运行命令、调度任务与基础设施维护。",
};

const ROLE_DISPLAY_NAMES: Record<string, string> = {
  explorer: "探索者",
  coder: "编码者",
  reviewer: "审查者",
  planner: "规划者",
  general: "通用 Agent",
  retriever: "检索者",
  validator: "验证者",
  creative: "创意者",
  ops: "运维者",
};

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
  render: TimelineRenderItem[]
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
          displayName: ROLE_DISPLAY_NAMES[role] || role,
          roleDescription: ROLE_DESCRIPTIONS[role] || ROLE_DESCRIPTIONS.general,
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
            displayName: ROLE_DISPLAY_NAMES[role] || role,
            roleDescription: ROLE_DESCRIPTIONS[role] || ROLE_DESCRIPTIONS.general,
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
      displayName: String(meta.display_name || ROLE_DISPLAY_NAMES[role] || role),
      roleDescription: String(
        meta.role_description || ROLE_DESCRIPTIONS[role] || ROLE_DESCRIPTIONS.general
      ),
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
      displayName: String(
        meta.display_name || existing?.displayName || ROLE_DISPLAY_NAMES[role] || role
      ),
      roleDescription: String(
        meta.role_description ||
          existing?.roleDescription ||
          ROLE_DESCRIPTIONS[role] ||
          ROLE_DESCRIPTIONS.general
      ),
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

type TimelineRenderItem =
  | { type: "user"; id: string; content: string }
  | { type: "agent"; id: string; event: AgentEvent }
  | { type: "subagent"; cardKey: string };

function buildTimeline(items: ChatItem[]): {
  render: TimelineRenderItem[];
  cards: Map<string, SubagentCardState>;
} {
  const cards = new Map<string, SubagentCardState>();
  const inserted = new Set<string>();
  const render: TimelineRenderItem[] = [];

  for (let index = 0; index < items.length; index += 1) {
    const item = items[index];
    if (item.kind === "user") {
      render.push({ type: "user", id: item.id, content: item.content });
      continue;
    }

    applySubagentEvent(cards, item.event, inserted, render);

    if (shouldHideThoughtForFinal(items, index)) continue;
    if (!shouldSkipAgentEvent(item.event)) {
      render.push({ type: "agent", id: item.id, event: item.event });
    }
  }

  return { render, cards };
}

export { deriveLiveActivity } from "../lib/chatActivity";

export function shouldSkipAgentEvent(ev: AgentEvent): boolean {
  if (HIDDEN_EVENT_TYPES.has(ev.type)) return true;
  if (ev.type === "subagent_start" || ev.type === "subagent_done" || ev.type === "subagent_step") {
    return true;
  }
  if (ev.type === "tool_call" && SPAWN_TOOLS.has(ev.content)) return true;
  if (ev.type === "plan") return true;
  if (ev.type === "plan_progress") return true;
  return false;
}

/** Hide thought bubbles once a final answer exists in the same turn (after last user). */
function shouldHideThoughtForFinal(items: ChatItem[], index: number): boolean {
  const item = items[index];
  if (item.kind !== "agent") return false;
  const t = item.event.type;
  if (t !== "thought" && t !== "thought_delta") return false;
  for (let i = index + 1; i < items.length; i += 1) {
    const next = items[i];
    if (next.kind === "user") break;
    if (next.kind === "agent" && next.event.type === "final") return true;
  }
  return false;
}

function formatDurationMs(ms: number): string {
  if (ms < 1000) return `${Math.max(1, Math.round(ms))}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function collapseSummary(ev: AgentEvent, durationMs?: number): string {
  const duration = durationMs !== undefined ? formatDurationMs(durationMs) : "";
  switch (ev.type) {
    case "thought":
    case "thought_delta":
      return duration ? `思考 ${duration}` : "思考";
    case "tool_call":
      return `调用 ${ev.content || "工具"}`;
    case "tool_result": {
      const ok = ev.metadata?.success !== false;
      const tool = String(ev.metadata?.tool || ev.content || "工具").split("\n")[0];
      return ok ? `结果 · ${tool}` : `失败 · ${tool}`;
    }
    case "status": {
      const text = String(ev.content || "").trim();
      if (text) return `状态 · ${text.slice(0, 48)}`;
      const hint = String(ev.metadata?.phase || ev.metadata?.tool || "处理中").trim();
      return `状态 · ${hint.slice(0, 48)}`;
    }
    default:
      return TYPE_LABEL[ev.type] || ev.type;
  }
}

function UserMessageBubble({ content }: { content: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-tr-md bg-gray-900 text-white px-4 py-2.5 text-sm whitespace-pre-wrap">
        {content}
      </div>
    </div>
  );
}

function AgentEventBubble({
  ev,
  collapsed,
  summary,
  expanded,
  onToggle,
  streaming = false,
}: {
  ev: AgentEvent;
  collapsed: boolean;
  summary: string;
  expanded: boolean;
  onToggle: () => void;
  streaming?: boolean;
}) {
  if (collapsed && !expanded) {
    return (
      <button
        type="button"
        onClick={onToggle}
        className="flex items-center gap-1.5 text-xs text-muted hover:text-gray-700 px-2 py-1 rounded-lg hover:bg-gray-50 w-full text-left"
      >
        <ChevronRight className="w-3.5 h-3.5 shrink-0" />
        <span>{summary}</span>
      </button>
    );
  }

  return (
    <div
      className={`rounded-xl border border-border bg-white p-3 text-sm ${
        ev.type === "final" ? "border-emerald-200 bg-emerald-50" : ""
      } ${ev.type === "error" ? "border-red-200 bg-red-50" : ""} ${
        ev.type === "interrupted" ? "border-amber-200 bg-amber-50" : ""
      } ${
        ev.type === "goal_status" || ev.type === "goal_resume"
          ? "border-emerald-200 bg-emerald-50/50"
          : ""
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-1">
        <div className="text-xs text-muted flex items-center gap-1.5">
          {streaming && (
            <span className="inline-block w-1.5 h-1.5 rounded-full bg-sky-500 animate-pulse" />
          )}
          {streaming && ev.type === "thought_delta"
            ? "回答中"
            : streaming && ev.type === "tool_output"
              ? "命令输出"
            : TYPE_LABEL[ev.type] || ev.type}
        </div>
        {COLLAPSIBLE_EVENT_TYPES.has(ev.type) && !streaming && (
          <button
            type="button"
            onClick={onToggle}
            className="text-xs text-muted hover:text-gray-700 flex items-center gap-0.5"
          >
            <ChevronDown className="w-3.5 h-3.5" />
            收起
          </button>
        )}
      </div>
      <pre className="whitespace-pre-wrap font-sans m-0">{String(ev.content ?? "")}</pre>
    </div>
  );
}

function StreamActivityRow({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-2 text-xs text-muted px-2 py-1">
      <span className="inline-flex gap-1">
        <span className="w-1.5 h-1.5 rounded-full bg-gray-400 animate-bounce [animation-delay:0ms]" />
        <span className="w-1.5 h-1.5 rounded-full bg-gray-400 animate-bounce [animation-delay:150ms]" />
        <span className="w-1.5 h-1.5 rounded-full bg-gray-400 animate-bounce [animation-delay:300ms]" />
      </span>
      <span>{label}</span>
    </div>
  );
}

function lastVisibleAgentItem(items: ChatItem[]): ChatItem | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const item = items[i];
    if (item.kind === "agent" && !shouldSkipAgentEvent(item.event)) return item;
  }
  return null;
}

function shouldShowActivityPulse(items: ChatItem[], streamBusy: boolean): boolean {
  return streamBusy && items.length > 0;
}

function buildAgentTimestamps(items: ChatItem[]): Map<string, number> {
  const times = new Map<string, number>();
  for (const item of items) {
    if (item.kind === "agent") {
      times.set(item.id, item.at);
    }
  }
  return times;
}

function agentDurationMs(
  id: string,
  items: ChatItem[],
  times: Map<string, number>,
  streamBusy: boolean
): number | undefined {
  const start = times.get(id);
  if (start === undefined) return undefined;
  let end: number | undefined;
  let seen = false;
  for (const item of items) {
    if (item.kind !== "agent" || shouldSkipAgentEvent(item.event)) continue;
    if (item.id === id) {
      seen = true;
      continue;
    }
    if (seen) {
      end = item.at;
      break;
    }
  }
  if (end === undefined) {
    if (streamBusy) return undefined;
    end = start;
  }
  return Math.max(0, end - start);
}

export function ChatMessageList({
  items,
  streamBusy = false,
  activityLabel,
}: {
  items: ChatItem[];
  streamBusy?: boolean;
  activityLabel?: string;
}) {
  const { render, cards } = useMemo(() => buildTimeline(items), [items]);
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set());
  const agentTimes = useMemo(() => buildAgentTimestamps(items), [items]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const lastVisibleAgentId = useMemo(() => lastVisibleAgentItem(items)?.id ?? null, [items]);
  const showActivityPulse = useMemo(
    () => shouldShowActivityPulse(items, streamBusy),
    [items, streamBusy]
  );
  const pulseLabel =
    activityLabel ?? deriveLiveActivity(items, streamBusy) ?? DEFAULT_ACTIVITY_LABEL;

  const planProgress = useMemo(() => derivePlanProgress(items), [items]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !items.length) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
    if (nearBottom || streamBusy) {
      bottomRef.current?.scrollIntoView({ behavior: streamBusy ? "auto" : "smooth" });
    }
  }, [items, streamBusy, render.length]);

  if (!items.length) return null;

  const toggleExpanded = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto px-6 py-4 space-y-3">
      {planProgress && (
        <PlanProgressBar
          current={planProgress.current}
          total={planProgress.total}
          task={planProgress.task}
        />
      )}
      {render.map((node) => {
        if (node.type === "user") {
          return <UserMessageBubble key={node.id} content={node.content} />;
        }
        if (node.type === "subagent") {
          const card = cards.get(node.cardKey);
          if (!card) return null;
          return <SubagentSpawnCard key={`card-${node.cardKey}`} card={card} />;
        }
        const ev = node.event;
        const collapsible = COLLAPSIBLE_EVENT_TYPES.has(ev.type);
        const isActive = streamBusy && node.id === lastVisibleAgentId;
        const keepExpandedDuringStream =
          streamBusy && (ev.type === "status" || ev.type === "tool_call");
        const collapsed = collapsible && !isActive && !keepExpandedDuringStream;
        const durationMs = agentDurationMs(node.id, items, agentTimes, streamBusy);
        const streaming =
          streamBusy &&
          isActive &&
          (ev.type === "thought_delta" || ev.type === "status" || ev.type === "tool_call");
        return (
          <AgentEventBubble
            key={node.id}
            ev={ev}
            collapsed={collapsed}
            summary={collapseSummary(ev, durationMs)}
            expanded={expandedIds.has(node.id)}
            onToggle={() => toggleExpanded(node.id)}
            streaming={streaming}
          />
        );
      })}
      {showActivityPulse && <StreamActivityRow label={pulseLabel} />}
      <div ref={bottomRef} className="h-px shrink-0" aria-hidden />
    </div>
  );
}

/** @deprecated use ChatMessageList */
export function ChatStream({ events }: { events: AgentEvent[] }) {
  const items: ChatItem[] = events.map((event, i) => ({
    kind: "agent",
    id: `agent-${i}`,
    event,
    at: Date.now(),
  }));
  return <ChatMessageList items={items} />;
}

function formatArguments(args: Record<string, unknown> | undefined): string {
  if (!args) return "";
  try {
    return JSON.stringify(args, null, 2);
  } catch {
    return String(args);
  }
}

export function ApprovalModal({
  paused,
  onApprove,
  onDeny,
  onAnswer,
}: {
  paused: PausedPayload;
  onApprove: (ok: boolean) => void;
  onDeny: () => void;
  onAnswer: (text: string) => void;
}) {
  const [answer, setAnswer] = useState("");

  if (paused.kind === "ask_user") {
    return (
      <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
        <div className="bg-white rounded-xl p-6 w-full max-w-md shadow-xl">
          <h3 className="font-semibold mb-2">Agent 提问</h3>
          <p className="text-sm text-gray-600 mb-4">
            {paused.question || String(paused.arguments?.question || "")}
          </p>
          <input
            className="w-full border border-border rounded-lg px-3 py-2 mb-3"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            placeholder="输入回答..."
          />
          <button
            className="w-full py-2 bg-accent text-white rounded-lg"
            onClick={() => onAnswer(answer)}
          >
            提交
          </button>
        </div>
      </div>
    );
  }

  const tool = paused.tool || "tool";
  const args = paused.arguments || {};
  const command = tool === "run_command" ? String(args.command || "") : "";
  const title = tool === "run_command" ? "命令审批" : "工具审批";

  return (
    <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
      <div className="bg-white rounded-xl p-6 w-full max-w-lg shadow-xl max-h-[85vh] overflow-y-auto">
        <h3 className="font-semibold mb-2">{title}</h3>
        <p className="text-sm text-gray-600 mb-3">
          工具 <code className="text-xs bg-gray-100 px-1 py-0.5 rounded">{tool}</code> 请求执行权限
        </p>
        {command && (
          <div className="mb-3 rounded-lg border border-border bg-gray-50 p-3">
            <div className="text-[11px] text-muted mb-1">命令</div>
            <pre className="text-sm font-mono whitespace-pre-wrap m-0">{command}</pre>
          </div>
        )}
        {paused.warning && (
          <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 whitespace-pre-wrap">
            {paused.warning}
          </div>
        )}
        {!command && Object.keys(args).length > 0 && (
          <div className="mb-3 rounded-lg border border-border bg-gray-50 p-3">
            <div className="text-[11px] text-muted mb-1">参数</div>
            <pre className="text-xs font-mono whitespace-pre-wrap m-0 max-h-40 overflow-y-auto">
              {formatArguments(args)}
            </pre>
          </div>
        )}
        <div className="flex gap-2">
          <button className="flex-1 py-2 border rounded-lg" onClick={onDeny}>
            拒绝
          </button>
          <button
            className="flex-1 py-2 bg-accent text-white rounded-lg"
            onClick={() => onApprove(true)}
          >
            批准
          </button>
        </div>
      </div>
    </div>
  );
}
