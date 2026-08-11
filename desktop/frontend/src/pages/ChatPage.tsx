import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CustomModelEntry,
  SessionGoal,
  createDraftSession,
  detachSessionAttachment,
  getSessionDetail,
  getSessionGoal,
  getSettings,
  patchSettings,
  type SessionAttachment,
} from "../api/client";
import { AttachmentChips } from "../components/AttachmentChips";
import { useChatContext } from "../context/ChatContext";
import { useChatStream } from "../context/ChatStreamContext";
import { usePreview } from "../context/PreviewContext";
import { ApprovalModal, ChatMessageList } from "../components/ChatStream";
import { ChatInputBar } from "../components/ChatInputBar";
import { GoalBar } from "../components/GoalBar";
import { PreviewPanel } from "../components/PreviewPanel";
import { OrionPlanetHero } from "../components/OrionLogo";
import {
  DEFAULT_ACTIVITY_LABEL,
  STARTUP_ACTIVITY_LABEL,
  deriveLiveActivity,
} from "../lib/chatActivity";
import { pendingToPaused, sessionDetailToChatItems } from "../lib/sessionDetail";

const CHIPS = [
  "帮我整理项目 README",
  "导出记忆备份并说明步骤",
  "检查调度任务状态",
  "列出可用技能并推荐一个",
];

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
    clearSessionMessages,
  } = useChatContext();
  const { busy, canCancel, paused, sendMessage, resumeInteraction, cancelActive, clearPaused, restorePaused } =
    useChatStream();
  const { target, setPolling, close: closePreview } = usePreview();
  const [input, setInput] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [customModelEntries, setCustomModelEntries] = useState<CustomModelEntry[]>([]);
  const [workspace, setWorkspace] = useState("");
  const [recentWorkspaces, setRecentWorkspaces] = useState<string[]>([]);
  const [attachMsg, setAttachMsg] = useState("");
  const [attachments, setAttachments] = useState<SessionAttachment[]>([]);
  const [sessionGoal, setSessionGoal] = useState<SessionGoal | null>(null);
  const [goalStatus, setGoalStatus] = useState("");
  const prevSessionIdRef = useRef<string | null>(null);
  const lastEventAtRef = useRef(0);
  const [idleFallback, setIdleFallback] = useState(false);
  const [activityTick, setActivityTick] = useState(0);

  useEffect(() => {
    const prev = prevSessionIdRef.current;
    prevSessionIdRef.current = sessionId;
    setSessionGoal(null);
    setGoalStatus("");

    if (sessionId === null) {
      if (prev !== null) clearSessionMessages(null);
      setAttachments([]);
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
        setMessages(loaded.length > 0 ? loaded : []);
        setAttachments(detail.attachments || []);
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
    setPolling(busy);
  }, [busy, setPolling]);

  useEffect(() => {
    if (!busy) {
      setIdleFallback(false);
      return;
    }
    lastEventAtRef.current = Date.now();
    const timer = window.setInterval(() => {
      if (Date.now() - lastEventAtRef.current >= 4000) {
        setIdleFallback(true);
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  useEffect(() => {
    if (!busy) return;
    lastEventAtRef.current = Date.now();
    setIdleFallback(false);
  }, [busy, messages]);

  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => setActivityTick((t) => t + 1), 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  const activityLabel = useMemo(() => {
    if (!busy) return undefined;
    void activityTick;
    void idleFallback;
    const derived = deriveLiveActivity(messages, true);
    if (derived) return derived;
    const hasVisibleAgent = messages.some((item) => item.kind === "agent");
    return hasVisibleAgent ? DEFAULT_ACTIVITY_LABEL : STARTUP_ACTIVITY_LABEL;
  }, [busy, idleFallback, activityTick, messages]);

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
    return row.session_id;
  };

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    const useGoalMode = chatMode === "goal";
    setInput("");
    setAttachMsg("");
    lastEventAtRef.current = Date.now();
    setIdleFallback(false);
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

  const onDetachAttachment = async (path: string) => {
    if (!sessionId) return;
    try {
      const result = await detachSessionAttachment(sessionId, path);
      setAttachments(result.attachments || []);
      setAttachMsg("已移除附件");
    } catch (e) {
      setAttachMsg(String(e));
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
            onStopAgent={() => cancelActive(sessionId)}
            canCancel={canCancel}
          />
        )}

        <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
          {empty ? (
            <div className="flex-1 flex flex-col items-center justify-center px-8 overflow-y-auto min-h-0">
              <OrionPlanetHero className="mb-6 opacity-90" />
              <h1 className="text-2xl font-semibold mb-2 text-foreground">连接一切，无所不能</h1>
              <p className="text-muted text-sm mb-8">Orion Agent 桌面助手</p>

              <div className="flex flex-wrap gap-2 justify-center max-w-2xl mb-8">
                {CHIPS.map((c) => (
                  <button
                    key={c}
                    onClick={() => setInput(c)}
                    className="px-3 py-1.5 text-sm rounded-full border border-border bg-card hover:bg-card-elevated text-foreground-muted hover:text-foreground transition-colors"
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <ChatMessageList
              items={messages}
              streamBusy={busy}
              activityLabel={activityLabel}
              previewOpen={previewOpen}
            />
          )}
        </div>

        <AttachmentChips
          attachments={attachments}
          onDetach={(path) => void onDetachAttachment(path)}
          disabled={busy}
        />

        {attachMsg && (
          <div className="px-4 py-1 text-xs text-muted text-center shrink-0">{attachMsg}</div>
        )}

        <ChatInputBar
          value={input}
          onChange={setInput}
          onSend={() => void send()}
          onCancel={() => void cancelActive(sessionId)}
          busy={busy}
          canCancel={canCancel}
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
          onAttach={({ count, attachments: added }) => {
            setAttachMsg(`已附加 ${count} 个文件`);
            if (added.length) {
              setAttachments((prev) => {
                const merged = [...prev];
                for (const item of added) {
                  if (!merged.some((m) => m.path === item.path)) merged.push(item);
                }
                return merged;
              });
            } else if (sessionId) {
              void getSessionDetail(sessionId).then((d) => setAttachments(d.attachments || []));
            }
          }}
          compact={previewOpen}
        />
      </div>

      {previewOpen && <PreviewPanel />}

      {paused && (
        <ApprovalModal
          paused={paused}
          onApprove={(ok) => void resumeInteraction({ approved: ok, sessionId, reloadGoal })}
          onDeny={() => void resumeInteraction({ approved: false, sessionId, reloadGoal })}
          onAnswer={(answer) => void resumeInteraction({ answer, sessionId, reloadGoal })}
        />
      )}
    </div>
  );
}
