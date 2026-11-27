import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { X } from "lucide-react";
import {
  CustomModelEntry,
  SessionGoal,
  createDraftSession,
  detachSessionAttachment,
  getSessionDetail,
  getSessionGoal,
  getSettings,
  listSessions,
  patchSettings,
  type SessionAttachment,
} from "../api/client";
import { AttachmentChips } from "../components/AttachmentChips";
import { useChatContext } from "../context/ChatContext";
import { useChatStream } from "../context/ChatStreamContext";
import { useI18n } from "../context/LocaleContext";
import { usePreview } from "../context/PreviewContext";
import { ApprovalCard, ChatMessageList } from "../components/ChatStream";
import { ChatInputBar } from "../components/ChatInputBar";
import { ChatSessionBar } from "../components/ChatSessionBar";
import { GoalBar } from "../components/GoalBar";
import { WorkspaceFilePanel } from "../components/WorkspaceFilePanel";
import { PreviewPanel } from "../components/PreviewPanel";
import { OrionPlanetHero } from "../components/OrionLogo";
import { ChatColumn, StatusBanner } from "../components/ui";
import { useTransientMessage } from "../lib/useTransientMessage";
import { displaySessionTitle } from "../lib/sessionTitle";
import {
  DEFAULT_ACTIVITY_LABEL,
  STARTUP_ACTIVITY_LABEL,
  deriveLiveActivity,
} from "../lib/chatActivity";
import { mergeSessionChatItems, pendingToPaused, sessionDetailToChatItems } from "../lib/sessionDetail";
import { deriveUsageStats } from "../lib/usageStats";

const CHIP_KEYS = ["readme", "memoryBackup", "schedule", "skills"] as const;

