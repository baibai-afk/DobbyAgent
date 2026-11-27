import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useReducer,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  AgentEvent,
  ClientContextPayload,
  PausedPayload,
  cancelChat,
  getSessionDetail,
  streamChat,
  streamResume,
  syncSession,
} from "../api/client";
import { mergeAgentEventIntoMessages, nextStreamItemId } from "../lib/chatActivity";
import { maybeReloadGoal } from "../lib/chatStreamGoal";
import { pendingToPaused, sessionDetailToChatItems } from "../lib/sessionDetail";
import {
  deriveStreamFlags,
  initialStreamState,
  streamReducer,
} from "../lib/streamState";
import { useChatContext } from "./ChatContext";
import { useI18n } from "./LocaleContext";
import { usePreview } from "./PreviewContext";
import { useTerminal } from "./TerminalContext";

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

type PausedState = { sessionId: string; payload: PausedPayload };

type ChatStreamContextValue = {
  busy: boolean;
  canCancel: boolean;
  canSend: boolean;
  stopDisabled: boolean;
  paused: PausedPayload | null;
  pausedSessionId: string | null;
  cancelNotice: string | null;
  sendMessage: (opts: SendOptions) => Promise<void>;
  resumeInteraction: (body: {
    approved?: boolean;
    answer?: string;
    trustTool?: boolean;
    trustAllCommands?: boolean;
    extraSteps?: number;
    sessionId?: string | null;
    reloadGoal?: () => Promise<void>;
  }) => Promise<void>;
  cancelActive: (sessionId?: string | null) => Promise<void>;
  clearPaused: () => void;
  clearPausedForSession: (sessionId: string) => void;
  restorePaused: (payload: PausedPayload | null) => void;
  dismissCancelNotice: () => void;
};

const CANCEL_WAIT_MS = 15_000;
const DELTA_BATCH_MS = 50;
const RECOVER_MAX_MS = 120_000;

function isDeltaEvent(ev: AgentEvent): boolean {
  return ev.type === "thought_delta" || ev.type === "tool_output";
}

function mergeEventBatch(prev: import("../lib/chatTypes").ChatItem[], events: AgentEvent[]) {
  let next = prev;
  for (const ev of events) {
    next = mergeAgentEventIntoMessages(next, ev);
  }
  return next;
}

const ChatStreamContext = createContext<ChatStreamContextValue | null>(null);

