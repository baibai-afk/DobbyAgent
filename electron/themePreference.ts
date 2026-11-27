import { app, nativeTheme } from "electron";
import * as fs from "fs";
import * as path from "path";

export type ThemePreference = "dark" | "light" | "system";

export type ResolvedTheme = "dark" | "light";

const NATIVE_BG: Record<ResolvedTheme, string> = {
  dark: "#0f1117",
  light: "#f4f6f9",
};

function configPath(): string {
  return path.join(app.getPath("userData"), "theme-preference.json");
}

export function readThemePreference(): ThemePreference {
  try {
    const raw = fs.readFileSync(configPath(), "utf8");
    const data = JSON.parse(raw) as { preference?: string };
    if (data.preference === "light" || data.preference === "dark" || data.preference === "system") {
      return data.preference;
    }
  } catch {
    /* ignore */
  }
  return "dark";
}

export function writeThemePreference(preference: ThemePreference): void {
  fs.mkdirSync(path.dirname(configPath()), { recursive: true });
  fs.writeFileSync(configPath(), JSON.stringify({ preference }, null, 2), "utf8");
}

export function resolveThemePreference(preference: ThemePreference): ResolvedTheme {
  if (preference === "system") {
    return nativeTheme.shouldUseDarkColors ? "dark" : "light";
  }
  return preference;
}

export function nativeBackgroundForPreference(preference: ThemePreference): string {
  return NATIVE_BG[resolveThemePreference(preference)];
}
