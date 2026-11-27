import { useState } from "react";
import { ChevronDown, ChevronUp, ClipboardList } from "lucide-react";
import { useClipboardCapture } from "../context/ClipboardCaptureContext";

export function ClipboardCaptureQueue() {
  const { queue, openQueueItem, dismissQueueItem } = useClipboardCapture();
  const [open, setOpen] = useState(true);

  if (!queue.length) return null;

  return (
    <div className="fixed bottom-6 left-[calc(var(--sidebar-width,256px)+1rem)] z-[55] w-72 max-w-[calc(100vw-2rem)] pointer-events-none max-lg:left-4">
      <div className="modal-surface pointer-events-auto shadow-overlay-panel border border-[var(--orion-hairline)] overflow-hidden">
        <button
          type="button"
          className="w-full flex items-center justify-between gap-2 px-3 py-2 text-sm font-medium text-foreground hover:bg-card-elevated"
          onClick={() => setOpen((v) => !v)}
        >
          <span className="inline-flex items-center gap-2">
            <ClipboardList className="w-4 h-4 text-accent" />
            Pending tasks ({queue.length})
          </span>
          {open ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
        </button>
        {open ? (
          <ul className="max-h-48 overflow-y-auto border-t border-[var(--orion-hairline)]">
            {queue.map((item) => (
              <li key={item.id} className="px-3 py-2 text-xs border-b border-[var(--orion-hairline)] last:border-0">
                <div className="font-medium text-foreground truncate">{item.label}</div>
                <div className="text-muted mt-1">{new Date(item.createdAt).toLocaleTimeString()}</div>
                <div className="flex gap-2 mt-2">
                  <button type="button" className="btn-sm text-xs" onClick={() => openQueueItem(item)}>
                    Open task
                  </button>
                  <button
                    type="button"
                    className="btn-sm text-xs text-red-400"
                    onClick={() => void dismissQueueItem(item)}
                  >
                    Dismiss
                  </button>
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}
