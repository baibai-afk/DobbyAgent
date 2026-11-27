import { useEffect, useState } from "react";
import { CustomModelEntry, getSettings, patchSettings, testModel } from "../api/client";
import { EnvConfigPanel } from "../components/EnvConfigPanel";
import { Page } from "../components/ui";
import { useI18n } from "../context/LocaleContext";
import { AppearanceSection, LanguageSection } from "./settings/GeneralSection";
import { WorkspaceSection } from "./settings/WorkspaceSection";
import { ModelSection } from "./settings/ModelSection";
import { SecuritySection } from "./settings/SecuritySection";
import { CapabilitiesSection } from "./settings/CapabilitiesSection";
import { ContextMenuSection } from "./settings/ContextMenuSection";
import { ClipboardSection } from "./settings/ClipboardSection";
import { ShortcutsSection } from "./settings/ShortcutsSection";
import { WindowAwarenessSection } from "./settings/WindowAwarenessSection";
import { CustomModelsSection } from "./settings/CustomModelsSection";
import {
  EMPTY_DRAFT,
  PRESETS,
  PROVIDERS,
  toDraft,
  type CapabilitiesConfig,
  type CustomModelDraft,
  type KeyStatus,
  type ModelTestLine,
  type SecurityConfig,
} from "./settings/types";

