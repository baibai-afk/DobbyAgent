import {
  Bot,
  Brain,
  CircleAlert,
  CircleCheck,
  CircleX,
  Clock,
  Eye,
  FilePen,
  FileSearch,
  FileText,
  FolderOpen,
  GitBranch,
  GitCommitHorizontal,
  Globe,
  Image,
  ListChecks,
  RefreshCw,
  Search,
  Sparkles,
  SquareTerminal,
  Undo2,
  Wrench,
} from "lucide-react";
import type { ReactElement } from "react";
import type { AgentEvent } from "../../api/client";
import { eventTypeLabel, type TranslateFn } from "../../i18n";
import { toolLabel } from "../../i18n/toolLabels";
import { clip, formatArguments } from "./format";

const ARG_PREVIEW_KEYS: Record<string, string[]> = {
  read_file: ["path", "file_path"],
  write_file: ["path", "file_path"],
  edit_file: ["path", "file_path"],
  list_directory: ["path", "directory"],
  search_files: ["pattern", "query"],
  run_command: ["command"],
  run_python: ["path", "code"],
  web_search: ["query"],
  extract_page: ["url"],
  browser_navigate: ["url"],
  semantic_search: ["query"],
  kb_search: ["query"],
  load_skill: ["name"],
  spawn_subagent: ["task"],
  analyze_image: ["path", "image_path"],
  http_request: ["url"],
};

export function summarizeToolArguments(
  tool: string,
  args: Record<string, unknown> | undefined,
): string {
  if (!args || typeof args !== "object") return "";
  for (const key of ARG_PREVIEW_KEYS[tool] || []) {
    const value = args[key];
    if (typeof value === "string" && value.trim()) return clip(value);
  }
  for (const value of Object.values(args)) {
    if (typeof value === "string" && value.trim()) return clip(value);
  }
  return "";
}

function toolNameOf(ev: AgentEvent): string {
  const meta = (ev.metadata || {}) as Record<string, unknown>;
  const fromMeta = typeof meta.tool === "string" ? meta.tool.trim() : "";
  if (fromMeta && ev.type !== "tool_call") return fromMeta;
  const raw = String(ev.content || "").split("\n")[0].trim();
  return (ev.type === "tool_call" ? raw : fromMeta || raw) || "tool";
}

function firstLine(text: string, limit = 90): string {
  const line = String(text || "")
    .split("\n")
    .map((item) => item.trim())
    .find(Boolean);
  return line ? clip(line, limit) : "";
}

function statusText(ev: AgentEvent, t: TranslateFn): string {
  const text = String(ev.content || "").trim();
  if (text) return clip(text, 110);
  const meta = (ev.metadata || {}) as Record<string, unknown>;
  const hint = String(meta.phase || meta.tool || "").trim();
  return hint ? clip(hint, 110) : t("activity.default");
}

type StepVisual = {
  icon: ReactElement;
  label: string;
  detail: string;
  title?: string;
  /** Full text shown when the row is expanded, or null when there is nothing more to show. */
  expanded: string | null;
  expandable: boolean;
};

/** Semantic per-tool icon for the timeline glyph. */
function toolIconOf(tool: string): ReactElement {
  if (/^browser_/.test(tool) || tool === "extract_page") return <Globe className="run-step-icon" />;
  switch (tool) {
    case "read_file":
      return <FileText className="run-step-icon" />;
    case "write_file":
      return <FilePen className="run-step-icon" />;
    case "edit_file":
      return <FilePen className="run-step-icon" />;
    case "list_directory":
      return <FolderOpen className="run-step-icon" />;
    case "search_files":
      return <FileSearch className="run-step-icon" />;
    case "run_command":
    case "run_python":
      return <SquareTerminal className="run-step-icon" />;
    case "web_search":
      return <Search className="run-step-icon" />;
    case "semantic_search":
    case "kb_search":
      return <ListChecks className="run-step-icon" />;
    case "analyze_image":
      return <Image className="run-step-icon" />;
    case "load_skill":
    case "list_skills":
      return <Sparkles className="run-step-icon" />;
    case "create_schedule":
    case "list_schedules":
    case "remove_schedule":
      return <Clock className="run-step-icon" />;
    case "spawn_subagent":
    case "spawn_subagents":
      return <Bot className="run-step-icon" />;
    case "verify_project":
      return <CircleCheck className="run-step-icon" />;
    case "git_status":
    case "git_diff":
    case "git_log":
    case "git_show":
    case "git_branch":
      return <GitBranch className="run-step-icon" />;
    case "git_add":
    case "git_commit":
      return <GitCommitHorizontal className="run-step-icon" />;
    case "git_restore":
    case "git_stash":
    case "git_switch":
      return <GitBranch className="run-step-icon" />;
    case "revert_file":
      return <Undo2 className="run-step-icon" />;
    case "finish_task":
      return <CircleCheck className="run-step-icon" />;
    default:
      return <Wrench className="run-step-icon" />;
  }
}

