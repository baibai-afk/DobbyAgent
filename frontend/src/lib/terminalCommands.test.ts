import { describe, expect, it } from "vitest";
import type { TerminalLine } from "../context/TerminalContext";
import { buildTerminalCommandBlocks, clampCommandIndex } from "./terminalCommands";

describe("buildTerminalCommandBlocks", () => {
  it("merges user prompt and result lines", () => {
    const lines: TerminalLine[] = [
      {
        id: "1",
        source: "user",
        command: "echo hi",
        text: "$ echo hi\n",
        timestamp: 1,
      },
      {
        id: "2",
        source: "user",
        command: "echo hi",
        text: "hi\n[exit_code] 0",
        exitCode: 0,
        success: true,
        timestamp: 2,
      },
    ];
    const blocks = buildTerminalCommandBlocks(lines);
    expect(blocks).toHaveLength(1);
    expect(blocks[0].command).toBe("echo hi");
    expect(blocks[0].text).toContain("hi");
  });

  it("keeps single-line agent blocks", () => {
    const lines: TerminalLine[] = [
      {
        id: "a",
        source: "agent",
        command: "dir",
        text: "$ dir\nfile.txt\n[exit_code] 0",
        exitCode: 0,
        success: true,
        timestamp: 3,
      },
    ];
    const blocks = buildTerminalCommandBlocks(lines);
    expect(blocks).toHaveLength(1);
    expect(blocks[0].command).toBe("dir");
  });
});

describe("clampCommandIndex", () => {
  it("clamps to valid range", () => {
    expect(clampCommandIndex(-2, 3)).toBe(0);
    expect(clampCommandIndex(5, 3)).toBe(2);
  });
});
