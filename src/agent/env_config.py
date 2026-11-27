from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class EnvFieldSpec:
    id: str
    settings_field: str
    env_key: str
    field_type: Literal["bool", "int", "float", "str"]
    source: Literal["env", "stored"] = "env"
    stored_key: str | None = None


@dataclass(frozen=True)
class EnvCategorySpec:
    id: str
    fields: tuple[EnvFieldSpec, ...]


ENV_CATEGORIES: tuple[EnvCategorySpec, ...] = (
    EnvCategorySpec(
        id="agent",
        fields=(
            EnvFieldSpec("llm_timeout", "llm_timeout", "LLM_TIMEOUT", "int"),
            EnvFieldSpec(
                "llm_first_byte_timeout",
                "llm_first_byte_timeout",
                "LLM_FIRST_BYTE_TIMEOUT",
                "int",
            ),
            EnvFieldSpec("llm_retries", "llm_retries", "LLM_RETRIES", "int"),
            EnvFieldSpec("context_max_chars", "context_max_chars", "CONTEXT_MAX_CHARS", "int"),
            EnvFieldSpec(
                "context_keep_recent_messages",
                "context_keep_recent_messages",
                "CONTEXT_KEEP_RECENT_MESSAGES",
                "int",
            ),
            EnvFieldSpec("enable_planning", "enable_planning", "ENABLE_PLANNING", "bool"),
            EnvFieldSpec("planning_min_chars", "planning_min_chars", "PLANNING_MIN_CHARS", "int"),
            EnvFieldSpec("memory_keep_turns", "memory_keep_turns", "MEMORY_KEEP_TURNS", "int"),
            EnvFieldSpec("shell_timeout", "shell_timeout", "SHELL_TIMEOUT", "int"),
            EnvFieldSpec("llm_stream_enabled", "llm_stream_enabled", "LLM_STREAM_ENABLED", "bool"),
        ),
    ),
    EnvCategorySpec(
        id="browser_web",
        fields=(
            EnvFieldSpec("browser_enabled", "browser_enabled", "BROWSER_ENABLED", "bool"),
            EnvFieldSpec("browser_headless", "browser_headless", "BROWSER_HEADLESS", "bool"),
            EnvFieldSpec("browser_block_media", "browser_block_media", "BROWSER_BLOCK_MEDIA", "bool"),
            EnvFieldSpec("web_search_enabled", "web_search_enabled", "WEB_SEARCH_ENABLED", "bool"),
            EnvFieldSpec(
                "browser_trusted_hosts",
                "browser_trusted_hosts",
                "BROWSER_TRUSTED_HOSTS",
                "str",
            ),
            EnvFieldSpec("web_search_max_results", "web_search_max_results", "WEB_SEARCH_MAX_RESULTS", "int"),
            EnvFieldSpec("vision_model", "vision_model", "VISION_MODEL", "str"),
            EnvFieldSpec(
                "chrome_devtools_enabled",
                "chrome_devtools_enabled",
                "",
                "bool",
                source="stored",
                stored_key="chrome_devtools_enabled",
            ),
            EnvFieldSpec(
                "chrome_devtools_browser_url",
                "chrome_devtools_browser_url",
                "",
                "str",
                source="stored",
                stored_key="chrome_devtools_browser_url",
            ),
        ),
    ),
    EnvCategorySpec(
        id="memory",
        fields=(
            EnvFieldSpec("cross_memory_enabled", "cross_memory_enabled", "CROSS_MEMORY_ENABLED", "bool"),
            EnvFieldSpec(
                "memory_tiered_recall_enabled",
                "memory_tiered_recall_enabled",
                "MEMORY_TIERED_RECALL_ENABLED",
                "bool",
            ),
            EnvFieldSpec(
                "memory_recall_new_sessions",
                "memory_recall_new_sessions",
                "MEMORY_RECALL_NEW_SESSIONS",
                "bool",
            ),
            EnvFieldSpec("memory_auto_recall", "memory_auto_recall", "MEMORY_AUTO_RECALL", "bool"),
            EnvFieldSpec("rag_enabled", "rag_enabled", "RAG_ENABLED", "bool"),
            EnvFieldSpec("rag_auto_recall", "rag_auto_recall", "RAG_AUTO_RECALL", "bool"),
            EnvFieldSpec("rag_auto_index", "rag_auto_index", "RAG_AUTO_INDEX", "bool"),
            EnvFieldSpec("memory_recall_max_chars", "memory_recall_max_chars", "MEMORY_RECALL_MAX_CHARS", "int"),
            EnvFieldSpec("memory_l1_top_k", "memory_l1_top_k", "MEMORY_L1_TOP_K", "int"),
            EnvFieldSpec("memory_l2_top_k", "memory_l2_top_k", "MEMORY_L2_TOP_K", "int"),
        ),
    ),
    EnvCategorySpec(
        id="multi_agent",
        fields=(
            EnvFieldSpec("multi_agent_enabled", "multi_agent_enabled", "MULTI_AGENT_ENABLED", "bool"),
            EnvFieldSpec("subagent_max_parallel", "subagent_max_parallel", "SUBAGENT_MAX_PARALLEL", "int"),
            EnvFieldSpec("subagent_max_steps", "subagent_max_steps", "SUBAGENT_MAX_STEPS", "int"),
            EnvFieldSpec("subagent_max_depth", "subagent_max_depth", "SUBAGENT_MAX_DEPTH", "int"),
        ),
    ),
    EnvCategorySpec(
        id="reasoning",
        fields=(
            EnvFieldSpec("paor_enabled", "paor_enabled", "PAOR_ENABLED", "bool"),
            EnvFieldSpec("replan_enabled", "replan_enabled", "REPLAN_ENABLED", "bool"),
            EnvFieldSpec("reflection_enabled", "reflection_enabled", "REFLECTION_ENABLED", "bool"),
            EnvFieldSpec("lessons_enabled", "lessons_enabled", "LESSONS_ENABLED", "bool"),
            EnvFieldSpec("lessons_auto_recall", "lessons_auto_recall", "LESSONS_AUTO_RECALL", "bool"),
        ),
    ),
    EnvCategorySpec(
        id="security",
        fields=(
            EnvFieldSpec("docker_enabled", "docker_enabled", "DOCKER_ENABLED", "bool"),
            EnvFieldSpec("http_enabled", "http_enabled", "HTTP_ENABLED", "bool"),
        ),
    ),
    EnvCategorySpec(
        id="extensions",
        fields=(
            EnvFieldSpec("mcp_enabled", "mcp_enabled", "MCP_ENABLED", "bool"),
            EnvFieldSpec("skills_auto_match", "skills_auto_match", "SKILLS_AUTO_MATCH", "bool"),
            EnvFieldSpec("skills_auto_create", "skills_auto_create", "SKILLS_AUTO_CREATE", "bool"),
            EnvFieldSpec("schedule_enabled", "schedule_enabled", "SCHEDULE_ENABLED", "bool"),
        ),
    ),
)

ENV_FIELD_BY_ID: dict[str, EnvFieldSpec] = {
    field.id: field for category in ENV_CATEGORIES for field in category.fields
}
