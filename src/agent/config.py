from __future__ import annotations
import logging


from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from agent.settings_store import load_stored_settings, mask_api_key, save_stored_settings
from agent.custom_models import (
    add_custom_model_entry,
    all_available_model_ids,
    get_custom_models,
    merge_custom_models_patch,
    remove_custom_model_id,
)

logger = logging.getLogger(__name__)

AVAILABLE_MODELS = [
    "deepseek/deepseek-chat",
    "gpt-4o-mini",
    "gpt-4o",
    "claude-3-5-sonnet-20241022",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    deepseek_api_key: str | None = None

    default_model: str = "deepseek/deepseek-chat"
    # default_factory, not a bare Path.cwd(): a class-level default is evaluated
    # once at import time, so every later Settings() would point at whatever the
    # cwd was when the module was first imported.
    workspace_root: Path = Field(default_factory=Path.cwd)
    max_steps: int = 15
    step_limit_enabled: bool = False
    llm_timeout: int = 300
    # Max seconds to wait for the FIRST byte of a response. A queued/hung endpoint
    # would otherwise burn the whole llm_timeout before any feedback reaches the user.
    # 0 disables the watchdog and keeps the old "wait until llm_timeout" behaviour.
    llm_first_byte_timeout: int = 60
    llm_retries: int = 1
    llm_stream_enabled: bool = True
    session_checkpoint_steps: int = 5
    prompt_include_skill_bodies: bool = False
    planning_require_keyword: bool = True
    enable_planning: bool = True
    planning_min_chars: int = 80
    memory_keep_turns: int = 8
    memory_compress_after_steps: int = 10
    tool_result_max_chars: int = 2000
    tool_result_summarize_threshold: int = 3500
    # Hard ceiling on what one request may carry to the model. Long single-turn
    # tasks accumulate hundreds of assistant/tool messages that the turn-based
    # compression can never fold away (one user turn == hundreds of steps), so
    # without this the payload grows without bound and the endpoint stalls.
    # 0 disables the ceiling.
    context_max_chars: int = 80000
    # Messages always kept verbatim at the tail when the ceiling is enforced.
    context_keep_recent_messages: int = 40
    session_events_soft_limit: int = 400
    shell_timeout: int = 30
    http_enabled: bool = True
    http_max_response_bytes: int = 50_000
    http_block_private_hosts: bool = True
    http_allowed_hosts: str = ""
    http_require_approval: bool = False

    require_tool_approval: bool = True
    approval_auto_allow_file_edits: bool = True
    session_trust_approvals: bool = True
    command_whitelist: str = (
        "python,py,pip,pip3,node,npm,npx,yarn,pnpm,dir,ls,type,cat,echo,findstr,where,"
        "wc,grep,rg,git,cd,chdir,pushd,popd,pytest,make,cargo,go,dotnet,uv,poetry,"
        "ruff,mypy,tsc,vitest,jest,cmd,tree,more,head,tail,cls,ver"
    )
    docker_enabled: bool = True
    docker_image: str = "python:3.12-slim"
    docker_network: str = "none"
    git_tools_enabled: bool = True
    delivery_gate_enabled: bool = True
    delivery_gate_reviewer_enabled: bool = True
    # Hard cap on the one-shot pre-delivery review; exceeding it skips the review.
    delivery_gate_review_timeout: int = 60
    # Session token budget: 0 = unlimited. action ∈ warn | downgrade | stop.
    session_token_budget: int = 0
    session_budget_warn_pct: int = 80
    session_budget_action: str = "warn"
    # Hard deny for destructive shell/Python (never waveable via approval).
    dangerous_command_block_enabled: bool = True

    operator_role: str = "standard"
    audit_enabled: bool = False
    audit_include_tool_args: bool = False
    audit_mirror_goal: bool = False
    audit_max_file_mb: int = 50
    redact_enabled: bool = False
    redact_in_llm_context: bool = False
    redact_extra_patterns: str = ""
    guardrails_enabled: bool = False
    guardrails_block_input: bool = True
    guardrails_block_output: bool = False
    guardrails_llm_enabled: bool = False
    guardrails_model: str | None = None
    guardrails_blocked_patterns: str = ""

    mcp_enabled: bool = True
    skills_auto_match: bool = True
    skills_auto_create: bool = True
    skills_auto_create_confirm: bool = True
    skills_auto_create_min_steps: int = 4
    skills_auto_create_min_tools: int = 2

    goal_default_budget: int = 128_000
    goal_max_auto_resumes: int = 15
    goal_blocker_threshold: int = 3

    multi_agent_enabled: bool = True
    subagent_max_steps: int = 25
    subagent_max_depth: int = 2
    subagent_max_parallel: int = 3
    # Wall-clock budget for one subagent run; 0 disables the cap.
    subagent_timeout_s: int = 600
    multi_agent_bus_enabled: bool = False
    multi_agent_bus_persist: bool = False
    multi_agent_bus_max_messages: int = 200
    multi_agent_arbitration_enabled: bool = False
    multi_agent_auto_arbitrate: bool = False
    multi_agent_arbitrator_model: str | None = None
    multi_agent_arbitration_min_confidence: float = 0.6

    coder_cli_enabled: bool = True
    coder_cli_binary: str = "opencode"
    coder_cli_model: str = ""
    coder_cli_timeout: int = 600
    coder_cli_output_format: str = "json"
    coder_cli_extra_args: str = ""

    schedule_enabled: bool = True
    schedule_embed_in_desktop: bool = True
    schedule_auto_approve: bool = True
    schedule_default_model: str | None = None
    schedule_max_job_runtime: int = 600
    schedule_timezone: str = "Asia/Shanghai"

    browser_enabled: bool = True
    browser_headless: bool = True
    browser_timeout_ms: int = 30_000
    browser_navigation_timeout_ms: int = 15_000
    browser_block_media: bool = True
    browser_idle_timeout_s: int = 600
    browser_trusted_hosts: str = ""
    web_search_enabled: bool = True
    web_search_max_results: int = 3
    web_search_backends: str = "duckduckgo,bing,google"
    web_search_timeout: int = 12
    web_search_retries: int = 1
    web_search_region: str = "wt-wt"
    web_extract_max_chars: int = 8000
    vision_model: str = ""
    image_model: str = "dall-e-3"
    tts_provider: str = "auto"
    tts_voice: str = "alloy"
    edge_tts_voice: str = "zh-CN-XiaoxiaoNeural"
    collaborative_critic_model: str = "claude-3-5-sonnet-20241022"

    trace_enabled: bool = True
    templates_enabled: bool = False
    cross_memory_enabled: bool = False
    memory_summary_max_chars: int = 500
    routing_enabled: bool = True
    # Empty = fall back to default_model. Routing is a no-op until a second
    # model is actually named, so enabling it by default never swaps models.
    routing_fast_model: str = ""
    routing_heavy_model: str = ""
    routing_budget_block_pct: int = 80
    rag_enabled: bool = False
    rag_auto_index: bool = False
    rag_chunk_chars: int = 800
    rag_embedding_model: str = "text-embedding-3-small"
    kb_enabled: bool = False
    kb_default_collection: str = "default"
    kb_api_key: str | None = None
    kb_api_host: str = "127.0.0.1"
    kb_api_port: int = 8765
    kb_incremental_enabled: bool = True
    kb_watch_enabled: bool = False
    kb_watch_debounce_sec: int = 5
    kb_watch_paths: str = ""
    kb_qna_enabled: bool = False
    kb_qna_min_score: float = 0.35
    kb_chunk_overlap: int = 100
    kb_search_max_chars: int = 2000
    incremental_compress_enabled: bool = True
    schema_trim_enabled: bool = True
    schema_intent_match_enabled: bool = True
    schema_intent_min_score: float = 2.0
    schema_mcp_max_tools: int = 12
    daily_token_limit: int = 0

    ingest_enabled: bool = True
    ingest_max_file_mb: int = 25
    video_enabled: bool = True
    stt_model: str = "whisper-1"
    video_max_frames: int = 8
    ocr_enabled: bool = True
    memory_auto_recall: bool = False
    rag_auto_recall: bool = False
    memory_recall_max_chars: int = 800
    llm_memory_summarize_enabled: bool = False
    memory_vector_backend: str = "sqlite"
    memory_tiered_recall_enabled: bool = True
    memory_recall_new_sessions: bool = False
    memory_l1_top_k: int = 6
    memory_l2_top_k: int = 8
    memory_decay_half_life_days: float = 30.0
    memory_link_expand_k: int = 5
    memory_cluster_similarity_threshold: float = 0.82
    idle_inference_enabled: bool = False
    idle_inference_after_sec: int = 300
    idle_inference_model: str = ""
    output_tools_enabled: bool = True
    prompt_profile: str = "default"
    prompt_profiles_enabled: bool = True
    prompt_watch_debounce_sec: int = 2
    output_format: str = "markdown"
    output_format_strict: bool = False
    plugins_enabled: bool = False
    plugins_catalog_url: str = ""
    plugins_catalog_ttl_sec: int = 3600
    dashboard_enabled: bool = False
    dashboard_api_key: str | None = None
    dashboard_api_host: str = "127.0.0.1"
    dashboard_api_port: int = 8766
    dashboard_sse_enabled: bool = True
    dashboard_sse_poll_ms: int = 1000

    desktop_enabled: bool = True
    desktop_api_host: str = "127.0.0.1"
    desktop_api_port: int = 8770

    dag_planning_enabled: bool = False
    reflection_enabled: bool = False
    reflection_llm_enabled: bool = False
    lessons_enabled: bool = True
    lessons_auto_recall: bool = False
    lessons_max_chars: int = 500
    reasoning_alternatives_enabled: bool = False
    plan_with_alternatives: bool = False

    paor_enabled: bool = False
    plan_fast_exec: bool = True
    replan_enabled: bool = False
    replan_failure_threshold: int = 2
    replan_max_count: int = 3
    replan_full_cooldown_steps: int = 2

    task_complexity_auto_enabled: bool = True
    task_complexity_moderate_threshold: int = 3
    task_complexity_complex_threshold: int = 6
    task_complexity_max_steps_moderate: int = 20
    task_complexity_max_steps_complex: int = 30

    tool_schema_validation: bool = False
    math_tools_enabled: bool = True
    sqlite_tools_enabled: bool = False
    sqlite_max_rows: int = 200
    sqlite_query_timeout: int = 30

    def resolve_workspace(self) -> Path:
        return self.workspace_root.resolve()

    _LEGACY_VISION_DEFAULT = "gpt-4o"

    def effective_vision_model(self) -> str:
        """Vision model for analyze_image/OCR fallback; defaults to the chat model."""
        chosen = (self.vision_model or "").strip()
        if not chosen:
            return self.default_model
        if chosen == self._LEGACY_VISION_DEFAULT and not self.openai_api_key:
            return self.default_model
        return chosen

    def get_command_whitelist(self) -> list[str]:
        return [part.strip().lower() for part in self.command_whitelist.split(",") if part.strip()]

    def get_browser_trusted_hosts(self) -> list[str]:
        return [part.strip().lower() for part in self.browser_trusted_hosts.split(",") if part.strip()]

    def apply_api_keys(self) -> None:
        import os

        if self.openai_api_key:
            os.environ["OPENAI_API_KEY"] = self.openai_api_key
        if self.anthropic_api_key:
            os.environ["ANTHROPIC_API_KEY"] = self.anthropic_api_key
        if self.deepseek_api_key:
            os.environ["DEEPSEEK_API_KEY"] = self.deepseek_api_key

        if self.coder_cli_enabled:
            try:
                from agent.coder_cli.auth_sync import sync_coder_cli_credentials

                sync_coder_cli_credentials(self)
            except OSError:
                pass

    def loop_max_steps(self) -> int:
        """Effective step cap for AgentLoop; 0 means unlimited."""
        return self.max_steps if self.step_limit_enabled else 0

    def to_stored_dict(self) -> dict[str, Any]:
        from agent.mcp.config import read_chrome_devtools_mcp_settings

        stored = load_stored_settings(workspace=self.resolve_workspace())
        chrome_enabled, chrome_url = read_chrome_devtools_mcp_settings()
        return {
            "openai_api_key": self.openai_api_key,
            "anthropic_api_key": self.anthropic_api_key,
            "deepseek_api_key": self.deepseek_api_key,
            "default_model": self.default_model,
            "workspace_root": str(self.workspace_root),
            "max_steps": self.max_steps,
            "step_limit_enabled": self.step_limit_enabled,
            "llm_timeout": self.llm_timeout,
            "llm_first_byte_timeout": self.llm_first_byte_timeout,
            "llm_retries": self.llm_retries,
            "context_max_chars": self.context_max_chars,
            "context_keep_recent_messages": self.context_keep_recent_messages,
            "shell_timeout": self.shell_timeout,
            "skills_auto_create": self.skills_auto_create,
            "skills_auto_create_confirm": self.skills_auto_create_confirm,
            "subagent_max_parallel": self.subagent_max_parallel,
            "subagent_timeout_s": self.subagent_timeout_s,
            "browser_enabled": self.browser_enabled,
            "browser_headless": self.browser_headless,
            "browser_trusted_hosts": self.browser_trusted_hosts,
            "browser_block_media": self.browser_block_media,
            "web_search_enabled": self.web_search_enabled,
            "require_tool_approval": self.require_tool_approval,
            "approval_auto_allow_file_edits": self.approval_auto_allow_file_edits,
            "session_trust_approvals": self.session_trust_approvals,
            "http_require_approval": self.http_require_approval,
            "command_whitelist": self.command_whitelist,
            "git_tools_enabled": self.git_tools_enabled,
            "delivery_gate_enabled": self.delivery_gate_enabled,
            "delivery_gate_reviewer_enabled": self.delivery_gate_reviewer_enabled,
            "delivery_gate_review_timeout": self.delivery_gate_review_timeout,
            "session_token_budget": self.session_token_budget,
            "session_budget_warn_pct": self.session_budget_warn_pct,
            "session_budget_action": self.session_budget_action,
            "dangerous_command_block_enabled": self.dangerous_command_block_enabled,
            "chrome_devtools_enabled": stored.get("chrome_devtools_enabled", chrome_enabled),
            "chrome_devtools_browser_url": stored.get("chrome_devtools_browser_url") or chrome_url,
        }

    def to_public_dict(self) -> dict[str, Any]:
        from agent.mcp.manager import get_mcp_manager
        from agent.sandbox.docker_executor import is_docker_available
        from agent.skills.registry import get_skill_registry
        from agent.tools.git import git_available as is_git_available

        mcp_servers: list[dict[str, Any]] = []
        try:
            manager = get_mcp_manager()
            mcp_servers = [
                {
                    "id": s.server_id,
                    "status": s.status,
                    "enabled": s.enabled,
                    "transport": s.transport,
                    "tool_count": s.tool_count,
                    "error": s.error,
                }
                for s in manager.server_statuses()
            ]
        except Exception:
            logger.debug("to_public_dict suppressed exception", exc_info=True)

        skills_count = len(get_skill_registry().list())
        chrome_enabled, chrome_url = self.chrome_devtools_public_settings()

        return {
            "default_model": self.default_model,
            "workspace_root": str(self.resolve_workspace()),
            "max_steps": self.max_steps,
            "step_limit_enabled": self.step_limit_enabled,
            "llm_timeout": self.llm_timeout,
            "llm_first_byte_timeout": self.llm_first_byte_timeout,
            "context_max_chars": self.context_max_chars,
            "context_keep_recent_messages": self.context_keep_recent_messages,
            "shell_timeout": self.shell_timeout,
            "models": AVAILABLE_MODELS,
            "require_tool_approval": self.require_tool_approval,
            "approval_auto_allow_file_edits": self.approval_auto_allow_file_edits,
            "session_trust_approvals": self.session_trust_approvals,
            "http_require_approval": self.http_require_approval,
            "command_whitelist": self.command_whitelist,
            "docker_enabled": self.docker_enabled,
            "docker_available": is_docker_available(),
            "git_tools_enabled": self.git_tools_enabled,
            "delivery_gate_enabled": self.delivery_gate_enabled,
            "delivery_gate_reviewer_enabled": self.delivery_gate_reviewer_enabled,
            "delivery_gate_review_timeout": self.delivery_gate_review_timeout,
            "session_token_budget": self.session_token_budget,
            "session_budget_warn_pct": self.session_budget_warn_pct,
            "session_budget_action": self.session_budget_action,
            "dangerous_command_block_enabled": self.dangerous_command_block_enabled,
            "git_available": is_git_available(),
            "mcp_enabled": self.mcp_enabled,
            "skills_auto_match": self.skills_auto_match,
            "skills_auto_create": self.skills_auto_create,
            "skills_auto_create_confirm": self.skills_auto_create_confirm,
            "skills_auto_create_min_steps": self.skills_auto_create_min_steps,
            "skills_auto_create_min_tools": self.skills_auto_create_min_tools,
            "planning_min_chars": self.planning_min_chars,
            "planning_require_keyword": self.planning_require_keyword,
            "llm_stream_enabled": self.llm_stream_enabled,
            "session_checkpoint_steps": self.session_checkpoint_steps,
            "prompt_include_skill_bodies": self.prompt_include_skill_bodies,
            "trace_enabled": self.trace_enabled,
            "templates_enabled": self.templates_enabled,
            "cross_memory_enabled": self.cross_memory_enabled,
            "routing_enabled": self.routing_enabled,
            "rag_enabled": self.rag_enabled,
            "kb_enabled": self.kb_enabled,
            "kb_qna_enabled": self.kb_qna_enabled,
            "skills_count": skills_count,
            "multi_agent_enabled": self.multi_agent_enabled,
            "subagent_max_steps": self.subagent_max_steps,
            "subagent_max_depth": self.subagent_max_depth,
            "subagent_max_parallel": self.subagent_max_parallel,
            "subagent_timeout_s": self.subagent_timeout_s,
            "coder_cli_enabled": self.coder_cli_enabled,
            "coder_cli_binary": self.coder_cli_binary,
            "schedule_enabled": self.schedule_enabled,
            "schedule_embed_in_desktop": self.schedule_embed_in_desktop,
            "schedule_auto_approve": self.schedule_auto_approve,
            "schedule_max_job_runtime": self.schedule_max_job_runtime,
            "schedule_timezone": self.schedule_timezone,
            "browser_enabled": self.browser_enabled,
            "browser_headless": self.browser_headless,
            "browser_block_media": self.browser_block_media,
            "browser_trusted_hosts": self.browser_trusted_hosts,
            "browser_navigation_timeout_ms": self.browser_navigation_timeout_ms,
            "browser_idle_timeout_s": self.browser_idle_timeout_s,
            "web_search_enabled": self.web_search_enabled,
            "web_search_backends": self.web_search_backends,
            "chrome_devtools_enabled": chrome_enabled,
            "chrome_devtools_browser_url": chrome_url,
            "vision_model": self.vision_model,
            "effective_vision_model": self.effective_vision_model(),
            "image_model": self.image_model,
            "tts_provider": self.tts_provider,
            "collaborative_critic_model": self.collaborative_critic_model,
            "mcp_servers": mcp_servers,
            "api_keys": {
                "openai": {
                    "configured": bool(self.openai_api_key),
                    "masked": mask_api_key(self.openai_api_key),
                },
                "anthropic": {
                    "configured": bool(self.anthropic_api_key),
                    "masked": mask_api_key(self.anthropic_api_key),
                },
                "deepseek": {
                    "configured": bool(self.deepseek_api_key),
                    "masked": mask_api_key(self.deepseek_api_key),
                },
            },
            "recent_workspaces": get_recent_workspaces(),
        }

    def chrome_devtools_public_settings(self) -> tuple[bool, str]:
        from agent.mcp.config import read_chrome_devtools_mcp_settings

        stored = load_stored_settings(workspace=self.resolve_workspace())
        parsed_enabled, parsed_url = read_chrome_devtools_mcp_settings()
        enabled = stored.get("chrome_devtools_enabled")
        browser_url = stored.get("chrome_devtools_browser_url")
        if enabled is None:
            enabled = parsed_enabled
        if not browser_url:
            browser_url = parsed_url
        return bool(enabled), str(browser_url)


_settings: Settings | None = None
RECENT_WORKSPACES_MAX = 8


def _validate_workspace_path(path: str | Path) -> Path:
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"Workspace path is not a directory: {resolved}")
    return resolved


