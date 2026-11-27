import { clipboard, Notification, BrowserWindow } from "electron";
import * as crypto from "crypto";
import { classifyClipboardText } from "./clipboardClassify";
import { looksLikeSecret } from "./clipboardSecrets";
import {
  readClipboardCaptureConfig,
  writeClipboardCaptureConfig,
  type ClipboardCaptureConfig,
} from "./clipboardCaptureConfig";
import { clipboardNotificationText } from "./appLocale";

export type ClipboardCaptureStored = {
  text: string;
  category: string;
  label: string;
  prompt: string;
  paths: string[];
  mode: "recommend" | "auto";
  createdAt: number;
};

export type ClipboardCaptureSuggest = {
  id: string;
  category: string;
  label: string;
};

export type ClipboardCaptureDeliverPayload = {
  id: string;
  category: string;
  label: string;
  text: string;
  prompt: string;
  paths: string[];
  mode: "recommend" | "auto";
};

const POLL_MS = 600;
const DEDUPE_MS = 15000;

const pending = new Map<string, ClipboardCaptureStored>();
let pollTimer: ReturnType<typeof setInterval> | null = null;
let lastHash = "";
let lastTriggeredAt = 0;
let getMainWindow: (() => BrowserWindow | null) | null = null;
let runtimePaused = false;

function hashText(text: string): string {
  return crypto.createHash("sha256").update(text).digest("hex").slice(0, 16);
}

function newId(): string {
  return crypto.randomBytes(8).toString("hex");
}

function sendToRenderer(channel: string, payload: unknown): void {
  const win = getMainWindow?.();
  if (!win || win.isDestroyed()) return;
  win.webContents.send(channel, payload);
}

function showNativeNotification(suggest: ClipboardCaptureSuggest): void {
  if (!Notification.isSupported()) return;
  const { title, body } = clipboardNotificationText(suggest.label);
  const n = new Notification({
    title,
    body,
    silent: false,
  });
  n.on("click", () => {
    void acceptClipboardCapture(suggest.id);
  });
  n.show();
}

function deliverSuggest(stored: ClipboardCaptureStored, id: string): void {
  const suggest: ClipboardCaptureSuggest = {
    id,
    category: stored.category,
    label: stored.label,
  };
  const win = getMainWindow?.();
  const useNative = win && (!win.isVisible() || win.isMinimized() || !win.isFocused());

  if (useNative) {
    showNativeNotification(suggest);
  } else {
    sendToRenderer("clipboard-capture-suggest", suggest);
  }
}

function deliverAuto(stored: ClipboardCaptureStored, id: string): void {
  const payload: ClipboardCaptureDeliverPayload = {
    id,
    category: stored.category,
    label: stored.label,
    text: stored.text,
    prompt: stored.prompt,
    paths: stored.paths,
    mode: "auto",
  };
  sendToRenderer("clipboard-capture-auto", payload);
  pending.delete(id);
}

function tick(): void {
  const cfg = readClipboardCaptureConfig();
  if (!cfg.enabled || cfg.paused || runtimePaused) return;

  let text = "";
  try {
    text = clipboard.readText();
  } catch {
    return;
  }

  const trimmed = text.trim();
  if (!trimmed || trimmed.length < 8) return;
  if (looksLikeSecret(trimmed)) return;

  const h = hashText(trimmed);
  const now = Date.now();
  if (h === lastHash && now - lastTriggeredAt < DEDUPE_MS) return;

  const result = classifyClipboardText(trimmed, cfg.builtIn, cfg.customRules);
  if (!result) return;

  lastHash = h;
  lastTriggeredAt = now;

  const id = newId();
  const stored: ClipboardCaptureStored = {
    text: trimmed,
    category: result.category,
    label: result.label,
    prompt: result.prompt,
    paths: result.paths,
    mode: cfg.mode,
    createdAt: now,
  };

  if (cfg.mode === "auto") {
    deliverAuto(stored, id);
    return;
  }

  pending.set(id, stored);
  deliverSuggest(stored, id);
}

export function initClipboardCapture(getWindow: () => BrowserWindow | null): void {
  getMainWindow = getWindow;
}

export function startClipboardCapturePolling(): void {
  if (pollTimer) return;
  pollTimer = setInterval(tick, POLL_MS);
}

export function stopClipboardCapturePolling(): void {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

export function clearClipboardCaptureMemory(): void {
  pending.clear();
  lastHash = "";
  lastTriggeredAt = 0;
}

export function getClipboardCaptureConfig(): ClipboardCaptureConfig {
  const cfg = readClipboardCaptureConfig();
  return { ...cfg, paused: runtimePaused || cfg.paused };
}

export function setClipboardCaptureConfig(config: ClipboardCaptureConfig): ClipboardCaptureConfig {
  runtimePaused = config.paused;
  writeClipboardCaptureConfig(config);
  if (!config.enabled) {
    clearClipboardCaptureMemory();
  }
  return getClipboardCaptureConfig();
}

export function setClipboardCapturePaused(paused: boolean): boolean {
  runtimePaused = paused;
  const cfg = readClipboardCaptureConfig();
  writeClipboardCaptureConfig({ ...cfg, paused });
  return paused;
}

export function isClipboardCapturePaused(): boolean {
  const cfg = readClipboardCaptureConfig();
  return runtimePaused || cfg.paused;
}

export async function acceptClipboardCapture(id: string): Promise<ClipboardCaptureDeliverPayload | null> {
  const stored = pending.get(id);
  if (!stored) return null;
  pending.delete(id);

  const win = getMainWindow?.();
  if (win && !win.isDestroyed()) {
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  }

  return {
    id,
    category: stored.category,
    label: stored.label,
    text: stored.text,
    prompt: stored.prompt,
    paths: stored.paths,
    mode: stored.mode,
  };
}

export function dismissClipboardCapture(id: string): boolean {
  return pending.delete(id);
}
