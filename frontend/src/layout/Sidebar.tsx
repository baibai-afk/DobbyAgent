import { NavLink, useNavigate } from "react-router-dom";
import {
  MessageSquare,
  Wand2,
  Brain,
  BookOpen,
  Clock,
  Puzzle,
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
import { useLayout } from "../context/LayoutContext";
import { OrionLogo } from "../components/OrionLogo";

const NAV = [
  { to: "/", label: "对话", icon: MessageSquare },
  { to: "/skills", label: "技能", icon: Wand2 },
  { to: "/memory", label: "记忆", icon: Brain },
  { to: "/kb", label: "知识库", icon: BookOpen },
  { to: "/schedule", label: "调度", icon: Clock },
  { to: "/plugins", label: "插件", icon: Puzzle },
  { to: "/settings", label: "设置", icon: Settings },
];

const PAGE_SIZE = 20;

export function Sidebar() {
  const navigate = useNavigate();
  const { sidebarCollapsed, toggleSidebar } = useLayout();
  const { sessionId, setSessionId, clearSessionMessages, setPlanMode, sessionsEpoch } =
    useChatContext();
  const [recent, setRecent] = useState<Array<{ id: string; title: string }>>([]);
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [flyoutOpen, setFlyoutOpen] = useState(false);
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
      const row = await createDraftSession("新建任务");
      setSessionId(row.session_id);
    } catch {
      setSessionId(null);
    }
    navigate("/");
  };

  const onDeleteTask = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!window.confirm("确定删除该任务？")) return;
    try {
      await deleteSession(id);
      clearSessionMessages(id);
      if (sessionId === id) setSessionId(null);
      void reload(0, false);
    } catch {
      /* ignore */
    }
  };

  const q = query.trim().toLowerCase();
  const filtered = recent.filter((s) => {
    if (!q) return true;
    const raw = (s.title || "").toLowerCase();
    const display = displaySessionTitle(s.title).toLowerCase();
    return raw.includes(q) || display.includes(q) || s.id.toLowerCase().includes(q);
  });

  return (
    <aside
      className={`app-sidebar shrink-0 flex flex-col h-full transition-[width] duration-200 ease-out relative ${
        sidebarCollapsed ? "w-[4.5rem]" : "w-64"
      }`}
    >
      <div className={`sidebar-header ${sidebarCollapsed ? "px-2 py-3" : "px-4 py-4"}`}>
        <div className={`flex items-center ${sidebarCollapsed ? "justify-center mb-3" : "gap-2.5 mb-4"}`}>
          <div className="w-9 h-9 rounded-card bg-gradient-to-br from-accent/30 to-accent/10 flex items-center justify-center shrink-0 ring-1 ring-accent/35 shadow-lg shadow-accent/10">
            <OrionLogo size={28} />
          </div>
          {!sidebarCollapsed && (
            <div className="min-w-0">
              <div className="sidebar-brand-title">Orion Agent</div>
              <div className="text-[11px] text-muted">Desktop · v0.1.0</div>
            </div>
          )}
        </div>

        {!sidebarCollapsed && (
          <>
            <div className="relative">
              <Search className="absolute left-2.5 top-2.5 w-4 h-4 text-muted pointer-events-none" />
              <input
                className="input pl-8 py-2"
                placeholder="搜索任务"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <button
              onClick={() => void onNewTask()}
              className="mt-3 btn-new-task"
            >
              <Plus className="w-4 h-4" /> 新建任务
            </button>
          </>
        )}

        {sidebarCollapsed && (
          <button
            onClick={() => void onNewTask()}
            className="btn-new-task-icon"
            title="新建任务"
          >
            <Plus className="w-4 h-4" />
          </button>
        )}
      </div>

      <nav className="sidebar-body">
        {NAV.map(({ to, label, icon: Icon }) => {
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
              最近任务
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
                    {displaySessionTitle(s.title) || s.id}
                  </button>
                  <button
                    onClick={(e) => void onDeleteTask(s.id, e)}
                    className="shrink-0 p-1.5 mr-1 rounded-control opacity-0 group-hover:opacity-100 text-muted hover:text-red-400 hover:bg-red-500/10 transition-colors"
                    title="删除任务"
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
                加载更多
              </button>
            )}
          </>
        )}
      </nav>

      <div className={`sidebar-footer ${sidebarCollapsed ? "px-2" : ""}`}>
        {!sidebarCollapsed && <ConnectionStatus />}
        <button
          type="button"
          onClick={toggleSidebar}
          className={`w-full flex items-center gap-2 rounded-control text-xs text-muted hover:text-foreground hover:bg-card-elevated transition-colors ${
            sidebarCollapsed ? "justify-center p-2.5" : "px-3 py-2"
          }`}
          title={sidebarCollapsed ? "展开侧栏" : "收起侧栏"}
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen className="w-4 h-4" />
          ) : (
            <>
              <PanelLeftClose className="w-4 h-4" />
              收起侧栏
            </>
          )}
        </button>
      </div>
    </aside>
  );
}
