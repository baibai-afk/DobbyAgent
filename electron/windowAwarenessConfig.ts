import * as fs from "fs";
import * as path from "path";
import { app } from "electron";
import { DEFAULT_BLOCKED_PROCESSES } from "./windowAwarenessPolicy";

export type WindowAwarenessPolicy = "blocklist" | "allowlist";

export type WindowAwarenessConfig = {
  enabled: boolean;
  policy: WindowAwarenessPolicy;
  blockedProcesses: string[];
  allowedProcesses: string[];
  skipWhenForegroundIsOrion: boolean;
};

export const DEFAULT_WINDOW_AWARENESS_CONFIG: WindowAwarenessConfig = {
  enabled: false,
  policy: "blocklist",
  blockedProcesses: [...DEFAULT_BLOCKED_PROCESSES],
  allowedProcesses: [],
  skipWhenForegroundIsOrion: true,
};

export function windowAwarenessConfigPath(): string {
  return path.join(app.getPath("userData"), "window-awareness.json");
}

export function readWindowAwarenessConfig(): WindowAwarenessConfig {
  const file = windowAwarenessConfigPath();
  try {
    if (!fs.existsSync(file)) {
      return { ...DEFAULT_WINDOW_AWARENESS_CONFIG, blockedProcesses: [...DEFAULT_BLOCKED_PROCESSES] };
    }
    const raw = JSON.parse(fs.readFileSync(file, "utf8")) as Partial<WindowAwarenessConfig>;
    return {
      enabled: raw.enabled === true,
      policy: raw.policy === "allowlist" ? "allowlist" : "blocklist",
      blockedProcesses: Array.isArray(raw.blockedProcesses)
        ? raw.blockedProcesses.map(String)
        : [...DEFAULT_BLOCKED_PROCESSES],
      allowedProcesses: Array.isArray(raw.allowedProcesses) ? raw.allowedProcesses.map(String) : [],
      skipWhenForegroundIsOrion: raw.skipWhenForegroundIsOrion !== false,
    };
  } catch {
    return { ...DEFAULT_WINDOW_AWARENESS_CONFIG, blockedProcesses: [...DEFAULT_BLOCKED_PROCESSES] };
  }
}

export function writeWindowAwarenessConfig(config: WindowAwarenessConfig): void {
  fs.mkdirSync(path.dirname(windowAwarenessConfigPath()), { recursive: true });
  fs.writeFileSync(windowAwarenessConfigPath(), JSON.stringify(config, null, 2), "utf8");
}
