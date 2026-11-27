import { execFile } from "child_process";
import * as fs from "fs";
import * as path from "path";
import { app } from "electron";
import { encodeContextPaths } from "./contextLaunch";

export type PinnedTemplate = {
  id: string;
  label: string;
  prompt: string;
  enabled?: boolean;
};

export type ContextMenuConfig = {
  enabled: boolean;
  builtIn: {
    quick: boolean;
    code_audit: boolean;
    readme: boolean;
    batch_summary: boolean;
    kb_pick: boolean;
  };
  pinnedTemplates: PinnedTemplate[];
  kbCollections: string[];
};

/** Bump when registry layout changes so installed apps re-register on next launch. */
const CONTEXT_MENU_REGISTRY_VERSION = "2-nested-shell";

const DEFAULT_CONFIG: ContextMenuConfig = {
  enabled: true,
  builtIn: {
    quick: true,
    code_audit: true,
    readme: true,
    batch_summary: true,
    kb_pick: true,
  },
  pinnedTemplates: [],
  kbCollections: [],
};

export function contextMenuConfigPath(): string {
  return path.join(app.getPath("userData"), "context-menu.json");
}

export function readContextMenuConfig(): ContextMenuConfig {
  const file = contextMenuConfigPath();
  try {
    if (!fs.existsSync(file)) return { ...DEFAULT_CONFIG, pinnedTemplates: [], kbCollections: [] };
    const raw = JSON.parse(fs.readFileSync(file, "utf8")) as Partial<ContextMenuConfig>;
    return {
      enabled: raw.enabled !== false,
      builtIn: { ...DEFAULT_CONFIG.builtIn, ...(raw.builtIn || {}) },
      pinnedTemplates: Array.isArray(raw.pinnedTemplates) ? raw.pinnedTemplates : [],
      kbCollections: Array.isArray(raw.kbCollections) ? raw.kbCollections : [],
    };
  } catch {
    return { ...DEFAULT_CONFIG, pinnedTemplates: [], kbCollections: [] };
  }
}

export function writeContextMenuConfig(config: ContextMenuConfig): void {
  fs.mkdirSync(path.dirname(contextMenuConfigPath()), { recursive: true });
  fs.writeFileSync(contextMenuConfigPath(), JSON.stringify(config, null, 2), "utf8");
}

function scriptsDir(): string {
  if (app.isPackaged) {
    const bundled = path.join(process.resourcesPath, "scripts");
    if (fs.existsSync(bundled)) return bundled;
  }
  return path.resolve(__dirname, "..", "..", "scripts");
}

function launchScriptPath(): string {
  return path.join(scriptsDir(), "orion-context-launch.ps1");
}

function registerScriptPath(): string {
  return path.join(scriptsDir(), "register-context-menu.ps1");
}

function unregisterScriptPath(): string {
  return path.join(scriptsDir(), "unregister-context-menu.ps1");
}

function installDir(): string {
  if (app.isPackaged) {
    return path.dirname(process.execPath);
  }
  return path.resolve(__dirname, "..", "..");
}

function runPowerShell(script: string, args: string[]): Promise<{ ok: boolean; output: string }> {
  return new Promise((resolve) => {
    execFile(
      "powershell.exe",
      ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, ...args],
      { windowsHide: true, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout, stderr) => {
        const output = `${stdout || ""}${stderr || ""}`.trim();
        resolve({ ok: !err, output: output || (err ? String(err) : "") });
      }
    );
  });
}

export async function registerExplorerContextMenu(config?: ContextMenuConfig): Promise<{ ok: boolean; output: string }> {
  if (process.platform !== "win32") {
    return { ok: false, output: "Only supported on Windows" };
  }
  const cfg = config || readContextMenuConfig();
  writeContextMenuConfig(cfg);
  const script = registerScriptPath();
  if (!fs.existsSync(script)) {
    return { ok: false, output: `Missing script: ${script}` };
  }
  const configArg = contextMenuConfigPath();
  const args = ["-InstallDir", installDir(), "-ConfigPath", configArg];
  if (!fs.existsSync(contextMenuRegistrationMarkerPath())) {
    args.push("-SkipUnregister");
  }
  return runPowerShell(script, args);
}

function contextMenuRegistrationMarkerPath(): string {
  return path.join(app.getPath("userData"), "context-menu-registered.json");
}

export async function ensureExplorerContextMenuRegistered(): Promise<void> {
  if (process.platform !== "win32" || !app.isPackaged) return;
  const cfg = readContextMenuConfig();
  if (!cfg.enabled) return;

  const marker = contextMenuRegistrationMarkerPath();
  try {
    if (fs.existsSync(marker)) {
      const raw = JSON.parse(fs.readFileSync(marker, "utf8")) as {
        version?: string;
        menuRegistryVersion?: string;
      };
      if (
        raw.version === app.getVersion() &&
        raw.menuRegistryVersion === CONTEXT_MENU_REGISTRY_VERSION
      ) {
        return;
      }
    }
  } catch {
    /* re-register */
  }

  const result = await registerExplorerContextMenu(cfg);
  if (result.ok) {
    fs.mkdirSync(path.dirname(marker), { recursive: true });
    fs.writeFileSync(
      marker,
      JSON.stringify(
        {
          version: app.getVersion(),
          menuRegistryVersion: CONTEXT_MENU_REGISTRY_VERSION,
          at: new Date().toISOString(),
        },
        null,
        2
      ),
      "utf8"
    );
  } else {
    console.warn("Context menu registration failed:", result.output);
  }
}

export async function unregisterExplorerContextMenu(): Promise<{ ok: boolean; output: string }> {
  if (process.platform !== "win32") {
    return { ok: false, output: "Only supported on Windows" };
  }
  const script = unregisterScriptPath();
  if (!fs.existsSync(script)) {
    return { ok: false, output: `Missing script: ${script}` };
  }
  return runPowerShell(script, []);
}

export function buildContextArgv(payload: {
  action: string;
  paths: string[];
  kbCollection?: string;
  templateId?: string;
  templatePrompt?: string;
}): string[] {
  const args = ["--context-action", payload.action, "--context-paths", encodeContextPaths(payload.paths)];
  if (payload.kbCollection) args.push("--context-kb-collection", payload.kbCollection);
  if (payload.templateId) args.push("--context-template-id", payload.templateId);
  if (payload.templatePrompt) args.push("--context-template-prompt", payload.templatePrompt);
  return args;
}

export { launchScriptPath, installDir };
