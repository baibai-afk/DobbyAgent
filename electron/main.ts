import { app, BrowserWindow, shell, ipcMain, dialog, Menu } from "electron";
import {
  nativeBackgroundForPreference,
  readThemePreference,
  resolveThemePreference,
  writeThemePreference,
  type ThemePreference,
} from "./themePreference";
import { spawn, ChildProcess } from "child_process";
import * as fs from "fs";
import * as path from "path";
import * as http from "http";
import { pathToFileURL } from "url";
import {
  deliverContextLaunchToRenderer,
  drainContextLaunchQueue,
  enqueueContextLaunch,
  peekContextLaunchQueue,
} from "./contextLaunchQueue";
import { parseContextLaunchFromArgv, type ContextLaunchPayload } from "./contextLaunch";
import {
  readContextMenuConfig,
  registerExplorerContextMenu,
  unregisterExplorerContextMenu,
  writeContextMenuConfig,
  ensureExplorerContextMenuRegistered,
  type ContextMenuConfig,
} from "./contextMenu";
import {
  acceptClipboardCapture,
  clearClipboardCaptureMemory,
  dismissClipboardCapture,
  getClipboardCaptureConfig,
  initClipboardCapture,
  setClipboardCaptureConfig,
  setClipboardCapturePaused,
  startClipboardCapturePolling,
  stopClipboardCapturePolling,
} from "./clipboardCapture";
import type { ClipboardCaptureConfig } from "./clipboardCaptureConfig";
import {
  getForegroundWindowContext,
  readWindowAwarenessConfig,
  toClientContextPayload,
  writeWindowAwarenessConfig,
  type WindowAwarenessConfig,
} from "./windowAwareness";
import {
  getGlobalShortcutsConfig,
  registerGlobalShortcuts,
  setGlobalShortcutsConfig,
  unregisterGlobalShortcuts,
} from "./globalShortcuts";
import type { GlobalShortcutsConfig } from "./globalShortcutsConfig";

function enrichContextLaunch(payload: ContextLaunchPayload): ContextLaunchPayload {
  const cfg = readContextMenuConfig();
  if (payload.action === "skill" && payload.templateId) {
    const tpl = cfg.pinnedTemplates.find((t) => t.id === payload.templateId);
    if (tpl?.prompt) {
      return { ...payload, templatePrompt: tpl.prompt };
    }
  }
  return payload;
}

function ingestAndEnqueueContextLaunch(argv: string[]): boolean {
  const payload = parseContextLaunchFromArgv(argv);
  if (!payload) return false;
  enqueueContextLaunch(enrichContextLaunch(payload));
  return true;
}

function focusMainWindow(): void {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function flushContextLaunchToRenderer(): void {
  if (!mainWindow || mainWindow.webContents.isLoading()) return;
  deliverContextLaunchToRenderer(mainWindow);
}

const API_HOST = process.env.DESKTOP_API_HOST || "127.0.0.1";
const API_PORT = Number(process.env.DESKTOP_API_PORT || 8770);
const API_URL = `http://${API_HOST}:${API_PORT}`;
const VITE_DEV_PORT = Number(process.env.VITE_DEV_PORT || 8780);
const VITE_DEV_URL = process.env.VITE_DEV_URL || `http://localhost:${VITE_DEV_PORT}`;

let mainWindow: BrowserWindow | null = null;
let apiProcess: ChildProcess | null = null;

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
  app.quit();
}

function loadingPagePath(): string {
  return path.join(__dirname, "loading.html");
}

