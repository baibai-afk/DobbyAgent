/**
 * Tiny dependency-free syntax highlighter.
 *
 * Tokenizes the RAW source in a single pass (comment / string / number /
 * keyword alternatives share one regex, so tokens never nest), then
 * HTML-escapes each slice. Never run regex replacements on already-generated
 * HTML — span attributes would get re-tokenized (the classic
 * `class="syntax-string">` garbage bug).
 */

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

type TokenRule = { re: string; className: string };

const KEYWORDS =
  "import|from|export|default|class|def|return|if|elif|else|for|while|try|except|finally|raise|with|as|async|await|yield|const|let|var|function|lambda|pass|break|continue|and|or|not|in|is|None|True|False|null|undefined|true|false|new|this|self|super|switch|case|interface|type|enum|public|private|static|void|struct|impl|fn|match";

const GENERIC_RULES: TokenRule[] = [
  // comments: /* block */, // line, # line
  { re: "\\/\\*[\\s\\S]*?\\*\\/|\\/\\/[^\\n]*|#[^\\n]*", className: "syntax-comment" },
  // strings: "..." / '...' / `...`
  {
    re: '"(?:\\\\.|[^"\\\\\\n])*"|\'(?:\\\\.|[^\'\\\\\\n])*\'|`(?:\\\\.|[^`\\\\])*`',
    className: "syntax-string",
  },
  { re: "\\b(?:0[xX][0-9a-fA-F]+|\\d+(?:\\.\\d+)?)\\b", className: "syntax-number" },
  { re: `\\b(?:${KEYWORDS})\\b`, className: "syntax-keyword" },
];

const JSON_RULES: TokenRule[] = [
  { re: '"(?:\\\\.|[^"\\\\])*"(?=\\s*:)', className: "syntax-key" },
  { re: '"(?:\\\\.|[^"\\\\])*"', className: "syntax-string" },
  { re: "\\b(?:true|false|null)\\b", className: "syntax-keyword" },
  { re: "-?\\b\\d+(?:\\.\\d+)?(?:[eE][+-]?\\d+)?\\b", className: "syntax-number" },
];

const MARKDOWN_RULES: TokenRule[] = [
  { re: "^#{1,6}[^\\n]*", className: "syntax-heading" },
  { re: "```[\\s\\S]*?```", className: "syntax-string" },
  { re: "`[^`\\n]+`", className: "syntax-string" },
  { re: "\\*\\*[^*\\n]+\\*\\*", className: "syntax-keyword" },
  { re: "^\\s*[-*+]\\s", className: "syntax-keyword" },
];

function tokenize(raw: string, rules: TokenRule[]): string {
  const combined = new RegExp(rules.map((rule) => `(${rule.re})`).join("|"), "gm");
  let out = "";
  let last = 0;
  for (const match of raw.matchAll(combined)) {
    const index = match.index ?? 0;
    out += escapeHtml(raw.slice(last, index));
    let className = "";
    for (let i = 0; i < rules.length; i += 1) {
      if (match[i + 1] !== undefined) {
        className = rules[i].className;
        break;
      }
    }
    out += `<span class="${className}">${escapeHtml(match[0])}</span>`;
    last = index + match[0].length;
  }
  out += escapeHtml(raw.slice(last));
  return out;
}

export function highlightCode(content: string, filename: string): string {
  const lang = detectLang(filename);
  if (lang === "json") return tokenize(content, JSON_RULES);
  if (lang === "markdown") return tokenize(content, MARKDOWN_RULES);
  return tokenize(content, GENERIC_RULES);
}
