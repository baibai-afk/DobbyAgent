import type { ReactElement, ReactNode } from "react";
import {
  CircleAlert,
  MessageCircleQuestion,
  ShieldAlert,
  Sparkles,
  Users,
  Wrench,
} from "lucide-react";
import type { PausedPayload } from "../../api/client";
import { AskUserForm } from "../AskUserForm";
import { useI18n } from "../../context/LocaleContext";
import { type MessageKey, type TranslateFn } from "../../i18n";
import { toolLabel } from "../../i18n/toolLabels";
import { formatArguments } from "./format";

const REASON_LABEL_KEYS: Record<string, MessageKey> = {
  command_not_whitelisted: "chat.approval.reason.commandNotWhitelisted",
  python_not_whitelisted: "chat.approval.reason.pythonNotWhitelisted",
  file_edit: "chat.approval.reason.fileEdit",
  git_write: "chat.approval.reason.gitWrite",
  http_request: "chat.approval.reason.httpRequest",
  mcp_tool: "chat.approval.reason.mcpTool",
  browser_interaction: "chat.approval.reason.browserInteraction",
  dangerous_tool: "chat.approval.reason.dangerousTool",
};

const RISK_LABEL_KEYS: Record<string, MessageKey> = {
  high: "chat.approval.risk.high",
  medium: "chat.approval.risk.medium",
  low: "chat.approval.risk.low",
};

function ApprovalShell({
  title,
  subtitle,
  icon,
  badge,
  children,
}: {
  title: string;
  subtitle?: string;
  icon?: ReactElement;
  badge?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="approval-dock orion-item-in">
      <div className="approval-card">
        <div className="approval-head">
          <span className="approval-head-icon">{icon ?? <ShieldAlert className="w-4 h-4" />}</span>
          <div className="approval-head-text">
            <div className="approval-title">{title}</div>
            {subtitle ? <div className="approval-subtitle">{subtitle}</div> : null}
          </div>
          {badge}
        </div>
        {children}
      </div>
    </div>
  );
}

function RiskBadge({ risk, t }: { risk?: string | null; t: TranslateFn }) {
  const level = risk === "high" || risk === "low" ? risk : "medium";
  return <span className={`approval-risk approval-risk-${level}`}>{t(RISK_LABEL_KEYS[level])}</span>;
}

/**
 * Inline permission / question dock that sits above the composer instead of covering
 * the conversation with a full-screen modal.
 */
