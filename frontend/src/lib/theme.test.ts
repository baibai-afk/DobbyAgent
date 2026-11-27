import { describe, expect, it, vi } from "vitest";
import {
  isThemePreference,
  readStoredThemePreference,
  resolveTheme,
  themeMetaColor,
} from "./theme";

describe("theme", () => {
  it("resolveTheme maps system preference from prefersDark", () => {
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
  });

  it("resolveTheme passes through explicit modes", () => {
    expect(resolveTheme("dark", false)).toBe("dark");
    expect(resolveTheme("light", true)).toBe("light");
  });

  it("validates stored theme preference", () => {
    expect(isThemePreference("dark")).toBe(true);
    expect(isThemePreference("light")).toBe(true);
    expect(isThemePreference("system")).toBe(true);
    expect(isThemePreference("invalid")).toBe(false);
  });

  it("readStoredThemePreference falls back to dark", () => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => {
        store.set(key, value);
      },
      removeItem: (key: string) => {
        store.delete(key);
      },
    });
    store.set("orion_theme", "nope");
    expect(readStoredThemePreference()).toBe("dark");
    store.set("orion_theme", "light");
    expect(readStoredThemePreference()).toBe("light");
    vi.unstubAllGlobals();
  });

  it("themeMetaColor returns palette values", () => {
    expect(themeMetaColor("dark")).toBe("#0c0e14");
    expect(themeMetaColor("light")).toBe("#f4f6f9");
  });
});
