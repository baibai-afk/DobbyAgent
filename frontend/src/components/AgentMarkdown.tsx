import { memo, useCallback, useState, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { highlightCode } from "../lib/syntaxHighlight";
import { useI18n } from "../context/LocaleContext";
import { Check, Copy } from "lucide-react";

const LANG_EXT: Record<string, string> = {
  python: "x.py",
  py: "x.py",
  typescript: "x.ts",
  ts: "x.ts",
  tsx: "x.tsx",
  javascript: "x.js",
  js: "x.js",
  jsx: "x.jsx",
  json: "x.json",
  markdown: "x.md",
  md: "x.md",
  shell: "x.sh",
  bash: "x.sh",
  sh: "x.sh",
  ps1: "x.ps1",
  bat: "x.bat",
};

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);

  const copy = useCallback(() => {
    void navigator.clipboard?.writeText(code).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  }, [code]);

  const filename = LANG_EXT[lang.toLowerCase()] ?? "";
  const html = highlightCode(code, filename);

  return (
    <div className="agent-md-code">
      <div className="agent-md-code-header">
        <span className="agent-md-code-lang">{lang || "text"}</span>
        <button type="button" className="agent-md-code-copy" onClick={copy}>
          {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
          {copied ? t("common.copied") : t("common.copy")}
        </button>
      </div>
      <pre className="agent-md-code-body">
        <code dangerouslySetInnerHTML={{ __html: html }} />
      </pre>
    </div>
  );
}

/** Whole-line 【…】 headings and plain-text fallbacks get light emphasis in markdown mode. */
function normalizeChineseHeadings(content: string): string {
  return content
    .split("\n")
    .map((line) => {
      const trimmed = line.trim();
      if (/^【[^】]+】$/.test(trimmed) || /^【[^】]+】\s*.{0,40}$/.test(trimmed)) {
        return `**${trimmed}**`;
      }
      return line;
    })
    .join("\n");
}

const components = {
  code({
    className,
    children,
    ...rest
  }: {
    className?: string;
    children?: ReactNode;
  }) {
    const raw = String(children ?? "").replace(/\n$/, "");
    const match = /language-(\w+)/.exec(className || "");
    if (!match && !raw.includes("\n")) {
      return (
        <code className="inline-code" {...rest}>
          {raw}
        </code>
      );
    }
    return <CodeBlock code={raw} lang={match?.[1] ?? ""} />;
  },
  pre({ children }: { children?: ReactNode }) {
    // CodeBlock owns the <pre>; avoid double-wrapping.
    return <>{children}</>;
  },
  a({ href, children }: { href?: string; children?: ReactNode }) {
    return (
      <a href={href} target="_blank" rel="noreferrer" className="agent-md-link">
        {children}
      </a>
    );
  },
  table({ children }: { children?: ReactNode }) {
    return (
      <div className="agent-md-table-wrap">
        <table>{children}</table>
      </div>
    );
  },
};

/**
 * Markdown renderer for agent messages: headings, bold, lists, tables,
 * fenced code blocks with syntax highlighting and copy support.
 */
export const AgentMarkdown = memo(function AgentMarkdown({ content }: { content: string }) {
  const normalized = normalizeChineseHeadings(String(content ?? ""));
  return (
    <div className="agent-md">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {normalized}
      </ReactMarkdown>
    </div>
  );
});
