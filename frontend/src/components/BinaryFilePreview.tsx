import { FolderOpen, ExternalLink } from "lucide-react";
import { openWorkspaceFile, revealWorkspaceFile } from "../lib/openWorkspaceFile";
import { useI18n } from "../context/LocaleContext";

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
  const { t } = useI18n();
  const openResolved = async (action: "open" | "reveal") => {
    try {
      if (action === "open") await openWorkspaceFile(path);
      else await revealWorkspaceFile(path);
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
      <p className="text-sm text-muted mb-6 max-w-xs">{t("preview.binaryUnsupported")}</p>
      <div className="flex flex-wrap gap-2 justify-center">
        <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void openResolved("open")}>
          <ExternalLink className="w-3.5 h-3.5" /> Open with system app
        </button>
        <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void openResolved("reveal")}>
          <FolderOpen className="w-3.5 h-3.5" /> Show in folder
        </button>
      </div>
    </div>
  );
}
