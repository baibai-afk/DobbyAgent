import { useEffect, useState } from "react";
import { FolderOpen } from "lucide-react";
import { CustomModelEntry, getSettings, patchSettings, testModel } from "../api/client";
import { FieldLabel, Page } from "../components/ui";

type KeyStatus = { configured?: boolean; masked?: string };

type CustomModelDraft = {
  model: string;
  label: string;
  api_base: string;
  api_key: string;
};

type ModelTestLine = { model: string; ok: boolean; detail: string };

const EMPTY_DRAFT: CustomModelDraft = {
  model: "",
  label: "",
  api_base: "",
  api_key: "",
};

const PROVIDERS = [
  {
    id: "openai",
    label: "OpenAI",
    field: "openai_api_key" as const,
    placeholder: "sk-...",
    hint: "GPT-4o / GPT-4o-mini 等",
  },
  {
    id: "anthropic",
    label: "Anthropic",
    field: "anthropic_api_key" as const,
    placeholder: "sk-ant-...",
    hint: "Claude 系列模型",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    field: "deepseek_api_key" as const,
    placeholder: "sk-...",
    hint: "DeepSeek Chat 等",
  },
];

const PRESETS: Array<CustomModelDraft & { title: string }> = [
  {
    title: "Ollama 本地",
    model: "ollama/llama3.2",
    label: "Ollama Llama3.2",
    api_base: "http://localhost:11434",
    api_key: "",
  },
  {
    title: "OpenRouter",
    model: "openrouter/meta-llama/llama-3.1-8b-instruct:free",
    label: "OpenRouter Llama",
    api_base: "https://openrouter.ai/api/v1",
    api_key: "",
  },
];

function toDraft(entry: CustomModelEntry): CustomModelDraft {
  return {
    model: entry.model,
    label: entry.label || "",
    api_base: entry.api_base || "",
    api_key: "",
  };
}

