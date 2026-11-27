import { contextBridge, ipcRenderer, type IpcRendererEvent } from "electron";

const API_BASE = process.env.DESKTOP_API_URL || "http://127.0.0.1:8770";

export type ContextLaunchPayload = {
  action: string;
  paths: string[];
  kbCollection?: string;
  templateId?: string;
  templatePrompt?: string;
};

export type PinnedContextTemplate = {
  id: string;
  label: string;
  prompt: string;
  enabled?: boolean;
};

export type ContextMenuConfig = {
  enabled: boolean;
  builtIn: {
    quick: boolean;
    code_audit: boolean;
    readme: boolean;
    batch_summary: boolean;
    kb_pick: boolean;
  };
  pinnedTemplates: PinnedContextTemplate[];
  kbCollections: string[];
};

export type ClipboardCustomRule = {
  id: string;
  name: string;
  pattern: string;
  enabled?: boolean;
  action: "prompt" | "skill";
  promptTemplate?: string;
  templateId?: string;
};

export type ClipboardCaptureConfig = {
  enabled: boolean;
  mode: "recommend" | "auto";
  paused: boolean;
  builtIn: {
    code: boolean;
    stack_trace: boolean;
    file_path: boolean;
    url: boolean;
    long_text: boolean;
  };
  customRules: ClipboardCustomRule[];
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

export type WindowAwarenessConfig = {
  enabled: boolean;
  policy: "blocklist" | "allowlist";
  blockedProcesses: string[];
  allowedProcesses: string[];
  skipWhenForegroundIsOrion: boolean;
};

export type ClientContextPayload = {
  window_title: string;
  process_name: string;
  exe_path?: string;
  pid?: number;
  open_file_hint?: string;
  page_title_hint?: string;
  app_label?: string;
};

export type GlobalShortcutAction =
  | "quick_input"
  | "capture_selection"
  | "pause_all"
  | "toggle_clipboard";

export type GlobalShortcutsConfig = {
  enabled: boolean;
  accelerators: Record<GlobalShortcutAction, string>;
};

export type GlobalShortcutEvent = {
  action: GlobalShortcutAction;
  payload?: {
    text?: string | null;
    paused?: boolean;
  };
};

contextBridge.exposeInMainWorld("orionDesktop", {
  apiBase: API_BASE,
  pickFiles: (): Promise<string[]> => ipcRenderer.invoke("pick-files"),
  pickFolder: (): Promise<string | null> => ipcRenderer.invoke("pick-folder"),
  openExternalUrl: (url: string): Promise<void> => ipcRenderer.invoke("open-external-url", url),
  openPath: (absPath: string): Promise<void> => ipcRenderer.invoke("open-path", absPath),
  showItemInFolder: (absPath: string): Promise<void> => ipcRenderer.invoke("show-item-in-folder", absPath),
  getPendingContextLaunch: (): Promise<ContextLaunchPayload[]> =>
    ipcRenderer.invoke("get-pending-context-launch"),
  onContextLaunch: (callback: (payload: ContextLaunchPayload) => void): (() => void) => {
    const listener = (_event: IpcRendererEvent, payload: ContextLaunchPayload) => {
      callback(payload);
    };
    ipcRenderer.on("context-launch", listener);
    return () => ipcRenderer.removeListener("context-launch", listener);
  },
  getContextMenuConfig: (): Promise<ContextMenuConfig> => ipcRenderer.invoke("get-context-menu-config"),
  setContextMenuConfig: (config: ContextMenuConfig): Promise<{ ok: boolean; output: string }> =>
    ipcRenderer.invoke("set-context-menu-config", config),
  registerContextMenu: (): Promise<{ ok: boolean; output: string }> =>
    ipcRenderer.invoke("register-context-menu"),
  unregisterContextMenu: (): Promise<{ ok: boolean; output: string }> =>
    ipcRenderer.invoke("unregister-context-menu"),
  getClipboardCaptureConfig: (): Promise<ClipboardCaptureConfig> =>
    ipcRenderer.invoke("get-clipboard-capture-config"),
  setClipboardCaptureConfig: (config: ClipboardCaptureConfig): Promise<ClipboardCaptureConfig> =>
    ipcRenderer.invoke("set-clipboard-capture-config", config),
  setClipboardCapturePaused: (paused: boolean): Promise<boolean> =>
    ipcRenderer.invoke("set-clipboard-capture-paused", paused),
  acceptClipboardCapture: (id: string): Promise<ClipboardCaptureDeliverPayload | null> =>
    ipcRenderer.invoke("clipboard-capture-accept", id),
  dismissClipboardCapture: (id: string): Promise<boolean> =>
    ipcRenderer.invoke("clipboard-capture-dismiss", id),
  onClipboardCaptureSuggest: (callback: (payload: ClipboardCaptureSuggest) => void): (() => void) => {
    const listener = (_event: IpcRendererEvent, payload: ClipboardCaptureSuggest) => {
      callback(payload);
    };
    ipcRenderer.on("clipboard-capture-suggest", listener);
    return () => ipcRenderer.removeListener("clipboard-capture-suggest", listener);
  },
  onClipboardCaptureAuto: (callback: (payload: ClipboardCaptureDeliverPayload) => void): (() => void) => {
    const listener = (_event: IpcRendererEvent, payload: ClipboardCaptureDeliverPayload) => {
      callback(payload);
    };
    ipcRenderer.on("clipboard-capture-auto", listener);
    return () => ipcRenderer.removeListener("clipboard-capture-auto", listener);
  },
  getWindowAwarenessConfig: (): Promise<WindowAwarenessConfig> =>
    ipcRenderer.invoke("get-window-awareness-config"),
  setWindowAwarenessConfig: (config: WindowAwarenessConfig): Promise<WindowAwarenessConfig> =>
    ipcRenderer.invoke("set-window-awareness-config", config),
  getForegroundWindowContext: (): Promise<ClientContextPayload | null> =>
    ipcRenderer.invoke("get-foreground-window-context"),
  setNativeBackgroundColor: (color: string): Promise<void> =>
    ipcRenderer.invoke("set-native-background-color", color),
  setThemePreference: (preference: "dark" | "light" | "system"): Promise<"dark" | "light" | "system"> =>
    ipcRenderer.invoke("set-theme-preference", preference),
  getGlobalShortcutsConfig: (): Promise<GlobalShortcutsConfig> =>
    ipcRenderer.invoke("get-global-shortcuts-config"),
  setGlobalShortcutsConfig: (config: GlobalShortcutsConfig): Promise<GlobalShortcutsConfig> =>
    ipcRenderer.invoke("set-global-shortcuts-config", config),
  onGlobalShortcut: (callback: (payload: GlobalShortcutEvent) => void): (() => void) => {
    const listener = (_event: IpcRendererEvent, payload: GlobalShortcutEvent) => {
      callback(payload);
    };
    ipcRenderer.on("global-shortcut", listener);
    return () => ipcRenderer.removeListener("global-shortcut", listener);
  },
  setAppLocale: (locale: "en" | "zh"): Promise<"en" | "zh"> =>
    ipcRenderer.invoke("set-app-locale", locale),
  getAppLocale: (): Promise<"en" | "zh"> => ipcRenderer.invoke("get-app-locale"),
});
