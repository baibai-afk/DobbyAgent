import { memo } from "react";
import type { AgentEvent } from "../../api/client";
import type { TranslateFn } from "../../i18n";
import { RunStepRow } from "./RunStepRow";

/** A tight cluster of run steps — the "process" rail of one turn. */
export const AgentActivityGroup = memo(function AgentActivityGroup({
  steps,
  streaming,
  activeId,
  expandedIds,
  onToggle,
  durations,
  t,
}: {
  steps: { id: string; event: AgentEvent }[];
  streaming: boolean;
  activeId: string | null;
  expandedIds: Set<string>;
  onToggle: (id: string) => void;
  durations: Map<string, number>;
  t: TranslateFn;
}) {
  return (
    <div className="run-timeline">
      {steps.map((step) => (
        <RunStepRow
          key={step.id}
          ev={step.event}
          expanded={expandedIds.has(step.id)}
          onToggle={() => onToggle(step.id)}
          streaming={streaming && step.id === activeId}
          durationMs={durations.get(step.id)}
          t={t}
        />
      ))}
    </div>
  );
});
