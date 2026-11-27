export type ContextLaunchPayload = {
  action: string;
  paths: string[];
  kbCollection?: string;
  templateId?: string;
  templatePrompt?: string;
};

const CODE_SUFFIXES = new Set([
  ".py",
  ".ts",
  ".tsx",
  ".js",
  ".jsx",
  ".go",
  ".rs",
  ".java",
  ".c",
  ".cpp",
  ".h",
  ".cs",
  ".rb",
  ".php",
  ".swift",
  ".kt",
  ".sql",
  ".sh",
  ".ps1",
  ".bat",
]);

const DOC_SUFFIXES = new Set([".pdf", ".md", ".txt", ".docx", ".html", ".htm", ".csv"]);

function extname(p: string): string {
  const base = p.replace(/\\/g, "/").split("/").pop() || p;
  const dot = base.lastIndexOf(".");
  return dot >= 0 ? base.slice(dot).toLowerCase() : "";
}

function basename(p: string): string {
  const parts = p.replace(/\\/g, "/").split("/").filter(Boolean);
  return parts[parts.length - 1] || p;
}

export function isLikelyDirectory(paths: string[]): boolean {
  if (paths.length !== 1) return false;
  const p = paths[0];
  if (p.endsWith("\\") || p.endsWith("/")) return true;
  const ext = extname(p);
  return !ext;
}

export function splitContextPaths(paths: string[]) {
  if (isLikelyDirectory(paths)) {
    return { filePaths: [] as string[], directoryPaths: paths };
  }
  return { filePaths: paths, directoryPaths: [] as string[] };
}

function formatPathList(paths: string[]): string {
  if (paths.length === 1) return paths[0];
  return paths.map((p) => `- ${p}`).join("\n");
}

function quickPrompt(paths: string[]): string {
  if (isLikelyDirectory(paths)) {
    return `Analyze the selected directory structure and provide an overview with recommendations:\n${formatPathList(paths)}`;
  }
  if (paths.length > 1) {
    const exts = new Set(paths.map(extname));
    if ([...exts].every((e) => CODE_SUFFIXES.has(e))) {
      return `Analyze the following code files and suggest structural improvements:\n${formatPathList(paths)}`;
    }
    if ([...exts].every((e) => DOC_SUFFIXES.has(e) || e === "")) {
      return `Interpret the following documents and extract key points:\n${formatPathList(paths)}`;
    }
    return `Analyze the following selected files/paths:\n${formatPathList(paths)}`;
  }
  const ext = extname(paths[0]);
  if (CODE_SUFFIXES.has(ext)) {
    return `Analyze the code file "${basename(paths[0])}", explain its purpose, key logic, and improvement opportunities:\n${paths[0]}`;
  }
  if (DOC_SUFFIXES.has(ext)) {
    return `Interpret the document "${basename(paths[0])}", extracting core content and actionable takeaways:\n${paths[0]}`;
  }
  return `Analyze the selected file(s):\n${formatPathList(paths)}`;
}

export function buildContextPrompt(payload: ContextLaunchPayload): string {
  const { action, paths } = payload;
  switch (action) {
    case "quick":
      return quickPrompt(paths);
    case "code_audit":
      return `Perform a security audit on the following paths; list risks, severity, and remediation:\n${formatPathList(paths)}`;
    case "readme":
      return isLikelyDirectory(paths)
        ? `Generate a README for this project directory (overview, structure, install, and usage):\n${formatPathList(paths)}`
        : `Generate a README based on the following paths:\n${formatPathList(paths)}`;
    case "batch_summary":
      return `Summarize each of the following files individually, then provide an overall summary:\n${formatPathList(paths)}`;
    case "kb":
    case "kb_pick":
      if (payload.kbCollection) {
        return `Analyze the following using knowledge base collection "${payload.kbCollection}", retrieving from that collection when needed:\n${formatPathList(paths)}`;
      }
      return `Analyze the following and use knowledge base retrieval when needed:\n${formatPathList(paths)}`;
    case "skill":
      if (payload.templatePrompt?.trim()) {
        return payload.templatePrompt.replace(/\{paths\}/g, formatPathList(paths));
      }
      return `Process using custom template "${payload.templateId || "skill"}":\n${formatPathList(paths)}`;
    default:
      return quickPrompt(paths);
  }
}

export function contextSessionTitle(payload: ContextLaunchPayload): string {
  if (payload.paths.length === 1) {
    return `Analyze ${basename(payload.paths[0])}`.slice(0, 80);
  }
  return `Context menu analysis (${payload.paths.length} items)`.slice(0, 80);
}
