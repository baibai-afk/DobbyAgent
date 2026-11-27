import type { MessageKey, TranslateFn } from "./index";

export const TOOL_LABEL_KEYS: Record<string, MessageKey> = {
  spawn_subagent: "tools.names.spawn_subagent",
  spawn_subagents: "tools.names.spawn_subagents",
  read_file: "tools.names.read_file",
  write_file: "tools.names.write_file",
  edit_file: "tools.names.edit_file",
  list_directory: "tools.names.list_directory",
  search_files: "tools.names.search_files",
  run_command: "tools.names.run_command",
  run_python: "tools.names.run_python",
  finish_task: "tools.names.finish_task",
  web_search: "tools.names.web_search",
  extract_page: "tools.names.extract_page",
  verify_project: "tools.names.verify_project",
  semantic_search: "tools.names.semantic_search",
  kb_search: "tools.names.kb_search",
  load_skill: "tools.names.load_skill",
  list_skills: "tools.names.list_skills",
  browser_navigate: "tools.names.browser_navigate",
  browser_snapshot: "tools.names.browser_snapshot",
  analyze_image: "tools.names.analyze_image",
  create_schedule: "tools.names.create_schedule",
  list_schedules: "tools.names.list_schedules",
  remove_schedule: "tools.names.remove_schedule",
  ask_user: "tools.names.ask_user",
  collaborative_reason: "tools.names.collaborative_reason",
};

const SUBAGENT_ROLES = [
  "explorer",
  "coder",
  "reviewer",
  "planner",
  "general",
  "retriever",
  "validator",
  "creative",
  "ops",
] as const;

export type SubagentRole = (typeof SUBAGENT_ROLES)[number];

function isSubagentRole(role: string): role is SubagentRole {
  return (SUBAGENT_ROLES as readonly string[]).includes(role);
}

export function toolLabel(name: string, t?: TranslateFn): string {
  if (!t) return name.replace(/_/g, " ");
  const key = TOOL_LABEL_KEYS[name];
  if (key) return t(key);
  return name.replace(/_/g, " ");
}

export function roleDisplayName(role: string, t?: TranslateFn): string {
  const normalized = role.trim().toLowerCase() || "general";
  if (!t) return normalized;
  if (isSubagentRole(normalized)) {
    return t(`subagent.roles.${normalized}.name` as MessageKey);
  }
  return normalized;
}

export function roleDescription(role: string, t?: TranslateFn): string {
  const normalized = role.trim().toLowerCase() || "general";
  if (!t) return normalized;
  if (isSubagentRole(normalized)) {
    return t(`subagent.roles.${normalized}.description` as MessageKey);
  }
  return t("subagent.roles.general.description");
}
