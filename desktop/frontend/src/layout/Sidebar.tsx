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
} from "lucide-react";
import { useEffect, useState } from "react";
import { deleteSession, listSessions, createDraftSession } from "../api/client";
import { useChatContext } from "../context/ChatContext";
import { OrionLogo } from "../components/OrionLogo";

function displaySessionTitle(title: string | undefined): string {
  const raw = (title || "").trim();
  if (!raw || raw.toLowerCase() === "new task" || raw.toLowerCase() === "new chat") {
    return "新建任务";
  }
  return raw;
}

const NAV = [
  { to: "/", label: "对话", icon: MessageSquare },
  { to: "/skills", label: "技能", icon: Wand2 },
  { to: "/memory", label: "记忆", icon: Brain },
  { to: "/kb", label: "知识库", icon: BookOpen },
  { to: "/schedule", label: "调度", icon: Clock },
  { to: "/plugins", label: "插件", icon: Puzzle },
  { to: "/settings", label: "设置", icon: Settings },
];

export function Sidebar() {
  const navigate = useNavigate();
  const { sessionId, setSessionId, clearSessionMessages, setPlanMode, sessionsEpoch } =
    useChatContext();
  const [recent, setRecent] = useState<Array<{ id: string; title: string }>>([]);
  const [query, setQuery] = useState("");

  const reload = () =>
    listSessions(10)
      .then(setRecent)
      .catch(() => setRecent([]));

  useEffect(() => {
    reload();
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
      reload();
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
    <aside className="w-64 shrink-0 flex flex-col border-r border-border bg-card h-full">
      <div className="p-4 border-b border-border">
        <div className="flex items-center gap-2 mb-3">
          <div className="w-8 h-8 rounded-lg bg-accent/20 flex items-center justify-center shrink-0 ring-1 ring-accent/30">
            <OrionLogo size={28} />
          </div>
          <div>
            <div className="font-semibold text-sm text-foreground">Orion Agent</div>
            <div className="text-xs text-muted">v0.1.0</div>
          </div>
        </div>
        <div className="relative">
          <Search className="absolute left-2.5 top-2.5 w-4 h-4 text-muted" />
          <input
            className="w-full pl-8 pr-2 py-2 text-sm rounded-lg border border-border bg-card-elevated text-foreground placeholder:text-muted"
            placeholder="搜索任务"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <button
          onClick={onNewTask}
          className="mt-3 w-full flex items-center justify-center gap-1 py-2 rounded-lg border border-border bg-card-elevated hover:bg-border/30 text-sm text-foreground transition-colors"
        >
          <Plus className="w-4 h-4" /> 新建任务
        </button>
      </div>

      <nav className="p-2 flex-1 overflow-y-auto">
        {NAV.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            className={({ isActive }) =>
              `flex items-center gap-2 px-3 py-2 rounded-lg text-sm mb-0.5 transition-colors ${
                isActive
                  ? "bg-accent/15 text-accent font-medium"
                  : "text-foreground-muted hover:bg-card-elevated hover:text-foreground"
              }`
            }
          >
            <Icon className="w-4 h-4" />
            {label}
          </NavLink>
        ))}

        <div className="mt-4 px-3 text-xs font-medium text-muted uppercase tracking-wide">最近任务</div>
        <div className="mt-1 space-y-0.5">
          {filtered.map((s) => (
            <div
              key={s.id}
              className={`group flex items-center gap-1 rounded-lg transition-colors ${
                sessionId === s.id ? "bg-accent/10 ring-1 ring-accent/20" : "hover:bg-card-elevated"
              }`}
            >
              <button
                onClick={() => {
                  setSessionId(s.id);
                  navigate("/");
                }}
                className={`flex-1 text-left px-3 py-2 text-sm truncate ${
                  sessionId === s.id ? "text-accent" : "text-foreground-muted"
                }`}
              >
                {displaySessionTitle(s.title) || s.id}
              </button>
              <button
                onClick={(e) => void onDeleteTask(s.id, e)}
                className="shrink-0 p-1.5 mr-1 rounded opacity-0 group-hover:opacity-100 text-muted hover:text-red-400 hover:bg-red-500/10 transition-colors"
                title="删除任务"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      </nav>
    </aside>
  );
}
