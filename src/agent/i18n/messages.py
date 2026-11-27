from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from agent.memory import TaskMemory

Locale = Literal["en", "zh"]

_TEMPLATES: dict[str, dict[Locale, str]] = {
    "planning": {
        "en": "Planning subtasks…",
        "zh": "正在规划子任务…",
    },
    "plan_needs_clarification": {
        "en": "Planning paused — need clarification before creating steps:\n{questions}",
        "zh": "规划暂停 — 需要先澄清以下问题再制定步骤：\n{questions}",
    },
    "llm_wait": {
        "en": "Waiting for model response…",
        "zh": "正在等待模型响应…",
    },
    "llm_wait_heartbeat": {
        "en": "Still waiting for model response…",
        "zh": "仍在等待模型响应…",
    },
    "pause": {
        "en": "Waiting for user confirmation…",
        "zh": "等待用户确认…",
    },
    "delegate_hint": {
        "en": (
            "Consider delegating with sub-agents: exploration/reading → spawn_subagent(role=explorer); "
            "implementation → spawn_subagent(role=coder); independent tasks → spawn_subagents in parallel."
        ),
        "zh": (
            "建议用子 Agent 分工：探索/读代码 → spawn_subagent(role=explorer)；"
            "实现/改代码 → spawn_subagent(role=coder)；"
            "互不依赖的多件事 → spawn_subagents 并行。"
        ),
    },
    "step_limit": {
        "en": "Reached maximum steps ({max_steps}) without a final answer.",
        "zh": "已达到最大步数（{max_steps}），尚未得到最终答案。",
    },
    "step_act": {
        "en": "{prefix}Calling model ({label})…",
        "zh": "{prefix}正在调用模型（{label}）…",
    },
    "step_tool": {
        "en": "{prefix}Running {tool} ({label})…",
        "zh": "{prefix}正在执行 {tool}（{label}）…",
    },
    "step_observe": {
        "en": "{prefix}Observing ({label})…",
        "zh": "{prefix}观察（{label}）…",
    },
    "step_reflect": {
        "en": "{prefix}Reflecting ({label})…",
        "zh": "{prefix}反思（{label}）…",
    },
    "step_replan": {
        "en": "{prefix}Replanning ({label})…",
        "zh": "{prefix}重新规划（{label}）…",
    },
    "step_generic": {
        "en": "{prefix}Working ({label})…",
        "zh": "{prefix}处理中（{label}）…",
    },
    "observe_tools": {
        "en": "Step {step}: {ok} succeeded, {fail} failed ({tools})",
        "zh": "第 {step} 步：{ok} 项成功、{fail} 项失败（{tools}）",
    },
    "observe_tools_generic": {
        "en": "tools",
        "zh": "工具调用",
    },
    "observe_thought_only": {
        "en": "Step {step}: thought only",
        "zh": "第 {step} 步：仅思考，未调用工具",
    },
    "observe_no_tools": {
        "en": "Step {step}: no tools",
        "zh": "第 {step} 步：未调用工具",
    },
    "reflect_ok": {
        "en": "Reflection (step {step}): step completed successfully.",
        "zh": "第 {step} 步已顺利完成。",
    },
    "reflect_ok_plan": {
        "en": "{base} Active plan: {node}.",
        "zh": "{base} 当前计划：{node}。",
    },
    "reflect_failures": {
        "en": "Reflection (step {step}): previous tool call(s) failed — {failures}.",
        "zh": "第 {step} 步失败 — {failures}",
    },
    "reflect_failures_generic": {
        "en": "Reflection (step {step}): tool failures detected.",
        "zh": "第 {step} 步：检测到工具调用失败，正在调整策略。",
    },
    "reflect_thought_only": {
        "en": "Reflection (step {step}): model responded without tools.",
        "zh": "第 {step} 步：模型未调用工具。",
    },
    "reflect_default": {
        "en": "Reflection (step {step}): proceeding.",
        "zh": "第 {step} 步：继续执行。",
    },
    "reflect_running": {
        "en": "Reflecting on the last step…",
        "zh": "正在反思上一步…",
    },
    "replan_added_node": {
        "en": "Replanned: added step {node_id} ({task}).",
        "zh": "已重新规划：新增步骤 {node_id}（{task}）。",
    },
    "replan_replaced_subtask": {
        "en": "Replanned: replaced step {index} with an alternative approach.",
        "zh": "已重新规划：将第 {index} 步替换为替代方案。",
    },
    "replan_full_applied": {
        "en": "Full replan applied; completed steps preserved.",
        "zh": "已整体重新规划，保留已完成的步骤。",
    },
    "replan_alt_task": {
        "en": "Alternative approach: {hint}",
        "zh": "替代方案：{hint}",
    },
    "replan_alt_task_generic": {
        "en": "Retry with a different strategy",
        "zh": "换一种策略重试",
    },
    "plan_prefix": {
        "en": "Plan {node_id}: {task} — ",
        "zh": "计划 {node_id}: {task} — ",
    },
    "subtask_prefix": {
        "en": "Subtask {index}/{total}: {task} — ",
        "zh": "子任务 {index}/{total}: {task} — ",
    },
    "step_label": {
        "en": "step {step}/{max_steps}",
        "zh": "第 {step}/{max_steps} 步",
    },
    "step_label_open": {
        "en": "step {step}",
        "zh": "第 {step} 步",
    },
    "task_complexity": {
        "en": "Detected {level} task (score {score}); enhanced execution enabled",
        "zh": "检测到{level}任务（评分 {score}），已启用增强执行模式",
    },
    "task_complexity_reasons": {
        "en": "{base}: {reasons}",
        "zh": "{base}：{reasons}",
    },
    "level_moderate": {"en": "moderate", "zh": "中等"},
    "level_complex": {"en": "complex", "zh": "复杂"},
    "init_workspace": {
        "en": "Initializing workspace and tools…",
        "zh": "正在初始化工作区与工具…",
    },
    "continue_session": {
        "en": "Continuing session…",
        "zh": "继续当前会话…",
    },
    "prepare_memory": {
        "en": "Preparing session memory…",
        "zh": "正在准备会话记忆…",
    },
    "mcp_unavailable": {
        "en": "MCP unavailable: {err}",
        "zh": "MCP 不可用：{err}",
    },
    "recall_context": {
        "en": "Recalling workspace context…",
        "zh": "正在召回工作区上下文…",
    },
    "rag_index": {
        "en": "Updating search index…",
        "zh": "正在更新搜索索引…",
    },
    "rag_updated": {
        "en": "Search index updated ({added} added, {updated} updated)",
        "zh": "搜索索引已更新（新增 {added}，更新 {updated}）",
    },
    "plan_continue": {
        "en": "Plan step complete; continuing with next step…",
        "zh": "计划步骤完成，继续下一步…",
    },
    "cancelled": {"en": "Cancelled", "zh": "已取消"},
    "empty_response": {
        "en": "Model returned an empty response.",
        "zh": "模型返回了空响应。",
    },
    "empty_response_retry": {
        "en": "Model returned nothing — retrying ({attempt})…",
        "zh": "模型没有返回内容 — 正在重试（第 {attempt} 次）…",
    },
    "subagent_timeout": {
        "en": "Sub-agent exceeded its {seconds}s budget and was stopped.",
        "zh": "子 Agent 超出 {seconds}s 预算，已中止。",
    },
    "subagent_needs_approval": {
        "en": (
            "Sub-agent stopped: tool `{tool}` needs user approval, and a sub-agent "
            "cannot ask for it. Do this step yourself, or use a read-only alternative."
        ),
        "zh": (
            "子 Agent 已停止：工具 `{tool}` 需要审批，而子 Agent 无法向用户发起审批。"
            "请你自己调用该工具完成这一步，或改用只读方式。"
        ),
    },
    "subagent_needs_input": {
        "en": (
            "Sub-agent stopped: it tried to ask the user a question via `{tool}`, "
            "which a sub-agent cannot collect. Ask the user yourself if you need it."
        ),
        "zh": (
            "子 Agent 已停止：它想通过 `{tool}` 向用户提问，而子 Agent 无法收集回答。"
            "如需该信息，请你自己向用户提问。"
        ),
    },
    "agent_continue": {
        "en": "Agent stopped early; continuing with remaining work…",
        "zh": "Agent 提前结束，继续剩余工作…",
    },
    "guardrail_blocked": {
        "en": "Input blocked by guardrails: {reason}",
        "zh": "输入被安全策略拦截：{reason}",
    },
    "skill_proposed": {
        "en": "Proposed skill '{name}'",
        "zh": "建议保存技能「{name}」",
    },
    "skill_saved": {
        "en": "Saved skill '{name}'",
        "zh": "已保存技能「{name}」",
    },
    "skill_skipped": {
        "en": "Skipped saving skill '{name}'",
        "zh": "已跳过保存技能「{name}」",
    },
    "delivery_gate_blocked": {
        "en": (
            "Finish blocked: {changed} changed but not verified. "
            "Verifying before wrapping up…"
        ),
        "zh": "收尾被拦截：{changed} 已修改但尚未验证，正在先做验证…",
    },
    "delivery_gate_auto_verify": {
        "en": "Auto-verifying changed code (auto {index})…",
        "zh": "自动验证改动（第 {index} 次）…",
    },
    "delivery_gate_passed": {
        "en": "Verification passed — finishing.",
        "zh": "验证通过，可以收尾。",
    },
    "delivery_gate_unverified_done": {
        "en": "Finishing without verification after {attempts} attempt(s).",
        "zh": "已尝试 {attempts} 次仍未验证，直接收尾并标注风险。",
    },
    "delivery_gate_skipped": {
        "en": "Verification could not run automatically (needs approval); asking the model to verify.",
        "zh": "自动验证需要授权，已改为要求模型自行验证。",
    },
    "delivery_gate_review_start": {
        "en": "Running an independent review of the changes…",
        "zh": "正在独立复核本次改动…",
    },
    "delivery_gate_review_ok": {
        "en": "Review passed ({elapsed}) — finishing.",
        "zh": "复核通过（耗时 {elapsed}），可以收尾。",
    },
    "delivery_gate_review_skipped": {
        "en": "Review skipped ({reason}) — finishing.",
        "zh": "复核已跳过（{reason}），继续收尾。",
    },
    "delivery_gate_review_blocked": {
        "en": "Review found problems ({elapsed}) — fixes requested: {reason}",
        "zh": "复核发现问题（耗时 {elapsed}），已要求修复：{reason}",
    },
    "delivery_gate_provenance_blocked": {
        "en": (
            "Provenance check failed: {missing} of {total} identifiers in {files} "
            "have no traceable source in this session — sending it back to re-check."
        ),
        "zh": (
            "来源核对未通过：{files} 中 {total} 个标识符里有 {missing} 个在本会话中"
            "找不到出处，已退回要求逐条核对。"
        ),
    },
    "budget_warning": {
        "en": "⚠️ Token budget {pct}% used ({used}/{limit}).",
        "zh": "⚠️ Token 预算已用 {pct}%（{used}/{limit}）。",
    },
    "budget_downgraded": {
        "en": "Token budget reached ({used}/{limit}) — switching to the faster model to stay within budget.",
        "zh": "已达 Token 预算（{used}/{limit}），已切换到更快/更省的模型以控制成本。",
    },
    "budget_stopped": {
        "en": "Token budget exhausted ({used}/{limit}) — stopping. Remaining work was not completed.",
        "zh": "Token 预算已用尽（{used}/{limit}），已停止；剩余工作未完成。",
    },
    "stuck_warn": {
        "en": "{count} steps with no progress — re-evaluating the approach…",
        "zh": "已连续 {count} 步没有进展，正在重新评估做法…",
    },
    "stuck_report": {
        "en": "Still stuck after {count} steps — asking the agent to report progress.",
        "zh": "已连续 {count} 步无法推进，正在要求先汇报进展…",
    },
    "stuck_abort": {
        "en": "Stopped after {count} unproductive steps and reported what was tried.",
        "zh": "连续 {count} 步无法推进，已停止并汇报已尝试的内容。",
    },
}