export function ChatStreamProvider({ children }: { children: ReactNode }) {
  const {
    sessionId,
    setSessionId,
    setMessagesForSession,
    migratePendingMessages,
    bumpSessions,
  } = useChatContext();
  const { locale, t } = useI18n();
  const { handleAgentEvent, bumpWorkspaceList } = usePreview();
  const { appendAgentEvent: appendTerminalEvent } = useTerminal();

  const [streamState, dispatchStream] = useReducer(streamReducer, undefined, initialStreamState);
  const streamFlags = deriveStreamFlags(streamState);
  const [pausedState, setPausedState] = useState<PausedState | null>(null);
  const [cancelNotice, setCancelNotice] = useState<string | null>(null);
  const streamingSessionIdRef = useRef<string | null>(null);
  const sessionIdRef = useRef(sessionId);
  const streamAbortRef = useRef<AbortController | null>(null);
  const pollAbortRef = useRef<AbortController | null>(null);
  const pollingRef = useRef(false);
  const cancelInFlightRef = useRef(false);
  const mountedRef = useRef(true);
  const pendingDeltaRef = useRef<Map<string, AgentEvent[]>>(new Map());
  const deltaFlushTimerRef = useRef<number | null>(null);
  const syncEventCountRef = useRef<Map<string, number>>(new Map());

  useEffect(() => {
    sessionIdRef.current = sessionId;
  }, [sessionId]);

  const applyPausedForSession = useCallback(
    (sid: string, payload: PausedPayload | null) => {
      if (!payload) {
        setPausedState((prev) => (prev?.sessionId === sid ? null : prev));
        return;
      }
      dispatchStream({ type: "PAUSE" });
      setPausedState({ sessionId: sid, payload });
    },
    []
  );

  const clearPaused = useCallback(() => setPausedState(null), []);

  const clearPausedForSession = useCallback((sid: string) => {
    setPausedState((prev) => (prev?.sessionId === sid ? null : prev));
  }, []);

  const pausedSessionId = pausedState?.sessionId ?? null;
  const paused =
    pausedState && pausedState.sessionId === sessionId ? pausedState.payload : null;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      pollAbortRef.current?.abort();
    };
  }, []);

  const detachStream = useCallback(() => {
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    pollAbortRef.current?.abort();
    pollAbortRef.current = null;
    pollingRef.current = false;
    streamingSessionIdRef.current = null;
    if (mountedRef.current) {
      dispatchStream({ type: "STREAM_END" });
      setPausedState(null);
    }
  }, []);

  useEffect(() => {
    const streaming = streamingSessionIdRef.current;
    if (!streaming || streaming === sessionId) return;
    detachStream();
  }, [detachStream, sessionId]);

  const applySyncPending = useCallback(
    (sid: string, reloadGoal?: () => Promise<void>) => {
      const batch = pendingDeltaRef.current.get(sid);
      if (!batch?.length) return;
      pendingDeltaRef.current.set(sid, []);
      setMessagesForSession(sid, (prev) => mergeEventBatch(prev, batch));
      const viewing = sid === sessionIdRef.current || sid === streamingSessionIdRef.current;
      if (!viewing) return;
      for (const ev of batch) {
        handleAgentEvent(ev, sid);
        maybeReloadGoal(ev, reloadGoal);
      }
    },
    [handleAgentEvent, setMessagesForSession]
  );

  const flushAllPendingDeltas = useCallback(
    (reloadGoal?: () => Promise<void>) => {
      if (deltaFlushTimerRef.current !== null) {
        window.clearTimeout(deltaFlushTimerRef.current);
        deltaFlushTimerRef.current = null;
      }
      for (const sid of pendingDeltaRef.current.keys()) {
        applySyncPending(sid, reloadGoal);
      }
    },
    [applySyncPending]
  );

  const scheduleDeltaFlush = useCallback(
    (reloadGoal?: () => Promise<void>) => {
      if (deltaFlushTimerRef.current !== null) return;
      deltaFlushTimerRef.current = window.setTimeout(() => {
        deltaFlushTimerRef.current = null;
        flushAllPendingDeltas(reloadGoal);
      }, DELTA_BATCH_MS);
    },
    [flushAllPendingDeltas]
  );

  const appendAgentEvent = useCallback(
    (
      ev: AgentEvent,
      targetSessionId?: string | null,
      reloadGoal?: () => Promise<void>
    ) => {
      const sid = targetSessionId ?? streamingSessionIdRef.current ?? sessionId;
      if (!sid) return;
      appendTerminalEvent(ev);
      syncEventCountRef.current.set(sid, (syncEventCountRef.current.get(sid) ?? 0) + 1);

      if (isDeltaEvent(ev)) {
        const queue = pendingDeltaRef.current.get(sid) ?? [];
        queue.push(ev);
        pendingDeltaRef.current.set(sid, queue);
        scheduleDeltaFlush(reloadGoal);
        return;
      }

      flushAllPendingDeltas(reloadGoal);
      setMessagesForSession(sid, (prev) => mergeAgentEventIntoMessages(prev, ev));
      const viewing =
        sid === sessionIdRef.current || sid === streamingSessionIdRef.current;
      if (!viewing) return;
      handleAgentEvent(ev, sid);
      maybeReloadGoal(ev, reloadGoal);
    },
    [
      appendTerminalEvent,
      flushAllPendingDeltas,
      handleAgentEvent,
      scheduleDeltaFlush,
      sessionId,
      setMessagesForSession,
    ]
  );

  const applySyncPayload = useCallback(
    (sid: string, payload: Awaited<ReturnType<typeof syncSession>>) => {
      syncEventCountRef.current.set(sid, payload.event_count);
      if (payload.events.length > 0) {
        setMessagesForSession(sid, (prev) => {
          if (prev.length === 0) return prev;
          return mergeEventBatch(prev, payload.events);
        });
        const viewing = sid === sessionIdRef.current || sid === streamingSessionIdRef.current;
        if (viewing) {
          for (const ev of payload.events) {
            handleAgentEvent(ev, sid);
          }
        }
      }
      setPausedState((prev) => {
        if (sid !== sessionIdRef.current) {
          return prev?.sessionId === sid ? null : prev;
        }
        const pending = pendingToPaused(payload.pending);
        if (pending) {
          dispatchStream({ type: "PAUSE" });
          return { sessionId: sid, payload: pending };
        }
        return null;
      });
      if (payload.running) {
        dispatchStream({ type: "REMOTE_RUNNING" });
      } else {
        dispatchStream({ type: "REMOTE_IDLE" });
      }
    },
    [handleAgentEvent, setMessagesForSession]
  );

  const recoverAfterDrop = useCallback(
    async (sid: string, abort?: AbortController) => {
      flushAllPendingDeltas();
      const started = Date.now();
      let backoff = 2000;
      let after = syncEventCountRef.current.get(sid) ?? 0;
      let lastPayload: Awaited<ReturnType<typeof syncSession>> | null = null;

      const initial = await getSessionDetail(sid).catch(() => null);
      if (initial && after === 0) {
        after = initial.meta?.event_count ?? initial.events?.length ?? 0;
        syncEventCountRef.current.set(sid, after);
        if (mountedRef.current) {
          setMessagesForSession(sid, (prev) => {
            if (prev.length > 0) return prev;
            return sessionDetailToChatItems(initial);
          });
        }
      }

      while (Date.now() - started < RECOVER_MAX_MS) {
        if (abort?.signal.aborted || pollAbortRef.current?.signal.aborted) {
          return lastPayload ?? initial;
        }
        const payload = await syncSession(sid, after);
        lastPayload = payload;
        after = payload.event_count;
        if (mountedRef.current) {
          applySyncPayload(sid, payload);
        }
        if (!payload.running) break;
        await new Promise((r) => setTimeout(r, backoff));
        backoff = Math.min(backoff * 2, 30_000);
      }
      return lastPayload ?? initial;
    },
    [applySyncPayload, flushAllPendingDeltas, setMessagesForSession]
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
      setPausedState((prev) => {
        if (sid !== sessionIdRef.current) {
          return prev?.sessionId === sid ? null : prev;
        }
        const pending = pendingToPaused(detail.pending);
        if (pending) {
          dispatchStream({ type: "PAUSE" });
          return { sessionId: sid, payload: pending };
        }
        return null;
      });
      if (detail.running) {
        dispatchStream({ type: "REMOTE_RUNNING" });
      } else {
        dispatchStream({ type: "REMOTE_IDLE" });
      }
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
        dispatchStream({ type: "REMOTE_POLL_START" });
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
          dispatchStream({ type: "REMOTE_POLL_END" });
          bumpSessions();
          bumpWorkspaceList();
        }
      }
    },
    [bumpSessions, bumpWorkspaceList, recoverAfterDrop]
  );

  useEffect(() => {
    if (!sessionId || streamFlags.busy || streamAbortRef.current || pollingRef.current) return;
    let cancelled = false;
    getSessionDetail(sessionId)
      .then((detail) => {
        if (cancelled) return;
        if (detail.running) {
          dispatchStream({ type: "REMOTE_RUNNING" });
          if (!streamFlags.busy && !streamAbortRef.current && !pollingRef.current) {
            void pollRunningSession(sessionId);
          }
        } else {
          dispatchStream({ type: "REMOTE_IDLE" });
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [sessionId, streamFlags.busy, pollRunningSession]);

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
              applyPausedForSession(sid, frame.data as PausedPayload);
              dispatchStream({ type: "PAUSE" });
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
          bumpSessions();
          void getSessionDetail(sid)
            .then((detail) => {
              if (cancelInFlightRef.current || !mountedRef.current) return;
              if (detail.running) {
                dispatchStream({ type: "STREAM_END", remoteStillRunning: true });
                void pollRunningSession(sid);
              } else {
                dispatchStream({ type: "STREAM_END" });
                bumpWorkspaceList();
              }
            })
            .catch(() => {
              if (mountedRef.current) {
                dispatchStream({ type: "STREAM_END" });
                bumpWorkspaceList();
              }
            });
        }
      }
    },
    [
      appendAgentEvent,
      applyPausedForSession,
      bumpSessions,
      bumpWorkspaceList,
      migratePendingMessages,
      pollRunningSession,
      recoverAfterDrop,
      setSessionId,
    ]
  );

  const sendMessage = useCallback(
    async (opts: SendOptions) => {
      opts.onBeforeSend?.();

      let streamSessionId = opts.sessionId;
      if (streamFlags.busy) {
        streamAbortRef.current?.abort();
        if (streamSessionId) {
          try {
            await cancelChat(streamSessionId);
          } catch {
            /* backend cancel-replace also handles in-flight runs */
          }
        }
      }
      try {
        if (!streamSessionId) {
          streamSessionId = await opts.ensureSession();
        }
      } catch (e) {
        appendAgentEvent({ type: "error", content: String(e) }, streamSessionId);
        return;
      }

      dispatchStream({ type: "START" });
      setPausedState(null);
      setCancelNotice(null);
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

      let clientContext: ClientContextPayload | null | undefined;
      try {
        clientContext = (await window.orionDesktop?.getForegroundWindowContext?.()) ?? null;
      } catch {
        clientContext = null;
      }

      await consumeStream(
        streamChat(
          {
            message: opts.message,
            session_id: streamSessionId,
            model: opts.model || null,
            prompt_profile: "default",
            goal_mode: opts.goalMode,
            plan_mode: opts.planMode,
            client_context: clientContext ?? undefined,
            locale,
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
    [appendAgentEvent, consumeStream, locale, setMessagesForSession, streamFlags.busy]
  );

  const resumeInteraction = useCallback(
    async (body: {
      approved?: boolean;
      answer?: string;
      trustTool?: boolean;
    trustAllCommands?: boolean;
      extraSteps?: number;
      sessionId?: string | null;
      reloadGoal?: () => Promise<void>;
    }) => {
      const sid = body.sessionId ?? streamingSessionIdRef.current ?? sessionId;
      if (!sid) return;
      dispatchStream({ type: "START" });
      setPausedState(null);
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
            trust_all_commands: body.trustAllCommands,
            extra_steps: body.extraSteps,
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
      dispatchStream({ type: "CANCEL_START" });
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
        setPausedState((prev) => (prev?.sessionId === sid ? null : prev));
        dispatchStream({ type: "CANCEL_DONE" });
        setCancelNotice(t("chat.cancelNotice"));
        bumpSessions();
        cancelInFlightRef.current = false;
      }
    },
    [appendAgentEvent, bumpSessions, sessionId, syncSessionAfterCancel, t]
  );

  const dismissCancelNotice = useCallback(() => setCancelNotice(null), []);

  const restorePaused = useCallback((payload: PausedPayload | null) => {
    const sid = sessionIdRef.current;
    if (!sid || !payload) {
      setPausedState(null);
      return;
    }
    dispatchStream({ type: "PAUSE" });
    setPausedState({ sessionId: sid, payload });
  }, []);

  const canCancel = streamFlags.canCancel;

  return (
    <ChatStreamContext.Provider
      value={{
        busy: streamFlags.busy,
        canCancel,
        canSend: streamFlags.canSend,
        stopDisabled: streamFlags.stopDisabled,
        paused,
        pausedSessionId,
        cancelNotice,
        sendMessage,
        resumeInteraction,
        cancelActive,
        clearPaused,
        clearPausedForSession,
        restorePaused,
        dismissCancelNotice,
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
