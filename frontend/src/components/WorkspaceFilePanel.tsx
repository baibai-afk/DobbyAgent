import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Eye,
  EyeOff,
  Folder,
  Paperclip,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Search,
} from "lucide-react";
import { attachToSession, listWorkspaceFiles, type WorkspaceEntry } from "../api/client";
import { usePreview } from "../context/PreviewContext";
import { useI18n } from "../context/LocaleContext";
import { openWorkspaceFile } from "../lib/openWorkspaceFile";
import { fileIconForName } from "../lib/fileIcons";
import { PanelResizeHandle } from "./PanelResizeHandle";
import { useHorizontalResize } from "../lib/useHorizontalResize";

const STORAGE_KEY = "orion_workspace_panel";
const HIDDEN_KEY = "orion_workspace_show_hidden";
const WORKSPACE_COLLAPSED_WIDTH = 40;

function formatSize(size?: number): string {
  if (size == null || size < 0) return "";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

type WorkspaceFilePanelProps = {
  workspace: string;
  sessionId: string | null;
  busy?: boolean;
  onSessionNeeded: () => Promise<string>;
  onAttached?: (payload: { count: number; path: string }) => void;
};

export function WorkspaceFilePanel({
  workspace,
  sessionId,
  busy,
  onSessionNeeded,
  onAttached,
}: WorkspaceFilePanelProps) {
  const { openFile, target, workspaceListRefreshKey } = usePreview();
  const { t } = useI18n();
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });
  const { width: panelWidth, beginResize } = useHorizontalResize({
    defaultWidth: 224,
    minWidth: 160,
    maxWidth: 360,
    storageKey: "orion_workspace_width",
    enabled: !collapsed,
  });
  const [showHidden, setShowHidden] = useState(() => {
    try {
      return localStorage.getItem(HIDDEN_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [search, setSearch] = useState("");
  const [currentPath, setCurrentPath] = useState("");
  const [entries, setEntries] = useState<WorkspaceEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const currentPathRef = useRef(currentPath);
  const showHiddenRef = useRef(showHidden);

  useEffect(() => {
    currentPathRef.current = currentPath;
  }, [currentPath]);

  useEffect(() => {
    showHiddenRef.current = showHidden;
  }, [showHidden]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, collapsed ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, [collapsed]);

  useEffect(() => {
    try {
      localStorage.setItem(HIDDEN_KEY, showHidden ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, [showHidden]);

  const reload = useCallback(
    async (path: string, hidden = showHidden) => {
      if (!workspace) {
        setEntries([]);
        setError("Workspace not set");
        return;
      }
      setLoading(true);
      setError("");
      try {
        const data = await listWorkspaceFiles(path, hidden);
        setCurrentPath(data.path || "");
        setEntries(data.entries || []);
      } catch (e) {
        setEntries([]);
        setError(String(e));
      } finally {
        setLoading(false);
      }
    },
    [workspace, showHidden]
  );

  useEffect(() => {
    setCurrentPath("");
    void reload("", showHidden);
  }, [workspace, showHidden, reload]);

  useEffect(() => {
    if (!workspace) return;
    void reload(currentPathRef.current, showHiddenRef.current);
  }, [workspaceListRefreshKey, workspace, reload]);

  const workspaceLabel = workspace
    ? workspace.replace(/\\/g, "/").split("/").filter(Boolean).pop() || workspace
    : "Workspace";

  const parentPath = currentPath.includes("/")
    ? currentPath.replace(/\\/g, "/").split("/").slice(0, -1).join("/")
    : "";

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return entries;
    return entries.filter((e) => e.name.toLowerCase().includes(q));
  }, [entries, search]);

  const openInSystem = async (path: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await openWorkspaceFile(path);
    } catch (err) {
      setError(String(err));
    }
  };

  const attachFile = async (path: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (busy) return;
    try {
      const sid = sessionId || (await onSessionNeeded());
      await attachToSession(sid, [path]);
      onAttached?.({ count: 1, path });
    } catch (err) {
      setError(String(err));
    }
  };

  if (collapsed) {
    return (
      <aside className="workspace-panel" style={{ width: WORKSPACE_COLLAPSED_WIDTH }}>
        <button
          type="button"
          className="w-full h-full flex flex-col items-center justify-start pt-3 text-muted hover:text-foreground transition-colors"
          title={t("workspaceFiles.expand")}
          onClick={() => setCollapsed(false)}
        >
          <PanelLeftOpen className="w-4 h-4" />
        </button>
      </aside>
    );
  }

  return (
    <aside className="workspace-panel" style={{ width: panelWidth }}>
      <div className="workspace-panel-header">
        <div className="min-w-0">
          <div className="text-xs font-medium text-foreground truncate">{t("workspaceFiles.title")}</div>
          <div className="text-[11px] text-muted truncate" title={workspace || t("workspaceFiles.notSet")}>
            {workspaceLabel}
          </div>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            className={`icon-btn p-1.5 ${showHidden ? "text-accent" : ""}`}
            title={showHidden ? t("workspaceFiles.hideDotfiles") : t("workspaceFiles.showHidden")}
            onClick={() => {
              setShowHidden((v) => !v);
              void reload(currentPath, !showHidden);
            }}
          >
            {showHidden ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            className="icon-btn p-1.5"
            title={t("workspaceFiles.refresh")}
            onClick={() => void reload(currentPath)}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
          <button
            type="button"
            className="icon-btn p-1.5"
            title={t("workspaceFiles.collapse")}
            onClick={() => setCollapsed(true)}
          >
            <PanelLeftClose className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div className="workspace-panel-toolbar">
        <div className="relative">
          <Search className="absolute left-2 top-2 w-3.5 h-3.5 text-muted opacity-60 pointer-events-none" />
          <input
            className="workspace-search"
            placeholder={t("workspaceFiles.filterPlaceholder")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </div>

      {currentPath && (
        <div className="workspace-panel-toolbar flex items-center gap-1 py-1.5">
          <button
            type="button"
            className="workspace-file-item !px-1.5 !py-1 shrink-0"
            title={t("workspaceFiles.goUp")}
            onClick={() => void reload(parentPath)}
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <span className="text-[11px] text-muted truncate" title={currentPath}>
            {currentPath}
          </span>
        </div>
      )}

      <div className="workspace-panel-body">
        {!workspace && (
          <p className="px-3 py-5 text-xs text-muted leading-relaxed">
            Please select a workspace in the input bar or Settings to browse files.
          </p>
        )}
        {error && workspace && <p className="px-3 py-2 text-xs text-red-300">{error}</p>}
        {!error && workspace && !loading && filtered.length === 0 && (
          <p className="px-3 py-5 text-xs text-muted">{t("workspaceFiles.empty")}</p>
        )}
        {filtered.map((entry) => {
          const selected =
            target?.kind === "file" &&
            target.path.replace(/\\/g, "/") === entry.path.replace(/\\/g, "/");
          const FileIcon = entry.kind === "dir" ? null : fileIconForName(entry.name);
          return (
          <div key={entry.path} className="group flex items-center min-w-0">
            <button
              type="button"
              className={`workspace-file-item flex-1 min-w-0 ${selected ? "workspace-file-item-selected" : ""}`}
              title={entry.path}
              onClick={() => {
                if (entry.kind === "dir") {
                  void reload(entry.path);
                } else {
                  openFile(entry.path);
                }
              }}
            >
              {entry.kind === "dir" ? (
                <Folder className="w-3.5 h-3.5 shrink-0 text-foreground-muted" />
              ) : FileIcon ? (
                <FileIcon className="w-3.5 h-3.5 shrink-0 text-foreground-muted" />
              ) : null}
              <span className="truncate">{entry.name}</span>
              {entry.kind === "file" && entry.size != null && (
                <span className="workspace-file-meta">{formatSize(entry.size)}</span>
              )}
              {entry.kind === "dir" && (
                <ChevronRight className="w-3 h-3 ml-auto shrink-0 opacity-40" />
              )}
            </button>
            {entry.kind === "file" && (
              <>
                <button
                  type="button"
                  className="shrink-0 p-1.5 opacity-0 group-hover:opacity-100 text-muted hover:text-accent transition-opacity"
                  title={t("workspaceFiles.openInApp")}
                  onClick={(e) => void openInSystem(entry.path, e)}
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  className="shrink-0 p-1.5 mr-1 opacity-0 group-hover:opacity-100 text-muted hover:text-accent transition-opacity disabled:opacity-30"
                  title={t("workspaceFiles.attach")}
                  disabled={busy}
                  onClick={(e) => void attachFile(entry.path, e)}
                >
                  <Paperclip className="w-3.5 h-3.5" />
                </button>
              </>
            )}
          </div>
          );
        })}
      </div>
      <PanelResizeHandle
        edge="right"
        label="Drag to resize workspace width"
        onBeginResize={beginResize}
      />
    </aside>
  );
}
