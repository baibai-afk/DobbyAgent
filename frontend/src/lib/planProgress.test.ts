import { describe, expect, it } from "vitest";
import type { ChatItem } from "./chatTypes";
import { derivePlanDisplayFromItems, planStepsForDisplay, topologicalOrder } from "./planProgress";

function agentItem(metadata: Record<string, unknown>, type: "plan" | "plan_progress" = "plan_progress"): ChatItem {
  return {
    kind: "agent",
    id: "agent-plan",
    event: { type, content: "", metadata },
    at: Date.now(),
  };
}

describe("derivePlanDisplayFromItems", () => {
  it("uses active plan node id and backend step number", () => {
    const items = [
      agentItem({
        subtask_total: 5,
        completed_index: 4,
        active_node_id: "n5",
        active_step_number: 5,
        plan_nodes: [
          { id: "n1", task: "Step 1", deps: [], status: "done" },
          { id: "n5", task: "Step 5", deps: ["n1"], status: "active" },
        ],
      }),
    ];
    const plan = derivePlanDisplayFromItems(items);
    expect(plan).toMatchObject({
      activeNodeId: "n5",
      stepNumber: 5,
      total: 5,
      task: "Step 5",
      completedIndex: 4,
      planNodes: [
        { id: "n1", task: "Step 1", deps: [], status: "done" },
        { id: "n5", task: "Step 5", deps: ["n1"], status: "active" },
      ],
    });
  });

  it("ignores plan events from a previous user turn", () => {
    const items: ChatItem[] = [
      {
        kind: "user",
        id: "user-1",
        content: "first task with plan",
        at: 1,
      },
      agentItem({
        subtask_total: 3,
        completed_index: 2,
        subtasks: ["A", "B", "C"],
      }),
      {
        kind: "user",
        id: "user-2",
        content: "second task without plan",
        at: 2,
      },
      {
        kind: "agent",
        id: "agent-final",
        event: { type: "final", content: "Done.", metadata: {} },
        at: 3,
      },
    ];
    expect(derivePlanDisplayFromItems(items, { currentTurnOnly: true })).toBeNull();
  });

  it("falls back to completed_index for linear plans", () => {
    const items = [
      agentItem({
        subtask_total: 3,
        completed_index: 1,
        subtasks: ["A", "B", "C"],
      }),
    ];
    const plan = derivePlanDisplayFromItems(items);
    expect(plan?.stepNumber).toBe(2);
    expect(plan?.total).toBe(3);
    expect(plan?.task).toBe("B");
  });
});

describe("planStepsForDisplay", () => {
  it("marks linear subtask progress", () => {
    const plan = derivePlanDisplayFromItems([
      agentItem({
        subtask_total: 3,
        completed_index: 1,
        subtasks: ["First detailed step", "Second step", "Third step"],
      }),
    ]);
    expect(plan).not.toBeNull();
    const rows = planStepsForDisplay(plan!);
    expect(rows.map((r) => r.status)).toEqual(["done", "active", "pending"]);
    expect(rows[1].task).toBe("Second step");
  });
});

describe("topologicalOrder", () => {
  it("orders nodes by dependencies", () => {
    const ordered = topologicalOrder([
      { id: "n2", task: "second", deps: ["n1"], status: "pending" },
      { id: "n1", task: "first", deps: [], status: "done" },
    ]);
    expect(ordered.map((node) => node.id)).toEqual(["n1", "n2"]);
  });
});
