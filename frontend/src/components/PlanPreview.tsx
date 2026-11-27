import type { PlanNode } from "../lib/planProgress";
import { planNodeBadgeLabel } from "../lib/planProgress";
import { useI18n } from "../context/LocaleContext";

export type { PlanNode } from "../lib/planProgress";

type PlanPreviewProps = {
  reasoning?: string;
  subtasks?: string[];
  planNodes?: PlanNode[];
};

function nodeStatusClass(status?: string): string {
  if (status === "done" || status === "skipped") {
    return "bg-accent/[0.06]";
  }
  if (status === "active") {
    return "bg-accent/[0.08] ring-1 ring-inset ring-accent/25";
  }
  return "bg-card-elevated";
}

function nodeBadgeClass(status?: string): string {
  if (status === "done" || status === "skipped") {
    return "bg-accent";
  }
  if (status === "active") {
    return "bg-state-active";
  }
  return "bg-foreground-muted";
}

export function PlanPreview({ subtasks, planNodes }: PlanPreviewProps) {
  const { t } = useI18n();
  const nodes: PlanNode[] = planNodes?.length
    ? planNodes
    : (subtasks || []).map((task, i) => ({
        id: String(i + 1),
        task,
        deps: [] as string[],
        status: i === 0 ? "active" : "pending",
      }));
  const hasDagIds = Boolean(planNodes?.length);

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      <div>
        <div className="text-xs font-medium text-muted mb-2">{t("preview.steps")}</div>
        <ol className="space-y-2 m-0 p-0 list-none">
          {nodes.map((node, index) => (
            <li
              key={node.id || index}
              className={`rounded-card shadow-card-inset p-3 border-0 ${nodeStatusClass(node.status)}`}
            >
              <div className="flex items-start gap-2">
                <span
                  className={`shrink-0 min-w-6 h-6 px-1 rounded-pill text-white text-[10px] flex items-center justify-center font-medium ${nodeBadgeClass(node.status)}`}
                >
                  {planNodeBadgeLabel(node, index, hasDagIds)}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-sm text-foreground">{node.task}</div>
                  {node.deps && node.deps.length > 0 && (
                    <div className="text-[11px] text-muted mt-1">
                      Depends on: {node.deps.join(", ")}
                    </div>
                  )}
                  {node.status && node.status !== "pending" && (
                    <div
                      className={`text-[11px] mt-1 ${
                        node.status === "active"
                          ? "text-state-active font-medium"
                          : "text-accent"
                      }`}
                    >
                      {node.status === "active" ? "In progress" : node.status}
                    </div>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ol>
        {!nodes.length && <p className="text-sm text-muted">{t("preview.noSteps")}</p>}
      </div>
    </div>
  );
}
