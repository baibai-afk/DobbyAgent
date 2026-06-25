import { useCallback, useEffect, useRef, useState } from "react";
import {
  AgentEvent,
  CustomModelEntry,
  PausedPayload,
  SessionGoal,
  cancelChat,
  createDraftSession,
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

export function ChatPage() {
  const { sessionId, setSessionId, model, setModel, chatMode, setChatMode, planMode, setPlanMode } =
    useChatContext();
  const { target, handleAgentEvent, setPolling } = usePreview();
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatItem[]>([]);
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
  const prevSessionIdRef = useRef<string | null>(sessionId);

  useEffect(() => {
    const prev = prevSessionIdRef.current;
    prevSessionIdRef.current = sessionId;
    activeSessionIdRef.current = sessionId;
    setSessionGoal(null);
    setGoalStatus("");
    if (sessionId === null) {
      setMessages([]);
      setPaused(null);
      return;
    }
    if (prev !== null && prev !== sessionId) {
      setMessages([]);
      setPaused(null);
    }
  }, [sessionId]);

  const reloadSettings = () =>
    getSettings().then((s) => {
      setModels((s.models as string[]) || []);
      setCustomModelEntries(s.custom_models || []);
      if (!model && s.default_model) setModel(String(s.default_model));
      setWorkspace(String(s.workspace_root || ""));
      setRecentWorkspaces((s.recent_workspaces as string[]) || []);
    });

  const reloadGoal = useCallback(async () => {
    const sid = sessionId;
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
    const row = await createDraftSession("New task");
    setSessionId(row.session_id);
    activeSessionIdRef.current = row.session_id;
    return row.session_id;
  };

  const appendAgentEvent = useCallback(
    (ev: AgentEvent) => {
      setMessages((prev) => [...prev, { kind: "agent", id: nextItemId("agent"), event: ev }]);
      handleAgentEvent(ev);
      if (ev.type === "goal_status" || ev.type === "goal_resume") {
        void reloadGoal();
      }
    },
    [handleAgentEvent, reloadGoal]
  );

  const consumeStream = async (gen: AsyncGenerator<{ event: string; data: unknown }>) => {
    for await (const frame of gen) {
      if (frame.event === "session") {
        const data = frame.data as { session_id?: string };
        if (data.session_id) {
          activeSessionIdRef.current = data.session_id;
          setSessionId(data.session_id);
        }
        continue;
      }
      if (frame.event === "paused") {
        setPaused(frame.data as PausedPayload);
        setBusy(false);
        break;
      }
      if (frame.event === "done") break;
      const ev = frame.data as AgentEvent;
      if (ev?.type) {
        appendAgentEvent(ev);
      }
    }
  };

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setBusy(true);
    setPaused(null);
    setAttachMsg("");
    setMessages((prev) => [...prev, { kind: "user", id: nextItemId("user"), content: text }]);
    try {
      await consumeStream(
        streamChat({
          message: text,
          session_id: sessionId,
          model: model || null,
          prompt_profile: "default",
          goal_mode: chatMode === "goal",
          plan_mode: planMode,
        })
      );
      setChatMode("auto");
      setPlanMode(false);
      await reloadGoal();
    } catch (e) {
      appendAgentEvent({ type: "error", content: String(e) });
    } finally {
      setBusy(false);
    }
  };

  const resume = async (body: { approved?: boolean; answer?: string }) => {
    const sid = activeSessionIdRef.current || sessionId;
    if (!sid) return;
    setBusy(true);
    setPaused(null);
    try {
      await consumeStream(
        streamResume({
          session_id: sid,
          approved: body.approved,
          answer: body.answer,
        })
      );
      await reloadGoal();
    } catch (e) {
      appendAgentEvent({ type: "error", content: String(e) });
    } finally {
      setBusy(false);
    }
  };

  const onCancel = async () => {
    const sid = activeSessionIdRef.current || sessionId;
    if (!sid || !busy) return;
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
  const showGoalBar = Boolean(sessionId && (busy || goalForSession));

  return (
    <div className="flex flex-1 min-h-0 h-full">
      <div className="flex flex-col flex-1 min-w-0 min-h-0">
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

        {empty && (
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
        )}

        {!empty && <ChatMessageList items={messages} />}

        {attachMsg && (
          <div className="px-4 py-1 text-xs text-muted text-center shrink-0">{attachMsg}</div>
        )}

        <ChatInputBar
          value={input}
          onChange={setInput}
          onSend={() => void send()}
          onCancel={() => void onCancel()}
          busy={busy}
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
