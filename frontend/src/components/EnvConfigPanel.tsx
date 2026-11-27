import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown } from "lucide-react";
import { getEnvConfig, patchEnvConfig, type EnvConfigField, type EnvConfigResponse } from "../api/client";
import { FieldLabel } from "./ui";
import { useI18n } from "../context/LocaleContext";
import type { MessageKey } from "../i18n";

type FieldValue = boolean | number | string;

function categoryLabelKey(id: string): MessageKey {
  return `settings.env.categories.${id}` as MessageKey;
}

function fieldLabelKey(id: string): MessageKey {
  return `settings.env.fields.${id}.label` as MessageKey;
}

function fieldHintKey(id: string): MessageKey {
  return `settings.env.fields.${id}.hint` as MessageKey;
}

function valuesFromConfig(config: EnvConfigResponse | null): Record<string, FieldValue> {
  const out: Record<string, FieldValue> = {};
  if (!config) return out;
  for (const category of config.categories) {
    for (const field of category.fields) {
      out[field.id] = field.value;
    }
  }
  return out;
}

function EnvFieldInput({
  field,
  value,
  onChange,
}: {
  field: EnvConfigField;
  value: FieldValue;
  onChange: (next: FieldValue) => void;
}) {
  const { t } = useI18n();
  const hint = t(fieldHintKey(field.id));
  const envTag = field.env_key ? (
    <code className="text-[10px] text-muted ml-2">{field.env_key}</code>
  ) : null;

  if (field.type === "bool") {
    return (
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={Boolean(value)}
          onChange={(e) => onChange(e.target.checked)}
        />
        <span>
          <span className="text-foreground">{t(fieldLabelKey(field.id))}</span>
          {envTag}
          {hint ? <p className="text-[11px] text-muted mt-1 leading-relaxed">{hint}</p> : null}
        </span>
      </label>
    );
  }

  if (field.type === "int" || field.type === "float") {
    return (
      <label className="block text-sm">
        <FieldLabel>
          {t(fieldLabelKey(field.id))}
          {envTag}
        </FieldLabel>
        <input
          className="input mt-1 w-full max-w-xs font-mono text-xs"
          type="number"
          step={field.type === "float" ? "0.01" : "1"}
          value={String(value ?? "")}
          onChange={(e) =>
            onChange(field.type === "float" ? Number(e.target.value) : Number(e.target.value))
          }
        />
        {hint ? <p className="mt-1 text-[11px] text-muted leading-relaxed">{hint}</p> : null}
      </label>
    );
  }

  return (
    <label className="block text-sm">
      <FieldLabel>
        {t(fieldLabelKey(field.id))}
        {envTag}
      </FieldLabel>
      <input
        className="input mt-1 w-full font-mono text-xs"
        value={String(value ?? "")}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint ? <p className="mt-1 text-[11px] text-muted leading-relaxed">{hint}</p> : null}
    </label>
  );
}

export function EnvConfigPanel() {
  const { t } = useI18n();
  const [config, setConfig] = useState<EnvConfigResponse | null>(null);
  const [values, setValues] = useState<Record<string, FieldValue>>({});
  const [openCategories, setOpenCategories] = useState<Record<string, boolean>>({
    browser_web: true,
    memory: true,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getEnvConfig();
      if (!data || !Array.isArray((data as EnvConfigResponse).categories)) {
        throw new Error("invalid env-config payload");
      }
      setConfig(data);
      setValues(valuesFromConfig(data));
    } catch (e) {
      setConfig(null);
      setValues({});
      setMsg(e instanceof Error && e.message !== "invalid env-config payload" ? String(e) : "");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const dirty = useMemo(() => {
    if (!config) return false;
    const baseline = valuesFromConfig(config);
    return Object.keys(values).some((key) => values[key] !== baseline[key]);
  }, [config, values]);

  const save = async () => {
    if (!config || !dirty) return;
    setSaving(true);
    setMsg("");
    try {
      const baseline = valuesFromConfig(config);
      const changed: Record<string, FieldValue> = {};
      for (const [key, value] of Object.entries(values)) {
        if (value !== baseline[key]) changed[key] = value;
      }
      const updated = await patchEnvConfig(changed);
      setConfig(updated);
      setValues(valuesFromConfig(updated));
      setMsg(t("settings.env.saved"));
    } catch (e) {
      setMsg(String(e));
    } finally {
      setSaving(false);
    }
  };

  const toggleCategory = (id: string) => {
    setOpenCategories((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <section className="space-y-3">
      <div>
        <h3 className="text-sm font-medium">{t("settings.env.title")}</h3>
        <p className="text-xs text-muted mt-1 leading-relaxed">{t("settings.env.description")}</p>
        {config ? (
          <p className="text-[11px] text-muted mt-2 font-mono break-all">
            {config.env_path}
            {!config.env_exists ? ` · ${t("settings.env.willCreate")}` : ""}
          </p>
        ) : null}
      </div>

      {loading ? (
        <p className="text-sm text-muted">{t("settings.env.loading")}</p>
      ) : !config ? (
        <p className="text-sm text-red-300">{msg || t("settings.env.loadFailed")}</p>
      ) : (
        <div className="space-y-2">
          {config.categories.map((category) => {
            const open = openCategories[category.id] ?? false;
            return (
              <div key={category.id} className="card overflow-hidden">
                <button
                  type="button"
                  className="w-full flex items-center justify-between gap-3 px-4 py-3 text-sm font-medium text-foreground hover:bg-[var(--orion-hover-overlay-subtle)] transition-colors"
                  onClick={() => toggleCategory(category.id)}
                  aria-expanded={open}
                >
                  <span>{t(categoryLabelKey(category.id))}</span>
                  <ChevronDown
                    className={`w-4 h-4 text-muted transition-transform ${open ? "rotate-180" : ""}`}
                  />
                </button>
                {open ? (
                  <div className="px-4 pb-4 pt-1 space-y-4 border-t border-border">
                    {category.fields.map((field) => (
                      <EnvFieldInput
                        key={field.id}
                        field={field}
                        value={values[field.id] ?? field.value}
                        onChange={(next) => setValues((prev) => ({ ...prev, [field.id]: next }))}
                      />
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="btn" disabled={!dirty || saving || loading} onClick={() => void save()}>
          {saving ? t("settings.env.saving") : t("settings.env.save")}
        </button>
        <button type="button" className="btn-sm" disabled={loading} onClick={() => void reload()}>
          {t("settings.env.reload")}
        </button>
        {msg ? <span className="text-xs text-muted">{msg}</span> : null}
      </div>
    </section>
  );
}
