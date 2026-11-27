import { useEffect, useState } from "react";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FieldLabel } from "../../components/ui";
import { useI18n } from "../../context/LocaleContext";
import { formatProcessList, parseProcessList } from "../../lib/windowAwarenessPolicy";
import type { WindowAwarenessConfig } from "./types";

/** Desktop shell: window-awareness allow/deny lists. Owns its own config state. */
export function WindowAwarenessSection() {
  const { t } = useI18n();
  const [winAwareCfg, setWinAwareCfg] = useState<WindowAwarenessConfig | null>(null);
  const [winAwareMsg, setWinAwareMsg] = useState("");
  const [winAwareEnableConfirm, setWinAwareEnableConfirm] = useState(false);
  const [winAwarePreview, setWinAwarePreview] = useState<string>("");
  const [blockedListText, setBlockedListText] = useState("");
  const [allowedListText, setAllowedListText] = useState("");

  useEffect(() => {
    void window.orionDesktop
      ?.getWindowAwarenessConfig?.()
      .then((cfg) => {
        setWinAwareCfg(cfg);
        setBlockedListText(formatProcessList(cfg.blockedProcesses));
        setAllowedListText(formatProcessList(cfg.allowedProcesses));
      })
      .catch(() => {});
  }, []);

  const saveWindowAwareness = async (next: WindowAwarenessConfig) => {
    if (!window.orionDesktop?.setWindowAwarenessConfig) return;
    setWinAwareMsg("");
    const saved = await window.orionDesktop.setWindowAwarenessConfig(next);
    setWinAwareCfg(saved);
    setBlockedListText(formatProcessList(saved.blockedProcesses));
    setAllowedListText(formatProcessList(saved.allowedProcesses));
    setWinAwareMsg(t("settings.desktop.winAware.saved"));
  };

  const buildWindowAwarenessFromForm = (): WindowAwarenessConfig | null => {
    if (!winAwareCfg) return null;
    return {
      ...winAwareCfg,
      blockedProcesses: parseProcessList(blockedListText),
      allowedProcesses: parseProcessList(allowedListText),
    };
  };

  const requestEnableWindowAwareness = (checked: boolean) => {
    if (!winAwareCfg) return;
    if (checked && !winAwareCfg.enabled) {
      setWinAwareEnableConfirm(true);
      return;
    }
    const next = buildWindowAwarenessFromForm();
    if (!next) return;
    void saveWindowAwareness({ ...next, enabled: checked });
  };

  const confirmEnableWindowAwareness = () => {
    const next = buildWindowAwarenessFromForm();
    if (!next) return;
    setWinAwareEnableConfirm(false);
    void saveWindowAwareness({ ...next, enabled: true });
  };

  const previewForegroundWindow = () => {
    void window.orionDesktop?.getForegroundWindowContext?.().then((ctx) => {
      if (!ctx) {
        setWinAwarePreview(t("settings.desktop.winAware.noSnapshot"));
        return;
      }
      const lines = [
        ctx.app_label
          ? t("settings.desktop.winAware.appLabel", { value: ctx.app_label })
          : undefined,
        ctx.process_name
          ? t("settings.desktop.winAware.processLabel", { value: ctx.process_name })
          : undefined,
        ctx.window_title
          ? t("settings.desktop.winAware.titleLabel", { value: ctx.window_title })
          : undefined,
        ctx.open_file_hint
          ? t("settings.desktop.winAware.fileHintLabel", { value: ctx.open_file_hint })
          : undefined,
        ctx.page_title_hint
          ? t("settings.desktop.winAware.pageTitleLabel", { value: ctx.page_title_hint })
          : undefined,
      ].filter(Boolean);
      setWinAwarePreview(lines.join("\n"));
    });
  };

  if (!(window.orionDesktop && winAwareCfg)) return null;

  return (
    <>
      <div className="space-y-3 rounded-control bg-card p-4 border-0 shadow-card-inset">
        <div>
          <p className="text-sm font-medium">{t("settings.desktop.winAware.title")}</p>
          <p className="text-xs text-muted mt-1 leading-relaxed">
            {t("settings.desktop.winAware.description")}
          </p>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={winAwareCfg.enabled}
            onChange={(e) => requestEnableWindowAwareness(e.target.checked)}
          />
          {t("settings.desktop.winAware.enable")}
        </label>
        {winAwareCfg.enabled ? (
          <>
            <div className="space-y-2 text-sm">
              <p className="text-xs text-muted">{t("settings.desktop.winAware.policy")}</p>
              <label className="flex items-center gap-2">
                <input
                  type="radio"
                  name="win-aware-policy"
                  checked={winAwareCfg.policy === "blocklist"}
                  onChange={() => setWinAwareCfg({ ...winAwareCfg, policy: "blocklist" })}
                />
                {t("settings.desktop.winAware.denylist")}
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="radio"
                  name="win-aware-policy"
                  checked={winAwareCfg.policy === "allowlist"}
                  onChange={() => setWinAwareCfg({ ...winAwareCfg, policy: "allowlist" })}
                />
                {t("settings.desktop.winAware.allowlist")}
              </label>
            </div>
            {winAwareCfg.policy === "blocklist" ? (
              <label className="block text-sm">
                <FieldLabel>{t("settings.desktop.winAware.denylistProcesses")}</FieldLabel>
                <textarea
                  className="input min-h-[88px] font-mono text-xs mt-1"
                  value={blockedListText}
                  onChange={(e) => setBlockedListText(e.target.value)}
                  placeholder="1Password&#10;Bitwarden"
                />
              </label>
            ) : (
              <label className="block text-sm">
                <FieldLabel>{t("settings.desktop.winAware.allowlistProcesses")}</FieldLabel>
                <textarea
                  className="input min-h-[88px] font-mono text-xs mt-1"
                  value={allowedListText}
                  onChange={(e) => setAllowedListText(e.target.value)}
                  placeholder="Code&#10;cursor&#10;chrome"
                />
              </label>
            )}
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={winAwareCfg.skipWhenForegroundIsOrion}
                onChange={(e) =>
                  setWinAwareCfg({ ...winAwareCfg, skipWhenForegroundIsOrion: e.target.checked })
                }
              />
              {t("settings.desktop.winAware.skipWhenForeground")}
            </label>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="btn-sm"
                onClick={() => {
                  const next = buildWindowAwarenessFromForm();
                  if (next) void saveWindowAwareness(next);
                }}
              >
                {t("settings.desktop.winAware.save")}
              </button>
              <button type="button" className="btn-sm" onClick={previewForegroundWindow}>
                {t("settings.desktop.winAware.preview")}
              </button>
            </div>
            {winAwarePreview ? (
              <pre className="text-xs text-muted whitespace-pre-wrap rounded-control bg-card-elevated p-2">
                {winAwarePreview}
              </pre>
            ) : null}
          </>
        ) : null}
        {winAwareMsg ? <p className="text-xs text-muted">{winAwareMsg}</p> : null}
      </div>
      <ConfirmDialog
        open={winAwareEnableConfirm}
        title={t("settings.desktop.winAware.enableConfirmTitle")}
        description={t("settings.desktop.winAware.enableConfirmDesc")}
        confirmLabel={t("settings.desktop.winAware.enableConfirmLabel")}
        onConfirm={confirmEnableWindowAwareness}
        onCancel={() => setWinAwareEnableConfirm(false)}
      />
    </>
  );
}
