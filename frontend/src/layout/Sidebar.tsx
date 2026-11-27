import { NavLink, useNavigate } from "react-router-dom";
import {
  MessageSquare,
  Wand2,
  Brain,
  BookOpen,
  Clock,
  Puzzle,
  History,
  Settings,
  Plus,
  Search,
  Trash2,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { deleteSession, listSessions, createDraftSession } from "../api/client";
import { SessionFlyout } from "../components/SessionFlyout";
import { ConnectionStatus } from "../components/ConnectionStatus";
import { displaySessionTitle } from "../lib/sessionTitle";
import { useChatContext } from "../context/ChatContext";
import { useChatStream } from "../context/ChatStreamContext";
import { useLayout } from "../context/LayoutContext";
import { useI18n } from "../context/LocaleContext";
import { OrionLogo } from "../components/OrionLogo";
import { PanelResizeHandle } from "../components/PanelResizeHandle";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ClipboardCaptureSidebarControls } from "../components/ClipboardCaptureSidebarControls";
import { useHorizontalResize } from "../lib/useHorizontalResize";
import type { MessageKey } from "../i18n";

const SIDEBAR_COLLAPSED_WIDTH = 72;

const NAV: Array<{ to: string; labelKey: MessageKey; icon: typeof MessageSquare }> = [
  { to: "/", labelKey: "nav.chat", icon: MessageSquare },
  { to: "/skills", labelKey: "nav.skills", icon: Wand2 },
  { to: "/memory", labelKey: "nav.memory", icon: Brain },
  { to: "/kb", labelKey: "nav.kb", icon: BookOpen },
  { to: "/schedule", labelKey: "nav.schedule", icon: Clock },
  { to: "/plugins", labelKey: "nav.plugins", icon: Puzzle },
  { to: "/runs", labelKey: "nav.runs", icon: History },
  { to: "/settings", labelKey: "nav.settings", icon: Settings },
];

const PAGE_SIZE = 20;

