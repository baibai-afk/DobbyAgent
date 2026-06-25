import { useMemo, useState } from "react";
import { AgentEvent, PausedPayload } from "../api/client";
import { SubagentSpawnCard, type SubagentCardState } from "./SubagentSpawnCard";

export type ChatItem =
  | { kind: "user"; id: string; content: string }
  | { kind: "agent"; id: string; event: AgentEvent };

const TYPE_LABEL: Record<string, string> = {
  thought: "思考",
  tool_call: "工具",
  tool_result: "结果",
  final: "完成",
  error: "错误",
  status: "状态",
  goal_status: "Goal 状态",
  goal_resume: "Goal 继续",
  plan: "计划",
  subagent_start: "子 Agent",
  subagent_done: "子 Agent",
  subagent_step: "子 Agent 步骤",
  interrupted: "已中断",
};

const SPAWN_TOOLS = new Set(["spawn_subagent", "spawn_subagents"]);

const HIDDEN_EVENT_TYPES = new Set([
  "thought_delta",
  "usage",
  "checkpoint",
  "approval_required",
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
    if (oldKey === newKey || !cards.has(newKey)) return;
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

  for (const item of items) {
    if (item.kind === "user") {
      render.push({ type: "user", id: item.id, content: item.content });
      continue;
    }

    applySubagentEvent(cards, item.event, inserted, render);

    if (!shouldSkipEvent(item.event)) {
      render.push({ type: "agent", id: item.id, event: item.event });
    }
  }

  return { render, cards };
}

function shouldSkipEvent(ev: AgentEvent): boolean {
  if (HIDDEN_EVENT_TYPES.has(ev.type)) return true;
  if (ev.type === "subagent_start" || ev.type === "subagent_done" || ev.type === "subagent_step") {
    return true;
  }
  if (ev.type === "tool_call" && SPAWN_TOOLS.has(ev.content)) return true;
  if (ev.type === "plan") return true;
  return false;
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

function AgentEventBubble({ ev }: { ev: AgentEvent }) {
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
      <div className="text-xs text-muted mb-1">{TYPE_LABEL[ev.type] || ev.type}</div>
      <pre className="whitespace-pre-wrap font-sans m-0">{String(ev.content ?? "")}</pre>
    </div>
  );
}

export function ChatMessageList({ items }: { items: ChatItem[] }) {
  const { render, cards } = useMemo(() => buildTimeline(items), [items]);

  if (!items.length) return null;

  return (
    <div className="flex-1 overflow-y-auto px-6 py-4 space-y-3">
      {render.map((node) => {
        if (node.type === "user") {
          return <UserMessageBubble key={node.id} content={node.content} />;
        }
        if (node.type === "subagent") {
          const card = cards.get(node.cardKey);
          if (!card) return null;
          return <SubagentSpawnCard key={`card-${node.cardKey}`} card={card} />;
        }
        return <AgentEventBubble key={node.id} ev={node.event} />;
      })}
    </div>
  );
}

/** @deprecated use ChatMessageList */
export function ChatStream({ events }: { events: AgentEvent[] }) {
  const items: ChatItem[] = events.map((event, i) => ({
    kind: "agent",
    id: `agent-${i}`,
    event,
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
