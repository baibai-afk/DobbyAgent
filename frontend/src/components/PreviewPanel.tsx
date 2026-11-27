import { usePreview, type PreviewTab } from "../context/PreviewContext";
import { DiffPreview } from "./DiffPreview";
import { PlanPreview } from "./PlanPreview";
import { TextFilePreview } from "./TextFilePreview";
import { BinaryFilePreview } from "./BinaryFilePreview";
import { WebPreview } from "./WebPreview";
import { BrowserLivePanel } from "./BrowserLivePanel";
import { PanelResizeHandle } from "./PanelResizeHandle";
import { useHorizontalResize } from "../lib/useHorizontalResize";
import { ExternalLink, FolderOpen, Pin, X } from "lucide-react";
import { openWorkspaceFile } from "../lib/openWorkspaceFile";
import { useI18n } from "../context/LocaleContext";

const PINNABLE_KINDS = new Set(["file", "plan", "url", "browser", "diff"]);
const PREVIEW_WIDTH_KEY = "orion_preview_panel_width_v3";
const DEFAULT_PREVIEW_WIDTH = 380;
const MIN_PREVIEW_WIDTH = 280;
const MAX_PREVIEW_WIDTH_RATIO = 0.72;

function maxPreviewWidth(): number {
  return Math.max(
    MIN_PREVIEW_WIDTH,
    Math.floor(window.innerWidth * MAX_PREVIEW_WIDTH_RATIO)
  );
}

function baseName(path: string): string {
  const parts = path.replace(/\\/g, "/").split("/").filter(Boolean);
  return parts[parts.length - 1] || path;
}

function stripProtocol(url: string): string {
  return url.replace(/^https?:\/\//, "");
}

export function PreviewPanel() {
  const {
    target,
    tabs,
    activeTabId,
    activateTab,
    closeTab,
    fileData,
    loading,
    error,
    close,
    previewPinned,
    togglePreviewPinned,
    browserRefreshKey,
    polling,
  } = usePreview();
  const { t } = useI18n();
  const { width: panelWidth, beginResize } = useHorizontalResize({
    defaultWidth: DEFAULT_PREVIEW_WIDTH,
    minWidth: MIN_PREVIEW_WIDTH,
    maxWidth: maxPreviewWidth,
    storageKey: PREVIEW_WIDTH_KEY,
    storage: "sessionStorage",
    edge: "left",
  });

  if (!target) return null;

  const tabLabel = (tab: PreviewTab): string => {
    const item = tab.target;
    switch (item.kind) {
      case "plan":
        return t("preview.planTitle");
      case "diff":
        return `Diff · ${baseName(item.path)}`;
      case "browser":
        return item.url ? stripProtocol(item.url).slice(0, 36) : t("preview.browserTitle");
      case "file":
        return baseName(item.path);
      case "url":
        return stripProtocol(item.url).slice(0, 36);
    }
  };

  const title =
    target.kind === "plan"
      ? t("preview.planTitle")
      : target.kind === "diff"
        ? `Diff · ${target.path}`
        : target.kind === "browser"
          ? stripProtocol(target.url || "").slice(0, 48) || t("preview.browserTitle")
          : target.kind === "file"
            ? fileData?.filename || target.path
            : stripProtocol(target.url).slice(0, 48);

  const openExternal = () => {
    const url =
      target.kind === "url"
        ? target.url
        : target.kind === "browser"
          ? target.url
          : null;
    if (!url) return;
    if (window.orionDesktop?.openExternalUrl) {
      void window.orionDesktop.openExternalUrl(url);
    } else {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  };

  return (
    <>
      <PanelResizeHandle
        variant="inline"
        edge="left"
        label={t("preview.resize")}
        onBeginResize={beginResize}
      />
      <aside
        className="preview-panel min-h-0 self-stretch"
        style={{ width: panelWidth }}
      >
      {tabs.length > 0 && (
        <div className="preview-tabstrip" role="tablist">
          {tabs.map((tab) => (
            <div
              key={tab.id}
              className={`preview-tab ${tab.id === activeTabId ? "preview-tab-active" : ""}`}
              title={tabLabel(tab)}
            >
              <button
                type="button"
                role="tab"
                aria-selected={tab.id === activeTabId}
                className="preview-tab-label"
                onClick={() => activateTab(tab.id)}
              >
                {tabLabel(tab)}
              </button>
              <button
                type="button"
                className="preview-tab-close"
                title={t("preview.closeTab")}
                onClick={(e) => {
                  e.stopPropagation();
                  closeTab(tab.id);
                }}
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="preview-panel-header">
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
          <button
            type="button"
            className="icon-btn"
            title={t("workspaceFiles.openInApp")}
            onClick={() => void openWorkspaceFile(target.path).catch((e) => window.alert(String(e)))}
          >
            <FolderOpen className="w-4 h-4" />
          </button>
        )}
        {(target.kind === "url" || (target.kind === "browser" && target.url)) && (
          <button type="button" className="icon-btn" title={t("preview.openInBrowser")} onClick={openExternal}>
            <ExternalLink className="w-4 h-4" />
          </button>
        )}
        {PINNABLE_KINDS.has(target.kind) && (
          <button
            type="button"
            className={`icon-btn ${previewPinned ? "text-accent" : ""}`}
            title={previewPinned ? t("preview.unpin") : t("preview.pin")}
            onClick={togglePreviewPinned}
          >
            <Pin className={`w-4 h-4 ${previewPinned ? "fill-current" : ""}`} />
          </button>
        )}
        <button type="button" className="icon-btn" title={t("preview.close")} onClick={close}>
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="preview-panel-body overflow-hidden !py-0 !px-0 flex flex-col min-h-0 flex-1">
        {target.kind === "plan" && (
          <PlanPreview
            reasoning={target.reasoning}
            subtasks={target.subtasks}
            planNodes={target.planNodes}
          />
        )}
        {target.kind === "diff" && (
          <DiffPreview path={target.path} oldText={target.oldText} newText={target.newText} />
        )}
        {loading && !fileData && target.kind === "file" && (
          <div className="p-4 text-sm text-muted">{t("preview.loading")}</div>
        )}
        {error && (
          <div className="p-4 text-sm text-red-300 whitespace-pre-wrap">{error}</div>
        )}
        {target.kind === "url" && !error && <WebPreview url={target.url} />}
        {target.kind === "browser" && (
          <BrowserLivePanel
            sessionId={target.sessionId}
            polling={polling}
            refreshKey={browserRefreshKey}
          />
        )}
        {target.kind === "file" && fileData?.kind === "text" && (
          <TextFilePreview
            content={fileData.content || ""}
            truncated={fileData.truncated}
            filename={fileData.filename}
          />
        )}
        {target.kind === "file" && fileData?.kind === "binary" && (
          <BinaryFilePreview
            filename={fileData.filename}
            path={fileData.path}
            size={fileData.size}
            mime={fileData.mime}
            previewable={fileData.previewable !== false}
            dataUrl={fileData.data_url}
          />
        )}
      </div>
      </aside>
    </>
  );
}
