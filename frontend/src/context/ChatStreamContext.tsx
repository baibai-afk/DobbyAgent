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
  PausedPayload,
  cancelChat,
  getSessionDetail,
  streamChat,
  streamResume,
} from "../api/client";
import { mergeAgentEventIntoMessages, nextStreamItemId } from "../lib/chatActivity";
import { maybeReloadGoal } from "../lib/chatStreamGoal";
import { pendingToPaused, sessionDetailToChatItems } from "../lib/sessionDetail";
import { useChatContext } from "./ChatContext";
import { usePreview } from "./PreviewContext";

type SendOptions = {
  message: string;
  sessionId: string | null;
  model: string;
  goalMode: boolean;
  planMode: boolean;
  ensureSession: () => Promise<string>;
  onBeforeSend?: () => void;
  reloadGoal?: () => Promise<void>;
};

type ChatStreamContextValue = {
  busy: boolean;
  canCancel: boolean;
  paused: PausedPayload | null;
  sendMessage: (opts: SendOptions) => Promise<void>;
  resumeInteraction: (body: {
    approved?: boolean;
    answer?: string;
    trustTool?: boolean;
    sessionId?: string | null;
    reloadGoal?: () => Promise<void>;
  }) => Promise<void>;
  cancelActive: (sessionId?: string | null) => Promise<void>;
  clearPaused: () => void;
  restorePaused: (payload: PausedPayload | null) => void;
};

const CANCEL_WAIT_MS = 15_000;

const ChatStreamContext = createContext<ChatStreamContextValue | null>(null);

