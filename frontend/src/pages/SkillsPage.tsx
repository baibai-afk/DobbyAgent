import { useCallback, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { Pencil, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import {
  deleteSkill,
  getSettings,
  getSkill,
  initSkill,
  listSkills,
  updateSkill,
  validateSkillId,
} from "../api/client";
import { EmptyState, Page, StatusBanner } from "../components/ui";
import { useI18n } from "../context/LocaleContext";

type SkillRow = {
  name: string;
  description: string;
  path: string;
  source?: string;
};

export function SkillsPage() {
  const { t } = useI18n();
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
  const [previewName, setPreviewName] = useState<string | null>(null);
  const [previewBody, setPreviewBody] = useState("");
  const [msgOk, setMsgOk] = useState(false);
  const [workspaceSkillsRoot, setWorkspaceSkillsRoot] = useState("");

  const canMutateSkill = (row: SkillRow) => {
    if (row.source === "plugin") return false;
    const root = workspaceSkillsRoot.replace(/\\/g, "/");
    if (!root) return row.source !== "plugin";
    const normalizedPath = row.path.replace(/\\/g, "/");
    return normalizedPath.includes(`${root}/.agent/skills/`);
  };

  const setStatusMsg = (text: string, ok = false) => {
    setMsg(text);
    setMsgOk(ok);
  };

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const [skills, settings] = await Promise.all([listSkills(), getSettings()]);
      setRows(skills);
      const root = String(settings.workspace_root || "").replace(/\\/g, "/");
      setSkillsDir(root ? `${root}/.agent/skills` : ".agent/skills");
      setWorkspaceSkillsRoot(root);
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
      setStatusMsg(idError === "Enter a skill-id" ? t("errors.enterSkillId") : t("errors.invalidSkillId"));
      return;
    }
    try {
      await initSkill(name.trim(), desc.trim());
      setStatusMsg(t("skills.created", { name: name.trim() }), true);
      setName("");
      setDesc("");
      await reload();
    } catch (e) {
      setStatusMsg(String(e));
    }
  };

  const openPreview = async (skillName: string) => {
    if (previewName === skillName) {
      setPreviewName(null);
      return;
    }
    try {
      const detail = await getSkill(skillName);
      setPreviewName(skillName);
      setPreviewBody(detail.body || "");
    } catch (e) {
      setStatusMsg(String(e));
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
      setStatusMsg(String(e));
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
      setStatusMsg(t("skills.updated", { name: editing }), true);
      setEditing(null);
      await reload();
    } catch (e) {
      setStatusMsg(String(e));
    }
  };

  const onDelete = async (skillName: string) => {
    if (!window.confirm(t("skills.deleteConfirm", { name: skillName }))) return;
    try {
      await deleteSkill(skillName);
      setStatusMsg(t("skills.deleted", { name: skillName }), true);
      if (editing === skillName) setEditing(null);
      await reload();
    } catch (e) {
      setStatusMsg(String(e));
    }
  };

  return (
    <Page title={t("skills.pageTitle")} subtitle={t("skills.pageSubtitle")}>
      <div className="flex flex-col h-full min-h-0 gap-4 overflow-y-auto pb-6">
        <section className="card p-4 shrink-0">
          <div className="mb-3">
            <h3 className="text-sm font-medium mb-1">{t("skills.newSkill.title")}</h3>
            <p className="text-xs text-muted leading-relaxed">
              {t("skills.newSkill.description", { dir: skillsDir || ".agent/skills" })}
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-[minmax(180px,240px)_1fr_auto] gap-3 items-end">
            <label className="block text-sm">
              <span className="text-muted block mb-1">{t("skills.fields.skillId")}</span>
              <input
                className="input"
                placeholder={t("skills.placeholders.skillId")}
                value={name}
                onChange={(e) => setName(e.target.value.toLowerCase())}
              />
            </label>
            <label className="block text-sm">
              <span className="text-muted block mb-1">{t("skills.fields.description")}</span>
              <input
                className="input"
                placeholder={t("skills.placeholders.description")}
                value={desc}
                onChange={(e) => setDesc(e.target.value)}
              />
            </label>
            <button className="btn w-full md:w-auto" onClick={() => void onInit()} disabled={!name.trim()}>
              {t("skills.initSkill")}
            </button>
          </div>
          {msg && (
            <p className={`text-xs mt-2 ${msgOk ? "text-accent" : "text-muted"}`}>{msg}</p>
          )}
        </section>

        <section className="flex-1 min-h-0 flex flex-col">
          <div className="flex items-center justify-between mb-3 shrink-0">
            <div>
              <h3 className="text-sm font-medium">{t("skills.loadedSkills")}</h3>
              <p className="text-xs text-muted">{t("skills.loadedSkillsCount", { count: rows.length })}</p>
            </div>
            <button className="btn-sm flex items-center gap-1" onClick={() => void reload()} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              {t("skills.refresh")}
            </button>
          </div>

          {rows.length === 0 && !loading ? (
            <EmptyState
              icon={<Sparkles className="w-5 h-5" />}
              title={t("skills.empty")}
              description={t("skills.newSkill.description", { dir: skillsDir || ".agent/skills" })}
            />
          ) : (
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-3 content-start">
              {rows.map((r) => {
                const mutable = canMutateSkill(r);
                return (
                <li key={r.name} className="card p-4 hover:border-border transition-colors">
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <button
                      type="button"
                      className="font-medium text-base text-left hover:text-accent"
                      onClick={() => void openPreview(r.name)}
                    >
                      {r.name}
                    </button>
                    {r.source && (
                      <span className="shrink-0 text-[11px] px-2 py-0.5 rounded-pill bg-card-elevated text-muted">
                        {r.source}
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-foreground-muted line-clamp-3">{r.description || t("skills.noDescription")}</p>
                  {previewName === r.name && previewBody && (
                    <pre className="mt-2 text-[11px] text-muted whitespace-pre-wrap font-mono max-h-32 overflow-y-auto bg-card-elevated rounded-control p-2 border-0">
                      {previewBody.slice(0, 400)}
                      {previewBody.length > 400 ? "…" : ""}
                    </pre>
                  )}
                  <p className="text-[11px] text-muted mt-3 truncate font-mono" title={r.path}>
                    {r.path}
                  </p>
                  <div className="flex gap-2 mt-3">
                    <button
                      className="btn-sm flex items-center gap-1"
                      onClick={() => void openEdit(r.name)}
                      disabled={editLoading || !mutable}
                      title={mutable ? t("skills.editTooltip") : t("skills.pluginOrExternalNoEdit")}
                    >
                      <Pencil className="w-3.5 h-3.5" />
                      {t("skills.edit")}
                    </button>
                    <button
                      className="btn-sm flex items-center gap-1 text-red-400 hover:text-red-300 disabled:opacity-40"
                      onClick={() => void onDelete(r.name)}
                      disabled={!mutable}
                      title={mutable ? t("skills.deleteTooltip") : t("skills.pluginOrExternalNoDelete")}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      {t("skills.delete")}
                    </button>
                  </div>
                </li>
              );})}
            </ul>
          )}
        </section>
      </div>

      {editing && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card rounded-card shadow-overlay-panel border-0 w-full max-w-2xl max-h-[90vh] flex flex-col">
            <div className="p-4 border-b border-border shrink-0">
              <h3 className="font-semibold">{t("skills.editTitle", { name: editing })}</h3>
            </div>
            <div className="p-4 space-y-3 overflow-y-auto flex-1 min-h-0">
              <label className="block text-sm">
                <span className="text-muted block mb-1">{t("skills.fields.description")}</span>
                <input className="input" value={editDesc} onChange={(e) => setEditDesc(e.target.value)} />
              </label>
              <label className="block text-sm">
                <span className="text-muted block mb-1">{t("skills.fields.keywords")}</span>
                <input
                  className="input"
                  value={editKeywords}
                  onChange={(e) => setEditKeywords(e.target.value)}
                  placeholder={t("skills.placeholders.keywords")}
                />
              </label>
              <label className="block text-sm">
                <span className="text-muted block mb-1">{t("skills.fields.skillBody")}</span>
                <textarea
                  className="input min-h-[240px] font-mono text-xs"
                  value={editBody}
                  onChange={(e) => setEditBody(e.target.value)}
                />
              </label>
            </div>
            <div className="p-4 border-t border-border flex gap-2 shrink-0">
              <button className="flex-1 py-2 border border-border rounded-control hover:bg-card-elevated" onClick={() => setEditing(null)}>
                {t("common.cancel")}
              </button>
              <button className="flex-1 py-2 bg-accent text-on-accent rounded-control hover:bg-accent-dim" onClick={() => void saveEdit()}>
                {t("common.save")}
              </button>
            </div>
          </div>
        </div>
      )}
    </Page>
  );
}
