import { FolderOpen, ExternalLink } from "lucide-react";
import { resolveWorkspacePath } from "../api/client";

function formatSize(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export function BinaryFilePreview({
  filename,
  path,
  size,
  mime,
  previewable,
  dataUrl,
}: {
  filename: string;
  path: string;
  size: number;
  mime?: string;
  previewable?: boolean;
  dataUrl?: string;
}) {
  const openResolved = async (action: "open" | "reveal") => {
    try {
      const resolved = await resolveWorkspacePath(path);
      if (action === "open" && window.orionDesktop?.openPath) {
        await window.orionDesktop.openPath(resolved.absolute_path);
      } else if (action === "reveal" && window.orionDesktop?.showItemInFolder) {
        await window.orionDesktop.showItemInFolder(resolved.absolute_path);
      }
    } catch (e) {
      window.alert(String(e));
    }
  };

  if (previewable && dataUrl) {
    return (
      <div className="h-full flex flex-col min-h-0 items-center justify-center p-4 bg-card-elevated">
        <img src={dataUrl} alt={filename} className="max-w-full max-h-full object-contain rounded-card" />
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col items-center justify-center p-8 text-center bg-card-elevated">
      <div className="text-sm font-medium text-foreground mb-1">{filename}</div>
      <div className="text-xs text-muted mb-4">
        {mime || "binary"} · {formatSize(size)}
      </div>
      <p className="text-sm text-muted mb-6 max-w-xs">此文件类型无法在应用内预览，可用系统默认程序打开。</p>
      <div className="flex flex-wrap gap-2 justify-center">
        <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void openResolved("open")}>
          <ExternalLink className="w-3.5 h-3.5" /> 用系统打开
        </button>
        <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void openResolved("reveal")}>
          <FolderOpen className="w-3.5 h-3.5" /> 在文件夹中显示
        </button>
      </div>
    </div>
  );
}
