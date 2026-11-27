import * as fs from "fs";
import * as path from "path";
import { app } from "electron";

export type GlobalShortcutAction =
  | "quick_input"
  | "capture_selection"
  | "pause_all"
  | "toggle_clipboard";

export type GlobalShortcutsConfig = {
  enabled: boolean;
  accelerators: Record<GlobalShortcutAction, string>;
};

const DEFAULT_CONFIG: GlobalShortcutsConfig = {
  enabled: true,
  accelerators: {
    quick_input: "Alt+Shift+O",
    capture_selection: "Alt+Shift+A",
    pause_all: "Alt+Shift+P",
    toggle_clipboard: "Alt+Shift+C",
  },
};

function configPath(): string {
  return path.join(app.getPath("userData"), "global-shortcuts.json");
}

export function readGlobalShortcutsConfig(): GlobalShortcutsConfig {
  try {
    const raw = fs.readFileSync(configPath(), "utf8");
    const parsed = JSON.parse(raw) as Partial<GlobalShortcutsConfig>;
    return {
      enabled: parsed.enabled !== false,
      accelerators: {
        ...DEFAULT_CONFIG.accelerators,
        ...(parsed.accelerators || {}),
      },
    };
  } catch {
    return { ...DEFAULT_CONFIG, accelerators: { ...DEFAULT_CONFIG.accelerators } };
  }
}

export function writeGlobalShortcutsConfig(config: GlobalShortcutsConfig): GlobalShortcutsConfig {
  const dir = path.dirname(configPath());
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
  const merged: GlobalShortcutsConfig = {
    enabled: config.enabled !== false,
    accelerators: {
      ...DEFAULT_CONFIG.accelerators,
      ...config.accelerators,
    },
  };
  fs.writeFileSync(configPath(), JSON.stringify(merged, null, 2), "utf8");
  return merged;
}
