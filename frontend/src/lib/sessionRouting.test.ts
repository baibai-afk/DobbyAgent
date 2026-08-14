import { describe, expect, it } from "vitest";
import { mergeAgentEventIntoMessages } from "./chatActivity";
import type { ChatItem } from "./chatTypes";

/** Regression: events merged into a session bucket must not depend on React closure sessionId. */
describe("session message routing", () => {
  it("writes agent events into the explicit session bucket via merge helper", () => {
    const buckets = new Map<string, ChatItem[]>();
    buckets.set("session-a", []);
    buckets.set("session-b", []);

    const appendToSession = (sessionId: string, ev: { type: string; content: string }) => {
      const prev = buckets.get(sessionId) ?? [];
      buckets.set(sessionId, mergeAgentEventIntoMessages(prev, ev));
    };

    appendToSession("session-a", { type: "status", content: "Starting A" });
    appendToSession("session-b", { type: "status", content: "Starting B" });
    appendToSession("session-a", { type: "final", content: "Done A" });

    expect(buckets.get("session-a")).toHaveLength(2);
    expect(buckets.get("session-b")).toHaveLength(1);
    expect(buckets.get("session-a")?.[0]).toMatchObject({
      kind: "agent",
      event: { type: "status", content: "Starting A" },
    });
    expect(buckets.get("session-b")?.[0]).toMatchObject({
      kind: "agent",
      event: { type: "status", content: "Starting B" },
    });
  });
});
