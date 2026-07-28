import { describe, expect, it } from "vitest";
import type { ChatItem } from "./chatTypes";
import {
  DEFAULT_ACTIVITY_LABEL,
  deriveLiveActivity,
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
      "Subtask 2/5: Fix bug — Running read_file (step 3)..."
    );
  });

  it("shows approval_required label", () => {
    const items = [agentItem("approval_required", "run_command")];
    expect(deriveLiveActivity(items, true)).toBe("等待确认…");
  });

  it("falls back to default label", () => {
    const items = [{ kind: "user", id: "u1", content: "hi", at: 1 } as ChatItem];
    expect(deriveLiveActivity(items, true)).toBe(DEFAULT_ACTIVITY_LABEL);
  });
});

describe("mergeAgentEventIntoMessages", () => {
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

  it("replaces tool_output preview with tool_result", () => {
    const withPreview = mergeAgentEventIntoMessages([], {
      type: "tool_output",
      content: "partial",
    });
    const withResult = mergeAgentEventIntoMessages(withPreview, {
      type: "tool_result",
      content: "full output",
      metadata: { tool: "run_command", success: true },
    });
    expect(withResult).toHaveLength(1);
    if (withResult[0].kind === "agent") {
      expect(withResult[0].event.type).toBe("tool_result");
      expect(withResult[0].event.content).toBe("full output");
    }
  });
});