export function SettingsPage() {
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
  const [visionModel, setVisionModel] = useState("");
  const [effectiveVisionModel, setEffectiveVisionModel] = useState("");
  const [workspaceRoot, setWorkspaceRoot] = useState("");
  const [recentWorkspaces, setRecentWorkspaces] = useState<string[]>([]);
  const [workspaceInput, setWorkspaceInput] = useState("");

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
      setVisionModel(String(s.vision_model || ""));
      setEffectiveVisionModel(String(s.effective_vision_model || s.default_model || ""));
      const ws = String(s.workspace_root || "");
      setWorkspaceRoot(ws);
      setWorkspaceInput(ws);
      setRecentWorkspaces((s.recent_workspaces as string[]) || []);
    });

  useEffect(() => {
    reload().catch(() => {});
  }, []);

  const saveWorkspace = async (path: string) => {
    const trimmed = path.trim();
    if (!trimmed) {
      setMsg("请输入有效的工作目录路径");
      return;
    }
    try {
      await patchSettings({ workspace_root: trimmed });
      await reload();
      setMsg("工作目录已更新");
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
    const manual = window.prompt("输入 workspace 文件夹路径", workspaceRoot);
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
    body.vision_model = visionModel.trim();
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
      setMsg("请至少填写一项 API Key、选择默认模型、设置命令超时或管理自定义模型");
      return;
    }

    try {
      await patchSettings(body);
      setInputs({ openai: "", anthropic: "", deepseek: "" });
      await reload();
      setTesting(true);
      const lines: ModelTestLine[] = [];
      if (model) {
        const result = await testModel({ model });
        lines.push({
          model,
          ok: result.ok,
          detail: result.ok ? result.reply || "OK" : result.error || "连通失败",
        });
      }
      for (const item of customModels) {
        const result = await testModel({
          model: item.model,
          api_base: item.api_base || undefined,
          api_key: item.api_key || undefined,
        });
        lines.push({
          model: item.label || item.model,
          ok: result.ok,
          detail: result.ok ? result.reply || "OK" : result.error || "连通失败",
        });
      }
      setTestResults(lines);
      const failed = lines.filter((line) => !line.ok);
      if (failed.length) {
        setMsg(`已保存，${failed.length} 个模型连通失败`);
      } else if (lines.length) {
        setMsg("已保存，模型连通正常");
      } else {
        setMsg("已保存");
      }
    } catch (e) {
      setMsg(String(e));
    } finally {
      setTesting(false);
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
    <Page title="API 配置" subtitle="模型密钥、工作目录与 Agent 行为偏好。">
      <p className="text-sm text-muted mb-4">
        配置 LLM 提供商 API Key、默认模型与自定义模型。保存后会写入{" "}
        <code className="text-xs">.agent/settings.json</code> 并同步到项目根目录{" "}
        <code className="text-xs">.env</code>，供 CLI 与外部工具使用。
      </p>
      <div className="max-w-2xl space-y-6 pr-1 pb-4">
        <section className="card p-4 space-y-3">
          <h3 className="text-sm font-medium">工作目录</h3>
          <p className="text-xs text-muted">
            Agent 读写文件、技能与记忆的根目录。切换后建议新建任务。
          </p>
          <label className="block text-sm">
            <FieldLabel>当前路径</FieldLabel>
            <input
              className="input mt-1 font-mono text-xs"
              value={workspaceInput}
              onChange={(e) => setWorkspaceInput(e.target.value)}
              placeholder="D:\projects\my-app"
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void pickWorkspaceFolder()}>
              <FolderOpen className="w-3.5 h-3.5" /> 选择文件夹
            </button>
            <button
              type="button"
              className="btn-sm"
              onClick={() => void saveWorkspace(workspaceInput)}
              disabled={!workspaceInput.trim() || workspaceInput.trim() === workspaceRoot}
            >
              应用路径
            </button>
          </div>
          {recentWorkspaces.length > 0 && (
            <div className="space-y-1">
              <div className="text-xs text-muted">最近使用</div>
              {recentWorkspaces.map((path) => (
                <button
                  key={path}
                  type="button"
                  className={`block w-full text-left text-xs font-mono truncate px-2 py-1.5 rounded-control border transition-colors ${
                    path === workspaceRoot
                      ? "item-selected"
                      : "border border-border hover:bg-card-elevated text-foreground-muted"
                  }`}
                  title={path}
                  onClick={() => void saveWorkspace(path)}
                >
                  {path}
                </button>
              ))}
            </div>
          )}
        </section>

        <div className="space-y-4">
        {PROVIDERS.map((p) => {
          const status = keys[p.id];
          return (
            <div key={p.id} className="space-y-2">
              {status?.configured && (
                <p className="status-banner status-banner-success">
                  {p.label} 已配置：{status.masked}
                </p>
              )}
              <label className="block text-sm">
                {p.label} API Key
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
          默认模型
          <select className="input mt-1" value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>

        <label className="block text-sm">
          命令超时（秒）
          <span className="text-muted text-xs ml-2">run_command / run_python 最长执行时间，1–3600</span>
          <input
            className="input mt-1"
            type="number"
            min={1}
            max={3600}
            value={shellTimeout}
            onChange={(e) => setShellTimeout(Math.max(1, Math.min(3600, Number(e.target.value) || 30)))}
          />
        </label>

        <div className="space-y-3 rounded-control bg-card-elevated p-4 border-0 shadow-float">
          <p className="text-sm font-medium">Agent 行为</p>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={skillsAutoCreate}
              onChange={(e) => setSkillsAutoCreate(e.target.checked)}
            />
            任务结束后自动建议保存技能
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={skillsAutoCreateConfirm}
              onChange={(e) => setSkillsAutoCreateConfirm(e.target.checked)}
            />
            保存技能前询问确认
          </label>
          <label className="block text-sm">
            子 Agent 最大并行数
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
        </div>

        <label className="block text-sm">
          视觉模型（analyze_image）
          <span className="text-muted text-xs ml-2">
            留空则使用默认对话模型
            {effectiveVisionModel ? `（当前生效：${effectiveVisionModel}）` : ""}
          </span>
          <input
            className="input mt-1 font-mono text-sm"
            placeholder="如 deepseek/deepseek-chat 或 openai/gpt-4o"
            value={visionModel}
            onChange={(e) => setVisionModel(e.target.value)}
          />
        </label>

        <div className="space-y-3">
          <div>
            <p className="text-sm font-medium">自定义模型</p>
            <p className="text-xs text-muted mt-1">
              填写 LiteLLM 模型 ID，并可指定 API 地址与 Key（用于 Ollama、OpenRouter、自建网关等）。
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {PRESETS.map((preset) => (
              <button
                key={preset.title}
                type="button"
                className="text-xs px-2.5 py-1 rounded-pill border border-border hover:bg-border/30"
                onClick={() => applyPreset(preset)}
              >
                {preset.title}
              </button>
            ))}
          </div>

          <div className="space-y-2 rounded-control bg-card-elevated p-3 border-0">
            <input
              className="input"
              placeholder="显示名称（可选）"
              value={draft.label}
              onChange={(e) => setDraft((prev) => ({ ...prev, label: e.target.value }))}
            />
            <input
              className="input font-mono text-sm"
              placeholder="模型 ID，如 ollama/llama3.2 或 openai/gpt-4o"
              value={draft.model}
              onChange={(e) => setDraft((prev) => ({ ...prev, model: e.target.value }))}
            />
            <input
              className="input font-mono text-sm"
              placeholder="API Base URL（可选，如 http://localhost:11434）"
              value={draft.api_base}
              onChange={(e) => setDraft((prev) => ({ ...prev, api_base: e.target.value }))}
            />
            <input
              className="input"
              type="password"
              placeholder="API Key（可选；留空则沿用上方提供商 Key 或已保存的 Key）"
              value={draft.api_key}
              onChange={(e) => setDraft((prev) => ({ ...prev, api_key: e.target.value }))}
            />
            <button type="button" className="btn" onClick={addCustomModel}>
              添加到列表
            </button>
          </div>

          {customModels.length > 0 && (
            <ul className="rounded-control divide-y divide-border border-0 bg-card-elevated">
              {customModels.map((item) => (
                <li key={item.model} className="px-3 py-2 text-sm space-y-1">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-medium truncate">{item.label || item.model}</p>
                      <p className="font-mono text-xs text-muted truncate">{item.model}</p>
                    </div>
                    <button
                      type="button"
                      className="text-xs text-red-600 hover:underline shrink-0"
                      onClick={() => removeCustomModel(item.model)}
                    >
                      删除
                    </button>
                  </div>
                  {item.api_base && (
                    <p className="text-xs text-muted truncate">Base: {item.api_base}</p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        <button type="button" className="btn" onClick={() => void save()} disabled={testing}>
          {testing ? "保存中…" : "保存"}
        </button>
        {msg && <p className="text-sm text-muted">{msg}</p>}
        {testResults.length > 0 && (
          <ul className="text-sm space-y-1 rounded-control p-3 bg-card-elevated border-0">
            {testResults.map((line) => (
              <li key={line.model} className={line.ok ? "text-accent" : "text-red-300"}>
                {line.ok ? "✓" : "✗"} {line.model}
                <span className="text-xs text-muted ml-2">{line.detail}</span>
              </li>
            ))}
          </ul>
        )}
        </div>
      </div>
    </Page>
  );
}
