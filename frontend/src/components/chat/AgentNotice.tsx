import { CircleAlert, CircleCheck, Sparkles, X } from "lucide-react";
import type { AgentEvent } from "../../api/client";
import { eventTypeLabel, type TranslateFn } from "../../i18n";
import { AgentMarkdown } from "../AgentMarkdown";
import { clip } from "./format";

/** Non-process agent output: the final answer, errors, goal notices, skill events. */
export function AgentNotice({ ev, t }: { ev: AgentEvent; t: TranslateFn }) {
  const content = String(ev.content ?? "");

  if (ev.type === "final") {
    return (
      <div className="agent-answer">
        <AgentMarkdown content={content} />
      </div>
    );
  }

  if (ev.type === "error") {
    return (
      <div className="agent-notice agent-notice-danger">
        <CircleAlert className="w-4 h-4 shrink-0 mt-0.5" />
        <div className="agent-notice-body">
          <AgentMarkdown content={content} />
        </div>
      </div>
    );
  }

  if (ev.type === "interrupted") {
    return (
      <div className="agent-notice agent-notice-muted">
        <X className="w-4 h-4 shrink-0 mt-0.5" />
        <div className="agent-notice-body">{content || eventTypeLabel("interrupted", t)}</div>
      </div>
    );
  }

  if (ev.type === "goal_status" || ev.type === "goal_resume") {
    return (
      <div className="agent-notice agent-notice-accent">
        <CircleCheck className="w-4 h-4 shrink-0 mt-0.5" />
        <div className="agent-notice-body">{content}</div>
      </div>
    );
  }

  if (
    ev.type === "skill_proposed" ||
    ev.type === "skill_created" ||
    ev.type === "skill_proposal_dismissed"
  ) {
    return (
      <div className="run-step">
        <span className="run-step-hit run-step-static">
          <span className="run-step-glyph">
            <Sparkles className="run-step-icon" />
          </span>
          <span className="run-step-text">
            <span className="run-step-label">{eventTypeLabel(ev.type, t) || ev.type}</span>
            {content ? <span className="run-step-detail">{clip(content, 110)}</span> : null}
          </span>
        </span>
      </div>
    );
  }

  return (
    <div className="agent-answer">
      <AgentMarkdown content={content} />
    </div>
  );
}