DESKTOP_WORKSPACE_DIRNAME = "OrionWorkspace"


def default_desktop_workspace() -> Path:
    """Dedicated folder for agent output when nothing has been chosen yet.

    Falling back to ``Path.cwd()`` means that launching the desktop app from a
    source checkout makes every task artifact (scratch scripts, JSON dumps,
    downloaded pages) land inside the repository and show up in ``git status``.
    """
    return Path.home() / DESKTOP_WORKSPACE_DIRNAME


def looks_like_source_checkout(path: Path) -> bool:
    """True when ``path`` is the root of a git working tree."""
    try:
        return (Path(path) / ".git").exists()
    except OSError:
        return False


def ensure_default_workspace() -> Path:
    """First desktop launch: use a dedicated folder instead of the process cwd.

    Only acts when the user has never picked a workspace — an explicit choice,
    even a suboptimal one, is never overridden. Returns the active workspace.
    """
    bootstrap = load_stored_settings()
    if bootstrap.get("workspace_root"):
        return Path(bootstrap["workspace_root"])

    target = default_desktop_workspace()
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError:
        logger.warning("Could not create default workspace %s; keeping cwd", target)
        return Path.cwd()
    save_stored_settings({**bootstrap, "workspace_root": str(target)})
    logger.info("Default workspace initialised at %s", target)
    return target


