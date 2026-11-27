import { describe, expect, it } from "vitest";
import { displaySessionTitle, isPlaceholderSessionTitle } from "./sessionTitle";

describe("sessionTitle", () => {
  it("detects Chinese placeholder titles", () => {
    expect(isPlaceholderSessionTitle("新任务")).toBe(true);
    expect(isPlaceholderSessionTitle("新建任务")).toBe(true);
    expect(isPlaceholderSessionTitle("修复登录 bug")).toBe(false);
  });

  it("uses fallback label for placeholders", () => {
    expect(displaySessionTitle("新任务", "新任务")).toBe("新任务");
    expect(displaySessionTitle("修复登录 bug", "新任务")).toBe("修复登录 bug");
  });
});
