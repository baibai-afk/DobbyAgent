import { X } from "lucide-react";

export type SessionAttachment = {
  path: string;
  kind: string;
  original_name: string;
  ingested_at?: number;
};

export function AttachmentChips({
  attachments,
  onDetach,
  disabled,
}: {
  attachments: SessionAttachment[];
  onDetach: (path: string) => void;
  disabled?: boolean;
}) {
  if (!attachments.length) return null;

  return (
    <div className="flex flex-wrap gap-2 px-4 py-2 shrink-0 border-t border-border/50 bg-surface/80">
      {attachments.map((item) => (
        <span
          key={item.path}
          className="inline-flex items-center gap-1.5 max-w-[220px] text-xs rounded-full border border-border bg-card-elevated px-2.5 py-1 text-foreground-muted"
          title={item.path}
        >
          <span className="truncate">{item.original_name || item.path}</span>
          <span className="text-[10px] uppercase opacity-60 shrink-0">{item.kind}</span>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onDetach(item.path)}
            className="shrink-0 p-0.5 rounded hover:bg-border/40 text-muted hover:text-foreground disabled:opacity-40"
            aria-label={`移除 ${item.original_name}`}
          >
            <X className="w-3 h-3" />
          </button>
        </span>
      ))}
    </div>
  );
}
