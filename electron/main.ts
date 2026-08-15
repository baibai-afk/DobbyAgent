import { app, BrowserWindow, shell, ipcMain, dialog, Menu } from "electron";
import { spawn, ChildProcess } from "child_process";
import * as fs from "fs";
import * as path from "path";
import * as http from "http";
import { pathToFileURL } from "url";

const API_HOST = process.env.DESKTOP_API_HOST || "127.0.0.1";
const API_PORT = Number(process.env.DESKTOP_API_PORT || 8770);
const API_URL = `http://${API_HOST}:${API_PORT}`;
const VITE_DEV_URL = process.env.VITE_DEV_URL || "http://localhost:5173";

let mainWindow: BrowserWindow | null = null;
let apiProcess: ChildProcess | null = null;

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
  app.quit();
}

function loadingPagePath(): string {
  return path.join(__dirname, "loading.html");
}

async function showLoadingPage(win: BrowserWindow, status: string): Promise<void> {
  const loadingPath = loadingPagePath();
  if (fs.existsSync(loadingPath)) {
    await win.loadFile(loadingPath, { query: { status } });
    return;
  }
  await win.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(
      `<body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;background:#0f1117;color:#e8ecf4;font-family:system-ui"><p>${status}</p></body>`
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

function startApi(): void {
  if (isDevMode() && process.env.SKIP_API_SPAWN === "1") return;
  const py = pythonCommand();
  const cwd = apiWorkingDirectory();
  apiProcess = spawn(py, ["-m", "agent.desktop.serve"], {
    cwd,
    env: {
      ...process.env,
      DESKTOP_ENABLED: "true",
      DESKTOP_API_HOST: API_HOST,
      DESKTOP_API_PORT: String(API_PORT),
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

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 960,
    minHeight: 640,
    title: "Orion Agent",
    icon: windowIcon,
    show: false,
    backgroundColor: "#0f1117",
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
  });

  mainWindow.webContents.on("did-fail-load", (_event, code, description, url, isMainFrame) => {
    if (!isMainFrame || !mainWindow) return;
    console.error(`Failed to load ${url}: ${code} ${description}`);
    void showLoadingPage(mainWindow, `Load failed (${code}): ${description}`);
    mainWindow.show();
  });

  if (!isDevMode()) {
    await showLoadingPage(mainWindow, "正在启动后端服务…");
    mainWindow.show();
    startApi();
    try {
      await waitForHealth();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      showFatalError(
        "Orion Agent 启动失败",
        `${message}\n\nPython: ${pythonCommand()}\n工作目录: ${apiWorkingDirectory()}\n\n` +
          "若已有一个实例在运行，请先关闭后再试。"
      );
      app.quit();
      return;
    }
    await showLoadingPage(mainWindow, "正在加载界面…");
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

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });
}

app.whenReady().then(() => {
  if (!gotSingleInstanceLock) return;

  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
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
  void createWindow().catch((err) => {
    const message = err instanceof Error ? err.message : String(err);
    console.error("createWindow failed:", err);
    showFatalError("Orion Agent 启动失败", message);
    app.quit();
  });
});

app.on("window-all-closed", () => {
  stopApi();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => stopApi());

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0 && mainWindow === null) {
    void createWindow().catch((err) => {
      const message = err instanceof Error ? err.message : String(err);
      console.error("createWindow failed:", err);
      showFatalError("Orion Agent 启动失败", message);
      app.quit();
    });
  }
});
