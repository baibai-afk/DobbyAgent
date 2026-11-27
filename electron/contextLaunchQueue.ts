import { BrowserWindow } from "electron";
import { parseContextLaunchFromArgv, type ContextLaunchPayload } from "./contextLaunch";

export type { ContextLaunchPayload };
export { parseContextLaunchFromArgv, encodeContextPaths } from "./contextLaunch";

const contextLaunchQueue: ContextLaunchPayload[] = [];

export function enqueueContextLaunch(payload: ContextLaunchPayload): void {
  contextLaunchQueue.push(payload);
}

export function drainContextLaunchQueue(): ContextLaunchPayload[] {
  if (!contextLaunchQueue.length) return [];
  return contextLaunchQueue.splice(0, contextLaunchQueue.length);
}

export function peekContextLaunchQueue(): ContextLaunchPayload[] {
  return [...contextLaunchQueue];
}

export function ingestContextLaunchFromArgv(argv: string[]): void {
  const payload = parseContextLaunchFromArgv(argv);
  if (payload) enqueueContextLaunch(payload);
}

export function deliverContextLaunchToRenderer(win: BrowserWindow): void {
  const pending = drainContextLaunchQueue();
  for (const payload of pending) {
    win.webContents.send("context-launch", payload);
  }
}
