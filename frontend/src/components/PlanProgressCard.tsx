import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { TranslateFn } from "../i18n";
import {
  formatPlanProgressLabel,
  planStepsForDisplay,
  type PlanDisplay,
} from "../lib/planProgress";

function stepStatusClass(status: string): string {
  switch (status) {
    case "done":
      return "text-state-success";
    case "active":
      return "text-accent font-medium";
    case "skipped":
      return "text-foreground-muted line-through";
    default:
      return "text-foreground-muted";
  }
}

export function PlanProgressCard({ plan, t }: { plan: PlanDisplay; t: TranslateFn }) {
  const [expanded, setExpanded] = useState(false);
  const steps = planStepsForDisplay(plan);
  const summaryTask =
    plan.task.length > 56 ? `${plan.task.slice(0, 53)}…` : plan.task;

  return (
    <div className="rounded-card shadow-card-inset border-0 bg-state-active/[0.06] px-3 py-2 text-xs">
      <button
        type="button"
        className="flex w-full items-start gap-2 text-left"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
      >
        <span className="mt-0.5 shrink-0 text-foreground-muted">
          {expanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="font-medium text-foreground">{formatPlanProgressLabel(plan, t)}</span>
          {!expanded && summaryTask ? (
            <span className="text-foreground-muted">
              {" "}
              · {t("chat.planProgress.current", { task: summaryTask })}
            </span>
          ) : null}
          <span className="ml-2 text-[10px] uppercase tracking-wide text-foreground-muted">
            {expanded ? t("chat.planProgress.collapse") : t("chat.planProgress.expand")}
          </span>
        </span>
      </button>

      {expanded ? (
        <div className="mt-2 pl-5 space-y-2 border-t border-[var(--orion-border-subtle)] pt-2">
          {plan.reasoning ? (
            <div>
              <div className="text-[10px] uppercase tracking-wide text-foreground-muted mb-1">
                {t("chat.planProgress.reasoning")}
              </div>
              <p className="text-foreground-muted whitespace-pre-wrap leading-relaxed">{plan.reasoning}</p>
            </div>
          ) : null}
          <div>
            <div className="text-[10px] uppercase tracking-wide text-foreground-muted mb-1">
              {t("chat.planProgress.steps")}
            </div>
            <ol className="space-y-2 list-none m-0 p-0">
              {steps.map((row) => (
                <li key={row.key} className={`flex gap-2 leading-relaxed ${stepStatusClass(row.status)}`}>
                  <span
                    className={`shrink-0 w-6 text-center tabular-nums rounded-sm ${
                      row.status === "active" ? "bg-accent/15" : "bg-[var(--orion-hover-overlay)]"
                    }`}
                  >
                    {row.badge}
                  </span>
                  <span className="min-w-0 flex-1 whitespace-pre-wrap">{row.task}</span>
                </li>
              ))}
            </ol>
          </div>
        </div>
      ) : null}
    </div>
  );
}
