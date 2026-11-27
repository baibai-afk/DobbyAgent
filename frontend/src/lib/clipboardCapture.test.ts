import { describe, expect, it } from "vitest";
import { classifyClipboardText } from "./clipboardCapture";

const ALL_ON = {
  code: true,
  stack_trace: true,
  file_path: true,
  url: true,
  long_text: true,
};

describe("classifyClipboardText", () => {
  it("detects stack trace", () => {
    const text =
      "Traceback (most recent call last):\n  File \"app.py\", line 10, in main\nValueError: bad";
    const result = classifyClipboardText(text, ALL_ON);
    expect(result?.category).toBe("stack_trace");
  });

  it("detects code snippet", () => {
    const text = "import os\n\ndef run():\n    return os.getcwd()\n\nclass Worker:\n    pass";
    const result = classifyClipboardText(text, ALL_ON);
    expect(result?.category).toBe("code");
  });

  it("detects url", () => {
    const result = classifyClipboardText("https://example.com/docs/guide", ALL_ON);
    expect(result?.category).toBe("url");
  });

  it("matches custom rule first", () => {
    const result = classifyClipboardText("Traceback something", ALL_ON, [
      {
        id: "log",
        name: "Log analysis",
        pattern: "Traceback",
        action: "prompt",
        promptTemplate: "Analyze log: {text}",
        enabled: true,
      },
    ]);
    expect(result?.category).toBe("custom");
    expect(result?.label).toBe("Log analysis");
    expect(result?.prompt).toContain("Analyze log");
  });

  it("detects long text", () => {
    const result = classifyClipboardText("word ".repeat(200), ALL_ON);
    expect(result?.category).toBe("long_text");
  });
});
