import { useMemo, useState } from "react";
import { AgentEvent, PausedPayload } from "../api/client";
import { SubagentSpawnCard, type SubagentCardState } from "./SubagentSpawnCard";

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
};

const SPAWN_TOOLS = new Set(["spawn_subagent", "spawn_subagents"]);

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
  return runId || `${role}:${task || ""}`;
}

function buildCards(events: AgentEvent[]): SubagentCardState[] {
  const cards = new Map<string, SubagentCardState>();

  for (const ev of events) {
    const meta = (ev.metadata || {}) as Record<string, unknown>;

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
        }
      }
      continue;
    }

    if (ev.type === "subagent_start") {
      const role = String(meta.role || "general");
      const runId = meta.run_id ? String(meta.run_id) : undefined;
      const key = cardKey(role, runId, ev.content);
      cards.set(key, {
        key,
        role,
        displayName: String(meta.display_name || ROLE_DISPLAY_NAMES[role] || role),
        roleDescription: String(
          meta.role_description || ROLE_DESCRIPTIONS[role] || ROLE_DESCRIPTIONS.general
        ),
        task: ev.content,
        status: "running",
        runId,
        steps: cards.get(key)?.steps || [],
      });
      continue;
    }

    if (ev.type === "subagent_done") {
      const role = String(meta.role || "general");
      const runId = meta.run_id ? String(meta.run_id) : undefined;
      const key =
        [...cards.keys()].find((k) => k === runId || k.startsWith(`${role}:`)) ||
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
      continue;
    }

    if (ev.type === "subagent_step") {
      const role = String(meta.role || "general");
      const runId = meta.run_id ? String(meta.run_id) : undefined;
      const key =
        (runId && cards.has(runId) ? runId : undefined) ||
        [...cards.keys()].find((k) => k.startsWith(`${role}:`)) ||
        cardKey(role, runId);
      const existing = cards.get(key);
      if (!existing) continue;
      existing.steps.push({
        content: ev.content,
        subType: meta.sub_type ? String(meta.sub_type) : undefined,
      });
      cards.set(key, existing);
    }
  }

  return [...cards.values()];
}

function shouldSkipEvent(ev: AgentEvent): boolean {
  if (ev.type === "subagent_start" || ev.type === "subagent_done" || ev.type === "subagent_step") {
    return true;
  }
  if (ev.type === "tool_call" && SPAWN_TOOLS.has(ev.content)) return true;
  if (ev.type === "plan") return true;
  return false;
}

export function ChatStream({ events }: { events: AgentEvent[] }) {
  const subagentCards = useMemo(() => buildCards(events), [events]);
  const visibleEvents = events.filter((ev) => !shouldSkipEvent(ev));

  if (!events.length) return null;

  return (
    <div className="flex-1 overflow-y-auto px-6 py-4 space-y-3">
      {subagentCards.map((card) => (
        <SubagentSpawnCard key={card.key} card={card} />
      ))}
      {visibleEvents.map((ev, i) => (
        <div
          key={i}
          className={`rounded-xl border border-border bg-white p-3 text-sm ${
            ev.type === "final" ? "border-emerald-200 bg-emerald-50" : ""
          } ${ev.type === "error" ? "border-red-200 bg-red-50" : ""} ${
            ev.type === "goal_status" || ev.type === "goal_resume"
              ? "border-emerald-200 bg-emerald-50/50"
              : ""
          }`}
        >
          <div className="text-xs text-muted mb-1">{TYPE_LABEL[ev.type] || ev.type}</div>
          <pre className="whitespace-pre-wrap font-sans m-0">{ev.content}</pre>
        </div>
      ))}
    </div>
  );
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

  return (
    <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
      <div className="bg-white rounded-xl p-6 w-full max-w-md shadow-xl">
        <h3 className="font-semibold mb-2">需要审批</h3>
        <p className="text-sm text-gray-600 mb-4">
          工具 <code>{paused.tool}</code> 请求执行权限
        </p>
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
