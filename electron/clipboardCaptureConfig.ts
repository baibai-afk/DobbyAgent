import * as fs from "fs";
import * as path from "path";
import { app } from "electron";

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

export type ClipboardCaptureConfig = {
  enabled: boolean;
  mode: "recommend" | "auto";
  paused: boolean;
  builtIn: {
    code: boolean;
    stack_trace: boolean;
    file_path: boolean;
    url: boolean;
    long_text: boolean;
  };
  customRules: ClipboardCustomRule[];
};

export const DEFAULT_CLIPBOARD_CAPTURE_CONFIG: ClipboardCaptureConfig = {
  enabled: false,
  mode: "recommend",
  paused: false,
  builtIn: {
    code: true,
    stack_trace: true,
    file_path: true,
    url: true,
    long_text: true,
  },
  customRules: [],
};

export function clipboardCaptureConfigPath(): string {
  return path.join(app.getPath("userData"), "clipboard-capture.json");
}

export function readClipboardCaptureConfig(): ClipboardCaptureConfig {
  const file = clipboardCaptureConfigPath();
  try {
    if (!fs.existsSync(file)) {
      return { ...DEFAULT_CLIPBOARD_CAPTURE_CONFIG, customRules: [] };
    }
    const raw = JSON.parse(fs.readFileSync(file, "utf8")) as Partial<ClipboardCaptureConfig>;
    return {
      enabled: raw.enabled === true,
      mode: raw.mode === "auto" ? "auto" : "recommend",
      paused: raw.paused === true,
      builtIn: { ...DEFAULT_CLIPBOARD_CAPTURE_CONFIG.builtIn, ...(raw.builtIn || {}) },
      customRules: Array.isArray(raw.customRules) ? raw.customRules : [],
    };
  } catch {
    return { ...DEFAULT_CLIPBOARD_CAPTURE_CONFIG, customRules: [] };
  }
}

export function writeClipboardCaptureConfig(config: ClipboardCaptureConfig): void {
  fs.mkdirSync(path.dirname(clipboardCaptureConfigPath()), { recursive: true });
  fs.writeFileSync(clipboardCaptureConfigPath(), JSON.stringify(config, null, 2), "utf8");
}
