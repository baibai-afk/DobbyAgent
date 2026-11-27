import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  AgentEvent,
  FilePreviewData,
  previewUrl,
  previewWorkspaceFile,
} from "../api/client";

export type PlanNode = {
  id: string;
  task: string;
  deps?: string[];
  status?: string;
};

export type PreviewTarget =
  | { kind: "file"; path: string }
  | { kind: "url"; url: string }
  | { kind: "browser"; sessionId: string; url?: string }
  | {
      kind: "plan";
      reasoning?: string;
      subtasks?: string[];
      planNodes?: PlanNode[];
    }
  | { kind: "diff"; path: string; oldText: string; newText: string }
  | null;

export type PreviewTab = { id: string; target: NonNullable<PreviewTarget> };

/** Stable identity for a preview target — drives tab de-duplication. */
export function previewTargetKey(target: NonNullable<PreviewTarget>): string {
  switch (target.kind) {
    case "file":
      return `file:${target.path}`;
    case "url":
      return `url:${target.url}`;
    case "browser":
      return `browser:${target.sessionId}`;
    case "diff":
      return `diff:${target.path}`;
    case "plan":
      return "plan";
  }
}

const FILE_TOOLS = new Set(["write_file", "edit_file", "read_file"]);
const BROWSER_TOOLS = new Set([
  "browser_navigate",
  "browser_screenshot",
  "browser_extract",
  "browser_snapshot",
  "browser_wait",
  "browser_scroll",
  "browser_hover",
  "browser_click",
  "browser_type",
  "browser_press",
  "browser_select",
  "browser_evaluate",
  "browser_fill_form",
  "browser_close",
]);

function normalizePreviewPath(path: string): string {
  return path.replace(/\\/g, "/").replace(/^\/+/, "");
}

function parsePathFromResult(content: string): string | null {
  const wrote = content.match(/Wrote \d+ bytes to (.+)/);
  if (wrote) return wrote[1].trim();
  const replaced = content.match(/Replaced \d+ occurrence\(s\) in (.+)/);
  if (replaced) return replaced[1].trim();
  return null;
}

type PreviewContextValue = {
  target: PreviewTarget;
  tabs: PreviewTab[];
  activeTabId: string | null;
  activateTab: (id: string) => void;
  closeTab: (id: string) => void;
  fileData: FilePreviewData | null;
  loading: boolean;
  error: string;
  openFile: (path: string) => void;
  openUrl: (url: string) => void;
  openPlan: (payload: {
    reasoning?: string;
    subtasks?: string[];
    planNodes?: PlanNode[];
  }) => void;
  openPlanPinned: (payload: {
    reasoning?: string;
    subtasks?: string[];
    planNodes?: PlanNode[];
  }) => void;
  openBrowser: (sessionId: string, url?: string) => void;
  openDiff: (path: string, oldText: string, newText: string) => void;
  close: () => void;
  refresh: () => void;
  previewPinned: boolean;
  togglePreviewPinned: () => void;
  handleAgentEvent: (ev: AgentEvent, sessionId?: string | null) => void;
  setPolling: (enabled: boolean) => void;
  polling: boolean;
  browserRefreshKey: number;
  workspaceListRefreshKey: number;
  bumpWorkspaceList: () => void;
};

const PreviewContext = createContext<PreviewContextValue | null>(null);

