export type WindowSnapshot = {
  windowTitle: string;
  processName: string;
  exePath: string;
  pid: number;
};

export type WindowContextHints = {
  openFileHint?: string;
  pageTitleHint?: string;
  appLabel?: string;
};

const EDITOR_PATTERNS: Array<{ re: RegExp; appLabel: string }> = [
  { re: /^(.*?) - .* - Visual Studio Code$/i, appLabel: "Visual Studio Code" },
  { re: /^(.*?) - .* - Cursor$/i, appLabel: "Cursor" },
  { re: /^(.+?) - Notepad\+\+$/i, appLabel: "Notepad++" },
];

const BROWSER_PROCESSES = new Set(["chrome", "msedge", "firefox", "brave", "opera", "vivaldi"]);

export function parseWindowTitleHints(
  snapshot: Pick<WindowSnapshot, "windowTitle" | "processName">
): WindowContextHints {
  const title = snapshot.windowTitle.trim();
  const process = snapshot.processName.trim().toLowerCase();
  const hints: WindowContextHints = {};

  for (const { re, appLabel } of EDITOR_PATTERNS) {
    const m = title.match(re);
    if (m?.[1]) {
      hints.openFileHint = m[1].trim();
      hints.appLabel = appLabel;
      return hints;
    }
  }

  if (BROWSER_PROCESSES.has(process) && title.includes(" - ")) {
    const page = title.split(" - ")[0]?.trim();
    if (page) {
      hints.pageTitleHint = page;
      hints.appLabel = snapshot.processName;
    }
  }

  if (process === "code") hints.appLabel = "Visual Studio Code";
  else if (process === "cursor") hints.appLabel = "Cursor";

  return hints;
}

export function enrichWindowContext<T extends WindowSnapshot>(
  snapshot: T
): T & WindowContextHints {
  return { ...snapshot, ...parseWindowTitleHints(snapshot) };
}
