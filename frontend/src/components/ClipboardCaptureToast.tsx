import { useClipboardCapture } from "../context/ClipboardCaptureContext";
import { useI18n } from "../context/LocaleContext";

export function ClipboardCaptureToast() {
  const { t } = useI18n();
  const { pendingSuggest, acceptSuggest, dismissSuggest } = useClipboardCapture();
  if (!pendingSuggest) return null;

  return (
    <div className="fixed bottom-6 right-6 z-[70] w-full max-w-sm pointer-events-none">
      <div className="modal-surface pointer-events-auto shadow-overlay-panel border border-[var(--orion-hairline)] p-4">
        <p className="text-sm font-medium text-foreground mb-1">{t("clipboardToast.title")}</p>
        <p className="text-sm text-muted mb-1">
          {t("clipboardToast.body", { label: pendingSuggest.label })}
        </p>
        <p className="text-xs text-muted mb-4">{t("clipboardToast.hint")}</p>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-sm" onClick={() => void dismissSuggest()}>{t("clipboardToast.dismiss")}</button>
          <button type="button" className="btn-sm btn-primary" onClick={() => void acceptSuggest()}>{t("clipboardToast.review")}</button>
        </div>
      </div>
    </div>
  );
}
