import * as fs from "fs";
import * as path from "path";
import type { ClipboardCaptureCategory, ClipboardCaptureConfig, ClipboardCustomRule } from "./clipboardCaptureConfig";
import { readContextMenuConfig } from "./contextMenu";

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
  long_text: "Long document",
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

function extractExistingPath(text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed || trimmed.includes("\n")) return null;
  const unquoted = trimmed.replace(/^["']|["']$/g, "");
  if (WIN_PATH.test(unquoted) || UNIX_PATH.test(unquoted)) {
    try {
      if (fs.existsSync(unquoted)) return path.normalize(unquoted);
    } catch {
      /* ignore */
    }
  }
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

function buildPrompt(category: ClipboardCaptureCategory, text: string, paths: string[]): string {
  const pathLine = paths.length ? paths.join("\n") : text.trim();
  switch (category) {
    case "stack_trace":
      return `Analyze the following stack trace, explain the root cause, and give actionable fix steps:\n\n${text.trim()}`;
    case "code":
      return `Explain the following code snippet — what it does, potential bugs, and refactor suggestions:\n\n\`\`\`\n${text.trim()}\n\`\`\``;
    case "file_path":
      return paths.some((p) => fs.existsSync(p) && fs.statSync(p).isDirectory())
        ? `Analyze the following directory structure and summarize with recommendations:\n${pathLine}`
        : `Read and analyze the following file:\n${pathLine}`;
    case "url":
      return `Fetch and summarize the following URL, highlighting key points and actionable suggestions:\n${text.trim()}`;
    case "long_text":
      return `Summarize the following long text and list key conclusions:\n\n${text.trim()}`;
    case "custom":
      return text.trim();
    default:
      return `Analyze the following content:\n\n${text.trim()}`;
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
    const existing = extractExistingPath(text);
    if (existing) paths.push(existing);

    let prompt = "";
    if (rule.action === "skill" && rule.templateId) {
      const tpl = readContextMenuConfig().pinnedTemplates.find((t) => t.id === rule.templateId);
      if (tpl?.prompt) {
        prompt = applyTemplate(tpl.prompt, text, paths);
      }
    }
    if (!prompt && rule.promptTemplate?.trim()) {
      prompt = applyTemplate(rule.promptTemplate, text, paths);
    }
    if (!prompt) {
      prompt = `Process the following using rule "${rule.name}":\n\n${text.trim()}`;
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
  builtIn: ClipboardCaptureConfig["builtIn"],
  customRules: ClipboardCustomRule[]
): ClassifyResult | null {
  const trimmed = text.trim();
  if (trimmed.length < 8) return null;

  const custom = matchCustomRule(trimmed, customRules);
  if (custom) return custom;

  const existingPath = extractExistingPath(trimmed);
  if (existingPath && builtIn.file_path) {
    const paths = [existingPath];
    return {
      category: "file_path",
      label: CATEGORY_LABELS.file_path,
      prompt: buildPrompt("file_path", trimmed, paths),
      paths,
    };
  }

  if (builtIn.url && URL_RE.test(trimmed)) {
    return {
      category: "url",
      label: CATEGORY_LABELS.url,
      prompt: buildPrompt("url", trimmed, []),
      paths: [],
    };
  }

  if (builtIn.stack_trace && isStackTrace(trimmed)) {
    return {
      category: "stack_trace",
      label: CATEGORY_LABELS.stack_trace,
      prompt: buildPrompt("stack_trace", trimmed, []),
      paths: [],
    };
  }

  if (builtIn.code && isLikelyCode(trimmed)) {
    return {
      category: "code",
      label: CATEGORY_LABELS.code,
      prompt: buildPrompt("code", trimmed, []),
      paths: [],
    };
  }

  if (builtIn.long_text && trimmed.length > 800) {
    return {
      category: "long_text",
      label: CATEGORY_LABELS.long_text,
      prompt: buildPrompt("long_text", trimmed, []),
      paths: [],
    };
  }

  return null;
}

export { CATEGORY_LABELS };
