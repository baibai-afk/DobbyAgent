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
import { useNavigate } from "react-router-dom";
import { attachToSession, createDraftSession, deleteSession } from "../api/client";
import { useChatContext } from "./ChatContext";
import { splitContextPaths } from "../lib/contextLaunch";
import { clipboardSessionTitle } from "../lib/clipboardCapture";

export type ClipboardCaptureSuggest = {
  id: string;
  category: string;
  label: string;
};

export type ClipboardCaptureDeliverPayload = {
  id: string;
  category: string;
  label: string;
  text: string;
  prompt: string;
  paths: string[];
  mode: "recommend" | "auto";
};

export type ClipboardQueueItem = {
  id: string;
  sessionId: string;
  label: string;
  prompt: string;
  createdAt: number;
};

type ClipboardCaptureContextValue = {
  enabled: boolean;
  paused: boolean;
  mode: "recommend" | "auto";
  pendingSuggest: ClipboardCaptureSuggest | null;
  queue: ClipboardQueueItem[];
  refreshConfig: () => Promise<void>;
  setPaused: (paused: boolean) => Promise<void>;
  acceptSuggest: () => Promise<void>;
  dismissSuggest: () => Promise<void>;
  openQueueItem: (item: ClipboardQueueItem) => void;
  dismissQueueItem: (item: ClipboardQueueItem) => Promise<void>;
};

const ClipboardCaptureContext = createContext<ClipboardCaptureContextValue | null>(null);

function splitAttachPaths(paths: string[]) {
  return splitContextPaths(paths);
}

export function ClipboardCaptureProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { setSessionId, bumpSessions, clearSessionMessages, setPlanMode, setChatInputPrefill, setAttachBannerPrefill } =
    useChatContext();
  const [enabled, setEnabled] = useState(false);
  const [paused, setPausedState] = useState(false);
  const [mode, setMode] = useState<"recommend" | "auto">("recommend");
  const [pendingSuggest, setPendingSuggest] = useState<ClipboardCaptureSuggest | null>(null);
  const [queue, setQueue] = useState<ClipboardQueueItem[]>([]);
  const handlingRef = useRef(false);

  const refreshConfig = useCallback(async () => {
    if (!window.orionDesktop?.getClipboardCaptureConfig) return;
    const cfg = await window.orionDesktop.getClipboardCaptureConfig();
    if (!cfg) return;
    setEnabled(Boolean(cfg.enabled));
    setPausedState(cfg.paused);
    setMode(cfg.mode);
  }, []);

  useEffect(() => {
    void refreshConfig();
  }, [refreshConfig]);

  const applyDeliver = useCallback(
    async (payload: ClipboardCaptureDeliverPayload, options?: { navigateToChat?: boolean; enqueue?: boolean }) => {
      if (handlingRef.current) return;
      handlingRef.current = true;
      try {
        const title = clipboardSessionTitle(payload.label);
        const row = await createDraftSession(title);
        setSessionId(row.session_id);
        bumpSessions();
        clearSessionMessages(row.session_id);
        setPlanMode(false);

        const { filePaths } = splitAttachPaths(payload.paths);
        if (filePaths.length) {
          try {
            await attachToSession(row.session_id, filePaths);
            setAttachBannerPrefill({ msg: `Attached ${filePaths.length} file(s)`, tone: "success" });
          } catch (e) {
            setAttachBannerPrefill({ msg: String(e), tone: "error" });
          }
        }

        setChatInputPrefill(payload.prompt);

        if (options?.enqueue) {
          setQueue((prev) => [
            {
              id: payload.id,
              sessionId: row.session_id,
              label: payload.label,
              prompt: payload.prompt,
              createdAt: Date.now(),
            },
            ...prev,
          ].slice(0, 20));
          return row.session_id;
        }

        if (options?.navigateToChat !== false) {
          navigate("/");
        }
        return row.session_id;
      } finally {
        handlingRef.current = false;
      }
    },
    [
      bumpSessions,
      clearSessionMessages,
      navigate,
      setAttachBannerPrefill,
      setChatInputPrefill,
      setPlanMode,
      setSessionId,
    ]
  );

  const acceptSuggest = useCallback(async () => {
    if (!pendingSuggest) return;
    const id = pendingSuggest.id;
    setPendingSuggest(null);
    const payload = await window.orionDesktop?.acceptClipboardCapture?.(id);
    if (payload) {
      await applyDeliver(payload, { navigateToChat: true });
    }
  }, [applyDeliver, pendingSuggest]);

  const dismissSuggest = useCallback(async () => {
    if (!pendingSuggest) return;
    const id = pendingSuggest.id;
    setPendingSuggest(null);
    await window.orionDesktop?.dismissClipboardCapture?.(id);
  }, [pendingSuggest]);

  const setPaused = useCallback(async (next: boolean) => {
    if (!window.orionDesktop?.setClipboardCapturePaused) {
      setPausedState(next);
      return;
    }
    await window.orionDesktop.setClipboardCapturePaused(next);
    setPausedState(next);
  }, []);

  const openQueueItem = useCallback(
    (item: ClipboardQueueItem) => {
      setSessionId(item.sessionId);
      setChatInputPrefill(item.prompt);
      clearSessionMessages(item.sessionId);
      setPlanMode(false);
      navigate("/");
      setQueue((prev) => prev.filter((q) => q.id !== item.id));
    },
    [clearSessionMessages, navigate, setChatInputPrefill, setPlanMode, setSessionId]
  );

  const dismissQueueItem = useCallback(async (item: ClipboardQueueItem) => {
    setQueue((prev) => prev.filter((q) => q.id !== item.id));
    try {
      await deleteSession(item.sessionId);
      bumpSessions();
    } catch {
      /* ignore */
    }
  }, [bumpSessions]);

  useEffect(() => {
    if (!window.orionDesktop?.onClipboardCaptureSuggest) return;
    const offSuggest = window.orionDesktop.onClipboardCaptureSuggest((payload) => {
      setPendingSuggest(payload);
    });
    const offAuto = window.orionDesktop.onClipboardCaptureAuto?.((payload) => {
      void applyDeliver(payload, { navigateToChat: false, enqueue: true });
    });
    return () => {
      offSuggest();
      offAuto?.();
    };
  }, [applyDeliver]);

  const value = useMemo(
    () => ({
      enabled,
      paused,
      mode,
      pendingSuggest,
      queue,
      refreshConfig,
      setPaused,
      acceptSuggest,
      dismissSuggest,
      openQueueItem,
      dismissQueueItem,
    }),
    [
      acceptSuggest,
      dismissQueueItem,
      dismissSuggest,
      enabled,
      mode,
      openQueueItem,
      paused,
      pendingSuggest,
      queue,
      refreshConfig,
      setPaused,
    ]
  );

  return <ClipboardCaptureContext.Provider value={value}>{children}</ClipboardCaptureContext.Provider>;
}

export function useClipboardCapture() {
  const ctx = useContext(ClipboardCaptureContext);
  if (!ctx) throw new Error("ClipboardCaptureProvider required");
  return ctx;
}
