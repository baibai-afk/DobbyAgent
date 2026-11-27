import { useEffect } from "react";

type ConfirmDialogProps = {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: "danger" | "default";
  onConfirm: () => void;
  onCancel: () => void;
};

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  variant = "default",
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCancel();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 bg-black/60 flex items-center justify-center z-[60]"
      onClick={onCancel}
    >
      <div
        className="modal-surface w-full max-w-md"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
      >
        <h3 id="confirm-dialog-title" className="font-semibold mb-2 text-foreground">
          {title}
        </h3>
        {description ? <p className="text-sm text-muted mb-5 whitespace-pre-wrap">{description}</p> : null}
        <div className="flex gap-2">
          <button
            type="button"
            className="flex-1 py-2 border border-border rounded-control text-foreground-muted hover:bg-card-elevated transition-colors"
            onClick={onCancel}
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            autoFocus
            className={
              variant === "danger"
                ? "flex-1 py-2 rounded-control bg-red-500/15 text-red-400 hover:bg-red-500/25 transition-colors"
                : "flex-1 py-2 bg-accent text-on-accent rounded-control hover:bg-accent-dim transition-colors"
            }
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
