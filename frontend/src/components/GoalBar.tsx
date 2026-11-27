import { Pause, Play, Target, X } from "lucide-react";
import { SessionGoal, goalAction } from "../api/client";
import { useI18n } from "../context/LocaleContext";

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
  const { t } = useI18n();
  if (!busy && !goal) return null;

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
          {goalMode ? t("chat.goalBar.goalMode") : t("chat.goalBar.goal")}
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
            {goal.state === "Active" && (
              <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void act("pause")}>
                <Pause className="w-3 h-3" /> {t("chat.goalBar.pause")}
              </button>
            )}
            {["Paused", "BudgetLimited", "UsageLimited", "Blocked"].includes(String(goal.state)) && (
              <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void act("resume")}>
                <Play className="w-3 h-3" /> {t("chat.goalBar.resume")}
              </button>
            )}
            <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void act("cancel")}>
              <X className="w-3 h-3" /> {t("chat.goalBar.cancel")}
            </button>
          </>
        ) : (
          <span className="text-sm text-muted">
            {goalMode ? t("chat.goalBar.pendingHint") : statusText || t("chat.goalBar.noGoal")}
          </span>
        )}
      </div>
      </div>
    </div>
  );
}
