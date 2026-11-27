from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class ChatStreamRequest(BaseModel):
    message: str
    session_id: str | None = None
    model: str | None = None
    prompt_profile: str | None = None
    resume: bool = False
    goal_mode: bool = False
    plan_mode: bool = False
    client_context: dict[str, Any] | None = None
    locale: Literal["en", "zh"] = "en"


class ChatResumeRequest(BaseModel):
    session_id: str
    approved: bool | None = None
    answer: str | None = None
    trust_tool: bool = False
    trust_all_commands: bool = False
    extra_steps: int = 0


class ChatCancelRequest(BaseModel):
    session_id: str


class SessionCreateRequest(BaseModel):
    title: str = "新建任务"


class SessionPatchRequest(BaseModel):
    title: str


class SkillInitRequest(BaseModel):
    name: str
    description: str = ""


class SkillUpdateRequest(BaseModel):
    description: str
    body: str
    keywords: str | None = None


class PluginToggleRequest(BaseModel):
    name: str
    enabled: bool


class PluginInstallRequest(BaseModel):
    source: str


class ScheduleCreateRequest(BaseModel):
    name: str
    cron: str
    prompt: str = ""
    template: str | None = None
    enabled: bool = True


class SchedulePatchRequest(BaseModel):
    enabled: bool | None = None
    cron: str | None = None
    prompt: str | None = None


class KbUploadRequest(BaseModel):
    paths: list[str]
    collection: str = "default"


class SessionAttachRequest(BaseModel):
    paths: list[str]


class SessionDetachRequest(BaseModel):
    path: str


class SettingsPatchRequest(BaseModel):
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    deepseek_api_key: str | None = None
    default_model: str | None = None
    workspace_root: str | None = None
    shell_timeout: int | None = None
    custom_models: list[dict[str, Any] | str] | None = None
    add_custom_model: str | None = None
    add_custom_model_entry: dict[str, Any] | None = None
    remove_custom_model: str | None = None
    skills_auto_create: bool | None = None
    skills_auto_create_confirm: bool | None = None
    subagent_max_parallel: int | None = None
    vision_model: str | None = None
    browser_enabled: bool | None = None
    browser_headless: bool | None = None
    browser_trusted_hosts: str | None = None
    browser_block_media: bool | None = None
    web_search_enabled: bool | None = None
    chrome_devtools_enabled: bool | None = None
    chrome_devtools_browser_url: str | None = None
    max_steps: int | None = None
    step_limit_enabled: bool | None = None
    require_tool_approval: bool | None = None
    approval_auto_allow_file_edits: bool | None = None
    session_trust_approvals: bool | None = None
    http_require_approval: bool | None = None
    command_whitelist: str | None = None


class EnvConfigPatchRequest(BaseModel):
    values: dict[str, bool | int | float | str]


class BrowserNavigateRequest(BaseModel):
    url: str


class BrowserClickRequest(BaseModel):
    x: float
    y: float
    normalized: bool = True


class BrowserTypeRequest(BaseModel):
    text: str
    selector: str | None = None
    clear: bool = True


class TestModelRequest(BaseModel):
    model: str
    api_base: str | None = None
    api_key: str | None = None
    locale: str | None = None


class MemoryExportRequest(BaseModel):
    filename: str | None = None


class MemoryContentPatchRequest(BaseModel):
    content: str


class GoalActionRequest(BaseModel):
    action: Literal["start", "pause", "resume", "status", "cancel"]
    description: str = ""
