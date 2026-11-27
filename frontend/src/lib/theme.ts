export type ThemePreference = "dark" | "light" | "system";
export type ResolvedTheme = "dark" | "light";

export const THEME_STORAGE_KEY = "orion_theme";

const THEME_META_COLORS: Record<ResolvedTheme, string> = {
  dark: "#0c0e14",
  light: "#f4f6f9",
};

const NATIVE_BG_COLORS: Record<ResolvedTheme, string> = {
  dark: "#0f1117",
  light: "#f4f6f9",
};

export function isThemePreference(value: string | null | undefined): value is ThemePreference {
  return value === "dark" || value === "light" || value === "system";
}

export function readStoredThemePreference(): ThemePreference {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    if (isThemePreference(stored)) return stored;
  } catch {
    /* ignore */
  }
  return "dark";
}

export function systemPrefersDark(): boolean {
  if (typeof window === "undefined" || !window.matchMedia) return true;
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function resolveTheme(
  preference: ThemePreference,
  prefersDark: boolean = systemPrefersDark(),
): ResolvedTheme {
  if (preference === "system") return prefersDark ? "dark" : "light";
  return preference;
}

export function themeMetaColor(resolved: ResolvedTheme): string {
  return THEME_META_COLORS[resolved];
}

export function nativeBackgroundColor(resolved: ResolvedTheme): string {
  return NATIVE_BG_COLORS[resolved];
}

export function applyResolvedTheme(resolved: ResolvedTheme): void {
  const root = document.documentElement;
  root.dataset.theme = resolved;
  root.style.colorScheme = resolved;

  let meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) {
    meta = document.createElement("meta");
    meta.setAttribute("name", "theme-color");
    document.head.appendChild(meta);
  }
  meta.setAttribute("content", themeMetaColor(resolved));

  if (typeof window !== "undefined" && window.orionDesktop?.setNativeBackgroundColor) {
    void window.orionDesktop.setNativeBackgroundColor(nativeBackgroundColor(resolved));
  }
}

export function bootstrapTheme(): ResolvedTheme {
  const preference = readStoredThemePreference();
  const resolved = resolveTheme(preference);
  applyResolvedTheme(resolved);
  return resolved;
}
