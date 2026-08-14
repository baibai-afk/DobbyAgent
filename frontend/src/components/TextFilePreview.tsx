export function TextFilePreview({
  content,
  truncated,
}: {
  content: string;
  truncated?: boolean;
}) {
  return (
    <div className="h-full flex flex-col min-h-0">
      {truncated && (
        <div className="shrink-0 px-3 py-2 text-xs text-amber-200 bg-amber-500/10 border-b border-amber-500/30">
          内容已截断（超过 100KB），仅显示前 100KB
        </div>
      )}
      <pre className="flex-1 overflow-auto p-4 text-sm whitespace-pre-wrap font-mono text-foreground m-0 bg-card-elevated">
        {content}
      </pre>
    </div>
  );
}
