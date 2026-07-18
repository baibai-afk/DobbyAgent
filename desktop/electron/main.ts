import { app, BrowserWindow, shell, ipcMain, dialog, Menu } from "electron";
import { spawn, ChildProcess } from "child_process";
import * as fs from "fs";
import * as path from "path";
import * as http from "http";

const API_HOST = process.env.DESKTOP_API_HOST || "127.0.0.1";
const API_PORT = Number(process.env.DESKTOP_API_PORT || 8770);
const API_URL = `http://${API_HOST}:${API_PORT}`;
const VITE_DEV_URL = process.env.VITE_DEV_URL || "http://localhost:5173";

let mainWindow: BrowserWindow | null = null;
let apiProcess: ChildProcess | null = null;

function desktopRoot(): string {
  return path.resolve(__dirname, "..");
}

function repoRoot(): string {
  return path.resolve(desktopRoot(), "..");
}

function isDevMode(): boolean {
  const flag = process.env.VITE_DEV;
  if (flag === "0" || flag === "false") return false;
  if (flag === "1" || flag === "true") return true;
  return !app.isPackaged;
}

function pythonCommand(): string {
  if (process.platform === "win32") {
    const venv = path.join(repoRoot(), ".venv", "Scripts", "python.exe");
    if (fs.existsSync(venv)) return venv;
    return "python";
  }
  const venv = path.join(repoRoot(), ".venv", "bin", "python3");
  if (fs.existsSync(venv)) return venv;
  return "python3";
}

function startApi(): void {
  if (isDevMode() && process.env.SKIP_API_SPAWN === "1") return;
  const py = pythonCommand();
  apiProcess = spawn(py, ["-m", "agent.desktop.serve"], {
    cwd: repoRoot(),
    env: { ...process.env },
    stdio: "ignore",
    windowsHide: true,
  });
}

function stopApi(): void {
  if (apiProcess && !apiProcess.killed) {
    apiProcess.kill();
  }
  apiProcess = null;
}

function waitForHealth(timeoutMs = 30000): Promise<void> {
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
  return path.join(desktopRoot(), "frontend", "dist", "index.html");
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
      `Missing UI build at ${indexPath}. Run "npm run build:ui" from the desktop folder.`
    );
  }
  await win.loadFile(indexPath);
}

async function createWindow(): Promise<void> {
  if (!isDevMode()) {
    startApi();
    await waitForHealth();
  }

  const iconPath = path.join(desktopRoot(), "frontend", "public", "favicon.ico");
  const windowIcon = fs.existsSync(iconPath) ? iconPath : undefined;

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 960,
    minHeight: 640,
    title: "Orion Agent",
    icon: windowIcon,
    show: false,
    backgroundColor: "#f8fafc",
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

  mainWindow.webContents.on("did-fail-load", (_event, code, description, url) => {
    console.error(`Failed to load ${url}: ${code} ${description}`);
  });

  try {
    await loadMainWindowContent(mainWindow);
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error(message);
    await mainWindow.loadURL(
      `data:text/html;charset=utf-8,${encodeURIComponent(
        `<body style="font-family:system-ui;padding:24px;line-height:1.5">` +
          `<h2>Orion Agent failed to start</h2><pre>${message}</pre>` +
          `<p>Dev: run <code>npm run dev</code> from the desktop folder.</p></body>`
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
  // Drop the default File / Edit / View menu bar (keep a minimal app menu on macOS).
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
    });
    if (result.canceled || !result.filePaths.length) return null;
    return result.filePaths[0];
  });
  ipcMain.handle("open-external-url", async (_event, url: string) => {
    if (typeof url === "string" && url.trim()) {
      await shell.openExternal(url.trim());
    }
  });
  void createWindow().catch((err) => {
    console.error("createWindow failed:", err);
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
      console.error("createWindow failed:", err);
    });
  }
});
