export type ClipboardCaptureCategory =
  | "code"
  | "stack_trace"
  | "file_path"
  | "url"
  | "long_text"
  | "custom";

export type ClipboardCustomRule = {
  id: string;
  name: string;
  pattern: string;
  enabled?: boolean;
  action: "prompt" | "skill";
  promptTemplate?: string;
  templateId?: string;
};

export type ClipboardBuiltInFlags = {
  code: boolean;
  stack_trace: boolean;
  file_path: boolean;
  url: boolean;
  long_text: boolean;
};

export type ClassifyResult = {
  category: ClipboardCaptureCategory;
  label: string;
  prompt: string;
  paths: string[];
  ruleId?: string;
};

const CATEGORY_LABELS: Record<ClipboardCaptureCategory, string> = {
  code: "Code snippet",
  stack_trace: "Error log",
  file_path: "Local path",
  url: "Web link",
  long_text: "Long text",
  custom: "Custom rule",
};

const CODE_MARKERS = [
  /\bdef\s+\w+\s*\(/,
  /\bfunction\s+\w+\s*\(/,
  /\b(class|interface|struct)\s+\w+/,
  /\bimport\s+[\w.{}\s,*]+\s+from\s+['"]/,
  /\bpublic\s+(static\s+)?(void|class|int|string)\b/,
  /^\s*#include\s+[<"]/m,
  /^\s*package\s+[\w.]+;/m,
  /;\s*$/m,
  /\{\s*\n[\s\S]*\}/,
];

const STACK_MARKERS = [/Traceback \(most recent call last\)/i, /\bat\s+[\w./\\:]+\(\d+\)/, /Exception in thread/i];

const WIN_PATH = /^[a-zA-Z]:\\(?:[^<>:"|?*\n\r]+\\)*[^<>:"|?*\n\r]*$/;
const UNIX_PATH = /^\/(?:[^/\0\n\r]+\/)*[^/\0\n\r]*$/;
const URL_RE = /^https?:\/\/[^\s]+$/i;

export function extractPathLike(text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed || trimmed.includes("\n")) return null;
  const unquoted = trimmed.replace(/^["']|["']$/g, "");
  if (WIN_PATH.test(unquoted) || UNIX_PATH.test(unquoted)) return unquoted;
  return null;
}

function isLikelyCode(text: string): boolean {
  if (text.length < 24) return false;
  let score = 0;
  for (const re of CODE_MARKERS) {
    if (re.test(text)) score += 1;
  }
  return score >= 2;
}

function isStackTrace(text: string): boolean {
  if (text.length < 40) return false;
  let hits = 0;
  for (const re of STACK_MARKERS) {
    if (re.test(text)) hits += 1;
  }
  return hits >= 1 && (text.includes("\n") || /Error:/i.test(text));
}

export function buildClipboardPrompt(
  category: ClipboardCaptureCategory,
  text: string,
  paths: string[]
): string {
  const pathLine = paths.length ? paths.join("\n") : text.trim();
  switch (category) {
    case "stack_trace":
      return `Analyze the following stack trace, explain the root cause, and provide actionable fix steps:\n\n${text.trim()}`;
    case "code":
      return `Explain the following code snippet, its purpose, potential bugs, and refactoring opportunities:\n\n\`\`\`\n${text.trim()}\n\`\`\``;
    case "file_path":
      return `Read and analyze the following path(s):\n${pathLine}`;
    case "url":
      return `Fetch and summarize the following page, highlighting key points and actionable recommendations:\n${text.trim()}`;
    case "long_text":
      return `Summarize the following long text and list key takeaways:\n\n${text.trim()}`;
    default:
      return text.trim();
  }
}

function applyTemplate(template: string, text: string, paths: string[]): string {
  const pathLine = paths.length ? paths.map((p) => `- ${p}`).join("\n") : text.trim();
  return template.replace(/\{text\}/g, text.trim()).replace(/\{paths\}/g, pathLine);
}

function matchCustomRule(text: string, rules: ClipboardCustomRule[]): ClassifyResult | null {
  for (const rule of rules) {
    if (rule.enabled === false) continue;
    if (!rule.pattern?.trim()) continue;
    let re: RegExp;
    try {
      re = new RegExp(rule.pattern, "i");
    } catch {
      continue;
    }
    if (!re.test(text)) continue;

    const paths: string[] = [];
    const pathLike = extractPathLike(text);
    if (pathLike) paths.push(pathLike);

    let prompt = "";
    if (rule.promptTemplate?.trim()) {
      prompt = applyTemplate(rule.promptTemplate, text, paths);
    }
    if (!prompt) {
      prompt = `Process the following per rule "${rule.name}":\n\n${text.trim()}`;
    }

    return {
      category: "custom",
      label: rule.name,
      prompt,
      paths,
      ruleId: rule.id,
    };
  }
  return null;
}

export function classifyClipboardText(
  text: string,
  builtIn: ClipboardBuiltInFlags,
  customRules: ClipboardCustomRule[] = [],
  pathExists?: (p: string) => boolean
): ClassifyResult | null {
  const trimmed = text.trim();
  if (trimmed.length < 8) return null;

  const custom = matchCustomRule(trimmed, customRules);
  if (custom) return custom;

  const pathLike = extractPathLike(trimmed);
  if (pathLike && builtIn.file_path && (!pathExists || pathExists(pathLike))) {
    return {
      category: "file_path",
      label: CATEGORY_LABELS.file_path,
      prompt: buildClipboardPrompt("file_path", trimmed, [pathLike]),
      paths: [pathLike],
    };
  }

  if (builtIn.url && URL_RE.test(trimmed)) {
    return {
      category: "url",
      label: CATEGORY_LABELS.url,
      prompt: buildClipboardPrompt("url", trimmed, []),
      paths: [],
    };
  }

  if (builtIn.stack_trace && isStackTrace(trimmed)) {
    return {
      category: "stack_trace",
      label: CATEGORY_LABELS.stack_trace,
      prompt: buildClipboardPrompt("stack_trace", trimmed, []),
      paths: [],
    };
  }

  if (builtIn.code && isLikelyCode(trimmed)) {
    return {
      category: "code",
      label: CATEGORY_LABELS.code,
      prompt: buildClipboardPrompt("code", trimmed, []),
      paths: [],
    };
  }

  if (builtIn.long_text && trimmed.length > 800) {
    return {
      category: "long_text",
      label: CATEGORY_LABELS.long_text,
      prompt: buildClipboardPrompt("long_text", trimmed, []),
      paths: [],
    };
  }

  return null;
}

export function clipboardSessionTitle(label: string): string {
  return `Clipboard · ${label}`.slice(0, 80);
}

export { CATEGORY_LABELS };
