import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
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
import { fileIconForName } from "../lib/fileIcons";

const STORAGE_KEY = "orion_workspace_panel";
const HIDDEN_KEY = "orion_workspace_show_hidden";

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
  const { openFile, target } = usePreview();
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === "1";
    } catch {
      return false;
    }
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
        setError("未设置工作目录");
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

  const workspaceLabel = workspace
    ? workspace.replace(/\\/g, "/").split("/").filter(Boolean).pop() || workspace
    : "工作目录";

  const parentPath = currentPath.includes("/")
    ? currentPath.replace(/\\/g, "/").split("/").slice(0, -1).join("/")
    : "";

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return entries;
    return entries.filter((e) => e.name.toLowerCase().includes(q));
  }, [entries, search]);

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
      <aside className="workspace-panel w-10">
        <button
          type="button"
          className="w-full h-full flex flex-col items-center justify-start pt-3 text-muted hover:text-foreground transition-colors"
          title="展开工作区文件"
          onClick={() => setCollapsed(false)}
        >
          <PanelLeftOpen className="w-4 h-4" />
        </button>
      </aside>
    );
  }

  return (
    <aside className="workspace-panel w-56">
      <div className="workspace-panel-header">
        <div className="min-w-0">
          <div className="text-xs font-medium text-foreground truncate">工作区文件</div>
          <div className="text-[11px] text-muted truncate" title={workspace || "未设置"}>
            {workspaceLabel}
          </div>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            className={`icon-btn p-1.5 ${showHidden ? "text-accent" : ""}`}
            title={showHidden ? "隐藏 dot 文件" : "显示 .agent 等隐藏文件"}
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
            title="刷新"
            onClick={() => void reload(currentPath)}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
          <button
            type="button"
            className="icon-btn p-1.5"
            title="收起"
            onClick={() => setCollapsed(true)}
          >
            <PanelLeftClose className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div className="workspace-panel-toolbar">
        <div className="relative">
          <Search className="absolute left-2 top-2 w-3 h-3 text-muted pointer-events-none" />
          <input
            className="workspace-search"
            placeholder="筛选当前目录"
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
            title="返回上级"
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
            请在输入栏或设置页选择工作目录后查看文件。
          </p>
        )}
        {error && workspace && <p className="px-3 py-2 text-xs text-red-300">{error}</p>}
        {!error && workspace && !loading && filtered.length === 0 && (
          <p className="px-3 py-5 text-xs text-muted">此目录暂无文件</p>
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
              <button
                type="button"
                className="shrink-0 p-1.5 mr-1 opacity-0 group-hover:opacity-100 text-muted hover:text-accent transition-opacity disabled:opacity-30"
                title="附加到对话"
                disabled={busy}
                onClick={(e) => void attachFile(entry.path, e)}
              >
                <Paperclip className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          );
        })}
      </div>
    </aside>
  );
}