export function ChatPage() {
  const { sessionId, setSessionId, model, setModel, chatMode, setChatMode, planMode, setPlanMode, messages, setMessages, clearSessionMessages, bumpSessions, sessionsEpoch } =
    useChatContext();
  const { busy, canCancel, paused, pausedSessionId, sendMessage, resumeInteraction, cancelActive, clearPaused, restorePaused } =
    useChatStream();
  const { t } = useI18n();
  const { target, close: closePreview } = usePreview();
  const [input, setInput] = useState("");
  const [queue, setQueue] = useState<Array<{ id: string; text: string }>>([]);
  const [models, setModels] = useState<string[]>([]);
  const [customModelEntries, setCustomModelEntries] = useState<CustomModelEntry[]>([]);
  const [workspace, setWorkspace] = useState("");
  const [recentWorkspaces, setRecentWorkspaces] = useState<string[]>([]);
  const [sessionTitle, setSessionTitle] = useState(() => t("session.newTask"));
  const { message: attachBanner, tone: attachTone, setMessage: setAttachMsg } = useTransientMessage();
  const [attachments, setAttachments] = useState<SessionAttachment[]>([]);
  const [sessionGoal, setSessionGoal] = useState<SessionGoal | null>(null);
  const [goalStatus, setGoalStatus] = useState("");
  const prevSessionIdRef = useRef<string | null>(null);
  const lastEventAtRef = useRef(0);
  const [activityPulse, setActivityPulse] = useState(0);

  useEffect(() => {
    const prev = prevSessionIdRef.current;
    prevSessionIdRef.current = sessionId;
    setSessionGoal(null);
    setGoalStatus("");

    if (sessionId === null) {
      if (prev !== null) clearSessionMessages(null);
      setAttachments([]);
      setSessionTitle(t("session.newTask"));
      closePreview();
      return;
    }

    const sessionChanged = prev !== null && prev !== sessionId;
    if (sessionChanged) clearPaused();

    let cancelled = false;
    getSessionDetail(sessionId)
      .then((detail) => {
        if (cancelled) return;
        const loaded = sessionDetailToChatItems(detail);
        setMessages((prev) => mergeSessionChatItems(prev, loaded));
        setAttachments(detail.attachments || []);
        setSessionTitle(displaySessionTitle(detail.title));
        if (!detail.running) {
          restorePaused(pendingToPaused(detail.pending));
        }
      })
      .catch(() => {
        if (!cancelled && sessionChanged) setMessages([]);
      });

    return () => {
      cancelled = true;
    };
  }, [sessionId, clearPaused, clearSessionMessages, closePreview, restorePaused, setMessages]);

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    listSessions(100, 0)
      .then((rows) => {
        if (cancelled) return;
        const row = rows.find((r) => r.id === sessionId);
        if (row?.title) setSessionTitle(displaySessionTitle(row.title));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [sessionId, sessionsEpoch]);

  const reloadSettings = () =>
    getSettings().then((s) => {
      setModels((s.models as string[]) || []);
      setCustomModelEntries(s.custom_models || []);
      if (!model && s.default_model) setModel(String(s.default_model));
      setWorkspace(String(s.workspace_root || ""));
      setRecentWorkspaces((s.recent_workspaces as string[]) || []);
    });

  const reloadGoal = useCallback(async () => {
    if (!sessionId) {
      setSessionGoal(null);
      setGoalStatus("");
      return;
    }
    try {
      const data = await getSessionGoal(sessionId);
      setSessionGoal(data.goal);
      setGoalStatus(data.status_text);
    } catch {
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
    if (!busy) return;
    lastEventAtRef.current = Date.now();
  }, [busy, messages]);

  useEffect(() => {
    if (!busy) {
      setActivityPulse(0);
      return;
    }
    lastEventAtRef.current = Date.now();
    const timer = window.setInterval(() => {
      setActivityPulse((tick) => tick + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  const activityLabel = useMemo(() => {
    if (!busy) return undefined;
    void activityPulse;
    const idleFallback = Date.now() - lastEventAtRef.current >= 4000;
    const derived = deriveLiveActivity(messages, true, undefined, Date.now(), {
      planMode,
      awaitingApproval: Boolean(paused),
    });
    if (derived) return derived;
    const hasVisibleAgent = messages.some((item) => item.kind === "agent");
    return hasVisibleAgent ? DEFAULT_ACTIVITY_LABEL : STARTUP_ACTIVITY_LABEL;
  }, [activityPulse, busy, messages, planMode, paused]);

  const usageStats = useMemo(() => deriveUsageStats(messages), [messages]);

  const workspaceLabel = workspace
    ? workspace.replace(/\\/g, "/").split("/").filter(Boolean).pop() || workspace
    : t("chat.workspace");

  const displayModel =
    customModelEntries.find((e) => e.model === model)?.label?.trim() || model || t("session.noModel");

  const onWorkspaceChange = async (path: string) => {
    try {
      await patchSettings({ workspace_root: path });
      await reloadSettings();
      setAttachMsg(t("chat.attach.workspaceChanged"), "success");
    } catch (e) {
      setAttachMsg(String(e), "error");
    }
  };

  const ensureSession = async (): Promise<string> => {
    if (sessionId) return sessionId;
    const row = await createDraftSession(t("session.newTask"));
    setSessionId(row.session_id);
    return row.session_id;
  };

  const send = async () => {
    const text = input.trim();
    if (!text) return;
    if (busy) {
      // Queue it: it will be sent automatically once the current task finishes.
      setInput("");
      setQueue((prev) => [
        ...prev,
        { id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, text },
      ]);
      return;
    }
    setInput("");
    await dispatchSendRef.current(text);
  };

  const dispatchSend = async (text: string) => {
    const useGoalMode = chatMode === "goal";
    setAttachMsg("", "neutral");
    lastEventAtRef.current = Date.now();
    await sendMessage({
      message: text,
      sessionId,
      model,
      goalMode: useGoalMode,
      planMode,
      ensureSession,
      onBeforeSend: clearPaused,
      reloadGoal,
    });
  };
  const dispatchSendRef = useRef(dispatchSend);
  useEffect(() => {
    dispatchSendRef.current = dispatchSend;
  });

  // Auto-send the next queued message when the current run settles.
  const prevBusyRef = useRef(busy);
  useEffect(() => {
    const wasBusy = prevBusyRef.current;
    prevBusyRef.current = busy;
    if (!wasBusy || busy || paused || !queue.length) return;
    const [next, ...rest] = queue;
    setQueue(rest);
    void dispatchSendRef.current(next.text);
  }, [busy, paused, queue]);

  const onDetachAttachment = async (path: string) => {
    if (!sessionId) return;
    try {
      const result = await detachSessionAttachment(sessionId, path);
      setAttachments(result.attachments || []);
      setAttachMsg(t("chat.attach.removed"), "success");
    } catch (e) {
      setAttachMsg(String(e), "error");
    }
  };

  const empty = !messages.length && !busy;
  const previewOpen = target !== null;
  const goalForSession =
    sessionGoal && sessionId && sessionGoal.session_id === sessionId ? sessionGoal : null;
  const showGoalBar = Boolean(chatMode === "goal" || goalForSession);

  return (
    <div className="flex flex-1 min-h-0 h-full min-w-0 gap-2">
      <WorkspaceFilePanel
        workspace={workspace}
        sessionId={sessionId}
        busy={busy}
        onSessionNeeded={ensureSession}
          onAttached={({ count }) => {
            setAttachMsg(t("chat.attach.added", { count }), "success");
            if (sessionId) {
              void getSessionDetail(sessionId).then((d) => setAttachments(d.attachments || []));
            }
          }}
      />

      <div className="chat-panel flex flex-col flex-1 min-w-0 min-h-0 overflow-hidden">
        <ChatSessionBar
          title={sessionTitle}
          sessionId={sessionId}
          workspaceLabel={workspaceLabel}
          modelLabel={displayModel}
          busy={busy}
          onTitleSaved={(t) => {
            setSessionTitle(displaySessionTitle(t));
            bumpSessions();
          }}
        />

        {showGoalBar && (
          <GoalBar
            goal={goalForSession}
            statusText={goalStatus}
            sessionId={sessionId}
            onUpdate={() => void reloadGoal()}
            busy={busy}
            goalMode={chatMode === "goal"}
            onStopAgent={() => cancelActive(sessionId)}
            canCancel={canCancel}
          />
        )}

        <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
          {empty ? (
            <div className="flex-1 flex flex-col overflow-y-auto min-h-0">
              <ChatColumn className="flex flex-col items-center justify-center flex-1 py-12 orion-item-in">
              <div className="relative mb-8">
                <div className="absolute inset-0 blur-3xl bg-accent/10 rounded-full scale-150" aria-hidden />
                <OrionPlanetHero className="relative opacity-95" />
              </div>
              <h1 className="text-2xl font-semibold mb-2 text-foreground tracking-tight">
                {t("chat.empty.title")}
              </h1>
              <p className="text-muted text-sm mb-8">{t("chat.empty.subtitle")}</p>

              <div className="grid w-full max-w-lg grid-cols-1 gap-2 sm:grid-cols-2">
                {CHIP_KEYS.map((key) => (
                  <button
                    key={key}
                    onClick={() => setInput(t(`chat.chips.${key}`))}
                    className="hero-chip"
                  >
                    {t(`chat.chips.${key}`)}
                  </button>
                ))}
              </div>
              </ChatColumn>
            </div>
          ) : (
            <ChatMessageList
              items={messages}
              streamBusy={busy}
              activityLabel={activityLabel}
              previewOpen={previewOpen}
              planMode={planMode}
            />
          )}
        </div>

        <AttachmentChips
          attachments={attachments}
          onDetach={(path) => void onDetachAttachment(path)}
          disabled={busy}
        />

        {attachBanner && (
          <ChatColumn className="py-1 shrink-0">
            <StatusBanner message={attachBanner} tone={attachTone} />
          </ChatColumn>
        )}

        {paused && (
          <div className="shrink-0 px-2">
            <div className="chat-column-shell">
              <ApprovalCard
                paused={paused}
                onApprove={(ok, opts) =>
                  void resumeInteraction({
                    approved: ok,
                    trustTool: opts?.trustTool === true,
                    trustAllCommands: opts?.trustAll === true,
                    extraSteps: opts?.extraSteps,
                    sessionId: pausedSessionId ?? sessionId,
                    reloadGoal,
                  })
                }
                onDeny={() =>
                  void resumeInteraction({
                    approved: false,
                    sessionId: pausedSessionId ?? sessionId,
                    reloadGoal,
                  })
                }
                onAnswer={(answer) =>
                  void resumeInteraction({
                    answer,
                    sessionId: pausedSessionId ?? sessionId,
                    reloadGoal,
                  })
                }
              />
            </div>
          </div>
        )}

        {queue.length > 0 && (
          <div className="shrink-0 px-2">
            <div className="chat-column-shell">
              <div className="queue-strip">
                <span className="queue-strip-label">
                  {t("chat.queuedTitle", { count: queue.length })}
                </span>
                <div className="queue-strip-items">
                  {queue.map((item, index) => (
                    <span key={item.id} className="queue-chip" title={item.text}>
                      <span className="queue-chip-index">{index + 1}</span>
                      <span className="queue-chip-text">{item.text}</span>
                      <button
                        type="button"
                        className="queue-chip-remove"
                        title={t("chat.queuedRemove")}
                        onClick={() => setQueue((prev) => prev.filter((q) => q.id !== item.id))}
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        <ChatInputBar
          value={input}
          onChange={setInput}
          onSend={() => void send()}
          onCancel={() => void cancelActive(sessionId)}
          busy={busy}
          canCancel={canCancel}
          activityLabel={activityLabel}
          usage={usageStats}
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
          onAttach={({ count, attachments: added }) => {
            setAttachMsg(t("chat.attach.added", { count }), "success");
            if (added.length) {
              setAttachments((prev) => {
                const merged = [...prev];
                for (const item of added) {
                  if (!merged.some((m) => m.path === item.path)) merged.push(item);
                }
                return merged;
              });
            }
          }}
          compact={previewOpen}
          showInlineActivity={empty || previewOpen}
        />
      </div>

      {previewOpen && <PreviewPanel />}
    </div>
  );
}
