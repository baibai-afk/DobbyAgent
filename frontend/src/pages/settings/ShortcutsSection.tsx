import { useEffect, useState } from "react";
import { useI18n } from "../../context/LocaleContext";

/** Desktop shell: global keyboard shortcuts. Owns its own config state. */
export function ShortcutsSection() {
  const { t } = useI18n();
  const [globalShortcutCfg, setGlobalShortcutCfg] = useState<{
    enabled: boolean;
    accelerators: Record<string, string>;
  } | null>(null);
  const [globalShortcutMsg, setGlobalShortcutMsg] = useState("");

  useEffect(() => {
    void window.orionDesktop?.getGlobalShortcutsConfig?.().then(setGlobalShortcutCfg).catch(() => {});
  }, []);

  if (!(window.orionDesktop && globalShortcutCfg)) return null;

  return (
    <div className="space-y-3 rounded-control bg-card p-4 border-0 shadow-card-inset">
      <div>
        <p className="text-sm font-medium">{t("settings.desktop.shortcuts.title")}</p>
        <p className="text-xs text-muted mt-1 leading-relaxed">
          {t("settings.desktop.shortcuts.description")}
        </p>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={globalShortcutCfg.enabled}
          onChange={(e) =>
            setGlobalShortcutCfg({ ...globalShortcutCfg, enabled: e.target.checked })
          }
        />
        {t("settings.desktop.shortcuts.enable")}
      </label>
      {globalShortcutCfg.enabled ? (
        <div className="grid gap-2 text-sm">
          {(
            [
              ["quick_input", "quickInput"],
              ["capture_selection", "captureSelection"],
              ["pause_all", "pauseAll"],
              ["toggle_clipboard", "toggleClipboard"],
            ] as const
          ).map(([key, labelKey]) => (
            <label key={key} className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-3">
              <span className="sm:w-44 text-muted">{t(`settings.desktop.shortcuts.${labelKey}`)}</span>
              <input
                className="input text-sm font-mono flex-1"
                value={globalShortcutCfg.accelerators[key] || ""}
                onChange={(e) =>
                  setGlobalShortcutCfg({
                    ...globalShortcutCfg,
                    accelerators: {
                      ...globalShortcutCfg.accelerators,
                      [key]: e.target.value,
                    },
                  })
                }
              />
            </label>
          ))}
        </div>
      ) : null}
      <button
        type="button"
        className="btn-sm"
        onClick={() => {
          if (!window.orionDesktop?.setGlobalShortcutsConfig || !globalShortcutCfg) return;
          void window.orionDesktop
            .setGlobalShortcutsConfig(globalShortcutCfg)
            .then((saved) => {
              setGlobalShortcutCfg(saved);
              setGlobalShortcutMsg(t("settings.desktop.shortcuts.saved"));
            })
            .catch((e) => setGlobalShortcutMsg(String(e)));
        }}
      >
        {t("settings.desktop.shortcuts.save")}
      </button>
      {globalShortcutMsg ? <p className="text-xs text-muted">{globalShortcutMsg}</p> : null}
    </div>
  );
}
