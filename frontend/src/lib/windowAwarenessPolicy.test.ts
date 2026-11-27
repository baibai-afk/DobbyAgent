import { describe, expect, it } from "vitest";
import {
  applyProcessPolicy,
  isOrionProcess,
  normalizeProcessName,
  parseProcessList,
} from "./windowAwarenessPolicy";

const baseCfg = {
  enabled: true,
  policy: "blocklist" as const,
  blockedProcesses: ["Bitwarden"],
  allowedProcesses: [],
  skipWhenForegroundIsOrion: true,
};

const snapshot = {
  windowTitle: "api.py - backend - Visual Studio Code",
  processName: "Code",
  exePath: "C:\\Programs\\Code.exe",
  pid: 42,
};

describe("windowAwarenessPolicy", () => {
  it("normalizes process names", () => {
    expect(normalizeProcessName("Code.exe")).toBe("code");
  });

  it("parses process lists", () => {
    expect(parseProcessList("Code\nchrome;msedge")).toEqual(["Code", "chrome", "msedge"]);
  });

  it("blocks listed processes", () => {
    expect(
      applyProcessPolicy(
        { ...snapshot, processName: "Bitwarden" },
        baseCfg
      )
    ).toBeNull();
  });

  it("allows non-blocked processes", () => {
    expect(applyProcessPolicy(snapshot, baseCfg)).toEqual(snapshot);
  });

  it("allowlist mode requires membership", () => {
    const cfg = { ...baseCfg, policy: "allowlist" as const, allowedProcesses: ["Code"] };
    expect(applyProcessPolicy(snapshot, cfg)).toEqual(snapshot);
    expect(applyProcessPolicy({ ...snapshot, processName: "chrome" }, cfg)).toBeNull();
  });

  it("skips Orion foreground when configured", () => {
    expect(
      applyProcessPolicy(
        {
          windowTitle: "Orion Agent",
          processName: "Orion Agent",
          exePath: "C:\\Programs\\Orion Agent\\Orion Agent.exe",
          pid: 1,
        },
        baseCfg
      )
    ).toBeNull();
    expect(
      isOrionProcess({
        windowTitle: "",
        processName: "Orion Agent",
        exePath: "C:\\Orion Agent\\Orion Agent.exe",
        pid: 1,
      })
    ).toBe(true);
  });

  it("returns null when disabled", () => {
    expect(applyProcessPolicy(snapshot, { ...baseCfg, enabled: false })).toBeNull();
  });
});
