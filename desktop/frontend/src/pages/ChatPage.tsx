import { useCallback, useEffect, useState } from "react";
import {
  AgentEvent,
  CustomModelEntry,
  PausedPayload,
  SessionGoal,
  createDraftSession,
  getSessionGoal,
  getSettings,
  patchSettings,
  streamChat,
  streamResume,
} from "../api/client";
import { useChatContext } from "../context/ChatContext";
import { usePreview } from "../context/PreviewContext";
import { ApprovalModal, ChatStream } from "../components/ChatStream";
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

export function ChatPage() {
  const { sessionId, setSessionId, model, setModel, chatMode, setChatMode, planMode, setPlanMode } =
    useChatContext();
  const { target, handleAgentEvent, setPolling } = usePreview();
  const [input, setInput] = useState("");
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [busy, setBusy] = useState(false);
  const [paused, setPaused] = useState<PausedPayload | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [customModelEntries, setCustomModelEntries] = useState<CustomModelEntry[]>([]);
  const [workspace, setWorkspace] = useState("");
  const [recentWorkspaces, setRecentWorkspaces] = useState<string[]>([]);
  const [attachMsg, setAttachMsg] = useState("");
  const [sessionGoal, setSessionGoal] = useState<SessionGoal | null>(null);
  const [goalStatus, setGoalStatus] = useState("");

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
      setSessionId(null);
    }
  }, [sessionId]);

  useEffect(() => {
    reloadSettings().catch(() => {});
  }, []);

  useEffect(() => {
    void reloadGoal();
  }, [reloadGoal]);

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
    return row.session_id;
  };

  const consumeStream = async (gen: AsyncGenerator<{ event: string; data: unknown }>) => {
    for await (const frame of gen) {
      if (frame.event === "paused") {
        setPaused(frame.data as PausedPayload);
        break;
      }
      if (frame.event === "done") break;
      const ev = frame.data as AgentEvent;
      if (ev?.type) {
        setEvents((prev) => [...prev, ev]);
        handleAgentEvent(ev);
        if (ev.type === "goal_status" || ev.type === "goal_resume") {
          void reloadGoal();
        }
      }
    }
  };

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    setBusy(true);
    setPaused(null);
    setEvents([]);
    setAttachMsg("");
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
      const sid = localStorage.getItem("orion_session_id");
      if (sid) setSessionId(sid);
      else if (!sessionId) setSessionId(null);
      setInput("");
      setChatMode("auto");
      setPlanMode(false);
      await reloadGoal();
    } catch (e) {
      setEvents([{ type: "error", content: String(e) }]);
    } finally {
      setBusy(false);
    }
  };

  const resume = async (body: { approved?: boolean; answer?: string }) => {
    if (!sessionId) return;
    setBusy(true);
    setPaused(null);
    try {
      await consumeStream(
        streamResume({
          session_id: sessionId,
          approved: body.approved,
          answer: body.answer,
        })
      );
      await reloadGoal();
    } catch (e) {
      setEvents((prev) => [...prev, { type: "error", content: String(e) }]);
    } finally {
      setBusy(false);
    }
  };

  const empty = !events.length && !busy;
  const previewOpen = target !== null;

  return (
    <div className="flex flex-1 min-h-0 h-full">
      <div className="flex flex-col flex-1 min-w-0 min-h-0">
        {(busy || sessionGoal) && (
          <GoalBar
            goal={sessionGoal}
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

        {!empty && <ChatStream events={events} />}

        {attachMsg && (
          <div className="px-4 py-1 text-xs text-muted text-center shrink-0">{attachMsg}</div>
        )}

        <ChatInputBar
          value={input}
          onChange={setInput}
          onSend={() => void send()}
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

      {paused && sessionId && (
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
