import type { Dispatch, SetStateAction } from "react";
import { useI18n } from "../../context/LocaleContext";
import { PRESETS, type CustomModelDraft } from "./types";

export function CustomModelsSection({
  draft,
  setDraft,
  customModels,
  onAdd,
  onRemove,
  onApplyPreset,
}: {
  draft: CustomModelDraft;
  setDraft: Dispatch<SetStateAction<CustomModelDraft>>;
  customModels: CustomModelDraft[];
  onAdd: () => void;
  onRemove: (model: string) => void;
  onApplyPreset: (preset: (typeof PRESETS)[number]) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-medium">{t("settings.desktop.customModels.title")}</p>
        <p className="text-xs text-muted mt-1">
          {t("settings.desktop.customModels.description")}
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {PRESETS.map((preset) => (
          <button
            key={preset.title}
            type="button"
            className="text-xs px-2.5 py-1 rounded-pill border border-border hover:bg-border/30"
            onClick={() => onApplyPreset(preset)}
          >
            {preset.title}
          </button>
        ))}
      </div>

      <div className="space-y-2 rounded-control bg-card-elevated p-3 border-0">
        <input
          className="input"
          placeholder={t("settings.desktop.customModels.labelPlaceholder")}
          value={draft.label}
          onChange={(e) => setDraft((prev) => ({ ...prev, label: e.target.value }))}
        />
        <input
          className="input font-mono text-sm"
          placeholder={t("settings.desktop.customModels.modelPlaceholder")}
          value={draft.model}
          onChange={(e) => setDraft((prev) => ({ ...prev, model: e.target.value }))}
        />
        <input
          className="input font-mono text-sm"
          placeholder={t("settings.desktop.customModels.basePlaceholder")}
          value={draft.api_base}
          onChange={(e) => setDraft((prev) => ({ ...prev, api_base: e.target.value }))}
        />
        <input
          className="input"
          type="password"
          placeholder={t("settings.desktop.customModels.keyPlaceholder")}
          value={draft.api_key}
          onChange={(e) => setDraft((prev) => ({ ...prev, api_key: e.target.value }))}
        />
        <button type="button" className="btn" onClick={onAdd}>
          {t("settings.desktop.customModels.add")}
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
                  onClick={() => onRemove(item.model)}
                >
                  {t("settings.desktop.customModels.delete")}
                </button>
              </div>
              {item.api_base && (
                <p className="text-xs text-muted truncate">
                  {t("settings.desktop.customModels.base", { value: item.api_base })}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
