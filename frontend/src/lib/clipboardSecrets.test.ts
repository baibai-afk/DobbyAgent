import { describe, expect, it } from "vitest";
import { looksLikeSecret } from "./clipboardSecrets";

describe("looksLikeSecret", () => {
  it("skips AWS access key", () => {
    expect(looksLikeSecret("AKIAIOSFODNN7EXAMPLE")).toBe(true);
  });

  it("skips OpenAI-style key", () => {
    expect(looksLikeSecret("sk-1234567890abcdefghijklmnopqrstuv")).toBe(true);
  });

  it("skips private key block", () => {
    expect(looksLikeSecret("-----BEGIN RSA PRIVATE KEY-----\nMII")).toBe(true);
  });

  it("allows normal code", () => {
    expect(looksLikeSecret("def hello():\n    return 1")).toBe(false);
  });

  it("allows traceback without secrets", () => {
    expect(
      looksLikeSecret("Traceback (most recent call last):\n  File \"a.py\", line 1\nValueError: x")
    ).toBe(false);
  });
});
