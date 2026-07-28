import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AgentEvent,
  CustomModelEntry,
  PausedPayload,
  SessionGoal,
  cancelChat,
  createDraftSession,
  getSessionDetail,
  getSessionGoal,
  getSettings,
  patchSettings,
  streamChat,
  streamResume,
} from "../api/client";
import { useChatContext } from "../context/ChatContext";
import { usePreview } from "../context/PreviewContext";
import { ApprovalModal, ChatMessageList, type ChatItem } from "../components/ChatStream";
import { ChatInputBar } from "../components/ChatInputBar";
import { GoalBar } from "../components/GoalBar";
import { PreviewPanel } from "../components/PreviewPanel";
import { OrionPlanetHero } from "../components/OrionLogo";
import {
  DEFAULT_ACTIVITY_LABEL,
  IDLE_FALLBACK_LABEL,
  STARTUP_ACTIVITY_LABEL,
  deriveLiveActivity,
  mergeAgentEventIntoMessages,
} from "../lib/chatActivity";

const CHIPS = [
  "帮我整理项目 README",
  "导出记忆备份并说明步骤",
  "检查调度任务状态",
  "列出可用技能并推荐一个",
];

let itemCounter = 0;
function nextItemId(prefix: string): string {
  itemCounter += 1;
  return `${prefix}-${itemCounter}-${Date.now()}`;
}

function sessionDetailToChatItems(detail: {
  turns: Array<{ role: string; content: string; events?: AgentEvent[] }>;
  pending?: PausedPayload | null;
}): ChatItem[] {
  const items: ChatItem[] = [];
  let at = Date.now() - (detail.turns.length + 1) * 1000;
  for (const turn of detail.turns) {
    at += 1000;
    if (turn.role === "user") {
      items.push({
        kind: "user",
        id: nextItemId("user"),
        content: String(turn.content || ""),
        at,
      });
      continue;
    }
    for (const ev of turn.events || []) {
      items.push({
        kind: "agent",
        id: nextItemId("agent"),
        event: ev,
        at: (at += 1),
      });
    }
    if (turn.content) {
      const hasFinal = (turn.events || []).some((ev) => ev.type === "final");
      const hasTerminal = (turn.events || []).some((ev) =>
        ["final", "error", "step_limit", "interrupted"].includes(ev.type)
      );
      if (!hasFinal && !hasTerminal) {
        // Backend strips final from events but keeps answer in turn.content.
        items.push({
          kind: "agent",
          id: nextItemId("agent"),
          event: {
            type: "final",
            content: String(turn.content),
            metadata: { via: "session_detail" },
          },
          at: (at += 1),
        });
      }
    }
  }
  return items;
}

function pendingToPaused(pending: unknown): PausedPayload | null {
  if (!pending || typeof pending !== "object") return null;
  const p = pending as Record<string, unknown>;
  const kind = p.kind;
  if (kind !== "approval" && kind !== "ask_user") return null;
  return {
    type: "paused",
    kind,
    tool: typeof p.tool === "string" ? p.tool : undefined,
    arguments:
      p.arguments && typeof p.arguments === "object"
        ? (p.arguments as Record<string, unknown>)
        : undefined,
    question: typeof p.question === "string" ? p.question : undefined,
    warning: typeof p.warning === "string" ? p.warning : p.warning === null ? null : undefined,
  };
}

