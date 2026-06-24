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

export type PreviewTarget =
  | { kind: "file"; path: string }
  | { kind: "url"; url: string }
  | null;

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
  close: () => void;
  refresh: () => void;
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
    } else {
      void loadUrl(target.url);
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
          openUrl(args.url);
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
      }
    },
    [openFile, openUrl, refresh]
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
        close,
        refresh,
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
