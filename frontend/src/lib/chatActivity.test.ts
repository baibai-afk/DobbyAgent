import { describe, expect, it } from "vitest";
import type { ChatItem } from "./chatTypes";
import {
  DEFAULT_ACTIVITY_LABEL,
  deriveLiveActivity,
  formatWaitDuration,
  formatWaitSuffix,
  mergeAgentEventIntoMessages,
} from "./chatActivity";

function agentItem(type: string, content: string, metadata?: Record<string, unknown>): ChatItem {
  return {
    kind: "agent",
    id: `agent-${type}-${content}`,
    event: { type, content, metadata },
    at: Date.now(),
  };
}

describe("formatWaitDuration", () => {
  it("formats seconds under a minute", () => {
    expect(formatWaitDuration(42)).toBe("42s");
  });

  it("formats minutes with leftover seconds", () => {
    expect(formatWaitDuration(750)).toBe("12m30s");
    expect(formatWaitDuration(120)).toBe("2m");
  });

  it("formats hours with leftover minutes", () => {
    expect(formatWaitDuration(73163)).toBe("20h19m");
    expect(formatWaitDuration(7200)).toBe("2h");
  });
});

describe("formatWaitSuffix", () => {
  it("shows human-readable duration instead of raw seconds", () => {
    const items = [agentItem("tool_call", "read_file", { step: 1 })];
    const now = Date.now() + 73163 * 1000;
    expect(formatWaitSuffix(items, undefined, now)).toBe(
      "(20h19m) · seems stuck — try stopping and resending",
    );
  });

  it("appends a stuck hint after 10 minutes without events", () => {
    const items = [agentItem("tool_call", "read_file", { step: 1 })];
    const now = Date.now() + 601 * 1000;
    expect(formatWaitSuffix(items, undefined, now)).toBe(
      "(10m1s) · seems stuck — try stopping and resending",
    );
  });

  it("shows no stuck hint for short waits", () => {
    const items = [agentItem("tool_call", "read_file", { step: 1 })];
    const now = Date.now() + 5 * 1000;
    expect(formatWaitSuffix(items, undefined, now)).toBe("(5s)");
  });
});

describe("deriveLiveActivity", () => {
  it("returns null when not busy", () => {
    const items = [agentItem("status", "Working")];
    expect(deriveLiveActivity(items, false)).toBeNull();
  });

  it("prefers status over tool_call", () => {
    const items = [
      agentItem("tool_call", "read_file", { step: 2 }),
      agentItem("status", "Reading files"),
    ];
    expect(deriveLiveActivity(items, true)).toBe("Reading files");
  });

  it("formats tool_call with step and plan prefix", () => {
    const items = [
      agentItem("plan_progress", "", {
        subtask_total: 5,
        completed_index: 1,
        subtasks: ["Fix bug"],
      }),
      agentItem("tool_call", "read_file", { step: 3 }),
    ];
    expect(deriveLiveActivity(items, true)).toBe(
      "Subtask 2/5: Fix bug — Calling read_file · step 3…"
    );
  });

  it("shows approval_required label", () => {
    const items = [agentItem("approval_required", "run_command")];
    expect(deriveLiveActivity(items, true, undefined, Date.now(), { awaitingApproval: true })).toBe(
      "Waiting for approval…",
    );
  });

  it("ignores approval_required when not paused", () => {
    const items = [
      agentItem("approval_required", "run_command"),
      agentItem("status", "Running command"),
    ];
    expect(deriveLiveActivity(items, true, undefined, Date.now(), { awaitingApproval: false })).toBe(
      "Running command",
    );
  });

  it("falls back to default label", () => {
    const items = [{ kind: "user", id: "u1", content: "hi", at: 1 } as ChatItem];
    expect(deriveLiveActivity(items, true)).toBe(DEFAULT_ACTIVITY_LABEL);
  });

  it("uses a transient progress ping while it is the newest event", () => {
    const items = [
      agentItem("tool_call", "read_file", { step: 1 }),
      agentItem("status", "Running read_file…", { step: 1, transient: true }),
    ];
    expect(deriveLiveActivity(items, true)).toBe("Running read_file…");
  });

  it("ignores stale transient pings once newer events arrive", () => {
    const items = [
      agentItem("tool_call", "read_file", { step: 1 }),
      agentItem("status", "Running read_file…", { step: 1, transient: true }),
      agentItem("tool_result", "ok", { step: 1 }),
      agentItem("tool_call", "edit_file", { step: 2 }),
    ];
    // Must not stay frozen on the already finished read_file ping.
    expect(deriveLiveActivity(items, true)).toBe("Calling edit_file · step 2…");
  });
});

