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
import { useChatContext } from "./ChatContext";


export type PlanNode = {
  id: string;
  task: string;
  deps?: string[];
  status?: string;
};

export type PreviewTarget =
  | { kind: "file"; path: string }
  | { kind: "url"; url: string }
  | { kind: "browser"; sessionId: string }
  | {
      kind: "plan";
      reasoning?: string;
      subtasks?: string[];
      planNodes?: PlanNode[];
    }
  | null;

const BROWSER_TOOLS = new Set([
  "browser_navigate",
  "browser_screenshot",
  "browser_extract",
  "browser_click",
  "browser_type",
]);

const FILE_TOOLS = new Set(["write_file", "edit_file", "read_file"]);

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
  openBrowser: (sessionId?: string) => void;
  openPlan: (payload: {
    reasoning?: string;
    subtasks?: string[];
    planNodes?: PlanNode[];
  }) => void;
  close: () => void;
  refresh: () => void;
  browserRefreshKey: number;
  handleAgentEvent: (ev: AgentEvent) => void;
  setPolling: (enabled: boolean) => void;
};

const PreviewContext = createContext<PreviewContextValue | null>(null);

export function PreviewProvider({ children }: { children: ReactNode }) {
  const { sessionId: chatSessionId } = useChatContext();
  const [target, setTarget] = useState<PreviewTarget>(null);
  const [fileData, setFileData] = useState<FilePreviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [browserRefreshKey, setBrowserRefreshKey] = useState(0);
  const [polling, setPolling] = useState(false);
  const targetRef = useRef<PreviewTarget>(null);

  useEffect(() => {
    targetRef.current = target;
  }, [target]);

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
    const id = window.setInterval(() => setRefreshKey((k) => k + 1), 1000);
    return () => window.clearInterval(id);
  }, [polling, target]);

  const openFile = useCallback((path: string) => {
    const normalized = path.replace(/\\/g, "/").replace(/^\/+/, "");
    setTarget({ kind: "file", path: normalized });
  }, []);

  const openUrl = useCallback((url: string) => {
    setTarget({ kind: "url", url: url.trim() });
  }, []);

  const openBrowser = useCallback(
    (sessionId?: string) => {
      const sid = sessionId || chatSessionId;
      if (!sid) return;
      setTarget({ kind: "browser", sessionId: sid });
    },
    [chatSessionId]
  );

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
  }, []);

  const refresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  const handleAgentEvent = useCallback(
    (ev: AgentEvent) => {
      const meta = ev.metadata || {};

      if (ev.type === "tool_call") {
        const tool = ev.content;
        const args = (meta.arguments || {}) as Record<string, unknown>;
        if (FILE_TOOLS.has(tool) && typeof args.path === "string") {
          openFile(args.path);
          return;
        }
        if (tool === "browser_navigate" && typeof args.url === "string") {
          openBrowser();
          return;
        }
        if (BROWSER_TOOLS.has(tool)) {
          openBrowser();
        }
        return;
      }

      if (ev.type === "tool_result") {
        const tool = String(meta.tool || "");
        if (BROWSER_TOOLS.has(tool) && meta.success !== false) {
          const current = targetRef.current;
          if (current?.kind === "browser") {
            setBrowserRefreshKey((k) => k + 1);
          } else {
            openBrowser();
          }
        }
        if (!FILE_TOOLS.has(tool) || meta.success === false) {
          if (!BROWSER_TOOLS.has(tool)) return;
          return;
        }
        const argsPath =
          typeof meta.arguments === "object" &&
          meta.arguments &&
          typeof (meta.arguments as Record<string, unknown>).path === "string"
            ? String((meta.arguments as Record<string, unknown>).path)
            : null;
        const parsed = parsePathFromResult(ev.content);
        const path = argsPath || parsed;
        if (!path) return;
        const current = targetRef.current;
        if (current?.kind === "file" && current.path === path.replace(/\\/g, "/").replace(/^\/+/, "")) {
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
        return;
      }

      if (ev.type === "plan_progress") {
        const planNodes = Array.isArray(meta.plan_nodes)
          ? (meta.plan_nodes as PlanNode[])
          : undefined;
        const subtasks = Array.isArray(meta.subtasks)
          ? (meta.subtasks as string[])
          : undefined;
        const current = targetRef.current;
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
        } else {
          openPlan(payload);
        }
      }
    },
    [openFile, openBrowser, openPlan, refresh]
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
        openBrowser,
        openPlan,
        close,
        refresh,
        browserRefreshKey,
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
