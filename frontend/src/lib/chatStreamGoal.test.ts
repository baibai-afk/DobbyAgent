import { describe, expect, it, vi } from "vitest";
import type { AgentEvent } from "../api/client";
import { isGoalProgressEvent, maybeReloadGoal } from "./chatStreamGoal";

describe("chatStreamGoal", () => {
  it("detects goal progress events", () => {
    expect(isGoalProgressEvent({ type: "goal_status", content: "Active" })).toBe(true);
    expect(isGoalProgressEvent({ type: "goal_resume", content: "Resuming" })).toBe(true);
    expect(isGoalProgressEvent({ type: "status", content: "Working" })).toBe(false);
  });

  it("calls reloadGoal on goal_status", async () => {
    const reloadGoal = vi.fn().mockResolvedValue(undefined);
    const ev: AgentEvent = { type: "goal_status", content: "BudgetLimited" };
    maybeReloadGoal(ev, reloadGoal);
    await Promise.resolve();
    expect(reloadGoal).toHaveBeenCalledOnce();
  });

  it("does not call reloadGoal for unrelated events", () => {
    const reloadGoal = vi.fn();
    maybeReloadGoal({ type: "tool_call", content: "read_file" }, reloadGoal);
    expect(reloadGoal).not.toHaveBeenCalled();
  });
});