export function SettingsPage() {
  const { locale, t } = useI18n();
  const [keys, setKeys] = useState<Record<string, KeyStatus>>({});
  const [inputs, setInputs] = useState<Record<string, string>>({
    openai: "",
    anthropic: "",
    deepseek: "",
  });
  const [model, setModel] = useState("");
  const [shellTimeout, setShellTimeout] = useState(30);
  const [models, setModels] = useState<string[]>([]);
  const [customModels, setCustomModels] = useState<CustomModelDraft[]>([]);
  const [draft, setDraft] = useState<CustomModelDraft>(EMPTY_DRAFT);
  const [msg, setMsg] = useState("");
  const [testResults, setTestResults] = useState<ModelTestLine[]>([]);
  const [testing, setTesting] = useState(false);
  const [skillsAutoCreate, setSkillsAutoCreate] = useState(true);
  const [skillsAutoCreateConfirm, setSkillsAutoCreateConfirm] = useState(true);
  const [subagentMaxParallel, setSubagentMaxParallel] = useState(3);
  const [subagentTimeoutS, setSubagentTimeoutS] = useState(600);
  const [stepLimitEnabled, setStepLimitEnabled] = useState(false);
  const [maxSteps, setMaxSteps] = useState(15);
  const [security, setSecurity] = useState<SecurityConfig>({
    require_tool_approval: true,
    approval_auto_allow_file_edits: true,
    session_trust_approvals: true,
    http_require_approval: false,
  });
  const [whitelistText, setWhitelistText] = useState("");
  const [securityMsg, setSecurityMsg] = useState("");
  const [securitySaving, setSecuritySaving] = useState(false);
  const [workspaceRoot, setWorkspaceRoot] = useState("");
  const [recentWorkspaces, setRecentWorkspaces] = useState<string[]>([]);
  const [workspaceInput, setWorkspaceInput] = useState("");
  const [capabilities, setCapabilities] = useState<CapabilitiesConfig>({
    git_tools_enabled: true,
    delivery_gate_enabled: true,
    delivery_gate_reviewer_enabled: true,
  });
  const [gitAvailable, setGitAvailable] = useState(true);
  const [capSaving, setCapSaving] = useState(false);
  const [capMsg, setCapMsg] = useState("");

  const reload = () =>
    getSettings().then((s) => {
      setKeys((s.api_keys as Record<string, KeyStatus>) || {});
      setModel(String(s.default_model || ""));
      setShellTimeout(Number(s.shell_timeout) > 0 ? Number(s.shell_timeout) : 30);
      setModels((s.models as string[]) || []);
      setCustomModels(((s.custom_models as CustomModelEntry[]) || []).map(toDraft));
      setSkillsAutoCreate(s.skills_auto_create !== false);
      setSkillsAutoCreateConfirm(s.skills_auto_create_confirm !== false);
      setSubagentMaxParallel(
        Number(s.subagent_max_parallel) > 0 ? Number(s.subagent_max_parallel) : 3
      );
      setSubagentTimeoutS(
        Number.isFinite(Number(s.subagent_timeout_s)) ? Number(s.subagent_timeout_s) : 600
      );
      setStepLimitEnabled(Boolean(s.step_limit_enabled));
      setMaxSteps(Number(s.max_steps) > 0 ? Number(s.max_steps) : 15);
      setCapabilities({
        git_tools_enabled: s.git_tools_enabled !== false,
        delivery_gate_enabled: s.delivery_gate_enabled !== false,
        delivery_gate_reviewer_enabled: s.delivery_gate_reviewer_enabled !== false,
      });
      setGitAvailable(s.git_available !== false);
      setSecurity({
        require_tool_approval: s.require_tool_approval !== false,
        approval_auto_allow_file_edits: s.approval_auto_allow_file_edits !== false,
        session_trust_approvals: s.session_trust_approvals !== false,
        http_require_approval: s.http_require_approval === true,
      });
      setWhitelistText(
        Array.isArray(s.command_whitelist)
          ? (s.command_whitelist as string[]).join(", ")
          : String(s.command_whitelist || "")
      );
      const ws = String(s.workspace_root || "");
      setWorkspaceRoot(ws);
      setWorkspaceInput(ws);
      setRecentWorkspaces((s.recent_workspaces as string[]) || []);
    });

  useEffect(() => {
    reload().catch(() => {});
    // Desktop-shell configs (context menu, clipboard, shortcuts, window awareness)
    // are owned by their own section components.
  }, []);

  const saveWorkspace = async (path: string) => {
    const trimmed = path.trim();
    if (!trimmed) {
      setMsg(t("settings.desktop.messages.enterValidPath"));
      return;
    }
    try {
      await patchSettings({ workspace_root: trimmed });
      await reload();
      setMsg(t("settings.desktop.messages.workspaceUpdated"));
    } catch (e) {
      setMsg(String(e));
    }
  };

  const pickWorkspaceFolder = async () => {
    if (window.orionDesktop?.pickFolder) {
      const folder = await window.orionDesktop.pickFolder();
      if (folder) await saveWorkspace(folder);
      return;
    }
    const manual = window.prompt(t("settings.desktop.messages.enterWorkspacePath"), workspaceRoot);
    if (manual?.trim()) await saveWorkspace(manual.trim());
  };

  const save = async () => {
    const body: Record<string, unknown> = {};
    for (const p of PROVIDERS) {
      const value = inputs[p.id]?.trim();
      if (value) body[p.field] = value;
    }
    if (model) body.default_model = model;
    if (shellTimeout > 0) body.shell_timeout = shellTimeout;
    body.skills_auto_create = skillsAutoCreate;
    body.skills_auto_create_confirm = skillsAutoCreateConfirm;
    body.subagent_max_parallel = subagentMaxParallel;
    body.subagent_timeout_s = subagentTimeoutS;
    body.step_limit_enabled = stepLimitEnabled;
    if (stepLimitEnabled && maxSteps >= 5 && maxSteps <= 50) body.max_steps = maxSteps;
    body.custom_models = customModels.map((item) => ({
      model: item.model.trim(),
      label: item.label.trim(),
      api_base: item.api_base.trim(),
      ...(item.api_key.trim() ? { api_key: item.api_key.trim() } : {}),
    }));

    if (
      !Object.keys(body).some((k) => k !== "custom_models") &&
      customModels.length === 0
    ) {
      setMsg(t("settings.desktop.messages.provideAtLeastOne"));
      return;
    }

    try {
      await patchSettings(body);
      setInputs({ openai: "", anthropic: "", deepseek: "" });
      await reload();
      setTesting(true);
      const lines: ModelTestLine[] = [];
      if (model) {
        const result = await testModel({ model, locale });
        lines.push({
          model,
          ok: result.ok,
          detail: result.ok
            ? result.reply || t("settings.desktop.messages.ok")
            : result.error || t("settings.desktop.messages.connectionFailed"),
          elapsedMs: result.elapsed_ms,
        });
      }
      for (const item of customModels) {
        const result = await testModel({
          model: item.model,
          api_base: item.api_base || undefined,
          api_key: item.api_key || undefined,
          locale,
        });
        lines.push({
          model: item.label || item.model,
          ok: result.ok,
          detail: result.ok
            ? result.reply || t("settings.desktop.messages.ok")
            : result.error || t("settings.desktop.messages.connectionFailed"),
          elapsedMs: result.elapsed_ms,
        });
      }
      setTestResults(lines);
      const failed = lines.filter((line) => !line.ok);
      if (failed.length) {
        setMsg(t("settings.desktop.messages.savedWithFailures", { count: failed.length }));
      } else if (lines.length) {
        setMsg(t("settings.desktop.messages.savedModelsOk"));
      } else {
        setMsg(t("settings.desktop.messages.saved"));
      }
    } catch (e) {
      setMsg(String(e));
    } finally {
      setTesting(false);
    }
  };

  /** Probe the currently selected default model without saving anything. */
  const testDefaultModel = async () => {
    if (!model) return;
    setTesting(true);
    setMsg("");
    try {
      const result = await testModel({ model, locale });
      setTestResults([
        {
          model,
          ok: result.ok,
          detail: result.ok
            ? result.reply || t("settings.desktop.messages.ok")
            : result.error || t("settings.desktop.messages.connectionFailed"),
          elapsedMs: result.elapsed_ms,
        },
      ]);
    } catch (e) {
      setTestResults([{ model, ok: false, detail: String(e) }]);
    } finally {
      setTesting(false);
    }
  };

  const saveSecurity = async () => {
    const tokens = whitelistText
      .split(/[\n,]/)
      .map((item) => item.trim().toLowerCase())
      .filter(Boolean);
    if (!tokens.length) {
      setSecurityMsg(t("settings.security.whitelistRequired"));
      return;
    }
    setSecuritySaving(true);
    setSecurityMsg("");
    try {
      await patchSettings({
        require_tool_approval: security.require_tool_approval,
        approval_auto_allow_file_edits: security.approval_auto_allow_file_edits,
        session_trust_approvals: security.session_trust_approvals,
        http_require_approval: security.http_require_approval,
        command_whitelist: tokens.join(", "),
      });
      await reload();
      setSecurityMsg(t("settings.security.saved"));
    } catch (e) {
      setSecurityMsg(String(e));
    } finally {
      setSecuritySaving(false);
    }
  };

  const saveCapabilities = async (next: CapabilitiesConfig) => {
    setCapabilities(next);
    setCapSaving(true);
    setCapMsg("");
    try {
      await patchSettings(next);
      await reload();
      setCapMsg(t("settings.capabilities.saved"));
    } catch (e) {
      setCapMsg(String(e));
    } finally {
      setCapSaving(false);
    }
  };

  const addCustomModel = () => {
    const modelId = draft.model.trim();
    if (!modelId) return;
    const next: CustomModelDraft = {
      model: modelId,
      label: draft.label.trim(),
      api_base: draft.api_base.trim(),
      api_key: draft.api_key.trim(),
    };
    setCustomModels((prev) => {
      const rest = prev.filter((item) => item.model !== modelId);
      return [...rest, next];
    });
    setDraft(EMPTY_DRAFT);
  };

  const removeCustomModel = (modelId: string) => {
    setCustomModels((prev) => prev.filter((item) => item.model !== modelId));
  };

  const applyPreset = (preset: (typeof PRESETS)[number]) => {
    setDraft({
      model: preset.model,
      label: preset.label,
      api_base: preset.api_base,
      api_key: preset.api_key,
    });
  };

  return (
    <Page title={t("settings.pageTitle")} subtitle={t("settings.pageSubtitle")}>
      <p className="text-sm text-muted mb-4">{t("settings.pageIntro")}</p>
      <div className="max-w-3xl space-y-6 pr-1 pb-4">
        <AppearanceSection />

        <LanguageSection />

        <WorkspaceSection
          workspaceInput={workspaceInput}
          setWorkspaceInput={setWorkspaceInput}
          workspaceRoot={workspaceRoot}
          recentWorkspaces={recentWorkspaces}
          onPickFolder={pickWorkspaceFolder}
          onApply={saveWorkspace}
        />

        <EnvConfigPanel />

        <div className="space-y-4">
          <ModelSection
            keys={keys}
            inputs={inputs}
            setInputs={setInputs}
            model={model}
            setModel={setModel}
            models={models}
            testing={testing}
            onTestDefault={testDefaultModel}
            shellTimeout={shellTimeout}
            setShellTimeout={setShellTimeout}
            skillsAutoCreate={skillsAutoCreate}
            setSkillsAutoCreate={setSkillsAutoCreate}
            skillsAutoCreateConfirm={skillsAutoCreateConfirm}
            setSkillsAutoCreateConfirm={setSkillsAutoCreateConfirm}
            stepLimitEnabled={stepLimitEnabled}
            setStepLimitEnabled={setStepLimitEnabled}
            maxSteps={maxSteps}
            setMaxSteps={setMaxSteps}
            subagentMaxParallel={subagentMaxParallel}
            setSubagentMaxParallel={setSubagentMaxParallel}
            subagentTimeoutS={subagentTimeoutS}
            setSubagentTimeoutS={setSubagentTimeoutS}
          />

          <SecuritySection
            security={security}
            setSecurity={setSecurity}
            whitelistText={whitelistText}
            setWhitelistText={setWhitelistText}
            securitySaving={securitySaving}
            securityMsg={securityMsg}
            onSave={saveSecurity}
          />

          <CapabilitiesSection
            capabilities={capabilities}
            capSaving={capSaving}
            gitAvailable={gitAvailable}
            capMsg={capMsg}
            onSave={saveCapabilities}
          />

          <ContextMenuSection />

          <ClipboardSection />

          <ShortcutsSection />

          <WindowAwarenessSection />

          <CustomModelsSection
            draft={draft}
            setDraft={setDraft}
            customModels={customModels}
            onAdd={addCustomModel}
            onRemove={removeCustomModel}
            onApplyPreset={applyPreset}
          />

          <button type="button" className="btn" onClick={() => void save()} disabled={testing}>
            {testing ? t("settings.desktop.messages.saving") : t("settings.desktop.messages.save")}
          </button>
          {msg && <p className="text-sm text-muted">{msg}</p>}
          {testResults.length > 0 && (
            <ul className="text-sm space-y-1 rounded-control p-3 bg-card-elevated border-0">
              {testResults.map((line) => (
                <li key={line.model} className={line.ok ? "text-accent" : "text-red-300"}>
                  {line.ok ? "✓" : "✗"} {line.model}
                  {line.elapsedMs !== undefined && (
                    <span className="text-xs text-muted ml-2">{line.elapsedMs} ms</span>
                  )}
                  <span className="text-xs text-muted ml-2">{line.detail}</span>
                </li>
              ))}
            </ul>
          )}

          <div className="pt-6 border-t border-border text-sm text-muted">
            <span>{t("settings.appVersionLabel", { version: __APP_VERSION__ })}</span>
          </div>
        </div>
      </div>
    </Page>
  );
}
