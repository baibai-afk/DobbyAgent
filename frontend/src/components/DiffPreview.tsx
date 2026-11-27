import { useMemo } from "react";
import { computeLineDiffDetailed, type DiffLine } from "../lib/textDiff";
import { useI18n } from "../context/LocaleContext";

type DiffPreviewProps = {
  path: string;
  oldText: string;
  newText: string;
  lines?: DiffLine[];
};

export function DiffPreview({ path, oldText, newText, lines }: DiffPreviewProps) {
  const { t } = useI18n();
  const diffResult = useMemo(() => {
    if (lines) return { lines, truncated: false as const, summary: undefined };
    return computeLineDiffDetailed(oldText, newText);
  }, [lines, oldText, newText]);
  const diffLines = diffResult.lines;

  return (
    <div className="diff-preview flex flex-col min-h-0 flex-1">
      <div className="px-3 py-2 text-[11px] text-muted font-mono border-b border-[var(--orion-hairline)] truncate" title={path}>
        {path}
      </div>
      {diffResult.truncated && diffResult.summary ? (
        <div className="px-3 py-2 text-xs text-amber-400/90 border-b border-[var(--orion-hairline)]">
          {t("preview.diffTruncated", { summary: diffResult.summary })}
        </div>
      ) : null}
      <pre className="diff-preview-body flex-1 overflow-auto p-0 m-0 text-xs font-mono leading-relaxed">
        {diffLines.map((line, idx) => (
          <div
            key={`${line.type}-${idx}`}
            className={
              line.type === "insert"
                ? "diff-line diff-line-insert"
                : line.type === "delete"
                  ? "diff-line diff-line-delete"
                  : "diff-line diff-line-context"
            }
          >
            <span className="diff-line-prefix">
              {line.type === "insert" ? "+" : line.type === "delete" ? "-" : " "}
            </span>
            <span className="diff-line-text">{line.text || " "}</span>
          </div>
        ))}
      </pre>
    </div>
  );
}