export function ChatPage() {
  const {
    sessionId,
    setSessionId,
    model,
    setModel,
    chatMode,
    setChatMode,
    planMode,
    setPlanMode,
    messages,
    setMessages,
    setMessagesForSession,
    migratePendingMessages,
    clearSessionMessages,
    bumpSessions,
  } = useChatContext();
  const { target, handleAgentEvent, setPolling, close: closePreview } = usePreview();
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [paused, setPaused] = useState<PausedPayload | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [customModelEntries, setCustomModelEntries] = useState<CustomModelEntry[]>([]);
  const [workspace, setWorkspace] = useState("");
  const [recentWorkspaces, setRecentWorkspaces] = useState<string[]>([]);
  const [attachMsg, setAttachMsg] = useState("");
  const [sessionGoal, setSessionGoal] = useState<SessionGoal | null>(null);
  const [goalStatus, setGoalStatus] = useState("");
  const activeSessionIdRef = useRef<string | null>(sessionId);
  const streamingSessionIdRef = useRef<string | null>(null);
  const prevSessionIdRef = useRef<string | null>(null);
  const streamAbortRef = useRef<AbortController | null>(null);
  const lastEventAtRef = useRef(0);
  const [idleFallback, setIdleFallback] = useState(false);

  useEffect(() => {
    const prev = prevSessionIdRef.current;
    prevSessionIdRef.current = sessionId;
    // View session only — do not retarget an in-flight stream.
    if (!streamingSessionIdRef.current) {
      activeSessionIdRef.current = sessionId;
    }
    setSessionGoal(null);
    setGoalStatus("");

    if (sessionId === null) {
      if (prev !== null) {
        clearSessionMessages(null);
      }
      setPaused(null);
      closePreview();
      // Leaving to new task while streaming: abort so events don't write wrong bucket.
      if (streamingSessionIdRef.current && busy) {
        const streamSid = streamingSessionIdRef.current;
        streamAbortRef.current?.abort();
        void cancelChat(streamSid).catch(() => {});
      }
      return;
    }

    const sessionChanged = prev !== null && prev !== sessionId;
    if (sessionChanged) {
      setPaused(null);
      if (streamingSessionIdRef.current && streamingSessionIdRef.current !== sessionId && busy) {
        const streamSid = streamingSessionIdRef.current;
        streamAbortRef.current?.abort();
        void cancelChat(streamSid).catch(() => {});
      }
    }

    if (busy && streamingSessionIdRef.current === sessionId) return;
    if (busy && streamingSessionIdRef.current && streamingSessionIdRef.current !== sessionId) {
      // Viewing another session while one streams — still load detail for the view.
    } else if (!sessionChanged && messages.length > 0) {
      return;
    }

    let cancelled = false;
    getSessionDetail(sessionId)
      .then((detail) => {
        if (cancelled) return;
        if (activeSessionIdRef.current !== sessionId && streamingSessionIdRef.current !== sessionId) {
          // View may have changed; only apply if still viewing this session.
          if (prevSessionIdRef.current !== sessionId) return;
        }
        setMessages((current) => {
          if (!sessionChanged && current.length > 0) return current;
          const loaded = sessionDetailToChatItems(detail);
          return loaded.length > 0 ? loaded : current;
        });
        const restored = pendingToPaused(
          (detail as { pending?: unknown }).pending ?? null
        );
        setPaused(restored);
      })
      .catch(() => {
        if (!cancelled && sessionChanged) {
          setMessages([]);
          setPaused(null);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [sessionId, busy, clearSessionMessages, closePreview, setMessages]);

  const reloadSettings = () =>
    getSettings().then((s) => {
      setModels((s.models as string[]) || []);
      setCustomModelEntries(s.custom_models || []);
      if (!model && s.default_model) setModel(String(s.default_model));
      setWorkspace(String(s.workspace_root || ""));
      setRecentWorkspaces((s.recent_workspaces as string[]) || []);
    });

  const reloadGoal = useCallback(async () => {
    const sid = activeSessionIdRef.current || sessionId;
    if (!sid) {
      setSessionGoal(null);
      setGoalStatus("");
      return;
    }
    try {
      const data = await getSessionGoal(sid);
      if (activeSessionIdRef.current !== sid) return;
      setSessionGoal(data.goal);
      setGoalStatus(data.status_text);
    } catch {
      if (activeSessionIdRef.current !== sid) return;
      setSessionGoal(null);
      setGoalStatus("");
    }
  }, [sessionId]);

  useEffect(() => {
    reloadSettings().catch(() => {});
  }, []);

  useEffect(() => {
    void reloadGoal();
  }, [reloadGoal, sessionId]);

  useEffect(() => {
    setPolling(busy);
  }, [busy, setPolling]);

  useEffect(() => {
    if (!busy) {
      setIdleFallback(false);
      return;
    }
    lastEventAtRef.current = Date.now();
    const timer = window.setInterval(() => {
      if (Date.now() - lastEventAtRef.current >= 5000) {
        setIdleFallback(true);
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  const activityLabel = useMemo(() => {
    if (!busy) return undefined;
    if (idleFallback) return IDLE_FALLBACK_LABEL;
    const derived = deriveLiveActivity(messages, true);
    if (derived) return derived;
    const hasVisibleAgent = messages.some(
      (item) => item.kind === "agent"
    );
    return hasVisibleAgent ? DEFAULT_ACTIVITY_LABEL : STARTUP_ACTIVITY_LABEL;
  }, [busy, idleFallback, messages]);

  const workspaceLabel = workspace
    ? workspace.replace(/\\/g, "/").split("/").filter(Boolean).pop() || workspace
    : "Workspace";

  const onWorkspaceChange = async (path: string) => {
    try {
      await patchSettings({ workspace_root: path });
      await reloadSettings();
      setAttachMsg("Workspace 已切换，建议新建任务");
    } catch (e) {
      setAttachMsg(String(e));
    }
  };

  const ensureSession = async (): Promise<string> => {
    if (sessionId) return sessionId;
    const row = await createDraftSession("新建任务");
    setSessionId(row.session_id);
    activeSessionIdRef.current = row.session_id;
    return row.session_id;
  };

  const appendAgentEvent = useCallback(
    (ev: AgentEvent) => {
      const targetSessionId =
        streamingSessionIdRef.current ?? activeSessionIdRef.current ?? sessionId;
      lastEventAtRef.current = Date.now();
      setIdleFallback(false);
      setMessagesForSession(targetSessionId, (prev) => mergeAgentEventIntoMessages(prev, ev));
      handleAgentEvent(ev);
      if (ev.type === "plan") {
        setPlanMode(true);
      }
      if (ev.type === "final") {
        setPlanMode(false);
      }
      if (ev.type === "goal_status" || ev.type === "goal_resume") {
        void reloadGoal();
      }
    },
    [handleAgentEvent, reloadGoal, sessionId, setMessagesForSession, setPlanMode]
  );

  const consumeStream = async (
    gen: AsyncGenerator<{ event: string; data: unknown }>,
    abort: AbortController,
    reloadGoalAfterSession = false
  ) => {
    const recoverAfterDrop = async (sid: string) => {
      const started = Date.now();
      let detail = await getSessionDetail(sid);
      while (detail.running && Date.now() - started < 60_000) {
        if (abort.signal.aborted) return detail;
        await new Promise((r) => setTimeout(r, 2000));
        detail = await getSessionDetail(sid);
      }
      const loaded = sessionDetailToChatItems(detail);
      setMessagesForSession(sid, () => loaded);
      const paused = pendingToPaused(detail.pending);
      if (paused) setPaused(paused);
      else setPaused(null);
      return detail;
    };

    try {
      for await (const frame of gen) {
        if (frame.event === "session") {
          const data = frame.data as { session_id?: string };
          if (data.session_id) {
            migratePendingMessages(data.session_id);
            streamingSessionIdRef.current = data.session_id;
            activeSessionIdRef.current = data.session_id;
            setSessionId(data.session_id);
            if (reloadGoalAfterSession) {
              void reloadGoal();
            }
          }
          continue;
        }
        if (frame.event === "paused") {
          setPaused(frame.data as PausedPayload);
          if (streamAbortRef.current === abort) {
            setBusy(false);
          }
          break;
        }
        if (frame.event === "done") break;
        const ev = frame.data as AgentEvent;
        if (ev?.type) {
          appendAgentEvent(ev);
        }
      }
    } catch (e) {
      const err = e as Error;
      if (err.name !== "AbortError") {
        const sid = streamingSessionIdRef.current || activeSessionIdRef.current || sessionId;
        if (sid) {
          try {
            await recoverAfterDrop(sid);
          } catch {
            appendAgentEvent({ type: "error", content: String(err) });
          }
        } else {
          appendAgentEvent({ type: "error", content: String(err) });
        }
      }
    } finally {
      if (streamAbortRef.current === abort) {
        streamAbortRef.current = null;
        streamingSessionIdRef.current = null;
        setBusy(false);
        bumpSessions();
      }
    }
  };

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    const useGoalMode = chatMode === "goal";
    setInput("");
    setPaused(null);
    setAttachMsg("");
    lastEventAtRef.current = Date.now();
    setIdleFallback(false);

    let streamSessionId = sessionId;
    try {
      if (!streamSessionId) {
        streamSessionId = await ensureSession();
      }
    } catch (e) {
      setAttachMsg(String(e));
      return;
    }

    setBusy(true);
    streamingSessionIdRef.current = streamSessionId;
    activeSessionIdRef.current = streamSessionId;

    setMessagesForSession(streamSessionId, (prev) => [
      ...prev,
      { kind: "user", id: nextItemId("user"), content: text, at: Date.now() },
    ]);
    streamAbortRef.current?.abort();
    const abort = new AbortController();
    streamAbortRef.current = abort;
    try {
      await consumeStream(
        streamChat(
          {
            message: text,
            session_id: streamSessionId,
            model: model || null,
            prompt_profile: "default",
            goal_mode: useGoalMode,
            plan_mode: planMode,
          },
          abort.signal
        ),
        abort,
        useGoalMode
      );
      await reloadGoal();
    } catch (e) {
      appendAgentEvent({ type: "error", content: String(e) });
      if (streamAbortRef.current === abort) {
        setBusy(false);
        streamAbortRef.current = null;
        streamingSessionIdRef.current = null;
      }
    }
  };

  const resume = async (body: { approved?: boolean; answer?: string }) => {
    const sid = streamingSessionIdRef.current || activeSessionIdRef.current || sessionId;
    if (!sid) return;
    setBusy(true);
    setPaused(null);
    streamingSessionIdRef.current = sid;
    activeSessionIdRef.current = sid;
    streamAbortRef.current?.abort();
    const abort = new AbortController();
    streamAbortRef.current = abort;
    try {
      await consumeStream(
        streamResume(
          {
            session_id: sid,
            approved: body.approved,
            answer: body.answer,
          },
          abort.signal
        ),
        abort
      );
      await reloadGoal();
    } catch (e) {
      appendAgentEvent({ type: "error", content: String(e) });
      if (streamAbortRef.current === abort) {
        setBusy(false);
        streamAbortRef.current = null;
        streamingSessionIdRef.current = null;
      }
    }
  };

  const onCancel = async () => {
    const sid = streamingSessionIdRef.current || activeSessionIdRef.current || sessionId;
    if (!sid || !busy) return;
    streamAbortRef.current?.abort();
    try {
      await cancelChat(sid);
    } catch (e) {
      appendAgentEvent({ type: "error", content: String(e) });
    }
  };

  const empty = !messages.length && !busy;
  const previewOpen = target !== null;
  const goalForSession =
    sessionGoal && sessionId && sessionGoal.session_id === sessionId ? sessionGoal : null;
  const showGoalBar = Boolean(chatMode === "goal" || goalForSession || (busy && sessionId));

  return (
    <div className="flex flex-1 min-h-0 h-full overflow-hidden">
      <div className="flex flex-col flex-1 min-w-0 min-h-0 overflow-hidden">
        {showGoalBar && (
          <GoalBar
            goal={goalForSession}
            statusText={goalStatus}
            sessionId={sessionId}
            onUpdate={() => void reloadGoal()}
            busy={busy}
            goalMode={chatMode === "goal"}
          />
        )}

        <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
          {empty ? (
            <div className="flex-1 flex flex-col items-center justify-center px-8 overflow-y-auto min-h-0">
              <OrionPlanetHero className="mb-6 opacity-90" />
              <h1 className="text-2xl font-semibold mb-2">连接一切，无所不能</h1>
              <p className="text-muted text-sm mb-8">Orion Agent 桌面助手</p>

              <div className="flex flex-wrap gap-2 justify-center max-w-2xl mb-8">
                {CHIPS.map((c) => (
                  <button
                    key={c}
                    onClick={() => setInput(c)}
                    className="px-3 py-1.5 text-sm rounded-full border border-border bg-white hover:bg-gray-50"
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <ChatMessageList items={messages} streamBusy={busy} activityLabel={activityLabel} />
          )}
        </div>

        {attachMsg && (
          <div className="px-4 py-1 text-xs text-muted text-center shrink-0">{attachMsg}</div>
        )}

        <ChatInputBar
          value={input}
          onChange={setInput}
          onSend={() => void send()}
          onCancel={() => void onCancel()}
          busy={busy}
          activityLabel={activityLabel}
          model={model}
          models={models}
          customModelEntries={customModelEntries}
          onModelChange={setModel}
          chatMode={chatMode}
          onChatModeChange={setChatMode}
          planMode={planMode}
          onPlanModeChange={setPlanMode}
          workspace={workspace}
          workspaceLabel={workspaceLabel}
          recentWorkspaces={recentWorkspaces}
          onWorkspaceChange={(path) => void onWorkspaceChange(path)}
          sessionId={sessionId}
          onSessionNeeded={ensureSession}
          onAttach={(count) => setAttachMsg(`已附加 ${count} 个文件`)}
          compact={previewOpen}
        />
      </div>

      {previewOpen && <PreviewPanel />}

      {paused && (
        <ApprovalModal
          paused={paused}
          onApprove={(ok) => void resume({ approved: ok })}
          onDeny={() => void resume({ approved: false })}
          onAnswer={(answer) => void resume({ answer })}
        />
      )}
    </div>
  );
}
