import { highlightCode } from "../lib/syntaxHighlight";

export function TextFilePreview({
  content,
  truncated,
  filename = "",
}: {
  content: string;
  truncated?: boolean;
  filename?: string;
}) {
  const html = filename ? highlightCode(content, filename) : content;

  return (
    <div className="h-full flex flex-col min-h-0 preview-code-body">
      {truncated && (
        <div className="syntax-truncate-banner">
          Content truncated (over 100KB); showing first 100KB only
        </div>
      )}
      {filename ? (
        <pre
          className="syntax-block syntax-code-block flex-1 overflow-auto"
          dangerouslySetInnerHTML={{ __html: html }}
        />
      ) : (
        <pre className="syntax-code-block flex-1 overflow-auto">{content}</pre>
      )}
    </div>
  );
}