def _push_recent_workspace(recents: list[str], workspace_path: Path) -> list[str]:
    key = str(workspace_path)
    merged = [key] + [item for item in recents if item != key]
    return merged[:RECENT_WORKSPACES_MAX]


def all_available_models() -> list[str]:
    return all_available_model_ids()


def get_recent_workspaces() -> list[str]:
    settings = get_settings()
    stored = load_stored_settings(workspace=settings.resolve_workspace())
    recents = list(stored.get("recent_workspaces") or [])
    return _push_recent_workspace(recents, settings.resolve_workspace())


def _merge_stored_settings(settings: Settings) -> Settings:
    bootstrap = load_stored_settings()
    stored = dict(bootstrap)
    workspace = bootstrap.get("workspace_root")
    if workspace:
        target_stored = load_stored_settings(workspace=Path(workspace))
        if target_stored:
            stored = {**bootstrap, **target_stored}

    if not stored:
        return settings

    updates: dict[str, Any] = {}
    for field in (
        "openai_api_key",
        "anthropic_api_key",
        "deepseek_api_key",
        "default_model",
        "max_steps",
        "step_limit_enabled",
        "llm_timeout",
        "llm_first_byte_timeout",
        "llm_retries",
        "context_max_chars",
        "context_keep_recent_messages",
        "shell_timeout",
        "skills_auto_create",
        "skills_auto_create_confirm",
        "subagent_max_parallel",
        "subagent_timeout_s",
        "browser_enabled",
        "browser_headless",
        "browser_trusted_hosts",
        "browser_block_media",
        "web_search_enabled",
        "require_tool_approval",
        "approval_auto_allow_file_edits",
        "session_trust_approvals",
        "http_require_approval",
        "command_whitelist",
        "git_tools_enabled",
        "delivery_gate_enabled",
        "delivery_gate_reviewer_enabled",
        "dangerous_command_block_enabled",
        "delivery_gate_review_timeout",
        "session_token_budget",
        "session_budget_warn_pct",
        "session_budget_action",
        "trace_enabled",
    ):
        value = stored.get(field)
        if field == "browser_trusted_hosts":
            if value is not None:
                updates[field] = str(value).strip()
            continue
        if field == "command_whitelist":
            if value is not None and str(value).strip():
                updates[field] = str(value).strip()
            continue
        if value is not None and value != "":
            if field in {
                "max_steps",
                "shell_timeout",
                "subagent_max_parallel",
                "subagent_timeout_s",
                "llm_timeout",
                "llm_first_byte_timeout",
                "llm_retries",
                "context_max_chars",
                "context_keep_recent_messages",
                "delivery_gate_review_timeout",
                "session_token_budget",
                "session_budget_warn_pct",
            }:
                updates[field] = int(value)
            elif field in {
                "step_limit_enabled",
                "skills_auto_create",
                "skills_auto_create_confirm",
                "browser_enabled",
                "browser_headless",
                "browser_block_media",
                "web_search_enabled",
                "require_tool_approval",
                "approval_auto_allow_file_edits",
                "session_trust_approvals",
                "http_require_approval",
                "git_tools_enabled",
                "delivery_gate_enabled",
                "delivery_gate_reviewer_enabled",
                "dangerous_command_block_enabled",
                "trace_enabled",
            }:
                updates[field] = bool(value)
            else:
                updates[field] = value

    workspace = stored.get("workspace_root")
    if workspace:
        updates["workspace_root"] = Path(workspace)

    if updates:
        return settings.model_copy(update=updates)
    return settings


