import { useEffect, useState } from "react";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FieldLabel } from "../../components/ui";
import { useClipboardCapture } from "../../context/ClipboardCaptureContext";
import { useI18n } from "../../context/LocaleContext";
import type { ClipboardCaptureConfig, ClipboardCustomRule } from "./types";

/** Desktop shell: clipboard capture config (suggest / auto modes, custom rules). */
export function ClipboardSection() {
  const { t } = useI18n();
  const [clipCfg, setClipCfg] = useState<ClipboardCaptureConfig | null>(null);
  const [clipMsg, setClipMsg] = useState("");
  const [clipEnableConfirm, setClipEnableConfirm] = useState(false);
  const [clipAutoConfirm, setClipAutoConfirm] = useState(false);
  const [newClipRule, setNewClipRule] = useState<ClipboardCustomRule>(() => ({
    id: "",
    name: "",
    pattern: "",
    action: "prompt",
    promptTemplate: t("settings.desktop.messages.clipRulePrompt", { text: "{text}" }),
    enabled: true,
  }));
  const clipCapture = useClipboardCapture();

  useEffect(() => {
    void window.orionDesktop?.getClipboardCaptureConfig?.().then(setClipCfg).catch(() => {});
  }, []);

  const saveClipboardCapture = async (next: ClipboardCaptureConfig) => {
    if (!window.orionDesktop?.setClipboardCaptureConfig) return;
    setClipMsg("");
    const saved = await window.orionDesktop.setClipboardCaptureConfig(next);
    setClipCfg(saved);
    await clipCapture.refreshConfig();
    setClipMsg(t("settings.desktop.clipboard.saved"));
  };

  const requestEnableClipboard = (checked: boolean) => {
    if (!clipCfg) return;
    if (checked && !clipCfg.enabled) {
      setClipEnableConfirm(true);
      return;
    }
    void saveClipboardCapture({ ...clipCfg, enabled: checked });
  };

  const confirmEnableClipboard = () => {
    if (!clipCfg) return;
    setClipEnableConfirm(false);
    void saveClipboardCapture({ ...clipCfg, enabled: true });
  };

  const requestAutoMode = () => {
    if (!clipCfg) return;
    if (clipCfg.mode === "auto") return;
    setClipAutoConfirm(true);
  };

  const confirmAutoMode = () => {
    if (!clipCfg) return;
    setClipAutoConfirm(false);
    void saveClipboardCapture({ ...clipCfg, mode: "auto" });
  };

  const addClipRule = () => {
    if (!clipCfg) return;
    const id = newClipRule.id.trim() || `rule_${Date.now()}`;
    const name = newClipRule.name.trim();
    const pattern = newClipRule.pattern.trim();
    if (!name || !pattern) return;
    if (clipCfg.customRules.length >= 10) {
      setClipMsg(t("settings.desktop.clipboard.maxRules"));
      return;
    }
    setClipCfg({
      ...clipCfg,
      customRules: [
        ...clipCfg.customRules,
        {
          id,
          name,
          pattern,
          action: newClipRule.action,
          promptTemplate: newClipRule.promptTemplate,
          templateId: newClipRule.templateId,
          enabled: true,
        },
      ],
    });
    setNewClipRule({
      id: "",
      name: "",
      pattern: "",
      action: "prompt",
      promptTemplate: t("settings.desktop.messages.clipRulePrompt", { text: "{text}" }),
      enabled: true,
    });
  };

  const removeClipRule = (id: string) => {
    if (!clipCfg) return;
    setClipCfg({
      ...clipCfg,
      customRules: clipCfg.customRules.filter((r) => r.id !== id),
    });
  };

  if (!(window.orionDesktop && clipCfg)) return null;

  return (
    <>
      <div className="space-y-3 rounded-control bg-card p-4 border-0 shadow-card-inset">
        <div>
          <p className="text-sm font-medium">{t("settings.desktop.clipboard.title")}</p>
          <p className="text-xs text-muted mt-1 leading-relaxed">
            {t("settings.desktop.clipboard.description")}
          </p>
        </div>

        <div className="rounded-control bg-card-elevated p-3 text-xs text-muted space-y-2 leading-relaxed">
          <p className="text-foreground font-medium text-sm">{t("settings.desktop.clipboard.howItWorks")}</p>
          <ul className="list-disc pl-4 space-y-1">
            <li>{t("settings.desktop.clipboard.how1")}</li>
            <li>{t("settings.desktop.clipboard.how2")}</li>
            <li>{t("settings.desktop.clipboard.how3")}</li>
            <li>{t("settings.desktop.clipboard.how4")}</li>
          </ul>
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={clipCfg.enabled}
            onChange={(e) => requestEnableClipboard(e.target.checked)}
          />
          {t("settings.desktop.clipboard.enable")}
        </label>
        {clipCfg.enabled ? (
          <>
            <div className="space-y-3 text-sm">
              <p className="text-xs text-muted">{t("settings.desktop.clipboard.chooseMode")}</p>
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  name="clip-mode"
                  className="mt-0.5"
                  checked={clipCfg.mode === "recommend"}
                  onChange={() =>
                    setClipCfg({ ...clipCfg, mode: "recommend" })
                  }
                />
                <span>
                  <span className="block font-medium">{t("settings.desktop.clipboard.suggestMode")}</span>
                  <span className="block text-xs text-muted mt-0.5">
                    {t("settings.desktop.clipboard.suggestModeDesc")}
                  </span>
                </span>
              </label>
              <label className="flex items-start gap-2">
                <input
                  type="radio"
                  name="clip-mode"
                  className="mt-0.5"
                  checked={clipCfg.mode === "auto"}
                  onChange={() => requestAutoMode()}
                />
                <span>
                  <span className="block font-medium">{t("settings.desktop.clipboard.fullAutoMode")}</span>
                  <span className="block text-xs text-muted mt-0.5">
                    {t("settings.desktop.clipboard.fullAutoModeDesc")}
                  </span>
                </span>
              </label>
            </div>
            <div className="space-y-2">
              <FieldLabel>{t("settings.desktop.clipboard.builtInCategories")}</FieldLabel>
              <p className="text-xs text-muted">
                {t("settings.desktop.clipboard.builtInHint")}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
              {(
                [
                  ["code", "catCode"],
                  ["stack_trace", "catStack"],
                  ["file_path", "catPath"],
                  ["url", "catUrl"],
                  ["long_text", "catLong"],
                ] as const
              ).map(([key, keyPrefix]) => (
                <label key={key} className="flex items-start gap-2 rounded-control bg-card-elevated p-2">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={clipCfg.builtIn[key]}
                    onChange={(e) =>
                      setClipCfg({
                        ...clipCfg,
                        builtIn: { ...clipCfg.builtIn, [key]: e.target.checked },
                      })
                    }
                  />
                  <span>
                    <span className="block">{t(`settings.desktop.clipboard.${keyPrefix}`)}</span>
                    <span className="block text-xs text-muted mt-0.5">
                      {t(`settings.desktop.clipboard.${keyPrefix}Hint`)}
                    </span>
                  </span>
                </label>
              ))}
              </div>
            </div>
            <div className="space-y-2">
              <FieldLabel>{t("settings.desktop.clipboard.customRules", { text: "{text}", paths: "{paths}" })}</FieldLabel>
              <p className="text-xs text-muted leading-relaxed">
                {t("settings.desktop.clipboard.customRulesDesc", { text: "{text}", paths: "{paths}" })}
              </p>
              {clipCfg.customRules.map((rule) => (
                <div key={rule.id} className="rounded-control bg-card-elevated p-2 text-xs">
                  <div className="flex justify-between gap-2">
                    <span className="font-medium">{rule.name}</span>
                    <button
                      type="button"
                      className="text-red-400 hover:underline"
                      onClick={() => removeClipRule(rule.id)}
                    >
                      {t("settings.desktop.clipboard.delete")}
                    </button>
                  </div>
                  <div className="font-mono text-muted mt-1">{rule.pattern}</div>
                </div>
              ))}
              <input
                className="input text-sm"
                placeholder={t("settings.desktop.clipboard.ruleNamePlaceholder")}
                value={newClipRule.name}
                onChange={(e) => setNewClipRule((p) => ({ ...p, name: e.target.value }))}
              />
              <input
                className="input text-sm font-mono"
                placeholder={t("settings.desktop.clipboard.regexPlaceholder")}
                value={newClipRule.pattern}
                onChange={(e) => setNewClipRule((p) => ({ ...p, pattern: e.target.value }))}
              />
              <textarea
                className="input min-h-[56px] text-sm"
                placeholder={t("settings.desktop.clipboard.promptPlaceholder")}
                value={newClipRule.promptTemplate}
                onChange={(e) =>
                  setNewClipRule((p) => ({ ...p, promptTemplate: e.target.value }))
                }
              />
              <button type="button" className="btn-sm" onClick={addClipRule}>
                {t("settings.desktop.clipboard.addRule")}
              </button>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="btn-sm"
                onClick={() => void saveClipboardCapture(clipCfg)}
              >
                {t("settings.desktop.clipboard.saveCapture")}
              </button>
              <button
                type="button"
                className="btn-sm"
                onClick={() => void clipCapture.setPaused(!clipCfg.paused)}
              >
                {clipCfg.paused
                  ? t("settings.desktop.clipboard.resumeCapture")
                  : t("settings.desktop.clipboard.pauseCapture")}
              </button>
            </div>
          </>
        ) : null}
        {clipMsg ? <p className="text-xs text-muted">{clipMsg}</p> : null}
      </div>
      <ConfirmDialog
        open={clipEnableConfirm}
        title={t("settings.desktop.clipboard.enableConfirmTitle")}
        description={t("settings.desktop.clipboard.enableConfirmDesc")}
        confirmLabel={t("settings.desktop.clipboard.enableConfirmLabel")}
        onConfirm={confirmEnableClipboard}
        onCancel={() => setClipEnableConfirm(false)}
      />
      <ConfirmDialog
        open={clipAutoConfirm}
        title={t("settings.desktop.clipboard.autoConfirmTitle")}
        description={t("settings.desktop.clipboard.autoConfirmDesc")}
        confirmLabel={t("settings.desktop.clipboard.autoConfirmLabel")}
        onConfirm={confirmAutoMode}
        onCancel={() => setClipAutoConfirm(false)}
      />
    </>
  );
}
