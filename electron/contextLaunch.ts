export type ContextLaunchPayload = {
  action: string;
  paths: string[];
  kbCollection?: string;
  templateId?: string;
  templatePrompt?: string;
};

function decodePaths(raw: string): string[] {
  const trimmed = raw.trim();
  if (!trimmed) return [];
  try {
    const json = Buffer.from(trimmed, "base64url").toString("utf8");
    const parsed = JSON.parse(json) as unknown;
    if (Array.isArray(parsed)) {
      return parsed.map((p) => String(p).trim()).filter(Boolean);
    }
  } catch {
    /* fall through */
  }
  try {
    const parsed = JSON.parse(trimmed) as unknown;
    if (Array.isArray(parsed)) {
      return parsed.map((p) => String(p).trim()).filter(Boolean);
    }
  } catch {
    /* fall through */
  }
  return [trimmed];
}

export function encodeContextPaths(paths: string[]): string {
  return Buffer.from(JSON.stringify(paths), "utf8").toString("base64url");
}

export function parseContextLaunchFromArgv(argv: string[]): ContextLaunchPayload | null {
  let action = "";
  let pathsRaw = "";
  let kbCollection = "";
  let templateId = "";
  let templatePrompt = "";

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--context-action" && argv[i + 1]) {
      action = argv[++i];
      continue;
    }
    if (arg.startsWith("--context-action=")) {
      action = arg.slice("--context-action=".length);
      continue;
    }
    if (arg === "--context-paths" && argv[i + 1]) {
      pathsRaw = argv[++i];
      continue;
    }
    if (arg.startsWith("--context-paths=")) {
      pathsRaw = arg.slice("--context-paths=".length);
      continue;
    }
    if (arg === "--context-kb-collection" && argv[i + 1]) {
      kbCollection = argv[++i];
      continue;
    }
    if (arg.startsWith("--context-kb-collection=")) {
      kbCollection = arg.slice("--context-kb-collection=".length);
      continue;
    }
    if (arg === "--context-template-id" && argv[i + 1]) {
      templateId = argv[++i];
      continue;
    }
    if (arg.startsWith("--context-template-id=")) {
      templateId = arg.slice("--context-template-id=".length);
      continue;
    }
    if (arg === "--context-template-prompt" && argv[i + 1]) {
      templatePrompt = argv[++i];
      continue;
    }
    if (arg.startsWith("--context-template-prompt=")) {
      templatePrompt = arg.slice("--context-template-prompt=".length);
      continue;
    }
  }

  if (!action) return null;
  const paths = decodePaths(pathsRaw);
  if (!paths.length && action !== "kb_pick") return null;

  const payload: ContextLaunchPayload = { action, paths };
  if (kbCollection) payload.kbCollection = kbCollection;
  if (templateId) payload.templateId = templateId;
  if (templatePrompt) payload.templatePrompt = templatePrompt;
  return payload;
}
