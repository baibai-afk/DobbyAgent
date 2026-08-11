import { ExternalLink, RefreshCw, X } from "lucide-react";
import { usePreview } from "../context/PreviewContext";
import { PlanPreview } from "./PlanPreview";
import { TextFilePreview } from "./TextFilePreview";
import { WebPreview } from "./WebPreview";
import { BrowserLivePreview } from "./BrowserLivePreview";

export function PreviewPanel() {
  const { target, fileData, loading, error, close, refresh, browserRefreshKey } = usePreview();

  if (!target) return null;

  const title =
    target.kind === "plan"
      ? "执行计划"
      : target.kind === "browser"
        ? "Agent 浏览器"
      : target.kind === "file"
        ? fileData?.filename || target.path
        : target.url.replace(/^https?:\/\//, "").slice(0, 48);

  const openExternal = () => {
    if (target.kind !== "url") return;
    if (window.orionDesktop?.openExternalUrl) {
      void window.orionDesktop.openExternalUrl(target.url);
    } else {
      window.open(target.url, "_blank", "noopener,noreferrer");
    }
  };

  return (
    <aside className="w-[min(42%,380px)] min-w-[300px] shrink-0 flex flex-col border-l border-border bg-card h-full min-h-0 self-stretch">
      <div className="flex items-center gap-2 px-3 py-2 border-b border-border shrink-0">
        <div className="flex-1 min-w-0">
          <div className="text-sm font-medium truncate" title={title}>
            {title}
          </div>
          {target.kind === "file" && (
            <div className="text-[11px] text-muted font-mono truncate" title={target.path}>
              {target.path}
            </div>
          )}
        </div>
        {target.kind === "file" && (
          <button type="button" className="icon-btn" title="刷新" onClick={refresh} disabled={loading}>
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </button>
        )}
        {target.kind === "url" && (
          <button type="button" className="icon-btn" title="在浏览器打开" onClick={openExternal}>
            <ExternalLink className="w-4 h-4" />
          </button>
        )}
        <button type="button" className="icon-btn" title="关闭预览" onClick={close}>
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 min-h-0 overflow-hidden">
        {target.kind === "plan" && (
          <PlanPreview
            reasoning={target.reasoning}
            subtasks={target.subtasks}
            planNodes={target.planNodes}
          />
        )}
        {loading && !fileData && target.kind === "file" && (
          <div className="p-4 text-sm text-muted">加载中…</div>
        )}
        {error && (
          <div className="p-4 text-sm text-red-600 whitespace-pre-wrap">{error}</div>
        )}
        {target.kind === "browser" && (
          <BrowserLivePreview sessionId={target.sessionId} refreshKey={browserRefreshKey} />
        )}
        {target.kind === "url" && !error && <WebPreview url={target.url} />}
        {target.kind === "file" && fileData?.kind === "text" && (
          <TextFilePreview content={fileData.content || ""} truncated={fileData.truncated} />
        )}
        {target.kind === "file" && fileData?.kind === "binary" && fileData.data_url && (
          <div className="h-full flex items-center justify-center p-4 overflow-auto">
            <img src={fileData.data_url} alt={fileData.filename} className="max-w-full max-h-full object-contain" />
          </div>
        )}
      </div>
    </aside>
  );
}
