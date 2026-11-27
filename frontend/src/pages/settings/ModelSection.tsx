import type { Dispatch, SetStateAction } from "react";
import { useI18n } from "../../context/LocaleContext";
import { PROVIDERS, type KeyStatus } from "./types";

export function ModelSection({
  keys,
  inputs,
  setInputs,
  model,
  setModel,
  models,
  testing,
  onTestDefault,
  shellTimeout,
  setShellTimeout,
  skillsAutoCreate,
  setSkillsAutoCreate,
  skillsAutoCreateConfirm,
  setSkillsAutoCreateConfirm,
  stepLimitEnabled,
  setStepLimitEnabled,
  maxSteps,
  setMaxSteps,
  subagentMaxParallel,
  setSubagentMaxParallel,
  subagentTimeoutS,
  setSubagentTimeoutS,
}: {
  keys: Record<string, KeyStatus>;
  inputs: Record<string, string>;
  setInputs: Dispatch<SetStateAction<Record<string, string>>>;
  model: string;
  setModel: (value: string) => void;
  models: string[];
  testing: boolean;
  onTestDefault: () => void;
  shellTimeout: number;
  setShellTimeout: (value: number) => void;
  skillsAutoCreate: boolean;
  setSkillsAutoCreate: (value: boolean) => void;
  skillsAutoCreateConfirm: boolean;
  setSkillsAutoCreateConfirm: (value: boolean) => void;
  stepLimitEnabled: boolean;
  setStepLimitEnabled: (value: boolean) => void;
  maxSteps: number;
  setMaxSteps: (value: number) => void;
  subagentMaxParallel: number;
  setSubagentMaxParallel: (value: number) => void;
  subagentTimeoutS: number;
  setSubagentTimeoutS: (value: number) => void;
}) {
  const { t } = useI18n();
  return (
    <>
      {PROVIDERS.map((p) => {
        const status = keys[p.id];
        return (
          <div key={p.id} className="space-y-2">
            {status?.configured && (
              <p className="status-banner status-banner-success">
                {t("settings.desktop.providerConfigured", { label: p.label, masked: status.masked ?? "" })}
              </p>
            )}
            <label className="block text-sm">
              {t("settings.desktop.apiKeyLabel", { label: p.label })}
              <span className="text-muted text-xs ml-2">{p.hint}</span>
              <input
                className="input mt-1"
                type="password"
                placeholder={p.placeholder}
                value={inputs[p.id]}
                onChange={(e) => setInputs((prev) => ({ ...prev, [p.id]: e.target.value }))}
              />
            </label>
          </div>
        );
      })}

      <label className="block text-sm">
        {t("settings.desktop.defaultModel")}
        <div className="flex items-center gap-2 mt-1">
          <select className="input" value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn-sm shrink-0 whitespace-nowrap"
            onClick={() => void onTestDefault()}
            disabled={testing || !model}
          >
            {testing ? t("settings.desktop.testing") : t("settings.desktop.testConnection")}
          </button>
        </div>
        <span className="text-muted text-xs mt-1 block">{t("settings.desktop.testConnectionHint")}</span>
      </label>

      <label className="block text-sm">
        {t("settings.desktop.commandTimeout")}
        <span className="text-muted text-xs ml-2">{t("settings.desktop.commandTimeoutHint")}</span>
        <input
          className="input mt-1"
          type="number"
          min={1}
          max={3600}
          value={shellTimeout}
          onChange={(e) => setShellTimeout(Math.max(1, Math.min(3600, Number(e.target.value) || 30)))}
        />
      </label>

      <div className="space-y-3 rounded-control bg-card p-4 border-0 shadow-card-inset">
        <p className="text-sm font-medium">{t("settings.desktop.behavior.title")}</p>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={skillsAutoCreate}
            onChange={(e) => setSkillsAutoCreate(e.target.checked)}
          />
          {t("settings.desktop.behavior.suggestSkill")}
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={skillsAutoCreateConfirm}
            onChange={(e) => setSkillsAutoCreateConfirm(e.target.checked)}
          />
          {t("settings.desktop.behavior.askBeforeSkill")}
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={stepLimitEnabled}
            onChange={(e) => setStepLimitEnabled(e.target.checked)}
          />
          {t("settings.stepLimitEnabled")}
          <span className="text-muted text-xs">{t("settings.stepLimitEnabledHint")}</span>
        </label>
        {stepLimitEnabled ? (
          <label className="block text-sm">
            {t("settings.maxSteps")}
            <span className="text-muted text-xs ml-2">{t("settings.maxStepsHint")}</span>
            <input
              className="input mt-1 w-28"
              type="number"
              min={5}
              max={50}
              value={maxSteps}
              onChange={(e) =>
                setMaxSteps(Math.max(5, Math.min(50, Number(e.target.value) || 15)))
              }
            />
          </label>
        ) : null}
        <label className="block text-sm">
          {t("settings.desktop.behavior.maxParallelSubAgents")}
          <span className="text-muted text-xs ml-2">1–8</span>
          <input
            className="input mt-1 w-28"
            type="number"
            min={1}
            max={8}
            value={subagentMaxParallel}
            onChange={(e) =>
              setSubagentMaxParallel(Math.max(1, Math.min(8, Number(e.target.value) || 3)))
            }
          />
        </label>
        <label className="block text-sm">
          {t("settings.desktop.behavior.subagentTimeBudget")}
          <span className="text-muted text-xs ml-2">{t("settings.desktop.behavior.subagentTimeBudgetHint")}</span>
          <input
            className="input mt-1 w-28"
            type="number"
            min={0}
            max={86400}
            value={subagentTimeoutS}
            onChange={(e) =>
              setSubagentTimeoutS(Math.max(0, Math.min(86400, Number(e.target.value) || 0)))
            }
          />
        </label>
      </div>
    </>
  );
}
