import { resolveWorkspacePath } from "../api/client";

export async function openWorkspaceFile(relativePath: string): Promise<void> {
  const resolved = await resolveWorkspacePath(relativePath);
  if (!resolved.is_file) {
    throw new Error("Not a file");
  }
  if (window.orionDesktop?.openPath) {
    await window.orionDesktop.openPath(resolved.absolute_path);
    return;
  }
  throw new Error("Open in system app is only available in the desktop app.");
}

export async function revealWorkspaceFile(relativePath: string): Promise<void> {
  const resolved = await resolveWorkspacePath(relativePath);
  if (window.orionDesktop?.showItemInFolder) {
    await window.orionDesktop.showItemInFolder(resolved.absolute_path);
    return;
  }
  throw new Error("Reveal in folder is only available in the desktop app.");
}
