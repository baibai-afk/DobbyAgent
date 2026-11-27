import { Pause, Play } from "lucide-react";
import { useClipboardCapture } from "../context/ClipboardCaptureContext";

export function ClipboardCaptureSidebarControls({ collapsed }: { collapsed: boolean }) {
  const { enabled, paused, queue, setPaused } = useClipboardCapture();

  if (!enabled) return null;

  return (
    <div className={collapsed ? "flex flex-col items-center gap-1" : "space-y-1 mb-2"}>
      {!collapsed && queue.length > 0 ? (
        <div className="text-xs text-muted px-1">Capture queue {queue.length}</div>
      ) : null}
      <button
        type="button"
        className={`w-full flex items-center gap-2 rounded-control text-xs transition-colors ${
          paused
            ? "text-amber-300 hover:bg-card-elevated"
            : "text-muted hover:text-foreground hover:bg-card-elevated"
        } ${collapsed ? "justify-center p-2.5" : "px-3 py-2"}`}
        title={paused ? "Resume clipboard smart capture" : "Pause clipboard smart capture"}
        onClick={() => void setPaused(!paused)}
      >
        {paused ? <Play className="w-4 h-4 shrink-0" /> : <Pause className="w-4 h-4 shrink-0" />}
        {!collapsed ? (paused ? "Capture paused" : "Pause capture") : null}
      </button>
    </div>
  );
}
