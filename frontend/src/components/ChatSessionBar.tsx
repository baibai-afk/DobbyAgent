import { useEffect, useRef, useState } from "react";
import { MessageSquare } from "lucide-react";
import { patchSessionTitle } from "../api/client";
import { useI18n } from "../context/LocaleContext";

type ChatSessionBarProps = {
  title: string;
  sessionId: string | null;
  workspaceLabel: string;
  modelLabel: string;
  busy?: boolean;
  onTitleSaved?: (title: string) => void;
};

export function ChatSessionBar({
  title,
  sessionId,
  workspaceLabel,
  modelLabel,
  busy,
  onTitleSaved,
}: ChatSessionBarProps) {
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!editing) setDraft(title);
  }, [title, editing]);

  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);

  const saveTitle = async () => {
    const next = draft.trim().slice(0, 80) || "新建任务";
    setEditing(false);
    if (next === title) return;
    if (!sessionId) {
      onTitleSaved?.(next);
      return;
    }
    try {
      const result = await patchSessionTitle(sessionId, next);
      onTitleSaved?.(result.title);
    } catch {
      setDraft(title);
    }
  };

  return (
    <header className="chat-session-bar">
      <div className="chat-session-bar-inner">
        <div className="flex items-center gap-2 min-w-0">
          <MessageSquare className="w-4 h-4 text-accent shrink-0" />
          {editing ? (
            <input
              ref={inputRef}
              className="input py-1 text-sm min-w-0 flex-1"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onBlur={() => void saveTitle()}
              onKeyDown={(e) => {
                if (e.key === "Enter") void saveTitle();
                if (e.key === "Escape") {
                  setDraft(title);
                  setEditing(false);
                }
              }}
            />
          ) : (
            <button
              type="button"
              className="text-sm font-medium truncate text-foreground text-left hover:text-accent transition-colors"
              title={t("chat.renameHint")}
              onClick={() => setEditing(true)}
            >
              {title}
            </button>
          )}
          {busy && (
            <span className="badge-running">
              {t("chat.runningBadge")}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0 text-[11px] text-muted">
          <span className="hidden sm:inline truncate max-w-[120px]" title={workspaceLabel}>
            {workspaceLabel}
          </span>
          <span className="hidden md:inline text-border">·</span>
          <span className="hidden md:inline truncate max-w-[160px]" title={modelLabel}>
            {modelLabel}
          </span>
        </div>
      </div>
    </header>
  );
}
