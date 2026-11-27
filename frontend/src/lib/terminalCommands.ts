import type { TerminalLine } from "../context/TerminalContext";

export type TerminalCommandBlock = {
  id: string;
  command: string;
  source: "agent" | "user";
  text: string;
  exitCode?: number;
  success?: boolean;
  timestamp: number;
  inProgress: boolean;
};

export function buildTerminalCommandBlocks(lines: TerminalLine[]): TerminalCommandBlock[] {
  const blocks: TerminalCommandBlock[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    const next = lines[index + 1];
    const prompt = line.text.startsWith("$ ");
    const command =
      line.command?.trim() ||
      (prompt ? line.text.slice(2).split("\n")[0]?.trim() : "") ||
      "(command)";

    if (
      prompt &&
      next &&
      next.exitCode !== undefined &&
      (next.command === line.command || !next.command)
    ) {
      blocks.push({
        id: next.id,
        command,
        source: line.source,
        text: next.text,
        exitCode: next.exitCode,
        success: next.success,
        timestamp: next.timestamp,
        inProgress: false,
      });
      index += 2;
      continue;
    }

    blocks.push({
      id: line.id,
      command,
      source: line.source,
      text: prompt ? line.text : line.text,
      exitCode: line.exitCode,
      success: line.success,
      timestamp: line.timestamp,
      inProgress: line.exitCode === undefined,
    });
    index += 1;
  }

  return blocks;
}

export function clampCommandIndex(index: number, blockCount: number): number {
  if (blockCount <= 0) return 0;
  return Math.min(Math.max(index, 0), blockCount - 1);
}