export function stepVisual(ev: AgentEvent, t: TranslateFn): StepVisual {
  const meta = (ev.metadata || {}) as Record<string, unknown>;

  if (ev.type === "status") {
    return {
      icon: <span className="run-step-pulse" aria-hidden />,
      label: statusText(ev, t),
      detail: "",
      expanded: null,
      expandable: false,
    };
  }

  if (ev.type === "thought" || ev.type === "thought_delta") {
    const text = String(ev.content || "").trim();
    return {
      icon: <Brain className="run-step-icon" />,
      label: t("chat.steps.thinking"),
      detail: text ? clip(text, 110) : "",
      expanded: text || null,
      expandable: Boolean(text),
    };
  }

  if (ev.type === "tool_call") {
    const tool = toolNameOf(ev);
    const args = meta.arguments as Record<string, unknown> | undefined;
    const summary = summarizeToolArguments(tool, args);
    let detail = summary;
    if (!detail) {
      detail =
        tool === "web_search" || tool === "semantic_search" || tool === "kb_search"
          ? t("chat.steps.searching")
          : t("chat.steps.running");
    }
    return {
      icon: toolIconOf(tool),
      label: toolLabel(tool, t),
      detail,
      title: String(ev.content || ""),
      expanded: args && Object.keys(args).length ? formatArguments(args) : null,
      expandable: Boolean(args && Object.keys(args).length),
    };
  }

  if (ev.type === "tool_result") {
    const tool = toolNameOf(ev);
    const ok = meta.success !== false;
    const blocked = meta.blocked === true;
    const output = String(ev.content || "");
    const args = meta.arguments as Record<string, unknown> | undefined;
    const summary = summarizeToolArguments(tool, args) || firstLine(output);
    return {
      icon: ok ? (
        toolIconOf(tool)
      ) : (
        <CircleX className="run-step-icon run-step-icon-error" />
      ),
      label: toolLabel(tool, t),
      detail: blocked
        ? t("chat.steps.blocked")
        : ok
          ? clip(summary, 110)
          : clip(firstLine(output) || t("chat.steps.failed"), 110),
      expanded: output.trim() ? output : null,
      expandable: Boolean(output.trim()),
    };
  }

  if (ev.type === "tool_output") {
    const tool = toolNameOf(ev);
    const output = String(ev.content || "");
    return {
      icon: toolIconOf(tool),
      label: t("chat.steps.output", { tool: toolLabel(tool, t) }),
      detail: firstLine(output, 110),
      expanded: output.trim() ? output : null,
      expandable: Boolean(output.trim()),
    };
  }

  // Reasoning-loop events (observe / reflect / replan) are compact status lines, not answers.
  if (ev.type === "observe" || ev.type === "reflect" || ev.type === "replan") {
    const text = String(ev.content || "").trim();
    const icon =
      ev.type === "observe" ? (
        <Eye className="run-step-icon" />
      ) : ev.type === "replan" ? (
        <RefreshCw className="run-step-icon" />
      ) : (
        <Brain className="run-step-icon" />
      );
    return {
      icon,
      label: eventTypeLabel(ev.type, t) || ev.type,
      detail: text ? clip(text, 110) : "",
      expanded: text.length > 100 ? text : null,
      expandable: text.length > 100,
    };
  }

  return {
    icon: <CircleAlert className="run-step-icon" />,
    label: eventTypeLabel(ev.type, t) || ev.type,
    detail: clip(String(ev.content || ""), 110),
    expanded: String(ev.content || "") || null,
    expandable: Boolean(String(ev.content || "").trim()),
  };
}
