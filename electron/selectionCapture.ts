import { clipboard } from "electron";
import { execFileSync } from "child_process";

/** Capture foreground selection via Ctrl+C without permanently changing clipboard when possible. */
export function captureSelectedText(): string | null {
  if (process.platform !== "win32") {
    return null;
  }
  const backup = clipboard.readText();
  try {
    execFileSync(
      "powershell.exe",
      [
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Add-Type -AssemblyName System.Windows.Forms; " +
          "[System.Windows.Forms.SendKeys]::SendWait('^c'); " +
          "Start-Sleep -Milliseconds 120",
      ],
      { windowsHide: true, timeout: 3000 }
    );
    const selected = clipboard.readText().trim();
    if (backup !== selected) {
      clipboard.writeText(backup);
    }
    return selected || null;
  } catch {
    if (backup) {
      clipboard.writeText(backup);
    }
    return null;
  }
}
