import type { Dispatch, SetStateAction } from "react";
import { ShieldCheck } from "lucide-react";
import { useI18n } from "../../context/LocaleContext";
import type { SecurityConfig } from "./types";

export function SecuritySection({
  security,
  setSecurity,
  whitelistText,
  setWhitelistText,
  securitySaving,
  securityMsg,
  onSave,
}: {
  security: SecurityConfig;
  setSecurity: Dispatch<SetStateAction<SecurityConfig>>;
  whitelistText: string;
  setWhitelistText: (value: string) => void;
  securitySaving: boolean;
  securityMsg: string;
  onSave: () => void;
}) {
  const { t } = useI18n();
  return (
    <section className="card p-4 space-y-3">
      <div className="flex items-center gap-2">
        <ShieldCheck className="w-4 h-4 text-accent" />
        <h3 className="text-sm font-medium">{t("settings.sections.security")}</h3>
      </div>
      <p className="text-xs text-muted leading-relaxed">
        {t("settings.sections.securityDescription")}
      </p>

      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={security.require_tool_approval}
          onChange={(e) =>
            setSecurity((prev) => ({ ...prev, require_tool_approval: e.target.checked }))
          }
        />
        <span>
          <span className="text-foreground">{t("settings.security.requireApproval")}</span>
          <p className="text-[11px] text-muted mt-0.5 leading-relaxed">
            {t("settings.security.requireApprovalHint")}
          </p>
        </span>
      </label>

      <label
        className={`flex items-start gap-2 text-sm ${
          security.require_tool_approval ? "" : "opacity-50"
        }`}
      >
        <input
          type="checkbox"
          className="mt-0.5"
          disabled={!security.require_tool_approval}
          checked={security.approval_auto_allow_file_edits}
          onChange={(e) =>
            setSecurity((prev) => ({
              ...prev,
              approval_auto_allow_file_edits: e.target.checked,
            }))
          }
        />
        <span>
          <span className="text-foreground">{t("settings.security.autoAllowFileEdits")}</span>
          <p className="text-[11px] text-muted mt-0.5 leading-relaxed">
            {t("settings.security.autoAllowFileEditsHint")}
          </p>
        </span>
      </label>

      <label
        className={`flex items-start gap-2 text-sm ${
          security.require_tool_approval ? "" : "opacity-50"
        }`}
      >
        <input
          type="checkbox"
          className="mt-0.5"
          disabled={!security.require_tool_approval}
          checked={security.session_trust_approvals}
          onChange={(e) =>
            setSecurity((prev) => ({ ...prev, session_trust_approvals: e.target.checked }))
          }
        />
        <span>
          <span className="text-foreground">{t("settings.security.sessionTrust")}</span>
          <p className="text-[11px] text-muted mt-0.5 leading-relaxed">
            {t("settings.security.sessionTrustHint")}
          </p>
        </span>
      </label>

      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5"
          checked={security.http_require_approval}
          onChange={(e) =>
            setSecurity((prev) => ({ ...prev, http_require_approval: e.target.checked }))
          }
        />
        <span>
          <span className="text-foreground">{t("settings.security.httpApproval")}</span>
          <p className="text-[11px] text-muted mt-0.5 leading-relaxed">
            {t("settings.security.httpApprovalHint")}
          </p>
        </span>
      </label>

      <label className="block text-sm">
        <span className="text-foreground">{t("settings.security.whitelist")}</span>
        <p className="text-[11px] text-muted mt-0.5 mb-1 leading-relaxed">
          {t("settings.security.whitelistHint")}
        </p>
        <textarea
          className="input font-mono text-xs leading-relaxed"
          rows={4}
          value={whitelistText}
          onChange={(e) => setWhitelistText(e.target.value)}
          placeholder="python, npm, git, pytest, ..."
        />
      </label>

      <div className="flex items-center gap-3">
        <button
          type="button"
          className="btn"
          disabled={securitySaving}
          onClick={() => void onSave()}
        >
          {securitySaving ? t("settings.security.saving") : t("settings.security.save")}
        </button>
        {securityMsg ? <span className="text-xs text-muted">{securityMsg}</span> : null}
      </div>
      <p className="text-[11px] text-muted leading-relaxed">
        {t("settings.security.note")}
      </p>
    </section>
  );
}
