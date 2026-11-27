import { execFile } from "child_process";
import * as fs from "fs";
import * as path from "path";
import { app } from "electron";
import {
  readWindowAwarenessConfig,
  writeWindowAwarenessConfig,
  type WindowAwarenessConfig,
} from "./windowAwarenessConfig";
import { applyProcessPolicy } from "./windowAwarenessPolicy";
import { enrichWindowContext, type WindowSnapshot } from "./windowTitleHints";

export type ForegroundWindowContext = WindowSnapshot & {
  openFileHint?: string;
  pageTitleHint?: string;
  appLabel?: string;
};

export type { WindowAwarenessConfig };
export { readWindowAwarenessConfig, writeWindowAwarenessConfig };

function scriptsDir(): string {
  if (app.isPackaged) {
    const bundled = path.join(process.resourcesPath, "scripts");
    if (fs.existsSync(bundled)) return bundled;
  }
  return path.resolve(__dirname, "..", "..", "scripts");
}

function foregroundScriptPath(): string {
  return path.join(scriptsDir(), "get-foreground-window.ps1");
}

function runForegroundScript(): Promise<WindowSnapshot | null> {
  if (process.platform !== "win32") return Promise.resolve(null);

  const script = foregroundScriptPath();
  if (!fs.existsSync(script)) return Promise.resolve(null);

  return new Promise((resolve) => {
    execFile(
      "powershell.exe",
      ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script],
      { windowsHide: true, timeout: 2000, maxBuffer: 256 * 1024 },
      (err, stdout) => {
        if (err || !stdout?.trim()) {
          resolve(null);
          return;
        }
        try {
          const raw = JSON.parse(stdout.trim()) as Partial<WindowSnapshot>;
          resolve({
            windowTitle: String(raw.windowTitle ?? ""),
            processName: String(raw.processName ?? ""),
            exePath: String(raw.exePath ?? ""),
            pid: Number(raw.pid ?? 0),
          });
        } catch {
          resolve(null);
        }
      }
    );
  });
}

export async function getForegroundWindowSnapshot(): Promise<WindowSnapshot | null> {
  return runForegroundScript();
}

export async function getForegroundWindowContext(
  config?: WindowAwarenessConfig
): Promise<ForegroundWindowContext | null> {
  const cfg = config ?? readWindowAwarenessConfig();
  if (!cfg.enabled) return null;

  const snapshot = await getForegroundWindowSnapshot();
  if (!snapshot) return null;

  const allowed = applyProcessPolicy(snapshot, cfg);
  if (!allowed) return null;

  return enrichWindowContext(allowed);
}

export function toClientContextPayload(ctx: ForegroundWindowContext): Record<string, unknown> {
  return {
    window_title: ctx.windowTitle,
    process_name: ctx.processName,
    exe_path: ctx.exePath || undefined,
    pid: ctx.pid || undefined,
    open_file_hint: ctx.openFileHint || undefined,
    page_title_hint: ctx.pageTitleHint || undefined,
    app_label: ctx.appLabel || undefined,
  };
}
