import { BrowserWindow, globalShortcut } from "electron";
import {
  readGlobalShortcutsConfig,
  writeGlobalShortcutsConfig,
  type GlobalShortcutAction,
  type GlobalShortcutsConfig,
} from "./globalShortcutsConfig";
import { captureSelectedText } from "./selectionCapture";
import {
  getClipboardCaptureConfig,
  setClipboardCapturePaused,
} from "./clipboardCapture";

function sendToRenderer(action: GlobalShortcutAction, payload?: unknown): void {
  const win = BrowserWindow.getAllWindows().find((w) => !w.isDestroyed());
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
  win.webContents.send("global-shortcut", { action, payload });
}

export function registerGlobalShortcuts(): void {
  unregisterGlobalShortcuts();
  const config = readGlobalShortcutsConfig();
  if (!config.enabled) return;

  const bindings: Array<[GlobalShortcutAction, string]> = [
    ["quick_input", config.accelerators.quick_input],
    ["capture_selection", config.accelerators.capture_selection],
    ["pause_all", config.accelerators.pause_all],
    ["toggle_clipboard", config.accelerators.toggle_clipboard],
  ];

  for (const [action, accelerator] of bindings) {
    if (!accelerator?.trim()) continue;
    try {
      const ok = globalShortcut.register(accelerator, () => {
        if (action === "capture_selection") {
          const text = captureSelectedText();
          sendToRenderer(action, { text });
          return;
        }
        if (action === "toggle_clipboard") {
          void (async () => {
            const cfg = getClipboardCaptureConfig();
            const paused = !cfg.paused;
            await setClipboardCapturePaused(paused);
            sendToRenderer(action, { paused });
          })();
          return;
        }
        sendToRenderer(action);
      });
      if (!ok) {
        console.warn(`Failed to register global shortcut ${accelerator} for ${action}`);
      }
    } catch (err) {
      console.warn(`Global shortcut registration error (${accelerator}):`, err);
    }
  }
}

export function unregisterGlobalShortcuts(): void {
  globalShortcut.unregisterAll();
}

export function getGlobalShortcutsConfig(): GlobalShortcutsConfig {
  return readGlobalShortcutsConfig();
}

export function setGlobalShortcutsConfig(config: GlobalShortcutsConfig): GlobalShortcutsConfig {
  const saved = writeGlobalShortcutsConfig(config);
  registerGlobalShortcuts();
  return saved;
}
