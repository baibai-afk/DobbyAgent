import { useState } from "react";
import { ChevronDown, ChevronRight, Bot } from "lucide-react";

export type SubagentCardState = {
  key: string;
  role: string;
  displayName: string;
  roleDescription: string;
  task: string;
  status: "running" | "done" | "failed";
  runId?: string;
  steps: Array<{ content: string; subType?: string }>;
};

const STATUS_LABEL = {
  running: "运行中",
  done: "已完成",
  failed: "失败",
} as const;

const STATUS_CLASS = {
  running: "bg-sky-50 text-sky-700 border-sky-200",
  done: "bg-emerald-50 text-emerald-700 border-emerald-200",
  failed: "bg-red-50 text-red-700 border-red-200",
} as const;

type SubagentSpawnCardProps = {
  card: SubagentCardState;
};

export function SubagentSpawnCard({ card }: SubagentSpawnCardProps) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="rounded-xl border border-violet-200 bg-violet-50/40 p-4 text-sm">
      <div className="flex items-start gap-3">
        <div className="shrink-0 w-9 h-9 rounded-lg bg-violet-600 text-white flex items-center justify-center">
          <Bot className="w-5 h-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap mb-1">
            <span className="font-semibold text-gray-900">{card.displayName}</span>
            <span className="text-xs font-mono text-muted">{card.role}</span>
            <span
              className={`text-[11px] px-2 py-0.5 rounded-full border ${STATUS_CLASS[card.status]}`}
            >
              {STATUS_LABEL[card.status]}
            </span>
          </div>
          <p className="text-xs text-violet-800/80 mb-2 m-0">{card.roleDescription}</p>
          <div className="rounded-lg border border-border bg-white p-2.5">
            <div className="text-[11px] text-muted mb-1">任务</div>
            <p className="text-sm text-gray-800 whitespace-pre-wrap m-0">{card.task}</p>
          </div>
          {card.steps.length > 0 && (
            <div className="mt-2">
              <button
                type="button"
                className="flex items-center gap-1 text-xs text-muted hover:text-gray-700"
                onClick={() => setExpanded((v) => !v)}
              >
                {expanded ? (
                  <ChevronDown className="w-3.5 h-3.5" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5" />
                )}
                执行步骤 ({card.steps.length})
              </button>
              {expanded && (
                <ul className="mt-1 space-y-1 pl-1 m-0 list-none">
                  {card.steps.slice(-8).map((step, i) => (
                    <li key={i} className="text-xs text-gray-600 truncate">
                      {step.subType ? `[${step.subType}] ` : ""}
                      {step.content.slice(0, 120)}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
