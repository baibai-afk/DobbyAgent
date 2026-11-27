import { memo } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { AgentEvent } from "../../api/client";
import type { TranslateFn } from "../../i18n";
import { formatDurationMs } from "./format";
import { stepVisual } from "./stepVisual";

/** One line of the run timeline: icon + label + one-line preview, expandable for detail. */
export const RunStepRow = memo(function RunStepRow({
  ev,
  expanded,
  onToggle,
  streaming = false,
  durationMs,
  t,
}: {
  ev: AgentEvent;
  expanded: boolean;
  onToggle: () => void;
  streaming?: boolean;
  durationMs?: number;
  t: TranslateFn;
}) {
  const visual = stepVisual(ev, t);
  const failed = ev.type === "tool_result" && ev.metadata?.success === false;
  const className = [
    "run-step",
    failed ? "run-step-error" : "",
    streaming ? "run-step-live" : "",
    visual.expandable ? "run-step-clickable" : "",
  ]
    .filter(Boolean)
    .join(" ");
  const timed =
    durationMs !== undefined &&
    durationMs >= 200 &&
    (ev.type === "thought" || ev.type === "thought_delta" || ev.type === "status" || ev.type === "tool_call");

  return (
    <div className={className}>
      <button
        type="button"
        className="run-step-hit"
        onClick={visual.expandable ? onToggle : undefined}
        disabled={!visual.expandable}
        title={visual.title}
      >
        <span className="run-step-glyph">{visual.icon}</span>
        <span className="run-step-text">
          <span className="run-step-label">{visual.label}</span>
          {visual.detail ? <span className="run-step-detail">{visual.detail}</span> : null}
        </span>
        {timed ? <span className="run-step-time">{formatDurationMs(durationMs!)}</span> : null}
        {visual.expandable ? (
          <span className="run-step-chevron" aria-hidden>
            {expanded ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
          </span>
        ) : null}
      </button>
      {visual.expandable && expanded && visual.expanded ? (
        <pre className="run-step-expanded">{visual.expanded}</pre>
      ) : null}
    </div>
  );
});
