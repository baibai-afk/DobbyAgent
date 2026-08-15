function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

type Lang = "python" | "typescript" | "javascript" | "json" | "markdown" | "shell" | "generic";

function detectLang(filename: string): Lang {
  const ext = filename.includes(".") ? filename.split(".").pop()?.toLowerCase() : "";
  switch (ext) {
    case "py":
      return "python";
    case "ts":
    case "tsx":
      return "typescript";
    case "js":
    case "jsx":
      return "javascript";
    case "json":
    case "jsonl":
      return "json";
    case "md":
    case "markdown":
      return "markdown";
    case "sh":
    case "bash":
    case "ps1":
    case "bat":
      return "shell";
    default:
      return "generic";
  }
}

function highlightGeneric(code: string): string {
  return escapeHtml(code)
    .replace(/(\/\/.*$|#.*$)/gm, '<span class="syntax-comment">$1</span>')
    .replace(/("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)/g, '<span class="syntax-string">$1</span>')
    .replace(
      /\b(import|from|export|class|def|return|if|else|elif|for|while|try|except|async|await|const|let|var|function|true|false|null|undefined)\b/g,
      '<span class="syntax-keyword">$1</span>'
    );
}

function highlightJson(code: string): string {
  return escapeHtml(code).replace(
    /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?/g,
    (match, _q, colon) => {
      if (colon) return `<span class="syntax-key">${match.slice(0, -1)}</span>:`;
      if (match.startsWith('"')) return `<span class="syntax-string">${match}</span>`;
      if (/true|false|null/.test(match)) return `<span class="syntax-keyword">${match}</span>`;
      return `<span class="syntax-number">${match}</span>`;
    }
  );
}

function highlightMarkdown(code: string): string {
  return escapeHtml(code)
    .replace(/^#{1,6}\s.+$/gm, (line) => `<span class="syntax-heading">${line}</span>`)
    .replace(/`[^`]+`/g, (m) => `<span class="syntax-string">${m}</span>`)
    .replace(/\*\*[^*]+\*\*/g, (m) => `<span class="syntax-keyword">${m}</span>`);
}

export function highlightCode(content: string, filename: string): string {
  const lang = detectLang(filename);
  if (lang === "json") return highlightJson(content);
  if (lang === "markdown") return highlightMarkdown(content);
  return highlightGeneric(content);
}
