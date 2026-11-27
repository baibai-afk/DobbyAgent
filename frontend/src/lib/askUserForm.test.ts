import { describe, expect, it } from "vitest";
import {
  ASK_USER_OTHER,
  formatAskUserAnswers,
  isAskUserDraftComplete,
  normalizeAskUserArguments,
} from "./askUserForm";

describe("normalizeAskUserArguments", () => {
  it("parses single question with options", () => {
    const items = normalizeAskUserArguments({
      question: "Pick one",
      options: ["A", "B", "A"],
    });
    expect(items).toEqual([{ id: "q0", question: "Pick one", options: ["A", "B"] }]);
  });

  it("parses questions array", () => {
    const items = normalizeAskUserArguments({
      questions: [{ question: "First?" }, { question: "Second?", options: ["x"] }],
    });
    expect(items).toHaveLength(2);
    expect(items[1].options).toEqual(["x"]);
  });

  it("accepts questions given as plain strings", () => {
    const items = normalizeAskUserArguments({ questions: ["Env?", "Model?"] });
    expect(items).toEqual([
      { id: "q0", question: "Env?", options: [] },
      { id: "q1", question: "Model?", options: [] },
    ]);
  });

  it("accepts questions encoded as a JSON string", () => {
    const items = normalizeAskUserArguments({ questions: '[{"question": "Nested?"}]' });
    expect(items).toHaveLength(1);
    expect(items[0].question).toBe("Nested?");
  });

  it("accepts option objects and alternative question keys", () => {
    const items = normalizeAskUserArguments({
      questions: [{ text: "Pick", options: [{ label: "A" }, { value: "B" }] }],
    });
    expect(items).toEqual([{ id: "q0", question: "Pick", options: ["A", "B"] }]);
  });

  it("recovers a question from wrapped/truncated raw arguments", () => {
    const items = normalizeAskUserArguments({ raw: '{"questions": [{"question": "Recovered?' });
    expect(items).toHaveLength(1);
    expect(items[0].question).toBe("Recovered?");
  });

  it("falls back to the paused question when arguments are unusable", () => {
    const items = normalizeAskUserArguments({}, "Fallback question?");
    expect(items).toEqual([{ id: "q0", question: "Fallback question?", options: [] }]);
  });
});

describe("isAskUserDraftComplete", () => {
  const items = normalizeAskUserArguments({ question: "Q", options: ["yes"] });

  it("requires a choice when options exist", () => {
    expect(isAskUserDraftComplete(items, { q0: { choice: null, otherText: "" } })).toBe(false);
    expect(isAskUserDraftComplete(items, { q0: { choice: "yes", otherText: "" } })).toBe(true);
  });

  it("requires text when Other is selected", () => {
    expect(
      isAskUserDraftComplete(items, { q0: { choice: ASK_USER_OTHER, otherText: "" } })
    ).toBe(false);
    expect(
      isAskUserDraftComplete(items, { q0: { choice: ASK_USER_OTHER, otherText: "custom" } })
    ).toBe(true);
  });
});

describe("formatAskUserAnswers", () => {
  it("formats multi-question replies", () => {
    const items = normalizeAskUserArguments({
      questions: [{ question: "A?" }, { question: "B?", options: ["1", "2"] }],
    });
    const text = formatAskUserAnswers(items, {
      q0: { choice: null, otherText: "free" },
      q1: { choice: "2", otherText: "" },
    });
    expect(text).toContain("Q1: A?");
    expect(text).toContain("A: free");
    expect(text).toContain("A: 2");
  });
});