def _base_settings() -> Settings:
    """Build a fresh ``Settings`` whose ``.env`` belongs to the active workspace.

    ``SettingsConfigDict(env_file=".env")`` resolves against the *process cwd*,
    but the desktop app can switch workspace at runtime — and the env-config
    endpoint writes to ``<workspace>/.env`` (``env_settings.env_file_path``).
    Reading the cwd's file while writing the workspace's silently discarded every
    env edit made after a workspace switch (and made tests order-dependent,
    because the value seen depended on which .env the runner happened to cwd in).

    Pin ``_env_file`` to the workspace explicitly; fall back to no env file at
    all rather than leaking another project's .env into this workspace.
    """
    workspace = load_stored_settings().get("workspace_root")
    if not workspace:
        return Settings()
    env_file = Path(workspace) / ".env"
    return Settings(_env_file=str(env_file) if env_file.is_file() else None)


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = _merge_stored_settings(_base_settings())
        _settings.apply_api_keys()
    return _settings


def reset_settings() -> None:
    global _settings
    _settings = None


def update_settings(updates: dict[str, Any]) -> Settings:
    global _settings
    current = get_settings()
    old_stored = load_stored_settings(workspace=current.resolve_workspace())
    data = current.to_stored_dict()
    recents = list(old_stored.get("recent_workspaces") or [])

    for field in ("openai_api_key", "anthropic_api_key", "deepseek_api_key"):
        clear_field = f"clear_{field}"
        if updates.get(clear_field):
            data[field] = None
            continue
        if field not in updates:
            continue
        value = updates[field]
        if value is None:
            continue
        stripped = str(value).strip()
        if stripped:
            data[field] = stripped

    if "default_model" in updates and updates["default_model"]:
        data["default_model"] = str(updates["default_model"]).strip()

    if "workspace_root" in updates and updates["workspace_root"]:
        workspace_path = _validate_workspace_path(updates["workspace_root"])
        data["workspace_root"] = str(workspace_path)
        recents = _push_recent_workspace(recents, workspace_path)

    if "max_steps" in updates and updates["max_steps"] is not None:
        max_steps = int(updates["max_steps"])
        if max_steps < 5 or max_steps > 50:
            raise ValueError("max_steps must be between 5 and 50")
        data["max_steps"] = max_steps

    if "step_limit_enabled" in updates and updates["step_limit_enabled"] is not None:
        data["step_limit_enabled"] = bool(updates["step_limit_enabled"])

    if "shell_timeout" in updates and updates["shell_timeout"] is not None:
        timeout = int(updates["shell_timeout"])
        if timeout < 1 or timeout > 3600:
            raise ValueError("shell_timeout must be between 1 and 3600 seconds")
        data["shell_timeout"] = timeout

    if "llm_timeout" in updates and updates["llm_timeout"] is not None:
        llm_timeout = int(updates["llm_timeout"])
        if llm_timeout < 30 or llm_timeout > 1800:
            raise ValueError("llm_timeout must be between 30 and 1800 seconds")
        data["llm_timeout"] = llm_timeout

    if "llm_first_byte_timeout" in updates and updates["llm_first_byte_timeout"] is not None:
        first_byte = int(updates["llm_first_byte_timeout"])
        if first_byte < 0 or first_byte > 600:
            raise ValueError("llm_first_byte_timeout must be between 0 and 600 seconds")
        data["llm_first_byte_timeout"] = first_byte

    if "llm_retries" in updates and updates["llm_retries"] is not None:
        llm_retries = int(updates["llm_retries"])
        if llm_retries < 0 or llm_retries > 5:
            raise ValueError("llm_retries must be between 0 and 5")
        data["llm_retries"] = llm_retries

    if "context_max_chars" in updates and updates["context_max_chars"] is not None:
        max_chars = int(updates["context_max_chars"])
        if max_chars != 0 and (max_chars < 5000 or max_chars > 2_000_000):
            raise ValueError(
                "context_max_chars must be 0 (unlimited) or between 5000 and 2000000"
            )
        data["context_max_chars"] = max_chars

    if (
        "context_keep_recent_messages" in updates
        and updates["context_keep_recent_messages"] is not None
    ):
        keep_recent = int(updates["context_keep_recent_messages"])
        if keep_recent < 2 or keep_recent > 500:
            raise ValueError("context_keep_recent_messages must be between 2 and 500")
        data["context_keep_recent_messages"] = keep_recent

    if "session_budget_action" in updates and updates["session_budget_action"] is not None:
        action = str(updates["session_budget_action"]).strip().lower()
        if action not in {"warn", "downgrade", "stop"}:
            raise ValueError("session_budget_action must be one of: warn, downgrade, stop")
        data["session_budget_action"] = action

    if "skills_auto_create" in updates and updates["skills_auto_create"] is not None:
        data["skills_auto_create"] = bool(updates["skills_auto_create"])

    if "skills_auto_create_confirm" in updates and updates["skills_auto_create_confirm"] is not None:
        data["skills_auto_create_confirm"] = bool(updates["skills_auto_create_confirm"])

    if "subagent_max_parallel" in updates and updates["subagent_max_parallel"] is not None:
        parallel = int(updates["subagent_max_parallel"])
        if parallel < 1 or parallel > 8:
            raise ValueError("subagent_max_parallel must be between 1 and 8")
        data["subagent_max_parallel"] = parallel

    if "subagent_timeout_s" in updates and updates["subagent_timeout_s"] is not None:
        timeout_s = int(updates["subagent_timeout_s"])
        if timeout_s < 0 or timeout_s > 86400:
            raise ValueError("subagent_timeout_s must be between 0 and 86400 seconds")
        data["subagent_timeout_s"] = timeout_s

    for bool_field in (
        "browser_enabled",
        "browser_headless",
        "browser_block_media",
        "web_search_enabled",
        "chrome_devtools_enabled",
        "git_tools_enabled",
        "delivery_gate_enabled",
        "delivery_gate_reviewer_enabled",
        "dangerous_command_block_enabled",
        "trace_enabled",
    ):
        if bool_field in updates and updates[bool_field] is not None:
            data[bool_field] = bool(updates[bool_field])

    if "browser_trusted_hosts" in updates and updates["browser_trusted_hosts"] is not None:
        data["browser_trusted_hosts"] = str(updates["browser_trusted_hosts"]).strip()

    for approval_bool_field in (
        "require_tool_approval",
        "approval_auto_allow_file_edits",
        "session_trust_approvals",
        "http_require_approval",
    ):
        if approval_bool_field in updates and updates[approval_bool_field] is not None:
            data[approval_bool_field] = bool(updates[approval_bool_field])

    if "command_whitelist" in updates and updates["command_whitelist"] is not None:
        raw_tokens = str(updates["command_whitelist"]).replace("\n", ",").split(",")
        cleaned: list[str] = []
        for token in raw_tokens:
            item = token.strip().lower()
            if item and item not in cleaned:
                cleaned.append(item)
        if not cleaned:
            raise ValueError("command_whitelist cannot be empty")
        data["command_whitelist"] = ", ".join(cleaned)

    if "chrome_devtools_browser_url" in updates and updates["chrome_devtools_browser_url"] is not None:
        url = str(updates["chrome_devtools_browser_url"]).strip()
        if not url:
            raise ValueError("chrome_devtools_browser_url cannot be empty")
        data["chrome_devtools_browser_url"] = url

    chrome_mcp_sync = any(
        key in updates and updates[key] is not None
        for key in ("chrome_devtools_enabled", "chrome_devtools_browser_url")
    )

    if "custom_models" in updates and updates["custom_models"] is not None:
        existing = get_custom_models()
        data["custom_models"] = merge_custom_models_patch(existing, updates["custom_models"])

    if updates.get("add_custom_model"):
        existing = list(data.get("custom_models") or get_custom_models())
        data["custom_models"] = add_custom_model_entry(existing, updates["add_custom_model"])

    if updates.get("add_custom_model_entry"):
        existing = list(data.get("custom_models") or get_custom_models())
        data["custom_models"] = add_custom_model_entry(existing, updates["add_custom_model_entry"])

    if updates.get("remove_custom_model"):
        existing = list(data.get("custom_models") or get_custom_models())
        data["custom_models"] = remove_custom_model_id(existing, str(updates["remove_custom_model"]))

    data["recent_workspaces"] = recents
    workspace = Path(data.get("workspace_root") or current.workspace_root)
    save_stored_settings(data, workspace=workspace)

    if chrome_mcp_sync:
        from agent.mcp.config import apply_chrome_devtools_mcp

        apply_chrome_devtools_mcp(
            enabled=bool(data.get("chrome_devtools_enabled", False)),
            browser_url=str(data.get("chrome_devtools_browser_url") or "http://127.0.0.1:9222"),
        )

    bootstrap = load_stored_settings()
    for key in (
        "openai_api_key",
        "anthropic_api_key",
        "deepseek_api_key",
        "default_model",
        "max_steps",
        "step_limit_enabled",
        "llm_timeout",
        "llm_first_byte_timeout",
        "llm_retries",
        "context_max_chars",
        "context_keep_recent_messages",
        "shell_timeout",
        "workspace_root",
        "skills_auto_create",
        "skills_auto_create_confirm",
        "subagent_max_parallel",
        "subagent_timeout_s",
        "browser_enabled",
        "browser_headless",
        "browser_trusted_hosts",
        "browser_block_media",
        "web_search_enabled",
        "require_tool_approval",
        "approval_auto_allow_file_edits",
        "session_trust_approvals",
        "http_require_approval",
        "command_whitelist",
        "git_tools_enabled",
        "delivery_gate_enabled",
        "delivery_gate_reviewer_enabled",
        "dangerous_command_block_enabled",
        "delivery_gate_review_timeout",
        "session_token_budget",
        "session_budget_warn_pct",
        "session_budget_action",
        "trace_enabled",
        "chrome_devtools_enabled",
        "chrome_devtools_browser_url",
    ):
        if key in data:
            bootstrap[key] = data[key]
    save_stored_settings(bootstrap, workspace=Path.cwd())

    _settings = None
    merged = _merge_stored_settings(_base_settings())
    inline_updates: dict[str, Any] = {}
    for field in (
        "shell_timeout",
        "max_steps",
        "step_limit_enabled",
        "llm_timeout",
        "llm_first_byte_timeout",
        "llm_retries",
        "context_max_chars",
        "context_keep_recent_messages",
        "browser_enabled",
        "browser_headless",
        "browser_block_media",
        "web_search_enabled",
        "require_tool_approval",
        "approval_auto_allow_file_edits",
        "session_trust_approvals",
        "http_require_approval",
        "git_tools_enabled",
        "delivery_gate_enabled",
        "delivery_gate_reviewer_enabled",
        "dangerous_command_block_enabled",
        "delivery_gate_review_timeout",
        "session_token_budget",
        "session_budget_warn_pct",
        "trace_enabled",
    ):
        if field in updates and updates[field] is not None:
            if field in {
                "shell_timeout",
                "max_steps",
                "llm_timeout",
                "llm_first_byte_timeout",
                "llm_retries",
                "context_max_chars",
                "context_keep_recent_messages",
                "delivery_gate_review_timeout",
                "session_token_budget",
                "session_budget_warn_pct",
                "subagent_timeout_s",
            }:
                inline_updates[field] = int(updates[field])
            else:
                inline_updates[field] = bool(updates[field])
    if "command_whitelist" in updates and updates["command_whitelist"] is not None:
        inline_updates["command_whitelist"] = str(data.get("command_whitelist") or "").strip()
    if "browser_trusted_hosts" in updates and updates["browser_trusted_hosts"] is not None:
        inline_updates["browser_trusted_hosts"] = str(updates["browser_trusted_hosts"]).strip()
    if inline_updates:
        merged = merged.model_copy(update=inline_updates)
    merged.apply_api_keys()
    try:
        from agent.env_sync import sync_env_file

        sync_env_file(merged, env_path=Path.cwd() / ".env")
    except OSError:
        pass
    _settings = merged
    return _settings
