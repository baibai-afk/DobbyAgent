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
  const [msg, setMsg] = useState("");

  const reload = () =>
    getSettings().then((s) => {
      setKeys((s.api_keys as Record<string, KeyStatus>) || {});
      setModel(String(s.default_model || ""));
      setModels((s.models as string[]) || []);
    });

  useEffect(() => {
    reload().catch(() => {});
  }, []);

  const save = async () => {
    const body: Record<string, string> = {};
    for (const p of PROVIDERS) {
      const value = inputs[p.id]?.trim();
      if (value) body[p.field] = value;
    }
    if (model) body.default_model = model;

    if (!Object.keys(body).length) {
      setMsg("请至少填写一项 API Key 或选择默认模型");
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

  return (
    <Page title="API 配置">
      <p className="text-sm text-muted mb-4">
        配置 LLM 提供商 API Key 与默认模型。留空的 Key 字段不会覆盖已有配置。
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

        <button className="btn" onClick={() => void save()}>
          保存
        </button>
        {msg && <p className="text-sm text-muted">{msg}</p>}
      </div>
    </Page>
  );
}
