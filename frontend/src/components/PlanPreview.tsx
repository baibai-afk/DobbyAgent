export type PlanNode = {
  id: string;
  task: string;
  deps?: string[];
  status?: string;
};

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
    return "bg-white/[0.04] border-l-2 border-l-state-active pl-[10px]";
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

export function PlanPreview({ reasoning, subtasks, planNodes }: PlanPreviewProps) {
  const nodes: PlanNode[] = planNodes?.length
    ? planNodes
    : (subtasks || []).map((task, i) => ({
        id: String(i + 1),
        task,
        deps: [] as string[],
        status: i === 0 ? "active" : "pending",
      }));

  return (
    <div className="h-full overflow-y-auto p-4 space-y-4">
      {reasoning && (
        <div className="rounded-card shadow-float bg-card-elevated p-3 border-0">
          <div className="text-xs font-medium text-foreground-muted mb-1">推理</div>
          <p className="text-sm text-foreground-muted whitespace-pre-wrap m-0">{reasoning}</p>
        </div>
      )}

      <div>
        <div className="text-xs font-medium text-muted mb-2">步骤</div>
        <ol className="space-y-2 m-0 p-0 list-none">
          {nodes.map((node, index) => (
            <li
              key={node.id || index}
              className={`rounded-card shadow-float p-3 border-0 ${nodeStatusClass(node.status)}`}
            >
              <div className="flex items-start gap-2">
                <span
                  className={`shrink-0 w-6 h-6 rounded-pill text-white text-xs flex items-center justify-center font-medium ${nodeBadgeClass(node.status)}`}
                >
                  {node.status === "done" ? "✓" : index + 1}
                </span>
                <div className="min-w-0 flex-1">
                  {node.id && planNodes?.length ? (
                    <div className="text-[11px] text-muted font-mono mb-0.5">{node.id}</div>
                  ) : null}
                  <div className="text-sm text-foreground">{node.task}</div>
                  {node.deps && node.deps.length > 0 && (
                    <div className="text-[11px] text-muted mt-1">
                      依赖: {node.deps.join(", ")}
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
                      {node.status === "active" ? "进行中" : node.status}
                    </div>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ol>
        {!nodes.length && (
          <p className="text-sm text-muted">暂无计划步骤</p>
        )}
      </div>
    </div>
  );
}
