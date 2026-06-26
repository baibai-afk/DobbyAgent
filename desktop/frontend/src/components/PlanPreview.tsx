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
    return "border-emerald-200 bg-emerald-50/80";
  }
  if (status === "active") {
    return "border-violet-300 bg-violet-50 ring-1 ring-violet-200";
  }
  return "border-border bg-gray-50/80";
}

function nodeBadgeClass(status?: string): string {
  if (status === "done" || status === "skipped") {
    return "bg-emerald-600";
  }
  if (status === "active") {
    return "bg-violet-600";
  }
  return "bg-gray-400";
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
        <div className="rounded-lg border border-violet-100 bg-violet-50/60 p-3">
          <div className="text-xs font-medium text-violet-700 mb-1">推理</div>
          <p className="text-sm text-gray-700 whitespace-pre-wrap m-0">{reasoning}</p>
        </div>
      )}

      <div>
        <div className="text-xs font-medium text-muted mb-2">步骤</div>
        <ol className="space-y-2 m-0 p-0 list-none">
          {nodes.map((node, index) => (
            <li
              key={node.id || index}
              className={`rounded-lg border p-3 ${nodeStatusClass(node.status)}`}
            >
              <div className="flex items-start gap-2">
                <span
                  className={`shrink-0 w-6 h-6 rounded-full text-white text-xs flex items-center justify-center font-medium ${nodeBadgeClass(node.status)}`}
                >
                  {node.status === "done" ? "✓" : index + 1}
                </span>
                <div className="min-w-0 flex-1">
                  {node.id && planNodes?.length ? (
                    <div className="text-[11px] text-muted font-mono mb-0.5">{node.id}</div>
                  ) : null}
                  <div className="text-sm text-gray-800">{node.task}</div>
                  {node.deps && node.deps.length > 0 && (
                    <div className="text-[11px] text-muted mt-1">
                      依赖: {node.deps.join(", ")}
                    </div>
                  )}
                  {node.status && node.status !== "pending" && (
                    <div
                      className={`text-[11px] mt-1 ${
                        node.status === "active" ? "text-violet-700 font-medium" : "text-emerald-600"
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
