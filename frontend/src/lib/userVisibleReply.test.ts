import { describe, expect, it } from "vitest";
import { mergeFinalWithTurnThought, shouldPromoteThoughtToFinal } from "./userVisibleReply";
import { mergeAgentEventIntoMessages } from "./chatActivity";
import type { ChatItem } from "./chatTypes";

describe("shouldPromoteThoughtToFinal", () => {
  it("promotes when final is much shorter than thought", () => {
    const thought = "这是一段很长的直接回复，包含用户需要的完整说明。".repeat(3);
    expect(shouldPromoteThoughtToFinal("完成。", thought)).toBe(true);
  });

  it("does not promote when final is substantial", () => {
    const finalText = "A".repeat(200);
    expect(shouldPromoteThoughtToFinal(finalText, "short thought")).toBe(false);
  });
});

describe("mergeAgentEventIntoMessages final promotion", () => {
  it("merges thin final with preceding thought_delta", () => {
    const base: ChatItem[] = [
      { kind: "user", id: "u1", content: "hi", at: 1 },
      {
        kind: "agent",
        id: "a1",
        at: 2,
        event: {
          type: "thought_delta",
          content: "完整答案在这里，细节很多，需要全部展示给用户而不是藏在思考里。".repeat(2),
          metadata: {},
        },
      },
    ];
    const next = mergeAgentEventIntoMessages(base, {
      type: "final",
      content: "好的。",
      metadata: {},
    });
    const fin = next.find((i) => i.kind === "agent" && i.event.type === "final");
    expect(fin?.kind === "agent" && fin.event.content).toContain("完整答案");
  });
});

describe("mergeFinalWithTurnThought", () => {
  it("returns thought when promotion applies", () => {
    const thought = "完整答案在这里，细节很多，需要全部展示给用户而不是藏在思考里。".repeat(2);
    expect(mergeFinalWithTurnThought("OK", thought)).toContain("完整答案");
  });
});
