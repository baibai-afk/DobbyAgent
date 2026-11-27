import { useEffect, useState } from "react";
import { FieldLabel } from "../../components/ui";
import { useI18n } from "../../context/LocaleContext";
import type { ContextMenuConfig, PinnedContextTemplate } from "./types";

/** Desktop shell: Windows Explorer context-menu integration. Owns its own config state. */
export function ContextMenuSection() {
  const { t } = useI18n();
  const [ctxMenu, setCtxMenu] = useState<ContextMenuConfig | null>(null);
  const [ctxMenuMsg, setCtxMenuMsg] = useState("");
  const [newTemplate, setNewTemplate] = useState<PinnedContextTemplate>(() => ({
    id: "",
    label: "",
    prompt: t("settings.desktop.messages.templatePrompt", { paths: "{paths}" }),
    enabled: true,
  }));
  const [newKbCollection, setNewKbCollection] = useState("");

  useEffect(() => {
    void window.orionDesktop?.getContextMenuConfig?.().then(setCtxMenu).catch(() => {});
  }, []);

  const saveContextMenu = async () => {
    if (!ctxMenu || !window.orionDesktop?.setContextMenuConfig) return;
    setCtxMenuMsg("");
    const result = await window.orionDesktop.setContextMenuConfig(ctxMenu);
    setCtxMenuMsg(
      result.ok
        ? t("settings.desktop.contextMenu.contextMenuUpdated")
        : result.output || t("settings.desktop.contextMenu.registrationFailed")
    );
  };

  const addPinnedTemplate = () => {
    if (!ctxMenu) return;
    const id = newTemplate.id.trim();
    const label = newTemplate.label.trim();
    const prompt = newTemplate.prompt.trim();
    if (!id || !label || !prompt) return;
    if (ctxMenu.pinnedTemplates.length >= 5) {
      setCtxMenuMsg(t("settings.desktop.contextMenu.maxTemplates"));
      return;
    }
    setCtxMenu({
      ...ctxMenu,
      pinnedTemplates: [...ctxMenu.pinnedTemplates, { id, label, prompt, enabled: true }],
    });
    setNewTemplate({ id: "", label: "", prompt: t("settings.desktop.messages.templatePrompt", { paths: "{paths}" }), enabled: true });
  };

  const removePinnedTemplate = (id: string) => {
    if (!ctxMenu) return;
    setCtxMenu({
      ...ctxMenu,
      pinnedTemplates: ctxMenu.pinnedTemplates.filter((t) => t.id !== id),
    });
  };

  const addKbCollectionPin = () => {
    if (!ctxMenu) return;
    const name = newKbCollection.trim();
    if (!name) return;
    if (ctxMenu.kbCollections.includes(name)) return;
    setCtxMenu({ ...ctxMenu, kbCollections: [...ctxMenu.kbCollections, name] });
    setNewKbCollection("");
  };

  if (!(window.orionDesktop && ctxMenu)) return null;

  return (
    <div className="space-y-3 rounded-control bg-card p-4 border-0 shadow-card-inset">
      <p className="text-sm font-medium">{t("settings.desktop.contextMenu.title")}</p>
      <p className="text-xs text-muted">
        {t("settings.desktop.contextMenu.description")}
      </p>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={ctxMenu.enabled}
          onChange={(e) => setCtxMenu({ ...ctxMenu, enabled: e.target.checked })}
        />
        {t("settings.desktop.contextMenu.enable")}
      </label>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
        {(
          [
            ["quick", "quick"],
            ["code_audit", "codeAudit"],
            ["readme", "readme"],
            ["batch_summary", "batchSummary"],
            ["kb_pick", "kbPick"],
          ] as const
        ).map(([key, labelKey]) => (
          <label key={key} className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={ctxMenu.builtIn[key]}
              onChange={(e) =>
                setCtxMenu({
                  ...ctxMenu,
                  builtIn: { ...ctxMenu.builtIn, [key]: e.target.checked },
                })
              }
            />
            {t(`settings.desktop.contextMenu.${labelKey}`)}
          </label>
        ))}
      </div>

      <div className="space-y-2">
        <FieldLabel>{t("settings.desktop.contextMenu.pinnedKb")}</FieldLabel>
        <div className="flex flex-wrap gap-2">
          {ctxMenu.kbCollections.map((name) => (
            <span key={name} className="tag-muted inline-flex items-center gap-1">
              {name}
              <button
                type="button"
                className="text-muted hover:text-red-400"
                onClick={() =>
                  setCtxMenu({
                    ...ctxMenu,
                    kbCollections: ctxMenu.kbCollections.filter((n) => n !== name),
                  })
                }
              >
                ×
              </button>
            </span>
          ))}
        </div>
        <div className="flex gap-2">
          <input
            className="input flex-1"
            placeholder={t("settings.desktop.contextMenu.collectionPlaceholder")}
            value={newKbCollection}
            onChange={(e) => setNewKbCollection(e.target.value)}
          />
          <button type="button" className="btn-sm" onClick={addKbCollectionPin}>
            {t("settings.desktop.contextMenu.add")}
          </button>
        </div>
      </div>

      <div className="space-y-2">
        <FieldLabel>{t("settings.desktop.contextMenu.pinnedTemplates", { paths: "{paths}" })}</FieldLabel>
        {ctxMenu.pinnedTemplates.map((tpl) => (
          <div key={tpl.id} className="rounded-control bg-card-elevated p-2 text-xs space-y-1">
            <div className="flex justify-between gap-2">
              <span className="font-medium text-foreground">{tpl.label}</span>
              <button
                type="button"
                className="text-red-400 hover:underline"
                onClick={() => removePinnedTemplate(tpl.id)}
              >
                {t("settings.desktop.contextMenu.delete")}
              </button>
            </div>
            <div className="text-muted font-mono">{tpl.id}</div>
          </div>
        ))}
        <input
          className="input text-sm"
          placeholder={t("settings.desktop.contextMenu.templateIdPlaceholder")}
          value={newTemplate.id}
          onChange={(e) => setNewTemplate((p) => ({ ...p, id: e.target.value }))}
        />
        <input
          className="input text-sm"
          placeholder={t("settings.desktop.contextMenu.menuLabelPlaceholder")}
          value={newTemplate.label}
          onChange={(e) => setNewTemplate((p) => ({ ...p, label: e.target.value }))}
        />
        <textarea
          className="input min-h-[56px] text-sm"
          placeholder={t("settings.desktop.contextMenu.promptTemplatePlaceholder")}
          value={newTemplate.prompt}
          onChange={(e) => setNewTemplate((p) => ({ ...p, prompt: e.target.value }))}
        />
        <button type="button" className="btn-sm" onClick={addPinnedTemplate}>
          {t("settings.desktop.contextMenu.addTemplate")}
        </button>
      </div>

      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-sm" onClick={() => void saveContextMenu()}>
          {t("settings.desktop.contextMenu.saveAndRefresh")}
        </button>
        <button
          type="button"
          className="btn-sm"
          onClick={() =>
            void window.orionDesktop?.registerContextMenu?.().then((r) =>
              setCtxMenuMsg(r.ok ? t("settings.desktop.contextMenu.registered") : r.output)
            )
          }
        >
          {t("settings.desktop.contextMenu.registerOnly")}
        </button>
        <button
          type="button"
          className="btn-sm"
          onClick={() =>
            void window.orionDesktop?.unregisterContextMenu?.().then((r) =>
              setCtxMenuMsg(r.ok ? t("settings.desktop.contextMenu.unregistered") : r.output)
            )
          }
        >
          {t("settings.desktop.contextMenu.unregister")}
        </button>
      </div>
      {ctxMenuMsg ? <p className="text-xs text-muted whitespace-pre-wrap">{ctxMenuMsg}</p> : null}
    </div>
  );
}
