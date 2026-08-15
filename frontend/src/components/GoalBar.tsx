import { Pause, Play, Target, X } from "lucide-react";
import { SessionGoal, goalAction } from "../api/client";

type GoalBarProps = {
  goal: SessionGoal | null;
  statusText: string;
  sessionId: string | null;
  onUpdate: () => void;
  busy: boolean;
  goalMode: boolean;
  canCancel?: boolean;
  onStopAgent?: () => void | Promise<void>;
};

export function GoalBar({
  goal,
  statusText,
  sessionId,
  onUpdate,
  busy,
  goalMode,
  canCancel,
  onStopAgent,
}: GoalBarProps) {
  if (!busy && !goal) return null;

  const pct = goal?.budget_pct ?? 0;
  const filled = Math.min(10, Math.max(0, Math.round(pct / 10)));

  const act = async (action: "pause" | "resume" | "cancel") => {
    if (!sessionId) return;
    try {
      if ((action === "pause" || action === "cancel") && (busy || canCancel) && onStopAgent) {
        try {
          await onStopAgent();
        } catch (e) {
          console.warn("onStopAgent failed:", e);
        }
      }
      await goalAction(sessionId, action);
      onUpdate();
    } catch (e) {
      window.alert(String(e));
    }
  };

  return (
    <div className="goal-sub-bar">
      <div className="chat-column-shell">
      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex items-center gap-1.5 text-sm font-medium text-accent">
          <Target className="w-4 h-4" />
          {goalMode ? "Goal 模式" : "Goal"}
        </div>

        {goal ? (
          <>
            <span
              className={
                goal.state === "Complete" ? "pill-tag-complete" : "pill-tag"
              }
            >
              {goal.state}
            </span>
            <span className="text-sm text-foreground-muted truncate max-w-md" title={goal.description}>
              {goal.description}
            </span>
            <span className="text-xs text-muted font-mono">
              {goal.tokens_used?.toLocaleString()}/{goal.token_budget?.toLocaleString()} ({pct}%)
            </span>
            <span className="text-xs text-muted tracking-widest">
              {"█".repeat(filled)}
              {"░".repeat(10 - filled)}
            </span>
            {goal.state === "Active" && (
              <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void act("pause")}>
                <Pause className="w-3 h-3" /> 暂停
              </button>
            )}
            {["Paused", "BudgetLimited", "UsageLimited", "Blocked"].includes(String(goal.state)) && (
              <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void act("resume")}>
                <Play className="w-3 h-3" /> 继续
              </button>
            )}
            <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void act("cancel")}>
              <X className="w-3 h-3" /> 取消
            </button>
          </>
        ) : (
          <span className="text-sm text-muted">
            {goalMode ? "发送消息后将自动创建 Goal 并持续执行直到完成" : statusText || "暂无 Goal"}
          </span>
        )}
      </div>
      </div>
    </div>
  );
}