_TOOL_LABELS: dict[str, dict[Locale, str]] = {
    "spawn_subagent": {"en": "Spawn sub-agent", "zh": "启动子 Agent"},
    "spawn_subagents": {"en": "Spawn sub-agents", "zh": "并行启动子 Agent"},
    "read_file": {"en": "Read file", "zh": "读取文件"},
    "write_file": {"en": "Write file", "zh": "写入文件"},
    "edit_file": {"en": "Edit file", "zh": "编辑文件"},
    "revert_file": {"en": "Revert file", "zh": "撤销改动"},
    "list_directory": {"en": "List directory", "zh": "列出目录"},
    "search_files": {"en": "Search files", "zh": "搜索文件"},
    "run_command": {"en": "Run command", "zh": "运行命令"},
    "run_python": {"en": "Run Python", "zh": "运行 Python"},
    "finish_task": {"en": "Finish task", "zh": "完成任务"},
    "web_search": {"en": "Web search", "zh": "网页搜索"},
    "extract_page": {"en": "Extract page", "zh": "提取网页"},
    "verify_project": {"en": "Verify project", "zh": "验证项目"},
    "semantic_search": {"en": "Semantic search", "zh": "语义搜索"},
    "kb_search": {"en": "Knowledge base search", "zh": "知识库搜索"},
    "load_skill": {"en": "Load skill", "zh": "加载技能"},
    "list_skills": {"en": "List skills", "zh": "列出技能"},
    "analyze_image": {"en": "Analyze image", "zh": "分析图片"},
    "http_request": {"en": "HTTP request", "zh": "HTTP 请求"},
    "browser_navigate": {"en": "Browser navigate", "zh": "浏览器导航"},
    "browser_snapshot": {"en": "Browser snapshot", "zh": "浏览器快照"},
    "create_schedule": {"en": "Create schedule", "zh": "创建定时任务"},
    "list_schedules": {"en": "List schedules", "zh": "列出定时任务"},
    "remove_schedule": {"en": "Remove schedule", "zh": "删除定时任务"},
    "ask_user": {"en": "Ask user", "zh": "询问用户"},
    "read_memory": {"en": "Read memory", "zh": "读取记忆"},
    "update_memory": {"en": "Update memory", "zh": "更新记忆"},
    "git_status": {"en": "Git status", "zh": "查看 Git 状态"},
    "git_diff": {"en": "Git diff", "zh": "查看 Git 差异"},
    "git_log": {"en": "Git log", "zh": "查看提交历史"},
    "git_show": {"en": "Git show", "zh": "查看 Git 对象"},
    "git_branch": {"en": "Git branches", "zh": "查看分支"},
    "git_add": {"en": "Git stage", "zh": "暂存改动"},
    "git_commit": {"en": "Git commit", "zh": "提交改动"},
    "git_restore": {"en": "Git restore", "zh": "恢复文件"},
    "git_stash": {"en": "Git stash", "zh": "暂存栈"},
    "git_switch": {"en": "Git switch branch", "zh": "切换分支"},
}


def normalize_locale(value: str | None) -> Locale:
    if value == "zh":
        return "zh"
    return "en"


def locale_from_mem(mem: TaskMemory | None) -> Locale:
    if mem is None:
        return "en"
    return normalize_locale(getattr(mem, "client_locale", "en"))


def agent_msg(key: str, locale: Locale | str = "en", **params: Any) -> str:
    loc = normalize_locale(locale if isinstance(locale, str) else "en")
    template = _TEMPLATES.get(key, {}).get(loc) or _TEMPLATES.get(key, {}).get("en") or key
    try:
        return template.format(**params)
    except KeyError:
        return template


def step_label(step: int, max_steps: int, locale: Locale | str = "en") -> str:
    if max_steps <= 0:
        return agent_msg("step_label_open", locale, step=step)
    return agent_msg("step_label", locale, step=step, max_steps=max_steps)


def tool_label(name: str, locale: Locale | str = "en") -> str:
    loc = normalize_locale(locale if isinstance(locale, str) else "en")
    labeled = _TOOL_LABELS.get(name, {}).get(loc) or _TOOL_LABELS.get(name, {}).get("en")
    if labeled:
        return labeled
    return name.replace("_", " ")
