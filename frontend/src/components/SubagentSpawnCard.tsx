import { memo, useState } from "react";
import { ChevronDown, ChevronRight, Bot } from "lucide-react";
import { useI18n } from "../context/LocaleContext";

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

const STATUS_CLASS = {
  running: "bg-state-running/15 text-state-running border-state-running/30",
  done: "bg-accent/15 text-accent border-accent/30",
  failed: "bg-red-500/15 text-red-300 border-red-500/30",
} as const;

type SubagentSpawnCardProps = {
  card: SubagentCardState;
};

export const SubagentSpawnCard = memo(function SubagentSpawnCard({ card }: SubagentSpawnCardProps) {
  const { t } = useI18n();
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="rounded-card shadow-card-inset border-0 bg-state-active/[0.04] p-4 text-sm">
      <div className="flex items-start gap-3">
        <div className="shrink-0 w-9 h-9 rounded-control border border-state-active/35 bg-state-active/10 text-state-active flex items-center justify-center">
          <Bot className="w-5 h-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap mb-1">
            <span className="font-semibold text-foreground">{card.displayName}</span>
            <span className="text-xs font-mono text-muted">{card.role}</span>
            <span
              className={`text-[11px] px-2 py-0.5 rounded-pill border ${STATUS_CLASS[card.status]}`}
            >
              {t(`subagent.status.${card.status}`)}
            </span>
          </div>
          <p className="text-xs text-foreground-muted mb-2 m-0">{card.roleDescription}</p>
          <div className="rounded-control bg-card-elevated p-2.5 shadow-card-inset border-0">
            <div className="text-[11px] text-muted mb-1">{t("subagent.taskLabel")}</div>
            <p className="text-sm text-foreground/90 whitespace-pre-wrap m-0">{card.task}</p>
          </div>
          {card.steps.length > 0 && (
            <div className="mt-2">
              <button
                type="button"
                className="flex items-center gap-1 text-xs text-muted hover:text-foreground transition-colors"
                onClick={() => setExpanded((v) => !v)}
              >
                {expanded ? (
                  <ChevronDown className="w-3.5 h-3.5" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5" />
                )}
                {t("subagent.executionSteps", { count: card.steps.length })}
              </button>
              {expanded && (
                <ul className="mt-1 space-y-1 pl-1 m-0 list-none">
                  {card.steps.slice(-8).map((step, i) => (
                    <li key={i} className="text-xs text-foreground-muted truncate">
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
});