describe("mergeAgentEventIntoMessages", () => {
  it("merges consecutive plan_progress events", () => {
    const first = mergeAgentEventIntoMessages([], {
      type: "plan_progress",
      content: "",
      metadata: { subtask_total: 3, completed_index: 0, subtasks: ["a", "b", "c"] },
    });
    const second = mergeAgentEventIntoMessages(first, {
      type: "plan_progress",
      content: "",
      metadata: { subtask_total: 3, completed_index: 1, subtasks: ["a", "b", "c"] },
    });
    expect(second.filter((i) => i.kind === "agent")).toHaveLength(1);
    expect(second[0].kind === "agent" && second[0].event.metadata?.completed_index).toBe(1);
  });
  it("appends a new agent event", () => {
    const next = mergeAgentEventIntoMessages([], {
      type: "status",
      content: "Starting",
    });
    expect(next).toHaveLength(1);
    expect(next[0].kind).toBe("agent");
    if (next[0].kind === "agent") {
      expect(next[0].event.type).toBe("status");
    }
  });

  it("merges consecutive thought_delta events", () => {
    const first = mergeAgentEventIntoMessages([], {
      type: "thought_delta",
      content: "Hello",
    });
    const second = mergeAgentEventIntoMessages(first, {
      type: "thought_delta",
      content: " world",
    });
    expect(second).toHaveLength(1);
    if (second[0].kind === "agent") {
      expect(second[0].event.content).toBe("Hello world");
    }
  });

  it("merges consecutive tool_output events", () => {
    const first = mergeAgentEventIntoMessages([], {
      type: "tool_output",
      content: "line1\n",
    });
    const second = mergeAgentEventIntoMessages(first, {
      type: "tool_output",
      content: "line2\n",
    });
    expect(second).toHaveLength(1);
    if (second[0].kind === "agent") {
      expect(second[0].event.content).toBe("line1\nline2\n");
    }
  });

  it("replaces thought_delta preview when final thought arrives", () => {
    const withStatus = mergeAgentEventIntoMessages(
      mergeAgentEventIntoMessages([], {
        type: "thought_delta",
        content: "Hello",
      }),
      {
        type: "status",
        content: "Still waiting",
      }
    );
    const final = mergeAgentEventIntoMessages(withStatus, {
      type: "thought",
      content: "Hello world",
    });
    expect(final).toHaveLength(2);
    if (final[0].kind === "agent") {
      expect(final[0].event.type).toBe("status");
    }
    if (final[1].kind === "agent") {
      expect(final[1].event.type).toBe("thought");
      expect(final[1].event.content).toBe("Hello world");
    }
  });

  it("replaces tool_output preview when tool_result arrives", () => {
    const withOutput = mergeAgentEventIntoMessages([], {
      type: "tool_output",
      content: "line1\n",
      metadata: { tool: "run_command" },
    });
    const withMore = mergeAgentEventIntoMessages(withOutput, {
      type: "tool_output",
      content: "line2\n",
      metadata: { tool: "run_command" },
    });
    const final = mergeAgentEventIntoMessages(withMore, {
      type: "tool_result",
      content: "done",
      metadata: { tool: "run_command", success: true },
    });
    const toolOutputs = final.filter(
      (item) => item.kind === "agent" && item.event.type === "tool_output"
    );
    expect(toolOutputs).toHaveLength(0);
    const results = final.filter(
      (item) => item.kind === "agent" && item.event.type === "tool_result"
    );
    expect(results).toHaveLength(1);
  });

  it("replaces duplicate final bubbles in the current turn", () => {
    const withUser: ChatItem[] = [
      { kind: "user", id: "u1", content: "go", at: 1 },
    ];
    const firstFinal = mergeAgentEventIntoMessages(withUser, {
      type: "final",
      content: "First answer",
    });
    const secondFinal = mergeAgentEventIntoMessages(firstFinal, {
      type: "final",
      content: "Second answer",
    });
    const finals = secondFinal.filter(
      (item) => item.kind === "agent" && item.event.type === "final"
    );
    expect(finals).toHaveLength(1);
    if (finals[0].kind === "agent") {
      expect(finals[0].event.content).toBe("Second answer");
    }
  });
});
