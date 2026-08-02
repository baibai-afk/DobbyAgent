import type { AgentEvent } from "../api/client";

export function isGoalProgressEvent(ev: AgentEvent): boolean {
  return ev.type === "goal_status" || ev.type === "goal_resume";
}

export function maybeReloadGoal(
  ev: AgentEvent,
  reloadGoal?: () => Promise<void>
): void {
  if (isGoalProgressEvent(ev) && reloadGoal) {
    void reloadGoal();
  }
}