export function Sidebar() {
  const navigate = useNavigate();
  const { t } = useI18n();
  const { sidebarCollapsed, toggleSidebar } = useLayout();
  const { cancelActive, clearPaused, clearPausedForSession } = useChatStream();
  const { width: sidebarWidth, beginResize: beginSidebarResize } = useHorizontalResize({
    defaultWidth: 256,
    minWidth: 200,
    maxWidth: 320,
    storageKey: "orion_sidebar_width",
    enabled: !sidebarCollapsed,
  });
  const { sessionId, setSessionId, clearSessionMessages, setPlanMode, sessionsEpoch } =
    useChatContext();
  const [recent, setRecent] = useState<Array<{ id: string; title: string }>>([]);
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [flyoutOpen, setFlyoutOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<{ id: string; title: string } | null>(null);
  const chatNavRef = useRef<HTMLDivElement>(null);

  const reload = (nextOffset = 0, append = false) =>
    listSessions(PAGE_SIZE, nextOffset)
      .then((rows) => {
        setRecent((prev) => (append ? [...prev, ...rows] : rows));
        setHasMore(rows.length >= PAGE_SIZE);
        setOffset(nextOffset);
      })
      .catch(() => {
        if (!append) setRecent([]);
        setHasMore(false);
      });

  useEffect(() => {
    void reload(0, false);
  }, [sessionId, sessionsEpoch]);

  const onNewTask = async () => {
    clearSessionMessages(null);
    setPlanMode(false);
    try {
      const row = await createDraftSession(t("session.newTask"));
      setSessionId(row.session_id);
    } catch {
      setSessionId(null);
    }
    navigate("/");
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

  return (
    <aside
      className="app-sidebar shrink-0 flex flex-col h-full relative"
      style={{ width: sidebarCollapsed ? SIDEBAR_COLLAPSED_WIDTH : sidebarWidth }}
    >
      <div className={`sidebar-header ${sidebarCollapsed ? "px-2 py-3" : "px-4 py-4"}`}>
        <div className={`flex items-center ${sidebarCollapsed ? "justify-center mb-3" : "gap-2.5 mb-4"}`}>
          <div className="w-9 h-9 rounded-card bg-accent/[0.14] ring-1 ring-accent/25 flex items-center justify-center shrink-0">
            <OrionLogo size={26} />
          </div>
          {!sidebarCollapsed && (
            <div className="min-w-0">
              <div className="sidebar-brand-title">{t("sidebar.brand")}</div>
              <div className="text-[11px] text-muted">
                {t("sidebar.version", { version: typeof __APP_VERSION__ !== "undefined" ? __APP_VERSION__ : "0.1.0" })}
              </div>
            </div>
          )}
        </div>

        {!sidebarCollapsed && (
          <>
            <div className="relative">
              <Search className="absolute left-2.5 top-2.5 w-4 h-4 text-muted pointer-events-none" />
              <input
                className="input pl-8 py-2"
                placeholder={t("sidebar.searchTasks")}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <button
              onClick={() => void onNewTask()}
              className="mt-3 btn-new-task"
            >
              <Plus className="w-4 h-4" /> {t("sidebar.newTask")}
            </button>
          </>
        )}

        {sidebarCollapsed && (
          <button
            onClick={() => void onNewTask()}
            className="btn-new-task-icon"
            title={t("sidebar.newTask")}
          >
            <Plus className="w-4 h-4" />
          </button>
        )}
      </div>

      <nav className="sidebar-body">
        {NAV.map(({ to, labelKey, icon: Icon }) => {
          const label = t(labelKey);
          const isChat = to === "/";
          if (sidebarCollapsed && isChat) {
            return (
              <div key={to} ref={chatNavRef} className="relative">
                <button
                  type="button"
                  title={label}
                  onClick={() => setFlyoutOpen((v) => !v)}
                  className={`sidebar-nav-link justify-center px-2 w-full ${
                    flyoutOpen || sessionId ? "sidebar-nav-link-active" : "sidebar-nav-link-idle"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                </button>
                <SessionFlyout
                  open={flyoutOpen}
                  onClose={() => setFlyoutOpen(false)}
                  anchorRef={chatNavRef}
                />
              </div>
            );
          }
          return (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              title={sidebarCollapsed ? label : undefined}
              className={({ isActive }) =>
                `sidebar-nav-link ${sidebarCollapsed ? "justify-center px-2" : ""} ${
                  isActive ? "sidebar-nav-link-active" : "sidebar-nav-link-idle"
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              {!sidebarCollapsed && label}
            </NavLink>
          );
        })}

        {!sidebarCollapsed && (
          <>
            <div className="mt-5 mb-2 px-3 text-[11px] font-medium text-muted uppercase tracking-wider">
              {t("sidebar.recentTasks")}
            </div>
            <div className="mt-1 space-y-1 px-0.5">
              {filtered.map((s) => (
                <div
                  key={s.id}
                  className={`group flex items-center gap-1 ${
                    sessionId === s.id ? "session-row-selected" : "session-row-idle"
                  }`}
                >
                  <button
                    onClick={() => {
                      setSessionId(s.id);
                      navigate("/");
                    }}
                    className={`flex-1 text-left px-3 py-2.5 text-sm truncate ${
                      sessionId === s.id ? "text-foreground font-medium" : "text-foreground-muted"
                    }`}
                  >
                    {displaySessionTitle(s.title, t("session.newTask")) || s.id}
                  </button>
                  <button
                    onClick={(e) => onDeleteTask(s.id, s.title, e)}
                    className="shrink-0 p-1.5 mr-1 rounded-control opacity-0 group-hover:opacity-100 text-muted hover:text-red-400 hover:bg-red-500/10 transition-colors"
                    title={t("sidebar.deleteTask")}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
            {hasMore && !q && (
              <button
                type="button"
                className="btn-sm w-full mt-2"
                onClick={() => void reload(offset + PAGE_SIZE, true)}
              >
                {t("sidebar.loadMore")}
              </button>
            )}
          </>
        )}
      </nav>

      <div className={`sidebar-footer ${sidebarCollapsed ? "px-2" : ""}`}>
        {!sidebarCollapsed && <ConnectionStatus />}
        {window.orionDesktop ? (
          <ClipboardCaptureSidebarControls collapsed={sidebarCollapsed} />
        ) : null}
        <button
          type="button"
          onClick={toggleSidebar}
          className={`w-full flex items-center gap-2 rounded-control text-xs text-muted hover:text-foreground hover:bg-card-elevated transition-colors ${
            sidebarCollapsed ? "justify-center p-2.5" : "px-3 py-2"
          }`}
          title={sidebarCollapsed ? t("sidebar.expandSidebar") : t("sidebar.collapseSidebar")}
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen className="w-4 h-4" />
          ) : (
            <>
              <PanelLeftClose className="w-4 h-4" />
              {t("sidebar.collapseSidebar")}
            </>
          )}
        </button>
      </div>
      {!sidebarCollapsed && (
        <PanelResizeHandle
          edge="right"
          label={t("sidebar.resizeSidebar")}
          onBeginResize={beginSidebarResize}
        />
      )}
      <ConfirmDialog
        open={pendingDelete !== null}
        title={t("sidebar.deleteConfirmTitle")}
        description={
          pendingDelete
            ? t("sidebar.deleteConfirmDescription", {
                title: displaySessionTitle(pendingDelete.title, t("session.newTask")) || pendingDelete.id,
              })
            : undefined
        }
        confirmLabel={t("common.delete")}
        cancelLabel={t("common.cancel")}
        variant="danger"
        onConfirm={() => void confirmDeleteTask()}
        onCancel={() => setPendingDelete(null)}
      />
    </aside>
  );
}