export function ChatStreamProvider({ children }: { children: ReactNode }) {
  const {
    sessionId,
    setSessionId,
    setMessagesForSession,
    migratePendingMessages,
    bumpSessions,
    setPlanMode,
  } = useChatContext();
  const { handleAgentEvent } = usePreview();

  const [busy, setBusy] = useState(false);
  const [remoteRunning, setRemoteRunning] = useState(false);
  const [paused, setPaused] = useState<PausedPayload | null>(null);
  const streamingSessionIdRef = useRef<string | null>(null);
  const streamAbortRef = useRef<AbortController | null>(null);
  const pollAbortRef = useRef<AbortController | null>(null);
  const pollingRef = useRef(false);
  const cancelInFlightRef = useRef(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      pollAbortRef.current?.abort();
    };
  }, []);

  const appendAgentEvent = useCallback(
    (
      ev: AgentEvent,
      targetSessionId?: string | null,
      reloadGoal?: () => Promise<void>
    ) => {
      const sid = targetSessionId ?? streamingSessionIdRef.current ?? sessionId;
      setMessagesForSession(sid, (prev) => mergeAgentEventIntoMessages(prev, ev));
      handleAgentEvent(ev);
      if (ev.type === "plan") setPlanMode(true);
      if (ev.type === "final") setPlanMode(false);
      maybeReloadGoal(ev, reloadGoal);
    },
    [handleAgentEvent, sessionId, setMessagesForSession, setPlanMode]
  );

  const recoverAfterDrop = useCallback(
    async (sid: string, abort?: AbortController) => {
      const started = Date.now();
      let detail = await getSessionDetail(sid);
      while (detail.running && Date.now() - started < 120_000) {
        if (abort?.signal.aborted || pollAbortRef.current?.signal.aborted) {
          return detail;
        }
        await new Promise((r) => setTimeout(r, 2000));
        detail = await getSessionDetail(sid);
      }
      if (!abort?.signal.aborted && !pollAbortRef.current?.signal.aborted && mountedRef.current) {
        setMessagesForSession(sid, () => sessionDetailToChatItems(detail));
        setPaused(pendingToPaused(detail.pending));
        setRemoteRunning(Boolean(detail.running));
      }
      return detail;
    },
    [setMessagesForSession]
  );

  const syncSessionAfterCancel = useCallback(
    async (sid: string) => {
      const deadline = Date.now() + CANCEL_WAIT_MS;
      let detail = await getSessionDetail(sid);
      while (detail.running && Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 400));
        detail = await getSessionDetail(sid);
      }
      setMessagesForSession(sid, () => sessionDetailToChatItems(detail));
      setPaused(pendingToPaused(detail.pending));
      setRemoteRunning(Boolean(detail.running));
      return detail;
    },
    [setMessagesForSession]
  );

  const pollRunningSession = useCallback(
    async (sid: string) => {
      if (pollingRef.current) return;
      pollingRef.current = true;
      pollAbortRef.current?.abort();
      const pollAbort = new AbortController();
      pollAbortRef.current = pollAbort;
      streamingSessionIdRef.current = sid;
      if (mountedRef.current) {
        setBusy(true);
        setRemoteRunning(true);
      }
      try {
        await recoverAfterDrop(sid, pollAbort);
      } finally {
        pollingRef.current = false;
        if (pollAbortRef.current === pollAbort) {
          pollAbortRef.current = null;
        }
        if (
          mountedRef.current &&
          streamingSessionIdRef.current === sid &&
          !streamAbortRef.current &&
          !cancelInFlightRef.current
        ) {
          streamingSessionIdRef.current = null;
          setBusy(false);
          setRemoteRunning(false);
          bumpSessions();
        }
      }
    },
    [bumpSessions, recoverAfterDrop]
  );

  useEffect(() => {
    if (!sessionId || busy || streamAbortRef.current || pollingRef.current) return;
    let cancelled = false;
    getSessionDetail(sessionId)
      .then((detail) => {
        if (cancelled) return;
        if (detail.running) {
          setRemoteRunning(true);
          if (!busy && !streamAbortRef.current && !pollingRef.current) {
            void pollRunningSession(sessionId);
          }
        } else {
          setRemoteRunning(false);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [sessionId, busy, pollRunningSession]);

  const consumeStream = useCallback(
    async (
      gen: AsyncGenerator<{ event: string; data: unknown }>,
      abort: AbortController,
      sid: string,
      reloadGoalAfterSession = false,
      reloadGoal?: () => Promise<void>
    ) => {
      try {
        for await (const frame of gen) {
          if (frame.event === "session") {
            const data = frame.data as { session_id?: string };
            if (data.session_id) {
              migratePendingMessages(data.session_id);
              streamingSessionIdRef.current = data.session_id;
              setSessionId(data.session_id);
              if (reloadGoalAfterSession) void reloadGoal?.();
            }
            continue;
          }
          if (frame.event === "paused") {
            if (mountedRef.current) {
              setPaused(frame.data as PausedPayload);
              if (streamAbortRef.current === abort) setBusy(false);
            }
            break;
          }
          if (frame.event === "done") break;
          const ev = frame.data as AgentEvent;
          if (ev?.type) appendAgentEvent(ev, sid, reloadGoal);
        }
      } catch (e) {
        const err = e as Error;
        if (err.name !== "AbortError") {
          try {
            await recoverAfterDrop(sid, abort);
          } catch {
            appendAgentEvent({ type: "error", content: String(err) }, sid);
          }
        }
      } finally {
        if (streamAbortRef.current === abort && !cancelInFlightRef.current && mountedRef.current) {
          streamAbortRef.current = null;
          streamingSessionIdRef.current = null;
          setBusy(false);
          bumpSessions();
          void getSessionDetail(sid)
            .then((detail) => {
              if (cancelInFlightRef.current || !mountedRef.current) return;
              if (detail.running) {
                setRemoteRunning(true);
                void pollRunningSession(sid);
              } else {
                setRemoteRunning(false);
              }
            })
            .catch(() => {
              if (mountedRef.current) setRemoteRunning(false);
            });
        }
      }
    },
    [appendAgentEvent, bumpSessions, migratePendingMessages, pollRunningSession, recoverAfterDrop, setSessionId]
  );

  const sendMessage = useCallback(
    async (opts: SendOptions) => {
      if (busy) return;
      opts.onBeforeSend?.();

      let streamSessionId = opts.sessionId;
      try {
        if (!streamSessionId) {
          streamSessionId = await opts.ensureSession();
        }
      } catch (e) {
        appendAgentEvent({ type: "error", content: String(e) }, streamSessionId);
        return;
      }

      setBusy(true);
      setRemoteRunning(true);
      setPaused(null);
      streamingSessionIdRef.current = streamSessionId;

      setMessagesForSession(streamSessionId, (prev) => [
        ...prev,
        {
          kind: "user",
          id: nextStreamItemId("user"),
          content: opts.message,
          at: Date.now(),
        },
      ]);

      streamAbortRef.current?.abort();
      const abort = new AbortController();
      streamAbortRef.current = abort;

      await consumeStream(
        streamChat(
          {
            message: opts.message,
            session_id: streamSessionId,
            model: opts.model || null,
            prompt_profile: "default",
            goal_mode: opts.goalMode,
            plan_mode: opts.planMode,
          },
          abort.signal
        ),
        abort,
        streamSessionId,
        opts.goalMode,
        opts.reloadGoal
      );
      void opts.reloadGoal?.();
    },
    [appendAgentEvent, busy, consumeStream, setMessagesForSession]
  );

  const resumeInteraction = useCallback(
    async (body: {
      approved?: boolean;
      answer?: string;
      trustTool?: boolean;
      sessionId?: string | null;
      reloadGoal?: () => Promise<void>;
    }) => {
      const sid = body.sessionId ?? streamingSessionIdRef.current ?? sessionId;
      if (!sid) return;
      setBusy(true);
      setRemoteRunning(true);
      setPaused(null);
      streamingSessionIdRef.current = sid;
      streamAbortRef.current?.abort();
      const abort = new AbortController();
      streamAbortRef.current = abort;
      await consumeStream(
        streamResume(
          {
            session_id: sid,
            approved: body.approved,
            answer: body.answer,
            trust_tool: body.trustTool,
          },
          abort.signal
        ),
        abort,
        sid,
        false,
        body.reloadGoal
      );
      void body.reloadGoal?.();
    },
    [consumeStream, sessionId]
  );

  const cancelActive = useCallback(
    async (explicitSessionId?: string | null) => {
      const sid = explicitSessionId ?? streamingSessionIdRef.current ?? sessionId;
      if (!sid || cancelInFlightRef.current) return;

      cancelInFlightRef.current = true;
      pollAbortRef.current?.abort();
      pollAbortRef.current = null;
      pollingRef.current = false;

      try {
        await cancelChat(sid);
      } catch (e) {
        appendAgentEvent({ type: "error", content: String(e) }, sid);
      }

      streamAbortRef.current?.abort();
      streamAbortRef.current = null;
      streamingSessionIdRef.current = null;

      try {
        await syncSessionAfterCancel(sid);
      } catch {
        /* best effort */
      } finally {
        setBusy(false);
        setRemoteRunning(false);
        bumpSessions();
        cancelInFlightRef.current = false;
      }
    },
    [appendAgentEvent, bumpSessions, sessionId, syncSessionAfterCancel]
  );

  const clearPaused = useCallback(() => setPaused(null), []);
  const restorePaused = useCallback((payload: PausedPayload | null) => setPaused(payload), []);

  const canCancel = busy || remoteRunning;

  return (
    <ChatStreamContext.Provider
      value={{
        busy,
        canCancel,
        paused,
        sendMessage,
        resumeInteraction,
        cancelActive,
        clearPaused,
        restorePaused,
      }}
    >
      {children}
    </ChatStreamContext.Provider>
  );
}

export function useChatStream() {
  const ctx = useContext(ChatStreamContext);
  if (!ctx) throw new Error("ChatStreamProvider required");
  return ctx;
}