export function ApprovalCard({
  paused,
  onApprove,
  onDeny,
  onAnswer,
}: {
  paused: PausedPayload;
  onApprove: (ok: boolean, opts?: { trustAll?: boolean; trustTool?: boolean; extraSteps?: number }) => void;
  onDeny: () => void;
  onAnswer: (text: string) => void;
}) {
  const { t } = useI18n();

  if (paused.kind === "step_limit") {
    const maxSteps = Number(paused.arguments?.max_steps) || 0;
    return (
      <ApprovalShell
        title={t("chat.approval.stepLimit.title")}
        subtitle={
          maxSteps > 0
            ? t("chat.approval.stepLimit.descriptionWithMax", { maxSteps })
            : t("chat.approval.stepLimit.description")
        }
        icon={<CircleAlert className="w-4 h-4" />}
      >
        <div className="approval-actions">
          <button type="button" className="approval-btn" onClick={onDeny}>
            {t("chat.approval.stepLimit.stop")}
          </button>
          <button type="button" className="approval-btn" onClick={() => onApprove(true, { extraSteps: 10 })}>
            {t("chat.approval.stepLimit.continuePlus10")}
          </button>
          <button type="button" className="approval-btn approval-btn-primary" onClick={() => onApprove(true)}>
            {t("chat.approval.stepLimit.continue")}
          </button>
        </div>
      </ApprovalShell>
    );
  }

  if (paused.kind === "skill_proposal") {
    const args = paused.arguments || {};
    const skillName = String(args.name || "skill");
    const description = String(args.description || "");
    const body = String(args.body || "");
    const preview = body.length > 600 ? `${body.slice(0, 600)}…` : body;
    return (
      <ApprovalShell
        title={t("chat.approval.skillProposal.title")}
        subtitle={t("chat.approval.skillProposal.description")}
        icon={<Sparkles className="w-4 h-4" />}
      >
        <div className="approval-fields">
          <div>
            <div className="approval-field-label">{t("chat.approval.skillProposal.name")}</div>
            <div className="approval-field-value">{skillName}</div>
          </div>
          {description ? (
            <div>
              <div className="approval-field-label">{t("chat.approval.skillProposal.descriptionLabel")}</div>
              <div className="approval-field-value">{description}</div>
            </div>
          ) : null}
          {preview ? (
            <div>
              <div className="approval-field-label">{t("chat.approval.skillProposal.preview")}</div>
              <pre className="approval-code">{preview}</pre>
            </div>
          ) : null}
        </div>
        <div className="approval-actions">
          <button type="button" className="approval-btn" onClick={onDeny}>
            {t("chat.approval.skillProposal.skip")}
          </button>
          <button type="button" className="approval-btn approval-btn-primary" onClick={() => onApprove(true)}>
            {t("chat.approval.skillProposal.save")}
          </button>
        </div>
      </ApprovalShell>
    );
  }

  if (paused.kind === "ask_user") {
    return (
      <ApprovalShell title={t("chat.approval.askUser.title")} icon={<MessageCircleQuestion className="w-4 h-4" />}>
        <AskUserForm
          arguments={(paused.arguments || {}) as Record<string, unknown>}
          question={paused.question}
          onSubmit={onAnswer}
        />
      </ApprovalShell>
    );
  }

  const rawTool = paused.tool || "tool";
  const tool = toolLabel(rawTool, t);
  const args = paused.arguments || {};
  const coderTasks = Array.isArray(args.coder_tasks)
    ? (args.coder_tasks as Array<Record<string, unknown>>)
    : [];

  if (rawTool === "spawn_subagents" && coderTasks.length > 0) {
    return (
      <ApprovalShell
        title={t("chat.approval.subagentBatch.title")}
        subtitle={t("chat.approval.subagentBatch.description", { count: coderTasks.length })}
        icon={<Users className="w-4 h-4" />}
      >
        <ul className="approval-list">
          {coderTasks.map((item, index) => (
            <li key={index}>
              {String(item.task || t("chat.approval.subagentBatch.taskFallback", { index: index + 1 }))}
            </li>
          ))}
        </ul>
        <div className="approval-actions">
          <button type="button" className="approval-btn" onClick={onDeny}>
            {t("chat.approval.subagentBatch.deny")}
          </button>
          <button type="button" className="approval-btn approval-btn-primary" onClick={() => onApprove(true)}>
            {t("chat.approval.subagentBatch.approveAll")}
          </button>
        </div>
      </ApprovalShell>
    );
  }

  const command = rawTool === "run_command" ? String(args.command || "") : "";
  const reasonKey =
    REASON_LABEL_KEYS[String(paused.reason || "dangerous_tool")] ?? REASON_LABEL_KEYS.dangerous_tool;
  const trustCommands = paused.trust_scope === "commands";

  return (
    <ApprovalShell
      title={t("chat.approval.inline.title")}
      subtitle={t(reasonKey, { tool })}
      icon={<ShieldAlert className="w-4 h-4" />}
      badge={<RiskBadge risk={paused.risk} t={t} />}
    >
      <div className="approval-tool">
        <Wrench className="w-3.5 h-3.5" />
        <span>{tool}</span>
      </div>
      {command ? (
        <pre className="approval-code">{command}</pre>
      ) : Object.keys(args).length > 0 ? (
        <pre className="approval-code">{formatArguments(args)}</pre>
      ) : null}
      {paused.warning ? <div className="approval-warning">{paused.warning}</div> : null}
      <div className="approval-actions">
        <button type="button" className="approval-btn" onClick={onDeny}>
          {t("chat.approval.tool.deny")}
        </button>
        <button type="button" className="approval-btn approval-btn-primary" onClick={() => onApprove(true)}>
          {t("chat.approval.tool.approve")}
        </button>
        <button
          type="button"
          className="approval-btn approval-btn-trust"
          onClick={() => onApprove(true, trustCommands ? { trustAll: true } : { trustTool: true })}
        >
          {trustCommands ? t("chat.approval.tool.trustCommands") : t("chat.approval.tool.trustTool")}
        </button>
      </div>
    </ApprovalShell>
  );
}
