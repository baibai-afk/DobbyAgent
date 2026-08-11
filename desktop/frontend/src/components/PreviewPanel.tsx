import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, Pin, RefreshCw, X } from "lucide-react";
import { usePreview } from "../context/PreviewContext";
import { PlanPreview } from "./PlanPreview";
import { TextFilePreview } from "./TextFilePreview";
import { WebPreview } from "./WebPreview";

const PINNABLE_KINDS = new Set(["file", "plan", "url"]);
const PREVIEW_WIDTH_KEY = "orion_preview_panel_width";
const DEFAULT_PREVIEW_WIDTH = 380;
const MIN_PREVIEW_WIDTH = 280;
const MAX_PREVIEW_WIDTH_RATIO = 0.78;

function clampPreviewWidth(width: number): number {
  const max = Math.max(
    MIN_PREVIEW_WIDTH,
    Math.floor(window.innerWidth * MAX_PREVIEW_WIDTH_RATIO)
  );
  return Math.max(MIN_PREVIEW_WIDTH, Math.min(max, Math.round(width)));
}

function readStoredPreviewWidth(): number {
  if (typeof window === "undefined") return DEFAULT_PREVIEW_WIDTH;
  const stored = Number(sessionStorage.getItem(PREVIEW_WIDTH_KEY));
  if (!Number.isFinite(stored) || stored <= 0) return DEFAULT_PREVIEW_WIDTH;
  return clampPreviewWidth(stored);
}

export function PreviewPanel() {
  const {
    target,
    fileData,
    loading,
    error,
    close,
    refresh,
    previewPinned,
    togglePreviewPinned,
  } = usePreview();
  const [panelWidth, setPanelWidth] = useState(readStoredPreviewWidth);
  const dragRef = useRef<{ startX: number; startWidth: number } | null>(null);

  useEffect(() => {
    sessionStorage.setItem(PREVIEW_WIDTH_KEY, String(panelWidth));
  }, [panelWidth]);

  useEffect(() => {
    const onResize = () => {
      setPanelWidth((current) => clampPreviewWidth(current));
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const beginResize = useCallback(
    (clientX: number) => {
      dragRef.current = { startX: clientX, startWidth: panelWidth };
      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";
    },
    [panelWidth]
  );

  useEffect(() => {
    const onMove = (clientX: number) => {
      if (!dragRef.current) return;
      const delta = dragRef.current.startX - clientX;
      setPanelWidth(clampPreviewWidth(dragRef.current.startWidth + delta));
    };

    const onMouseMove = (event: MouseEvent) => onMove(event.clientX);
    const onTouchMove = (event: TouchEvent) => {
      if (!dragRef.current || event.touches.length === 0) return;
      event.preventDefault();
      onMove(event.touches[0].clientX);
    };
    const onEnd = () => {
      if (!dragRef.current) return;
      dragRef.current = null;
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    };

    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onEnd);
    window.addEventListener("touchmove", onTouchMove, { passive: false });
    window.addEventListener("touchend", onEnd);
    window.addEventListener("touchcancel", onEnd);
    return () => {
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onEnd);
      window.removeEventListener("touchmove", onTouchMove);
      window.removeEventListener("touchend", onEnd);
      window.removeEventListener("touchcancel", onEnd);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    };
  }, []);

  if (!target) return null;

  const title =
    target.kind === "plan"
      ? "执行计划"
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
    <aside
      className="relative shrink-0 flex flex-col border-l border-border bg-card h-full min-h-0 self-stretch"
      style={{ width: panelWidth }}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="拖动调整预览宽度"
        title="拖动调整预览宽度"
        className="absolute left-0 top-0 bottom-0 z-20 w-3 -translate-x-1/2 cursor-col-resize touch-none group"
        onMouseDown={(event) => {
          event.preventDefault();
          beginResize(event.clientX);
        }}
        onTouchStart={(event) => {
          if (event.touches.length === 0) return;
          beginResize(event.touches[0].clientX);
        }}
      >
        <div className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-border transition-colors group-hover:bg-accent group-active:bg-accent" />
      </div>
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
        {PINNABLE_KINDS.has(target.kind) && (
          <button
            type="button"
            className={`icon-btn ${previewPinned ? "text-accent" : ""}`}
            title={
              previewPinned
                ? "取消固定"
                : "固定预览（Agent 操作其他内容时不切换）"
            }
            onClick={togglePreviewPinned}
          >
            <Pin className={`w-4 h-4 ${previewPinned ? "fill-current" : ""}`} />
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
