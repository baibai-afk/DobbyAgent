import { useEffect, useState } from "react";
import { getSettings, patchSettings } from "../api/client";
import { Page } from "./SkillsPage";

type KeyStatus = { configured?: boolean; masked?: string };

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

export function SettingsPage() {
  const [keys, setKeys] = useState<Record<string, KeyStatus>>({});
  const [inputs, setInputs] = useState<Record<string, string>>({
    openai: "",
    anthropic: "",
    deepseek: "",
  });
  const [model, setModel] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [customModels, setCustomModels] = useState<string[]>([]);
  const [newCustomModel, setNewCustomModel] = useState("");
  const [msg, setMsg] = useState("");

  const reload = () =>
    getSettings().then((s) => {
      setKeys((s.api_keys as Record<string, KeyStatus>) || {});
      setModel(String(s.default_model || ""));
      setModels((s.models as string[]) || []);
      setCustomModels((s.custom_models as string[]) || []);
    });

  useEffect(() => {
    reload().catch(() => {});
  }, []);

  const save = async () => {
    const body: Record<string, unknown> = {};
    for (const p of PROVIDERS) {
      const value = inputs[p.id]?.trim();
      if (value) body[p.field] = value;
    }
    if (model) body.default_model = model;
    body.custom_models = customModels;

    if (
      !Object.keys(body).some((k) => k !== "custom_models") &&
      customModels.length === 0
    ) {
      setMsg("请至少填写一项 API Key、选择默认模型或管理自定义模型");
      return;
    }

    try {
      await patchSettings(body);
      setInputs({ openai: "", anthropic: "", deepseek: "" });
      await reload();
      setMsg("已保存");
    } catch (e) {
      setMsg(String(e));
    }
  };

  const addCustomModel = () => {
    const name = newCustomModel.trim();
    if (!name || customModels.includes(name)) return;
    setCustomModels((prev) => [...prev, name]);
    setNewCustomModel("");
  };

  const removeCustomModel = (name: string) => {
    setCustomModels((prev) => prev.filter((m) => m !== name));
  };

  return (
    <Page title="API 配置">
      <p className="text-sm text-muted mb-4">
        配置 LLM 提供商 API Key、默认模型与自定义模型。留空的 Key 字段不会覆盖已有配置。
      </p>
      <div className="max-w-lg space-y-4">
        {PROVIDERS.map((p) => {
          const status = keys[p.id];
          return (
            <div key={p.id} className="space-y-2">
              {status?.configured && (
                <p className="text-sm text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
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

        <div className="space-y-2">
          <p className="text-sm font-medium">自定义模型</p>
          <p className="text-xs text-muted">
            添加 LiteLLM 兼容的模型 ID（如 openai/my-model），将出现在对话栏模型列表中。
          </p>
          <div className="flex gap-2">
            <input
              className="input flex-1"
              placeholder="provider/model-name"
              value={newCustomModel}
              onChange={(e) => setNewCustomModel(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addCustomModel();
                }
              }}
            />
            <button type="button" className="btn" onClick={addCustomModel}>
              添加
            </button>
          </div>
          {customModels.length > 0 && (
            <ul className="border border-border rounded-lg divide-y divide-border">
              {customModels.map((m) => (
                <li key={m} className="flex items-center justify-between px-3 py-2 text-sm">
                  <span className="font-mono truncate">{m}</span>
                  <button
                    type="button"
                    className="text-xs text-red-600 hover:underline shrink-0 ml-2"
                    onClick={() => removeCustomModel(m)}
                  >
                    删除
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <button className="btn" onClick={() => void save()}>
          保存
        </button>
        {msg && <p className="text-sm text-muted">{msg}</p>}
      </div>
    </Page>
  );
}
