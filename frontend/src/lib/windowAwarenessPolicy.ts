import type { WindowSnapshot } from "./windowTitleHints";

export type WindowAwarenessPolicy = "blocklist" | "allowlist";

export type WindowAwarenessConfigLike = {
  enabled: boolean;
  policy: WindowAwarenessPolicy;
  blockedProcesses: string[];
  allowedProcesses: string[];
  skipWhenForegroundIsOrion: boolean;
};

export const DEFAULT_BLOCKED_PROCESSES = [
  "1Password",
  "1password",
  "Bitwarden",
  "bitwarden",
  "KeePass",
  "keepass",
  "LastPass",
  "lastpass",
  "Dashlane",
  "dashlane",
  "Enpass",
  "enpass",
];

export function normalizeProcessName(name: string): string {
  return name.trim().replace(/\.exe$/i, "").toLowerCase();
}

export function parseProcessList(text: string): string[] {
  return text
    .split(/[\n,;]+/)
    .map((s) => s.trim().replace(/\.exe$/i, ""))
    .filter(Boolean);
}

export function formatProcessList(list: string[]): string {
  return list.join("\n");
}

export function isOrionProcess(snapshot: WindowSnapshot): boolean {
  const name = normalizeProcessName(snapshot.processName);
  const exe = snapshot.exePath.toLowerCase();
  return (
    name === "orion agent" ||
    name === "orion-agent-desktop" ||
    (name === "electron" && exe.includes("orion agent")) ||
    exe.includes("orion agent.exe") ||
    exe.includes("orion-agent-desktop.exe")
  );
}

export function applyProcessPolicy(
  snapshot: WindowSnapshot,
  cfg: WindowAwarenessConfigLike
): WindowSnapshot | null {
  if (!cfg.enabled) return null;
  if (!snapshot.windowTitle.trim() && !snapshot.processName.trim()) return null;

  if (cfg.skipWhenForegroundIsOrion && isOrionProcess(snapshot)) {
    return null;
  }

  const proc = normalizeProcessName(snapshot.processName);
  if (!proc) return null;

  if (cfg.policy === "allowlist") {
    const allowed = new Set(cfg.allowedProcesses.map(normalizeProcessName));
    if (!allowed.has(proc)) return null;
    return snapshot;
  }

  const blocked = new Set(cfg.blockedProcesses.map(normalizeProcessName));
  if (blocked.has(proc)) return null;
  return snapshot;
}
