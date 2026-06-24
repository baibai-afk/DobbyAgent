import { app, BrowserWindow, shell, ipcMain, dialog } from "electron";
import { spawn, ChildProcess } from "child_process";
import * as fs from "fs";
import * as path from "path";
import * as http from "http";

const API_HOST = process.env.DESKTOP_API_HOST || "127.0.0.1";
const API_PORT = Number(process.env.DESKTOP_API_PORT || 8770);
const API_URL = `http://${API_HOST}:${API_PORT}`;

let mainWindow: BrowserWindow | null = null;
let apiProcess: ChildProcess | null = null;

function repoRoot(): string {
  return path.resolve(__dirname, "..", "..");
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
  if (process.env.VITE_DEV && process.env.SKIP_API_SPAWN === "1") return;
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

async function createWindow(): Promise<void> {
  if (!process.env.VITE_DEV) {
    startApi();
    await waitForHealth();
  }

  const iconPath = path.join(__dirname, "..", "frontend", "public", "favicon.ico");
  const windowIcon = fs.existsSync(iconPath) ? iconPath : undefined;

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 960,
    minHeight: 640,
    title: "Orion Agent",
    icon: windowIcon,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      webviewTag: true,
    },
  });

  const devUrl = process.env.VITE_DEV ? "http://localhost:5173" : null;
  if (devUrl) {
    await mainWindow.loadURL(devUrl);
    mainWindow.webContents.openDevTools({ mode: "detach" });
  } else {
    await mainWindow.loadFile(path.join(__dirname, "..", "frontend", "dist", "index.html"));
  }

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });
}

app.whenReady().then(() => {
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
  void createWindow();
});

app.on("window-all-closed", () => {
  stopApi();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => stopApi());

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) void createWindow();
});
