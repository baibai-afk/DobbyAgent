from __future__ import annotations

import logging
from typing import Any

from agent.config import get_settings
from agent.mcp.adapter import MCPToolAdapter
from agent.mcp.manager import get_mcp_manager
from agent.memory import TaskMemory
from agent.multi.roles import mcp_allowed_for_role, normalize_role, tools_for_role
from agent.security.operator import is_tool_allowed_for_operator
from agent.tools.ask_user import AskUserTool
from agent.tools.base import Tool, ToolRegistry
from agent.tools.browser_tools import (
    BrowserClickTool,
    BrowserCloseTool,
    BrowserEvaluateTool,
    BrowserExtractTool,
    BrowserFillFormTool,
    BrowserHoverTool,
    BrowserNavigateTool,
    BrowserPressTool,
    BrowserScreenshotTool,
    BrowserScrollTool,
    BrowserSelectTool,
    BrowserSnapshotTool,
    BrowserTypeTool,
    BrowserWaitTool,
)
from agent.tools.collaborative_reason import CollaborativeReasonTool
from agent.tools.edit import EditFileTool
from agent.tools.extract_page import ExtractPageTool
from agent.tools.file import ListDirectoryTool, ReadFileTool, RevertFileTool, WriteFileTool
from agent.tools.finish import FinishTaskTool
from agent.tools.http import HttpRequestTool
from agent.tools.media import AnalyzeImageTool, GenerateImageTool, TextToSpeechTool
from agent.tools.python_run import RunPythonTool
from agent.tools.search import SearchFilesTool
from agent.tools.shell import RunCommandTool
from agent.tools.verify_project import VerifyProjectTool
from agent.tools.skills import ListSkillsTool, LoadSkillTool, SaveSkillTool
from agent.tools.update_goal import UpdateGoalTool
from agent.tools.web_search import WebSearchTool
from agent.tools.schedule_tools import (
    CreateScheduleTool,
    ListSchedulesTool,
    RemoveScheduleTool,
)

_CORE_TOOL_CLASSES: list[type[Tool]] = [
    ReadFileTool,
    WriteFileTool,
    EditFileTool,
    RevertFileTool,
    ListDirectoryTool,
    SearchFilesTool,
    RunCommandTool,
    RunPythonTool,
    VerifyProjectTool,
    HttpRequestTool,
    AskUserTool,
    FinishTaskTool,
    ListSkillsTool,
    LoadSkillTool,
    SaveSkillTool,
    UpdateGoalTool,
]

_WEB_TOOL_CLASSES: list[type[Tool]] = [
    WebSearchTool,
    ExtractPageTool,
    BrowserNavigateTool,
    BrowserScreenshotTool,
    BrowserExtractTool,
    BrowserSnapshotTool,
    BrowserWaitTool,
    BrowserScrollTool,
    BrowserClickTool,
    BrowserTypeTool,
    BrowserPressTool,
    BrowserHoverTool,
    BrowserSelectTool,
    BrowserEvaluateTool,
    BrowserFillFormTool,
    BrowserCloseTool,
    AnalyzeImageTool,
    GenerateImageTool,
    TextToSpeechTool,
    CollaborativeReasonTool,
]

logger = logging.getLogger(__name__)


def _web_tool_enabled(name: str, settings: Any) -> bool:
    if name in {"web_search", "extract_page"}:
        return settings.web_search_enabled
    if name.startswith("browser_"):
        return settings.browser_enabled
    return True


def _register_core_tools(registry: ToolRegistry) -> None:
    for tool_cls in _CORE_TOOL_CLASSES:
        registry.register(tool_cls())


def _register_web_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    for tool_cls in _WEB_TOOL_CLASSES:
        tool = tool_cls()
        if not _web_tool_enabled(tool.name, settings):
            continue
        registry.register(tool)
    if settings.web_search_enabled:
        from agent.tools.fact_check import FactCheckTool

        registry.register(FactCheckTool())


def _register_git_tools(registry: ToolRegistry) -> None:
    """Register native git tools when enabled (they degrade gracefully without a repo)."""
    settings = get_settings()
    if not settings.git_tools_enabled:
        return
    from agent.tools.git import GIT_TOOL_CLASSES

    for tool_cls in GIT_TOOL_CLASSES:
        registry.register(tool_cls())


def _register_mcp_tools(registry: ToolRegistry, *, role: str | None = None) -> list[str]:
    settings = get_settings()
    errors: list[str] = []
    if not settings.mcp_enabled:
        return errors
    role = normalize_role(role or "general")
    try:
        manager = get_mcp_manager()
        tools = manager.list_all_tools()
        for server_id, err in manager._server_errors.items():
            errors.append(f"{server_id}: {err}")
        for info in tools:
            if not mcp_allowed_for_role(role, info.name):
                continue
            registry.register(MCPToolAdapter(info))
    except Exception as exc:  # noqa: BLE001 - logged
        logger.warning("MCP tool registration failed: %s", exc)
        errors.append(str(exc))
    return errors