async function showLoadingPage(
  win: BrowserWindow,
  status: string,
  resolvedTheme: "dark" | "light" = resolveThemePreference(readThemePreference())
): Promise<void> {
  const loadingPath = loadingPagePath();
  if (fs.existsSync(loadingPath)) {
    await win.loadFile(loadingPath, { query: { status, theme: resolvedTheme } });
    return;
  }
  const bg = nativeBackgroundForPreference(readThemePreference());
  const fg = resolvedTheme === "light" ? "#1a1d24" : "#e8ecf4";
  await win.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(
      `<body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;background:${bg};color:${fg};font-family:system-ui"><p>${status}</p></body>`
    )}`
  );
}

function showFatalError(title: string, message: string): void {
  dialog.showErrorBox(title, message);
}

/** App root inside asar (electron + frontend/dist). */
function appRoot(): string {
  return path.resolve(__dirname, "../..");
}

/** Extra resources next to app.asar (bundled Python venv). */
function resourcesRoot(): string {
  return process.resourcesPath;
}

function isDevMode(): boolean {
  const flag = process.env.VITE_DEV;
  if (flag === "0" || flag === "false") return false;
  if (flag === "1" || flag === "true") return true;
  return !app.isPackaged;
}

function devRepoRoot(): string {
  return path.resolve(__dirname, "../..");
}

function pythonCommand(): string {
  if (process.platform === "win32") {
    if (app.isPackaged) {
      const bundled = path.join(resourcesRoot(), "python-env", "Scripts", "python.exe");
      if (fs.existsSync(bundled)) return bundled;
    }
    const devVenv = path.join(devRepoRoot(), ".venv", "Scripts", "python.exe");
    if (fs.existsSync(devVenv)) return devVenv;
    return "python";
  }
  if (app.isPackaged) {
    const bundled = path.join(resourcesRoot(), "python-env", "bin", "python3");
    if (fs.existsSync(bundled)) return bundled;
  }
  const devVenv = path.join(devRepoRoot(), ".venv", "bin", "python3");
  if (fs.existsSync(devVenv)) return devVenv;
  return "python3";
}

function apiWorkingDirectory(): string {
  if (app.isPackaged) {
    return app.getPath("documents");
  }
  return devRepoRoot();
}

function playwrightBrowsersPath(): string | undefined {
  if (!app.isPackaged) return undefined;
  const bundled = path.join(resourcesRoot(), "python-env", "playwright-browsers");
  return fs.existsSync(bundled) ? bundled : undefined;
}

function startApi(): void {
  if (isDevMode() && process.env.SKIP_API_SPAWN === "1") return;
  const py = pythonCommand();
  const cwd = apiWorkingDirectory();
  const browsersPath = playwrightBrowsersPath();
  apiProcess = spawn(py, ["-m", "agent.desktop.serve"], {
    cwd,
    env: {
      ...process.env,
      DESKTOP_ENABLED: "true",
      DESKTOP_API_HOST: API_HOST,
      DESKTOP_API_PORT: String(API_PORT),
      ...(browsersPath ? { PLAYWRIGHT_BROWSERS_PATH: browsersPath } : {}),
    },
    stdio: app.isPackaged ? "pipe" : "ignore",
    windowsHide: true,
  });
  if (app.isPackaged && apiProcess.stderr) {
    apiProcess.stderr.on("data", (chunk: Buffer) => {
      console.error(`[api] ${chunk.toString()}`);
    });
  }
}

function stopApi(): void {
  if (apiProcess && !apiProcess.killed) {
    apiProcess.kill();
  }
  apiProcess = null;
}

function waitForHealth(timeoutMs = 60000): Promise<void> {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      http
        .get(`${API_URL}/api/health`, (res) => {
          if (res.statusCode === 200) resolve();
          else retry();
        })
        .on("error", retry);
    };
    const retry = () => {
      if (Date.now() - start > timeoutMs) reject(new Error("API health timeout"));
      else setTimeout(tick, 400);
    };
    tick();
  });
}

function productionIndexPath(): string {
  return path.join(appRoot(), "frontend", "dist", "index.html");
}

async function loadMainWindowContent(win: BrowserWindow): Promise<void> {
  if (isDevMode()) {
    await win.loadURL(VITE_DEV_URL);
    if (process.env.DESKTOP_DEVTOOLS === "1") {
      win.webContents.openDevTools({ mode: "right" });
    }
    return;
  }

  const indexPath = productionIndexPath();
  if (!fs.existsSync(indexPath)) {
    throw new Error(
      `Missing UI build at ${indexPath}. Rebuild with "npm run build" or run pack.bat.`
    );
  }
  await win.loadURL(`${pathToFileURL(indexPath).href}#/`);
}

