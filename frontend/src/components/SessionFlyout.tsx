import { useEffect, useRef, useState } from "react";
import { Plus, Search, Trash2, X } from "lucide-react";
import { createDraftSession, deleteSession, listSessions } from "../api/client";
import { useChatContext } from "../context/ChatContext";
import { useChatStream } from "../context/ChatStreamContext";
import { useNavigate } from "react-router-dom";
import { displaySessionTitle } from "../lib/sessionTitle";
import { ConfirmDialog } from "./ConfirmDialog";
import { useI18n } from "../context/LocaleContext";

type SessionFlyoutProps = {
  open: boolean;
  onClose: () => void;
  anchorRef: React.RefObject<HTMLElement | null>;
};

export function SessionFlyout({ open, onClose, anchorRef }: SessionFlyoutProps) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const { sessionId, setSessionId, clearSessionMessages, setPlanMode, sessionsEpoch } =
    useChatContext();
  const { cancelActive, clearPaused, clearPausedForSession } = useChatStream();
  const panelRef = useRef<HTMLDivElement>(null);
  const [recent, setRecent] = useState<Array<{ id: string; title: string }>>([]);
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<{ id: string; title: string } | null>(null);
  const pageSize = 20;

  const reload = async (nextOffset = 0, append = false) => {
    try {
      const rows = await listSessions(pageSize, nextOffset);
      setRecent((prev) => (append ? [...prev, ...rows] : rows));
      setHasMore(rows.length >= pageSize);
      setOffset(nextOffset);
    } catch {
      if (!append) setRecent([]);
      setHasMore(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    void reload(0, false);
    setQuery("");
  }, [open, sessionsEpoch]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      const t = e.target as Node;
      if (panelRef.current?.contains(t)) return;
      if (anchorRef.current?.contains(t)) return;
      onClose();
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open, onClose, anchorRef]);

  const onNewTask = async () => {
    clearSessionMessages(null);
    setPlanMode(false);
    try {
      const row = await createDraftSession("New Task");
      setSessionId(row.session_id);
    } catch {
      setSessionId(null);
    }
    navigate("/");
    onClose();
  };

  const onDeleteTask = (id: string, title: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setPendingDelete({ id, title });
  };

  const confirmDeleteTask = async () => {
    if (!pendingDelete) return;
    const { id } = pendingDelete;
    setPendingDelete(null);
    try {
      await cancelActive(id);
      await deleteSession(id);
      clearPausedForSession(id);
      clearSessionMessages(id);
      if (sessionId === id) {
        setSessionId(null);
        clearPaused();
      }
      void reload(0, false);
    } catch {
      /* ignore */
    }
  };

  const q = query.trim().toLowerCase();
  const filtered = recent.filter((s) => {
    if (!q) return true;
    const raw = (s.title || "").toLowerCase();
    const display = displaySessionTitle(s.title, t("session.newTask")).toLowerCase();
    return raw.includes(q) || display.includes(q) || s.id.toLowerCase().includes(q);
  });

  if (!open && !pendingDelete) return null;

  return (
    <>
      {open ? (
        <div
          ref={panelRef}
          className="absolute left-full top-0 ml-2 z-50 w-72 max-h-[min(70vh,520px)] flex flex-col rounded-card shadow-overlay-panel bg-card border-0 overflow-hidden"
        >
          <div className="panel-title-bar flex items-center justify-between px-3 py-2 shrink-0">
            <span className="text-sm font-medium">{t("sessionFlyout.title")}</span>
            <button type="button" className="icon-btn p-1" onClick={onClose} title={t("common.close")}>
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="panel-toolbar shrink-0 space-y-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-2.5 w-3.5 h-3.5 text-muted pointer-events-none" />
              <input
                className="input pl-8 py-1.5 text-sm"
                placeholder={t("sessionFlyout.searchPlaceholder")}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <button type="button" onClick={() => void onNewTask()} className="btn-new-task">
              <Plus className="w-4 h-4" /> {t("sidebar.newTask")}
            </button>
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto p-2 space-y-1">
            {filtered.map((s) => (
              <div
                key={s.id}
                className={`group flex items-center gap-1 ${
                  sessionId === s.id ? "session-row-selected" : "session-row-idle"
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    setSessionId(s.id);
                    navigate("/");
                    onClose();
                  }}
                  className={`flex-1 text-left px-3 py-2.5 text-sm truncate ${
                    sessionId === s.id ? "text-foreground font-medium" : "text-foreground-muted"
                  }`}
                >
                  {displaySessionTitle(s.title, t("session.newTask")) || s.id}
                </button>
                <button
                  type="button"
                  onClick={(e) => onDeleteTask(s.id, s.title, e)}
                  className="shrink-0 p-1.5 mr-1 rounded-control opacity-0 group-hover:opacity-100 text-muted hover:text-red-400 hover:bg-red-500/10 transition-colors"
                  title={t("sessionFlyout.deleteTask")}
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
            {!filtered.length && (
              <p className="text-xs text-muted px-2 py-4 text-center">{t("sessionFlyout.empty")}</p>
            )}
          </div>
          {hasMore && !q && (
            <div className="p-2 pt-0 shrink-0">
              <button
                type="button"
                className="btn-sm w-full"
                onClick={() => void reload(offset + pageSize, true)}
              >
                {t("sidebar.loadMore")}
              </button>
            </div>
          )}
        </div>
      ) : null}
      <ConfirmDialog
        open={pendingDelete !== null}
        title={t("sessionFlyout.deleteConfirmTitle")}
        description={
          pendingDelete
            ? t("sidebar.deleteConfirmDescription", {
                title:
                  displaySessionTitle(pendingDelete.title, t("session.newTask")) ||
                  pendingDelete.id,
              })
            : undefined
        }
        confirmLabel={t("common.delete")}
        cancelLabel={t("common.cancel")}
        variant="danger"
        onConfirm={() => void confirmDeleteTask()}
        onCancel={() => setPendingDelete(null)}
      />
    </>
  );
}