_SCHEDULE_TOOL_CLASSES: list[type[Tool]] = [
    CreateScheduleTool,
    ListSchedulesTool,
    RemoveScheduleTool,
]


def _register_schedule_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    if not settings.schedule_enabled:
        return
    for tool_cls in _SCHEDULE_TOOL_CLASSES:
        registry.register(tool_cls())


def _register_spawn_tools(registry: ToolRegistry) -> None:
    from agent.tools.spawn_subagent import SpawnSubagentTool, SpawnSubagentsTool

    registry.register(SpawnSubagentTool())
    registry.register(SpawnSubagentsTool())


def _register_multi_bus_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    if not settings.multi_agent_bus_enabled:
        return
    from agent.tools.multi_bus_tools import ListAgentMessagesTool, PostAgentMessageTool

    registry.register(PostAgentMessageTool())
    registry.register(ListAgentMessagesTool())


def _register_multi_arbitration_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    if not settings.multi_agent_arbitration_enabled:
        return
    from agent.tools.multi_arbitration_tools import ArbitrateSubagentResultsTool

    registry.register(ArbitrateSubagentResultsTool())


def _register_role_optional_tools(registry: ToolRegistry, allowed: frozenset[str]) -> None:
    settings = get_settings()
    names = set(allowed)
    if "fact_check" in names and settings.web_search_enabled:
        from agent.tools.fact_check import FactCheckTool

        registry.register(FactCheckTool())
    if "semantic_search" in names and settings.rag_enabled:
        from agent.tools.rag_tools import SemanticSearchTool

        registry.register(SemanticSearchTool())
    if "kb_search" in names and (settings.kb_enabled or settings.kb_qna_enabled):
        from agent.tools.kb_tools import KbSearchTool

        registry.register(KbSearchTool())
    if names & {"create_schedule", "list_schedules", "remove_schedule"} and settings.schedule_enabled:
        for tool_cls in _SCHEDULE_TOOL_CLASSES:
            tool = tool_cls()
            if tool.name in names:
                registry.register(tool)


def _register_tools_for_role(registry: ToolRegistry, allowed: frozenset[str]) -> None:
    settings = get_settings()
    from agent.tools.git import GIT_TOOL_CLASSES

    for tool_cls in _CORE_TOOL_CLASSES + _WEB_TOOL_CLASSES + list(GIT_TOOL_CLASSES):
        tool = tool_cls()
        if tool.name not in allowed:
            continue
        if tool.name.startswith("git_") and not settings.git_tools_enabled:
            continue
        if not _web_tool_enabled(tool.name, settings):
            continue
        registry.register(tool)


def _register_kb_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    if not settings.kb_enabled and not settings.kb_qna_enabled:
        return
    from agent.tools.kb_tools import KbAnswerTool, KbSearchTool

    registry.register(KbSearchTool())
    if settings.kb_qna_enabled:
        registry.register(KbAnswerTool())


def _register_kb_qna_registry(registry: ToolRegistry) -> None:
    settings = get_settings()
    from agent.tools.file import ListDirectoryTool, ReadFileTool
    from agent.tools.finish import FinishTaskTool
    from agent.tools.ask_user import AskUserTool
    from agent.tools.kb_tools import KbAnswerTool, KbSearchTool
    from agent.tools.rag_tools import SemanticSearchTool

    registry.register(KbSearchTool())
    registry.register(KbAnswerTool())
    registry.register(ReadFileTool())
    registry.register(ListDirectoryTool())
    registry.register(FinishTaskTool())
    registry.register(AskUserTool())
    if settings.rag_enabled:
        registry.register(SemanticSearchTool())
    if settings.ingest_enabled:
        from agent.tools.document_tools import ParseDocumentTool

        registry.register(ParseDocumentTool())


def _register_optional_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    if settings.kb_qna_enabled:
        return
    if settings.cross_memory_enabled:
        from agent.tools.memory_tools import (
            ApplyProposalTool,
            ForgetMemoryTool,
            ListProposalsTool,
            PinMemoryTool,
            ReadMemoryTool,
            UpdateMemoryTool,
        )

        registry.register(ReadMemoryTool())
        registry.register(UpdateMemoryTool())
        registry.register(ForgetMemoryTool())
        registry.register(PinMemoryTool())

    if settings.memory_tiered_recall_enabled or settings.idle_inference_enabled:
        from agent.tools.memory_tools import ApplyProposalTool, ListProposalsTool

        registry.register(ListProposalsTool())
        registry.register(ApplyProposalTool())
    if settings.templates_enabled:
        from agent.tools.template_tools import ApplyTemplateTool, ListTemplatesTool

        registry.register(ListTemplatesTool())
        registry.register(ApplyTemplateTool())
    if settings.rag_enabled:
        from agent.tools.rag_tools import SemanticSearchTool

        registry.register(SemanticSearchTool())
    _register_kb_tools(registry)
    _register_ingest_tools(registry)
    _register_reasoning_tools(registry)
    _register_execution_tools(registry)


