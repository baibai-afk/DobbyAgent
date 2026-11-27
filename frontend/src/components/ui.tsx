import type { ReactNode } from "react";

export function ChatColumn({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={`chat-column-shell ${className}`.trim()}>{children}</div>;
}

export function Page({
  title,
  subtitle,
  children,
  actions,
  headerDivider = true,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
  actions?: ReactNode;
  headerDivider?: boolean;
}) {
  return (
    <div className="page-shell">
      <header className={`page-header shrink-0 ${headerDivider ? "" : "page-header-plain"}`.trim()}>
        <div className="min-w-0">
          <h1 className="page-title">{title}</h1>
          {subtitle ? <p className="page-subtitle">{subtitle}</p> : null}
        </div>
        {actions ? <div className="flex items-center gap-2 shrink-0">{actions}</div> : null}
      </header>
      <div className="page-body">
        <div className="page-content">{children}</div>
      </div>
    </div>
  );
}

export function InfoCallout({
  title,
  icon,
  children,
}: {
  title: string;
  icon?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="info-callout">
      <h3 className="info-callout-title">
        {icon}
        {title}
      </h3>
      <div className="info-callout-body">{children}</div>
    </div>
  );
}

export function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat-card">
      <div className="stat-card-value">{value}</div>
      <div className="stat-card-label">{label}</div>
    </div>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="section-title-row">
      <h3 className="section-title">{children}</h3>
      {action}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  icon,
  action,
}: {
  title: string;
  description?: string;
  icon?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      {icon ? <div className="empty-state-icon">{icon}</div> : null}
      <p className="empty-state-title">{title}</p>
      {description ? <p className="empty-state-desc">{description}</p> : null}
      {action ? <div className="mt-4 flex items-center justify-center gap-2">{action}</div> : null}
    </div>
  );
}

export function StatusBanner({
  message,
  tone = "neutral",
}: {
  message: string;
  tone?: "neutral" | "success" | "error";
}) {
  if (!message) return null;
  return <p className={`status-banner status-banner-${tone}`}>{message}</p>;
}

export function FieldLabel({ children }: { children: ReactNode }) {
  return <span className="field-label">{children}</span>;
}

export function SegmentedPicker({
  label,
  icon,
  open,
  onToggle,
  children,
  className = "",
}: {
  label: string;
  icon?: ReactNode;
  open: boolean;
  onToggle: (e: React.MouseEvent) => void;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`relative min-w-0 ${className}`.trim()}>
      <div className="segmented-control">
        <button
          type="button"
          className={`segmented-item ${open ? "segmented-item-active" : ""}`}
          onClick={onToggle}
        >
          {icon}
          <span className="min-w-0 flex-1 truncate text-left">{label}</span>
          <svg
            className="w-3 h-3 opacity-60 shrink-0"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden
          >
            <path d="m6 9 6 6 6-6" />
          </svg>
        </button>
      </div>
      {open ? children : null}
    </div>
  );
}