async function createWindow(): Promise<void> {
  const iconCandidates = [
    path.join(appRoot(), "frontend", "public", "favicon.ico"),
    path.join(resourcesRoot(), "icon.ico"),
  ];
  const windowIcon = iconCandidates.find((p) => fs.existsSync(p));
  const startupBackground = nativeBackgroundForPreference(readThemePreference());
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 960,
    minHeight: 640,
    title: "Orion Agent",
    icon: windowIcon,
    show: false,
    backgroundColor: startupBackground,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      webviewTag: true,
    },
  });

  mainWindow.once("ready-to-show", () => {
    mainWindow?.show();
    mainWindow?.focus();
    if (peekContextLaunchQueue().length) flushContextLaunchToRenderer();
  });

  mainWindow.webContents.on("did-fail-load", (_event, code, description, url, isMainFrame) => {
    if (!isMainFrame || !mainWindow) return;
    console.error(`Failed to load ${url}: ${code} ${description}`);
    void showLoadingPage(mainWindow, `Load failed (${code}): ${description}`);
    mainWindow.show();
  });

  if (!isDevMode()) {
    await showLoadingPage(mainWindow, "Starting backend service…");
    mainWindow.show();
    startApi();
    try {
      await waitForHealth();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      showFatalError(
        "Orion Agent failed to start",
        `${message}\n\nPython: ${pythonCommand()}\nWorking directory: ${apiWorkingDirectory()}\n\n` +
          "If another instance is already running, close it and try again."
      );
      app.quit();
      return;
    }
    await showLoadingPage(mainWindow, "Loading UI…");
  }

  try {
    await loadMainWindowContent(mainWindow);
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error(message);
    await mainWindow.loadURL(
      `data:text/html;charset=utf-8,${encodeURIComponent(
        `<body style="font-family:system-ui;padding:24px;line-height:1.5;background:#0f1117;color:#e8ecf4">` +
          `<h2>Orion Agent failed to start</h2><pre>${message}</pre>` +
          `<p>Dev: run <code>npm run dev</code> or <code>start.bat</code>.</p>` +
          `<p>Packaged: ensure Python backend was bundled (run pack.bat).</p>` +
          `<p>Python: ${pythonCommand()}</p>` +
          `<p>CWD: ${apiWorkingDirectory()}</p></body>`
      )}`
    );
    mainWindow.show();
  }

  mainWindow.webContents.on("did-finish-load", () => {
    flushContextLaunchToRenderer();
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });

  initClipboardCapture(() => mainWindow);
  startClipboardCapturePolling();

  if (app.isPackaged && process.platform === "win32") {
    void ensureExplorerContextMenuRegistered();
  }
}

