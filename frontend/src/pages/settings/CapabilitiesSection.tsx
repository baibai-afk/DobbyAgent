import { useI18n } from "../../context/LocaleContext";
import type { CapabilitiesConfig } from "./types";

export function CapabilitiesSection({
  capabilities,
  capSaving,
  gitAvailable,
  capMsg,
  onSave,
}: {
  capabilities: CapabilitiesConfig;
  capSaving: boolean;
  gitAvailable: boolean;
  capMsg: string;
  onSave: (next: CapabilitiesConfig) => void;
}) {
  const { t } = useI18n();
  return (
    <section className="space-y-4 rounded-control bg-card p-4 border-0 shadow-card-inset">
      <div>
        <p className="text-sm font-medium">{t("settings.capabilities.title")}</p>
        <p className="text-xs text-muted mt-0.5">
          {t("settings.capabilities.description")}
        </p>
      </div>

      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={capabilities.git_tools_enabled}
          disabled={capSaving}
          onChange={(e) =>
            void onSave({
              ...capabilities,
              git_tools_enabled: e.target.checked,
            })
          }
        />
        <span>
          <span className="text-foreground">{t("settings.capabilities.gitTools")}</span>
          <p className="text-[11px] text-muted mt-0.5 leading-relaxed">
            {gitAvailable
              ? t("settings.capabilities.gitToolsHint")
              : t("settings.capabilities.gitMissing")}
          </p>
        </span>
      </label>

      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={capabilities.delivery_gate_enabled}
          disabled={capSaving}
          onChange={(e) =>
            void onSave({
              ...capabilities,
              delivery_gate_enabled: e.target.checked,
            })
          }
        />
        <span>
          <span className="text-foreground">{t("settings.capabilities.deliveryGate")}</span>
          <p className="text-[11px] text-muted mt-0.5 leading-relaxed">
            {t("settings.capabilities.deliveryGateHint")}
          </p>
        </span>
      </label>

      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={capabilities.delivery_gate_reviewer_enabled}
          disabled={capSaving || !capabilities.delivery_gate_enabled}
          onChange={(e) =>
            void onSave({
              ...capabilities,
              delivery_gate_reviewer_enabled: e.target.checked,
            })
          }
        />
        <span>
          <span className="text-foreground">{t("settings.capabilities.deliveryGateReview")}</span>
          <p className="text-[11px] text-muted mt-0.5 leading-relaxed">
            {t("settings.capabilities.deliveryGateReviewHint")}
          </p>
        </span>
      </label>

      {capMsg ? <span className="text-xs text-muted">{capMsg}</span> : null}
    </section>
  );
}