def _register_reasoning_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    from agent.tools.plan_tools import CompletePlanStepTool

    registry.register(CompletePlanStepTool())
    if settings.dag_planning_enabled:
        from agent.tools.plan_tools import UpdatePlanNodeTool

        registry.register(UpdatePlanNodeTool())
    if settings.lessons_enabled:
        from agent.tools.lessons_tools import ReadLessonsTool, RecordLessonTool

        registry.register(ReadLessonsTool())
        registry.register(RecordLessonTool())
    if settings.reasoning_alternatives_enabled:
        from agent.tools.reason_tools import ReasonAlternativesTool

        registry.register(ReasonAlternativesTool())


def _register_execution_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    if settings.math_tools_enabled:
        from agent.tools.math_tools import CalculateStatsTool, CalculateTool

        registry.register(CalculateTool())
        registry.register(CalculateStatsTool())
    if settings.sqlite_tools_enabled:
        from agent.tools.sqlite_tools import ExecuteSqliteTool, QuerySqliteTool

        registry.register(QuerySqliteTool())
        registry.register(ExecuteSqliteTool())
    from agent.tools.spreadsheet_tools import WriteSpreadsheetTool

    registry.register(WriteSpreadsheetTool())


def _register_ingest_tools(registry: ToolRegistry) -> None:
    settings = get_settings()
    if settings.ingest_enabled:
        from agent.tools.document_tools import ParseDocumentTool

        registry.register(ParseDocumentTool())
    if settings.video_enabled or settings.ocr_enabled:
        from agent.tools.av_tools import AnalyzeVideoTool, OcrImageTool, TranscribeAudioTool

        if settings.video_enabled:
            registry.register(TranscribeAudioTool())
            registry.register(AnalyzeVideoTool())
        if settings.ocr_enabled:
            registry.register(OcrImageTool())
    if settings.output_tools_enabled:
        from agent.tools.output_tools import ExportReportTool, FormatOutputTool, RenderDiagramTool

        registry.register(ExportReportTool())
        registry.register(RenderDiagramTool())
        registry.register(FormatOutputTool())
    if settings.prompt_profiles_enabled:
        from agent.tools.prompt_tools import ApplyPromptProfileTool, ListPromptProfilesTool

        registry.register(ListPromptProfilesTool())
        registry.register(ApplyPromptProfileTool())


def _apply_operator_role_filter(registry: ToolRegistry, memory: TaskMemory | None) -> None:
    if memory is not None and memory.subagent_depth > 0:
        return
    settings = get_settings()
    remove = {
        tool.name
        for tool in registry.list_tools()
        if not is_tool_allowed_for_operator(tool.name, settings.operator_role)
    }
    if remove:
        registry.remove_tools(remove)


def build_agent_registry(memory: TaskMemory | None = None) -> ToolRegistry:
    from agent.plugins.registry import apply_enabled_plugins

    apply_enabled_plugins()
    # Skills are loaded lazily; avoid full disk rescan on every turn.
    registry = ToolRegistry()
    settings = get_settings()
    if settings.kb_qna_enabled:
        _register_kb_qna_registry(registry)
        if memory is not None:
            memory.mcp_errors = []
        _apply_operator_role_filter(registry, memory)
        return registry
    _register_core_tools(registry)
    _register_git_tools(registry)
    _register_web_tools(registry)
    mcp_errors = _register_mcp_tools(registry)
    if memory is not None:
        memory.mcp_errors = mcp_errors
    settings = get_settings()
    if memory is None or memory.subagent_depth == 0:
        _register_schedule_tools(registry)
        if settings.multi_agent_enabled:
            _register_spawn_tools(registry)
            _register_multi_arbitration_tools(registry)
        _register_multi_bus_tools(registry)
        _register_optional_tools(registry)
    _apply_operator_role_filter(registry, memory)
    return registry


def build_subagent_registry(role: str, *, depth: int) -> ToolRegistry:
    settings = get_settings()
    role = normalize_role(role)
    allowed = tools_for_role(role, depth=depth, max_depth=settings.subagent_max_depth)

    registry = ToolRegistry()
    _register_tools_for_role(registry, allowed)
    _register_role_optional_tools(registry, allowed)
    _register_multi_bus_tools(registry)
    _register_mcp_tools(registry, role=role)
    return registry


def invalidate_registry_cache() -> None:
    from agent.tools.base import reset_default_registry

    reset_default_registry()
