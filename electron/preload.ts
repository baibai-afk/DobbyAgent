import { contextBridge, ipcRenderer } from "electron";

const API_BASE = process.env.DESKTOP_API_URL || "http://127.0.0.1:8770";

contextBridge.exposeInMainWorld("orionDesktop", {
  apiBase: API_BASE,
  pickFiles: (): Promise<string[]> => ipcRenderer.invoke("pick-files"),
  pickFolder: (): Promise<string | null> => ipcRenderer.invoke("pick-folder"),
  openExternalUrl: (url: string): Promise<void> => ipcRenderer.invoke("open-external-url", url),
  openPath: (absPath: string): Promise<void> => ipcRenderer.invoke("open-path", absPath),
  showItemInFolder: (absPath: string): Promise<void> => ipcRenderer.invoke("show-item-in-folder", absPath),
});
