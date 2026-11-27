import type { CustomModelEntry } from "../../api/client";

// Shared types / constants for the settings sections. Kept in one place so the
// page component and its extracted section components agree on the shapes.

export type PinnedContextTemplate = {
  id: string;
  label: string;
  prompt: string;
  enabled?: boolean;
};

export type ContextMenuConfig = {
  enabled: boolean;
  builtIn: {
    quick: boolean;
    code_audit: boolean;
    readme: boolean;
    batch_summary: boolean;
    kb_pick: boolean;
  };
  pinnedTemplates: PinnedContextTemplate[];
  kbCollections: string[];
};

export type ClipboardCustomRule = {
  id: string;
  name: string;
  pattern: string;
  enabled?: boolean;
  action: "prompt" | "skill";
  promptTemplate?: string;
  templateId?: string;
};

export type ClipboardCaptureConfig = {
  enabled: boolean;
  mode: "recommend" | "auto";
  paused: boolean;
  builtIn: {
    code: boolean;
    stack_trace: boolean;
    file_path: boolean;
    url: boolean;
    long_text: boolean;
  };
  customRules: ClipboardCustomRule[];
};

export type WindowAwarenessConfig = {
  enabled: boolean;
  policy: "blocklist" | "allowlist";
  blockedProcesses: string[];
  allowedProcesses: string[];
  skipWhenForegroundIsOrion: boolean;
};

export type KeyStatus = { configured?: boolean; masked?: string };

export type CustomModelDraft = {
  model: string;
  label: string;
  api_base: string;
  api_key: string;
};

export type ModelTestLine = { model: string; ok: boolean; detail: string; elapsedMs?: number };

export type SecurityConfig = {
  require_tool_approval: boolean;
  approval_auto_allow_file_edits: boolean;
  session_trust_approvals: boolean;
  http_require_approval: boolean;
};

export type CapabilitiesConfig = {
  git_tools_enabled: boolean;
  delivery_gate_enabled: boolean;
  delivery_gate_reviewer_enabled: boolean;
};

export const EMPTY_DRAFT: CustomModelDraft = {
  model: "",
  label: "",
  api_base: "",
  api_key: "",
};

export const PROVIDERS = [
  {
    id: "openai",
    label: "OpenAI",
    field: "openai_api_key" as const,
    placeholder: "sk-...",
    hint: "GPT-4o / GPT-4o-mini, etc.",
  },
  {
    id: "anthropic",
    label: "Anthropic",
    field: "anthropic_api_key" as const,
    placeholder: "sk-ant-...",
    hint: "Claude models",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    field: "deepseek_api_key" as const,
    placeholder: "sk-...",
    hint: "DeepSeek Chat, etc.",
  },
];

export const PRESETS: Array<CustomModelDraft & { title: string }> = [
  {
    title: "Ollama (local)",
    model: "ollama/llama3.2",
    label: "Ollama Llama3.2",
    api_base: "http://localhost:11434",
    api_key: "",
  },
  {
    title: "OpenRouter",
    model: "openrouter/meta-llama/llama-3.1-8b-instruct:free",
    label: "OpenRouter Llama",
    api_base: "https://openrouter.ai/api/v1",
    api_key: "",
  },
];

export function toDraft(entry: CustomModelEntry): CustomModelDraft {
  return {
    model: entry.model,
    label: entry.label || "",
    api_base: entry.api_base || "",
    api_key: "",
  };
}