app.whenReady().then(() => {
  if (!gotSingleInstanceLock) return;

  ingestAndEnqueueContextLaunch(process.argv);

  app.on("second-instance", (_event, argv) => {
    const launched = ingestAndEnqueueContextLaunch(argv);
    if (launched) focusMainWindow();
    flushContextLaunchToRenderer();
  });

  if (process.platform === "darwin") {
    Menu.setApplicationMenu(
      Menu.buildFromTemplate([
        {
          label: app.name,
          submenu: [
            { role: "about" },
            { type: "separator" },
            { role: "hide" },
            { role: "hideOthers" },
            { role: "unhide" },
            { type: "separator" },
            { role: "quit" },
          ],
        },
      ])
    );
  } else {
    Menu.setApplicationMenu(null);
  }

  ipcMain.handle("pick-files", async () => {
    const win = BrowserWindow.getFocusedWindow() ?? mainWindow;
    const result = await dialog.showOpenDialog(win!, {
      properties: ["openFile", "multiSelections"],
    });
    if (result.canceled) return [];
    return result.filePaths;
  });
  ipcMain.handle("pick-folder", async () => {
    const win = BrowserWindow.getFocusedWindow() ?? mainWindow;
    const result = await dialog.showOpenDialog(win!, {
      properties: ["openDirectory"],
      defaultPath: apiWorkingDirectory(),
    });
    if (result.canceled || !result.filePaths.length) return null;
    return result.filePaths[0];
  });
  ipcMain.handle("open-external-url", async (_event, url: string) => {
    if (typeof url === "string" && url.trim()) {
      await shell.openExternal(url.trim());
    }
  });
  ipcMain.handle("open-path", async (_event, absPath: string) => {
    if (typeof absPath === "string" && absPath.trim()) {
      await shell.openPath(absPath.trim());
    }
  });
  ipcMain.handle("show-item-in-folder", async (_event, absPath: string) => {
    if (typeof absPath === "string" && absPath.trim()) {
      shell.showItemInFolder(absPath.trim());
    }
  });
  ipcMain.handle("get-pending-context-launch", async () => drainContextLaunchQueue());
  ipcMain.handle("get-context-menu-config", async () => readContextMenuConfig());
  ipcMain.handle("set-context-menu-config", async (_event, config: ContextMenuConfig) => {
    writeContextMenuConfig(config);
    if (config.enabled) {
      return registerExplorerContextMenu(config);
    }
    return unregisterExplorerContextMenu();
  });
  ipcMain.handle("register-context-menu", async () => registerExplorerContextMenu());
  ipcMain.handle("unregister-context-menu", async () => unregisterExplorerContextMenu());
  ipcMain.handle("get-clipboard-capture-config", async () => getClipboardCaptureConfig());
  ipcMain.handle("set-clipboard-capture-config", async (_event, config: ClipboardCaptureConfig) =>
    setClipboardCaptureConfig(config)
  );
  ipcMain.handle("set-clipboard-capture-paused", async (_event, paused: boolean) =>
    setClipboardCapturePaused(Boolean(paused))
  );
  ipcMain.handle("clipboard-capture-accept", async (_event, id: string) =>
    acceptClipboardCapture(String(id || ""))
  );
  ipcMain.handle("clipboard-capture-dismiss", async (_event, id: string) =>
    dismissClipboardCapture(String(id || ""))
  );
  ipcMain.handle("get-window-awareness-config", async () => readWindowAwarenessConfig());
  ipcMain.handle("set-window-awareness-config", async (_event, config: WindowAwarenessConfig) => {
    writeWindowAwarenessConfig(config);
    return readWindowAwarenessConfig();
  });
  ipcMain.handle("get-foreground-window-context", async () => {
    const ctx = await getForegroundWindowContext();
    return ctx ? toClientContextPayload(ctx) : null;
  });
  ipcMain.handle("set-native-background-color", async (_event, color: string) => {
    const value = String(color || "").trim();
    if (!/^#[0-9a-fA-F]{6}$/.test(value)) return;
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setBackgroundColor(value);
    }
  });
  ipcMain.handle("set-theme-preference", async (_event, preference: ThemePreference) => {
    if (preference !== "dark" && preference !== "light" && preference !== "system") {
      return readThemePreference();
    }
    writeThemePreference(preference);
    const resolved = resolveThemePreference(preference);
    const bg = nativeBackgroundForPreference(preference);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setBackgroundColor(bg);
    }
    return preference;
  });
  ipcMain.handle("get-global-shortcuts-config", async () => getGlobalShortcutsConfig());
  ipcMain.handle("set-global-shortcuts-config", async (_event, config: GlobalShortcutsConfig) =>
    setGlobalShortcutsConfig(config)
  );
  ipcMain.handle("set-app-locale", async (_event, locale: string) => {
    const { setAppLocale } = await import("./appLocale");
    return setAppLocale(String(locale || "en"));
  });
  ipcMain.handle("get-app-locale", async () => {
    const { getAppLocale } = await import("./appLocale");
    return getAppLocale();
  });
  registerGlobalShortcuts();
  void createWindow().catch((err) => {
    const message = err instanceof Error ? err.message : String(err);
    console.error("createWindow failed:", err);
    showFatalError("Orion Agent failed to start", message);
    app.quit();
  });
});

app.on("window-all-closed", () => {
  unregisterGlobalShortcuts();
  stopClipboardCapturePolling();
  clearClipboardCaptureMemory();
  stopApi();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  unregisterGlobalShortcuts();
  stopClipboardCapturePolling();
  clearClipboardCaptureMemory();
  stopApi();
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0 && mainWindow === null) {
    void createWindow().catch((err) => {
      const message = err instanceof Error ? err.message : String(err);
      console.error("createWindow failed:", err);
      showFatalError("Orion Agent failed to start", message);
      app.quit();
    });
  }
});
