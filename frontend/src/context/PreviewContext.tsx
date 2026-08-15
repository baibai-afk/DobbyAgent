import {
  createContext,
  useCallback,
  useContext,
  useEffect,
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
  | {
      kind: "plan";
      reasoning?: string;
      subtasks?: string[];
      planNodes?: PlanNode[];
    }
  | null;

const FILE_TOOLS = new Set(["write_file", "edit_file", "read_file"]);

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
  close: () => void;
  refresh: () => void;
  previewPinned: boolean;
  togglePreviewPinned: () => void;
  handleAgentEvent: (ev: AgentEvent) => void;
  setPolling: (enabled: boolean) => void;
};

const PreviewContext = createContext<PreviewContextValue | null>(null);

export function PreviewProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<PreviewTarget>(null);
  const [fileData, setFileData] = useState<FilePreviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [previewPinned, setPreviewPinned] = useState(false);
  const [polling, setPolling] = useState(false);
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
    if (!polling || !target || target.kind !== "file") return;
    const intervalMs = fileData && fileData.size > 100_000 ? 5000 : 3000;
    const id = window.setInterval(() => setRefreshKey((k) => k + 1), intervalMs);
    return () => window.clearInterval(id);
  }, [polling, target, fileData?.size]);

  const openFile = useCallback((path: string) => {
    setTarget({ kind: "file", path: normalizePreviewPath(path) });
  }, []);

  const openUrl = useCallback((url: string) => {
    setTarget({ kind: "url", url: url.trim() });
  }, []);

  const openPlan = useCallback(
    (payload: { reasoning?: string; subtasks?: string[]; planNodes?: PlanNode[] }) => {
      setTarget({ kind: "plan", ...payload });
    },
    []
  );

  const close = useCallback(() => {
    setTarget(null);
    setFileData(null);
    setError("");
    setPreviewPinned(false);
  }, []);

  const togglePreviewPinned = useCallback(() => {
    setPreviewPinned((pinned) => !pinned);
  }, []);

  const refresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  const handleAgentEvent = useCallback(
    (ev: AgentEvent) => {
      const meta = ev.metadata || {};
      const pinned = pinnedRef.current;
      const current = targetRef.current;

      if (ev.type === "tool_call") {
        const tool = ev.content;
        const args = (meta.arguments || {}) as Record<string, unknown>;
        if (FILE_TOOLS.has(tool) && typeof args.path === "string") {
          const path = normalizePreviewPath(args.path);
          if (pinned) {
            if (current?.kind === "file" && current.path === path) refresh();
            return;
          }
          openFile(path);
          return;
        }
        if (tool === "browser_navigate" && typeof args.url === "string") {
          if (pinned) {
            if (current?.kind === "url") openUrl(String(args.url));
            return;
          }
          openUrl(String(args.url));
        }
        return;
      }

      if (ev.type === "tool_result") {
        const tool = String(meta.tool || "");
        if (!FILE_TOOLS.has(tool) || meta.success === false) return;
        const argsPath =
          typeof meta.arguments === "object" &&
          meta.arguments &&
          typeof (meta.arguments as Record<string, unknown>).path === "string"
            ? normalizePreviewPath(String((meta.arguments as Record<string, unknown>).path))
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
        if (pinned && current?.kind !== "plan") return;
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
        return;
      }

      if (ev.type === "plan_progress") {
        if (pinned && current?.kind !== "plan") return;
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
        if (current?.kind === "plan") {
          setTarget({ kind: "plan", ...payload });
        } else if (!pinned) {
          openPlan(payload);
        }
      }
    },
    [openFile, openUrl, openPlan, refresh]
  );

  return (
    <PreviewContext.Provider
      value={{
        target,
        fileData,
        loading,
        error,
        openFile,
        openUrl,
        openPlan,
        close,
        refresh,
        previewPinned,
        togglePreviewPinned,
        handleAgentEvent,
        setPolling,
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
