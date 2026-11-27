import { describe, expect, it } from "vitest";
import { computeLineDiff } from "./textDiff";

describe("computeLineDiff", () => {
  it("marks inserts and deletes", () => {
    const lines = computeLineDiff("alpha\nbeta", "alpha\ngamma");
    expect(lines.some((l) => l.type === "delete" && l.text === "beta")).toBe(true);
    expect(lines.some((l) => l.type === "insert" && l.text === "gamma")).toBe(true);
    expect(lines.some((l) => l.type === "context" && l.text === "alpha")).toBe(true);
  });
});
