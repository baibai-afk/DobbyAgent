import { describe, expect, it } from "vitest";
import { buildContextPrompt, isLikelyDirectory, splitContextPaths } from "./contextLaunch";

describe("contextLaunch", () => {
  it("detects directory paths", () => {
    expect(isLikelyDirectory(["D:\\project\\"])).toBe(true);
    expect(isLikelyDirectory(["D:\\project\\readme.md"])).toBe(false);
  });

  it("builds quick prompt for code file", () => {
    const prompt = buildContextPrompt({
      action: "quick",
      paths: ["D:\\repo\\main.py"],
    });
    expect(prompt).toContain("main.py");
    expect(prompt).toContain("purpose");
  });

  it("builds readme prompt for directory", () => {
    const prompt = buildContextPrompt({
      action: "readme",
      paths: ["D:\\repo\\"],
    });
    expect(prompt).toContain("README");
    expect(prompt).toContain("D:\\repo\\");
  });

  it("splits files vs directories", () => {
    expect(splitContextPaths(["a.txt", "b.txt"]).filePaths).toHaveLength(2);
    expect(splitContextPaths(["D:\\proj\\"]).directoryPaths).toHaveLength(1);
  });

  it("includes kb collection name", () => {
    const prompt = buildContextPrompt({
      action: "kb",
      paths: ["D:\\a.md"],
      kbCollection: "research",
    });
    expect(prompt).toContain("research");
  });

  it("uses custom template prompt", () => {
    const prompt = buildContextPrompt({
      action: "skill",
      paths: ["D:\\x.py"],
      templateId: "audit",
      templatePrompt: "Audit {paths} please",
    });
    expect(prompt).toContain("Audit");
    expect(prompt).toContain("D:\\x.py");
  });
});
