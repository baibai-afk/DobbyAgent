import { describe, expect, it } from "vitest";
import type { ChatItem } from "./chatTypes";
import { deriveUsageStats, formatCost, formatTokens } from "./usageStats";

function user(content: string): ChatItem {
  return { kind: "user", id: `u-${content}`, content, at: 0 };
}

function usage(meta: Record<string, unknown>): ChatItem {
  return {
    kind: "agent",
    id: `a-${Math.random()}`,
    event: { type: "usage", content: "", metadata: meta },
    at: 0,
  };
}

describe("deriveUsageStats", () => {
  it("returns zeroed stats when there is no usage", () => {
    const stats = deriveUsageStats([user("hi")]);
    expect(stats.hasData).toBe(false);
    expect(stats.total.calls).toBe(0);
    expect(stats.total.totalTokens).toBe(0);
  });

  it("accumulates tokens, cost and call count", () => {
    const stats = deriveUsageStats([
      user("one"),
      usage({ prompt_tokens: 100, completion_tokens: 20, total_tokens: 120, cost: 0.001 }),
      usage({ prompt_tokens: 200, completion_tokens: 40, total_tokens: 240, cost: 0.002 }),
    ]);
    expect(stats.hasData).toBe(true);
    expect(stats.total.calls).toBe(2);
    expect(stats.total.promptTokens).toBe(300);
    expect(stats.total.completionTokens).toBe(60);
    expect(stats.total.totalTokens).toBe(360);
    expect(stats.total.cost).toBeCloseTo(0.003, 6);
  });

  it("scopes currentTurn to events after the last user message", () => {
    const stats = deriveUsageStats([
      user("first"),
      usage({ total_tokens: 500, cost: 0.01 }),
      user("second"),
      usage({ total_tokens: 120, cost: 0.002 }),
      usage({ total_tokens: 80, cost: 0.001 }),
    ]);
    expect(stats.total.totalTokens).toBe(700);
    expect(stats.currentTurn.totalTokens).toBe(200);
    expect(stats.currentTurn.calls).toBe(2);
  });

  it("derives total from prompt+completion when total_tokens is missing", () => {
    const stats = deriveUsageStats([user("x"), usage({ prompt_tokens: 30, completion_tokens: 12 })]);
    expect(stats.total.totalTokens).toBe(42);
  });

  it("ignores malformed metadata", () => {
    const stats = deriveUsageStats([
      user("x"),
      usage({ prompt_tokens: "oops", completion_tokens: null, cost: undefined }),
    ]);
    expect(stats.total.totalTokens).toBe(0);
    expect(stats.total.cost).toBe(0);
    expect(stats.total.calls).toBe(1);
  });
});

describe("formatTokens", () => {
  it("formats ranges compactly", () => {
    expect(formatTokens(0)).toBe("0");
    expect(formatTokens(932)).toBe("932");
    expect(formatTokens(1200)).toBe("1.2k");
    expect(formatTokens(12_400)).toBe("12k");
    expect(formatTokens(3_210_000)).toBe("3.21M");
  });
});

describe("formatCost", () => {
  it("formats cost across magnitudes", () => {
    expect(formatCost(0)).toBe("$0");
    expect(formatCost(0.00005)).toBe("<$0.0001");
    expect(formatCost(0.0032)).toBe("$0.0032");
    expect(formatCost(0.42)).toBe("$0.420");
    expect(formatCost(3.5)).toBe("$3.50");
  });
});