export function PreviewProvider({ children }: { children: ReactNode }) {
  const [tabs, setTabs] = useState<PreviewTab[]>([]);
  const [activeTabId, setActiveTabId] = useState<string | null>(null);
  const target = useMemo<PreviewTarget>(
    () => tabs.find((tab) => tab.id === activeTabId)?.target ?? null,
    [tabs, activeTabId]
  );
  const [fileData, setFileData] = useState<FilePreviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [previewPinned, setPreviewPinned] = useState(false);
  const [polling, setPolling] = useState(false);
  const [browserRefreshKey, setBrowserRefreshKey] = useState(0);
  const [workspaceListRefreshKey, setWorkspaceListRefreshKey] = useState(0);
  const targetRef = useRef<PreviewTarget>(null);
  const pinnedRef = useRef(false);

  useEffect(() => {
    targetRef.current = target;
  }, [target]);

  useEffect(() => {
    pinnedRef.current = previewPinned;
  }, [previewPinned]);

  const loadFile = useCallback(async (path: string) => {
    setLoading(true);
    setError("");
    try {
      const data = await previewWorkspaceFile(path);
      setFileData(data);
    } catch (e) {
      setFileData(null);
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  const loadUrl = useCallback(async (url: string) => {
    setLoading(true);
    setError("");
    try {
      await previewUrl(url);
      setFileData(null);
      setError("");
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!target) {
      setFileData(null);
      setError("");
      return;
    }
    if (target.kind === "file") {
      void loadFile(target.path);
    } else if (target.kind === "url") {
      void loadUrl(target.url);
    } else {
      setLoading(false);
      setFileData(null);
      setError("");
    }
  }, [target, refreshKey, loadFile, loadUrl]);

  useEffect(() => {
    if (!target || target.kind !== "file") return;
    const id = window.setTimeout(() => setRefreshKey((k) => k + 1), 30_000);
    return () => window.clearTimeout(id);
  }, [target?.kind === "file" ? target.path : null]);

  /** Insert or update a tab and focus it. */
  const upsertTab = useCallback((next: NonNullable<PreviewTarget>) => {
    const id = previewTargetKey(next);
    setTabs((prev) => {
      const index = prev.findIndex((tab) => tab.id === id);
      if (index === -1) return [...prev, { id, target: next }];
      if (prev[index].target === next) return prev;
      const copy = [...prev];
      copy[index] = { id, target: next };
      return copy;
    });
    setActiveTabId(id);
  }, []);

  const activateTab = useCallback((id: string) => {
    setActiveTabId(id);
  }, []);

  const closeTab = useCallback((id: string) => {
    setTabs((prev) => {
      const index = prev.findIndex((tab) => tab.id === id);
      if (index === -1) return prev;
      const next = prev.filter((tab) => tab.id !== id);
      setActiveTabId((current) => {
        if (current !== id) return current;
        if (!next.length) return null;
        return next[Math.min(index, next.length - 1)].id;
      });
      return next;
    });
    setFileData(null);
    setError("");
    setPreviewPinned(false);
  }, []);

  const openFile = useCallback(
    (path: string) => {
      upsertTab({ kind: "file", path: normalizePreviewPath(path) });
    },
    [upsertTab]
  );

  const openUrl = useCallback(
    (url: string) => {
      upsertTab({ kind: "url", url: url.trim() });
    },
    [upsertTab]
  );

  const openPlan = useCallback(
    (payload: { reasoning?: string; subtasks?: string[]; planNodes?: PlanNode[] }) => {
      upsertTab({ kind: "plan", ...payload });
    },
    [upsertTab]
  );

  const openPlanPinned = useCallback(
    (payload: { reasoning?: string; subtasks?: string[]; planNodes?: PlanNode[] }) => {
      upsertTab({ kind: "plan", ...payload });
      setPreviewPinned(true);
    },
    [upsertTab]
  );

  const openBrowser = useCallback(
    (sessionId: string, url?: string) => {
      upsertTab({ kind: "browser", sessionId, url: url?.trim() || undefined });
      setBrowserRefreshKey((k) => k + 1);
    },
    [upsertTab]
  );

  const openDiff = useCallback(
    (path: string, oldText: string, newText: string) => {
      upsertTab({
        kind: "diff",
        path: normalizePreviewPath(path),
        oldText,
        newText,
      });
    },
    [upsertTab]
  );

  const close = useCallback(() => {
    if (activeTabId) closeTab(activeTabId);
  }, [activeTabId, closeTab]);

  const togglePreviewPinned = useCallback(() => {
    setPreviewPinned((pinned) => !pinned);
  }, []);

  const refresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  const bumpWorkspaceList = useCallback(() => {
    setWorkspaceListRefreshKey((k) => k + 1);
  }, []);

  const handleAgentEvent = useCallback(
    (ev: AgentEvent, sessionId?: string | null) => {
      const meta = ev.metadata || {};
      const pinned = pinnedRef.current;
      const current = targetRef.current;
      const planPreviewActive = current?.kind === "plan";

      if (ev.type === "final") {
        bumpWorkspaceList();
        return;
      }

      if (ev.type === "tool_call") {
        const tool = ev.content;
        const args = (meta.arguments || {}) as Record<string, unknown>;
        if (planPreviewActive) {
          return;
        }
        if (FILE_TOOLS.has(tool) && typeof args.path === "string") {
          const path = normalizePreviewPath(args.path);
          if (tool === "edit_file") {
            const oldString = typeof args.old_string === "string" ? args.old_string : "";
            const newString = typeof args.new_string === "string" ? args.new_string : "";
            if (oldString || newString) {
              openDiff(path, oldString, newString);
              return;
            }
          }
          if (pinned) {
            if (current?.kind === "file" && current.path === path) refresh();
            return;
          }
          openFile(path);
          return;
        }
        if (BROWSER_TOOLS.has(tool) && sessionId) {
          const url = typeof args.url === "string" ? String(args.url) : current?.kind === "browser" ? current.url : undefined;
          if (pinned && current?.kind !== "browser" && current?.kind !== "url") return;
          openBrowser(sessionId, url);
        }
        return;
      }

      if (ev.type === "tool_result") {
        const tool = String(meta.tool || "");
        if (planPreviewActive) {
          return;
        }
        if (BROWSER_TOOLS.has(tool) && sessionId) {
          setBrowserRefreshKey((k) => k + 1);
          if (current?.kind !== "browser" && !pinned) {
            openBrowser(sessionId);
          }
        }
        if (FILE_TOOLS.has(tool) && meta.success !== false && tool !== "read_file") {
          bumpWorkspaceList();
        }
        if (!FILE_TOOLS.has(tool) || meta.success === false) return;
        const args =
          typeof meta.arguments === "object" && meta.arguments
            ? (meta.arguments as Record<string, unknown>)
            : null;
        if (tool === "edit_file" && args) {
          const oldString = typeof args.old_string === "string" ? args.old_string : "";
          const newString = typeof args.new_string === "string" ? args.new_string : "";
          const pathArg =
            typeof args.path === "string" ? normalizePreviewPath(String(args.path)) : null;
          if (pathArg && (oldString || newString)) {
            openDiff(pathArg, oldString, newString);
            return;
          }
        }
        const argsPath =
          args && typeof args.path === "string"
            ? normalizePreviewPath(String(args.path))
            : null;
        const parsed = parsePathFromResult(ev.content);
        const path = argsPath || (parsed ? normalizePreviewPath(parsed) : null);
        if (!path) return;
        if (pinned) {
          if (current?.kind === "file" && current.path === path) refresh();
          return;
        }
        if (current?.kind === "file" && current.path === path) {
          refresh();
        } else {
          openFile(path);
        }
        return;
      }

      if (ev.type === "plan") {
        const planNodes = Array.isArray(meta.plan_nodes)
          ? (meta.plan_nodes as PlanNode[])
          : undefined;
        const subtasks = Array.isArray(meta.subtasks)
          ? (meta.subtasks as string[])
          : undefined;
        openPlan({
          reasoning: typeof meta.reasoning === "string" ? meta.reasoning : undefined,
          subtasks,
          planNodes,
        });
        setPreviewPinned(true);
        return;
      }

      if (ev.type === "plan_progress") {
        const planNodes = Array.isArray(meta.plan_nodes)
          ? (meta.plan_nodes as PlanNode[])
          : undefined;
        const subtasks = Array.isArray(meta.subtasks)
          ? (meta.subtasks as string[])
          : undefined;
        const payload = {
          reasoning:
            typeof meta.reasoning === "string"
              ? meta.reasoning
              : current?.kind === "plan"
                ? current.reasoning
                : undefined,
          subtasks,
          planNodes,
        };
        openPlan(payload);
        setPreviewPinned(true);
      }
    },
    [openFile, openUrl, openPlan, openBrowser, openDiff, refresh, bumpWorkspaceList]
  );

  return (
    <PreviewContext.Provider
      value={{
        target,
        tabs,
        activeTabId,
        activateTab,
        closeTab,
        fileData,
        loading,
        error,
        openFile,
        openUrl,
        openPlan,
        openPlanPinned,
        openBrowser,
        openDiff,
        close,
        refresh,
        previewPinned,
        togglePreviewPinned,
        handleAgentEvent,
        setPolling,
        polling,
        browserRefreshKey,
        workspaceListRefreshKey,
        bumpWorkspaceList,
      }}
    >
      {children}
    </PreviewContext.Provider>
  );
}

export function usePreview() {
  const ctx = useContext(PreviewContext);
  if (!ctx) throw new Error("usePreview must be used within PreviewProvider");
  return ctx;
}

export function toWorkspaceRelative(workspace: string, absPath: string): string | null {
  const wsNorm = workspace.replace(/\\/g, "/").replace(/\/$/, "");
  const pNorm = absPath.replace(/\\/g, "/");
  const wsLower = wsNorm.toLowerCase();
  const pLower = pNorm.toLowerCase();
  if (pLower === wsLower) return ".";
  const prefix = `${wsLower}/`;
  if (pLower.startsWith(prefix)) {
    return pNorm.slice(wsNorm.length + 1);
  }
  return null;
}
