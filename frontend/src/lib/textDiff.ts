export type DiffLine = {
  type: "context" | "insert" | "delete";
  text: string;
};

export type DiffResult = {
  lines: DiffLine[];
  truncated: boolean;
  summary?: string;
};

const MAX_DIFF_LINES = 2000;
const MAX_RENDER_LINES = 200;

/** Line-oriented diff for edit previews (insert = green, delete = red). */
export function computeLineDiff(oldText: string, newText: string): DiffLine[] {
  return computeLineDiffDetailed(oldText, newText).lines;
}

export function computeLineDiffDetailed(oldText: string, newText: string): DiffResult {
  const oldLines = oldText.replace(/\r\n/g, "\n").split("\n");
  const newLines = newText.replace(/\r\n/g, "\n").split("\n");
  const totalLines = oldLines.length + newLines.length;

  if (totalLines > MAX_DIFF_LINES) {
    const added = Math.max(0, newLines.length - oldLines.length);
    const removed = Math.max(0, oldLines.length - newLines.length);
    return {
      lines: [],
      truncated: true,
      summary: `Diff too large (${totalLines} lines). Approx +${added} / -${removed} lines.`,
    };
  }

  const n = oldLines.length;
  const m = newLines.length;
  if (n * m > 4_000_000) {
    return {
      lines: [],
      truncated: true,
      summary: `Diff too large to compute (${n} × ${m} cells).`,
    };
  }

  const lcs: number[][] = Array.from({ length: n + 1 }, () => Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      lcs[i][j] =
        oldLines[i] === newLines[j]
          ? lcs[i + 1][j + 1] + 1
          : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }

  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (oldLines[i] === newLines[j]) {
      out.push({ type: "context", text: oldLines[i] });
      i += 1;
      j += 1;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      out.push({ type: "delete", text: oldLines[i] });
      i += 1;
    } else {
      out.push({ type: "insert", text: newLines[j] });
      j += 1;
    }
  }
  while (i < n) {
    out.push({ type: "delete", text: oldLines[i] });
    i += 1;
  }
  while (j < m) {
    out.push({ type: "insert", text: newLines[j] });
    j += 1;
  }

  const changed = out.filter((line) => line.type !== "context");
  if (changed.length > MAX_RENDER_LINES) {
    const head = changed.slice(0, MAX_RENDER_LINES);
    return {
      lines: head,
      truncated: true,
      summary: `Showing first ${MAX_RENDER_LINES} changed lines of ${changed.length}.`,
    };
  }

  return { lines: out, truncated: false };
}
