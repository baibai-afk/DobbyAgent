import { useCallback, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { Pencil, RefreshCw, Trash2 } from "lucide-react";
import {
  deleteSkill,
  getSettings,
  getSkill,
  initSkill,
  listSkills,
  updateSkill,
  validateSkillId,
} from "../api/client";

type SkillRow = {
  name: string;
  description: string;
  path: string;
  source?: string;
};

export function SkillsPage() {
  const location = useLocation();
  const [rows, setRows] = useState<SkillRow[]>([]);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [msg, setMsg] = useState("");
  const [skillsDir, setSkillsDir] = useState("");
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [editDesc, setEditDesc] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editKeywords, setEditKeywords] = useState("");
  const [editLoading, setEditLoading] = useState(false);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const [skills, settings] = await Promise.all([listSkills(), getSettings()]);
      setRows(skills);
      const root = String(settings.workspace_root || "").replace(/\\/g, "/");
      setSkillsDir(root ? `${root}/.agent/skills` : ".agent/skills");
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (location.pathname === "/skills") void reload();
  }, [location.pathname, reload]);

  const onInit = async () => {
    const idError = validateSkillId(name);
    if (idError) {
      setMsg(idError);
      return;
    }
    try {
      await initSkill(name.trim(), desc.trim());
      setMsg(`已创建「${name.trim()}」`);
      setName("");
      setDesc("");
      await reload();
    } catch (e) {
      setMsg(String(e));
    }
  };

  const openEdit = async (skillName: string) => {
    setEditLoading(true);
    try {
      const detail = await getSkill(skillName);
      setEditing(skillName);
      setEditDesc(detail.description || "");
      setEditBody(detail.body || "");
      setEditKeywords(detail.keywords || "");
    } catch (e) {
      setMsg(String(e));
    } finally {
      setEditLoading(false);
    }
  };

  const saveEdit = async () => {
    if (!editing) return;
    try {
      await updateSkill(editing, {
        description: editDesc.trim(),
        body: editBody.trim(),
        keywords: editKeywords.trim() || undefined,
      });
      setMsg(`已更新「${editing}」`);
      setEditing(null);
      await reload();
    } catch (e) {
      setMsg(String(e));
    }
  };

  const onDelete = async (skillName: string) => {
    if (!window.confirm(`确定删除技能「${skillName}」？此操作不可撤销。`)) return;
    try {
      await deleteSkill(skillName);
      setMsg(`已删除「${skillName}」`);
      if (editing === skillName) setEditing(null);
      await reload();
    } catch (e) {
      setMsg(String(e));
    }
  };

  return (
    <Page title="技能">
      <div className="flex flex-col h-full min-h-0 gap-4 overflow-y-auto pb-6">
        <section className="card p-4 shrink-0">
          <div className="mb-3">
            <h3 className="text-sm font-medium mb-1">新建技能</h3>
            <p className="text-xs text-muted leading-relaxed">
              技能是可复用的工作流说明。创建后会在{" "}
              <span className="font-mono text-[11px] bg-card-elevated px-1 rounded">{skillsDir || ".agent/skills"}</span>{" "}
              下生成目录。
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-[minmax(180px,240px)_1fr_auto] gap-3 items-end">
            <label className="block text-sm">
              <span className="text-muted block mb-1">skill-id</span>
              <input
                className="input"
                placeholder="code-review"
                value={name}
                onChange={(e) => setName(e.target.value.toLowerCase())}
              />
            </label>
            <label className="block text-sm">
              <span className="text-muted block mb-1">描述</span>
              <input
                className="input"
                placeholder="何时使用该技能、要完成什么目标"
                value={desc}
                onChange={(e) => setDesc(e.target.value)}
              />
            </label>
            <button className="btn w-full md:w-auto" onClick={() => void onInit()} disabled={!name.trim()}>
              初始化技能
            </button>
          </div>
          {msg && <p className="text-xs text-muted mt-2">{msg}</p>}
        </section>

        <section className="flex-1 min-h-0 flex flex-col">
          <div className="flex items-center justify-between mb-3 shrink-0">
            <div>
              <h3 className="text-sm font-medium">已加载技能</h3>
              <p className="text-xs text-muted">共 {rows.length} 个 · 来自 skills 文件夹</p>
            </div>
            <button className="btn-sm flex items-center gap-1" onClick={() => void reload()} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新
            </button>
          </div>

          {rows.length === 0 && !loading ? (
            <div className="card p-8 text-center text-sm text-muted">
              暂无技能。上方创建新技能，或将含 SKILL.md 的目录放入 skills 文件夹后刷新。
            </div>
          ) : (
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-3 content-start">
              {rows.map((r) => (
                <li key={r.name} className="card p-4 hover:border-border transition-colors">
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <div className="font-medium text-base">{r.name}</div>
                    {r.source && (
                      <span className="shrink-0 text-[11px] px-2 py-0.5 rounded-full bg-card-elevated text-muted">
                        {r.source}
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-foreground-muted line-clamp-3">{r.description || "无描述"}</p>
                  <p className="text-[11px] text-muted mt-3 truncate font-mono" title={r.path}>
                    {r.path}
                  </p>
                  <div className="flex gap-2 mt-3">
                    <button
                      className="btn-sm flex items-center gap-1"
                      onClick={() => void openEdit(r.name)}
                      disabled={editLoading}
                    >
                      <Pencil className="w-3.5 h-3.5" />
                      编辑
                    </button>
                    <button
                      className="btn-sm flex items-center gap-1 text-red-400 hover:text-red-300"
                      onClick={() => void onDelete(r.name)}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      删除
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {editing && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl w-full max-w-2xl max-h-[90vh] flex flex-col shadow-panel">
            <div className="p-4 border-b border-border shrink-0">
              <h3 className="font-semibold">编辑技能 · {editing}</h3>
            </div>
            <div className="p-4 space-y-3 overflow-y-auto flex-1 min-h-0">
              <label className="block text-sm">
                <span className="text-muted block mb-1">描述</span>
                <input className="input" value={editDesc} onChange={(e) => setEditDesc(e.target.value)} />
              </label>
              <label className="block text-sm">
                <span className="text-muted block mb-1">关键词（可选）</span>
                <input
                  className="input"
                  value={editKeywords}
                  onChange={(e) => setEditKeywords(e.target.value)}
                  placeholder="comma, separated"
                />
              </label>
              <label className="block text-sm">
                <span className="text-muted block mb-1">SKILL.md 正文</span>
                <textarea
                  className="input min-h-[240px] font-mono text-xs"
                  value={editBody}
                  onChange={(e) => setEditBody(e.target.value)}
                />
              </label>
            </div>
            <div className="p-4 border-t border-border flex gap-2 shrink-0">
              <button className="flex-1 py-2 border border-border rounded-lg hover:bg-card-elevated" onClick={() => setEditing(null)}>
                取消
              </button>
              <button className="flex-1 py-2 bg-accent text-white rounded-lg hover:bg-accent-dim" onClick={() => void saveEdit()}>
                保存
              </button>
            </div>
          </div>
        </div>
      )}
    </Page>
  );
}

function Page({
  title,
  children,
  actions,
}: {
  title: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="p-6 h-full flex flex-col min-h-0 overflow-hidden">
      <div className="flex items-center justify-between gap-4 mb-4 shrink-0">
        <h2 className="text-xl font-semibold">{title}</h2>
        {actions}
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto pb-8">{children}</div>
    </div>
  );
}

export { Page };
