/// <reference types="vite/client" />

declare const __APP_VERSION__: string;

type ContextLaunchPayload = {
  action: string;
  paths: string[];
  kbCollection?: string;
  templateId?: string;
  templatePrompt?: string;
};

type PinnedContextTemplate = {
  id: string;
  label: string;
  prompt: string;
  enabled?: boolean;
};

type ContextMenuConfig = {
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

type ClipboardCustomRule = {
  id: string;
  name: string;
  pattern: string;
  enabled?: boolean;
  action: "prompt" | "skill";
  promptTemplate?: string;
  templateId?: string;
};

type ClipboardCaptureConfig = {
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

type ClipboardCaptureSuggest = {
  id: string;
  category: string;
  label: string;
};

type ClipboardCaptureDeliverPayload = {
  id: string;
  category: string;
  label: string;
  text: string;
  prompt: string;
  paths: string[];
  mode: "recommend" | "auto";
};

type WindowAwarenessConfig = {
  enabled: boolean;
  policy: "blocklist" | "allowlist";
  blockedProcesses: string[];
  allowedProcesses: string[];
  skipWhenForegroundIsOrion: boolean;
};

type ClientContextPayload = {
  window_title: string;
  process_name: string;
  exe_path?: string;
  pid?: number;
  open_file_hint?: string;
  page_title_hint?: string;
  app_label?: string;
};

type GlobalShortcutAction =
  | "quick_input"
  | "capture_selection"
  | "pause_all"
  | "toggle_clipboard";

type GlobalShortcutsConfig = {
  enabled: boolean;
  accelerators: Record<GlobalShortcutAction, string>;
};

type GlobalShortcutEvent = {
  action: GlobalShortcutAction;
  payload?: {
    text?: string | null;
    paused?: boolean;
  };
};

interface Window {
  orionDesktop?: {
    apiBase: string;
    pickFiles?: () => Promise<string[]>;
    pickFolder?: () => Promise<string | null>;
    openExternalUrl?: (url: string) => Promise<void>;
    openPath?: (absPath: string) => Promise<void>;
    showItemInFolder?: (absPath: string) => Promise<void>;
    getPendingContextLaunch?: () => Promise<ContextLaunchPayload[]>;
    onContextLaunch?: (callback: (payload: ContextLaunchPayload) => void) => () => void;
    getContextMenuConfig?: () => Promise<ContextMenuConfig>;
    setContextMenuConfig?: (config: ContextMenuConfig) => Promise<{ ok: boolean; output: string }>;
    registerContextMenu?: () => Promise<{ ok: boolean; output: string }>;
    unregisterContextMenu?: () => Promise<{ ok: boolean; output: string }>;
    getClipboardCaptureConfig?: () => Promise<ClipboardCaptureConfig>;
    setClipboardCaptureConfig?: (config: ClipboardCaptureConfig) => Promise<ClipboardCaptureConfig>;
    setClipboardCapturePaused?: (paused: boolean) => Promise<boolean>;
    acceptClipboardCapture?: (id: string) => Promise<ClipboardCaptureDeliverPayload | null>;
    dismissClipboardCapture?: (id: string) => Promise<boolean>;
    onClipboardCaptureSuggest?: (callback: (payload: ClipboardCaptureSuggest) => void) => () => void;
    onClipboardCaptureAuto?: (callback: (payload: ClipboardCaptureDeliverPayload) => void) => () => void;
    getWindowAwarenessConfig?: () => Promise<WindowAwarenessConfig>;
    setWindowAwarenessConfig?: (config: WindowAwarenessConfig) => Promise<WindowAwarenessConfig>;
    getForegroundWindowContext?: () => Promise<ClientContextPayload | null>;
    setNativeBackgroundColor?: (color: string) => Promise<void>;
    setThemePreference?: (preference: "dark" | "light" | "system") => Promise<"dark" | "light" | "system">;
    getGlobalShortcutsConfig?: () => Promise<GlobalShortcutsConfig>;
    setGlobalShortcutsConfig?: (config: GlobalShortcutsConfig) => Promise<GlobalShortcutsConfig>;
    onGlobalShortcut?: (callback: (payload: GlobalShortcutEvent) => void) => () => void;
    setAppLocale?: (locale: "en" | "zh") => Promise<"en" | "zh">;
    getAppLocale?: () => Promise<"en" | "zh">;
  };
}

declare namespace JSX {
  interface IntrinsicElements {
    webview: React.DetailedHTMLProps<
      React.HTMLAttributes<HTMLElement> & { src?: string; allowpopups?: string },
      HTMLElement
    >;
  }
}
