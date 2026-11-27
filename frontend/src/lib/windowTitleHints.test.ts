import { describe, expect, it } from "vitest";
import { enrichWindowContext, parseWindowTitleHints } from "./windowTitleHints";

describe("parseWindowTitleHints", () => {
  it("extracts VS Code open file", () => {
    const hints = parseWindowTitleHints({
      windowTitle: "api.py - backend - Visual Studio Code",
      processName: "Code",
    });
    expect(hints.openFileHint).toBe("api.py");
    expect(hints.appLabel).toBe("Visual Studio Code");
  });

  it("extracts Cursor open file", () => {
    const hints = parseWindowTitleHints({
      windowTitle: "loop.ts - AGENT - Cursor",
      processName: "Cursor",
    });
    expect(hints.openFileHint).toBe("loop.ts");
    expect(hints.appLabel).toBe("Cursor");
  });

  it("extracts browser page title hint", () => {
    const hints = parseWindowTitleHints({
      windowTitle: "FastAPI docs - Google Chrome",
      processName: "chrome",
    });
    expect(hints.pageTitleHint).toBe("FastAPI docs");
  });
});

describe("enrichWindowContext", () => {
  it("merges hints onto snapshot", () => {
    const out = enrichWindowContext({
      windowTitle: "README.md - repo - Visual Studio Code",
      processName: "Code",
      exePath: "C:\\Programs\\Code.exe",
      pid: 1,
    });
    expect(out.openFileHint).toBe("README.md");
    expect(out.windowTitle).toContain("README.md");
  });
});
