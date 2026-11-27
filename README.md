# Orion Agent

一款任务执行型 AI Agent（智能体），接受自然语言目标，将其拆分为子任务，调用工具并返回结果。通过 LiteLLM 支持多种 LLM 提供商，提供 CLI 与 OpenCode 风格 TUI（终端用户界面）。

## 功能特性

- **ReAct Agent 循环**：带工具调用（文件、Shell、HTTP）
- **多模型支持**：OpenAI、Anthropic、DeepSeek 及其他 OpenAI 兼容 API
- **CLI + TUI**：单次运行与交互式聊天模式
- **Skills 与 MCP**：工作流指南与外部工具服务器

## 快速开始

### 1. 安装

**Windows（一键配置）：**

```bat
cli/setup.bat
```

会自动：创建 `.venv`、安装依赖（含 web 扩展）、从 `.env.example` 生成 `.env`、设置 `WORKSPACE_ROOT`、安装 Playwright Chromium。完成后编辑 `.env` 填入 API Key，再运行 `start.bat`（Desktop）或 `cli/chat.bat` / `agent chat`（TUI）。

**Windows 安装包（Electron）：**

```bat
npm run dist:win
```

产物：`release/Orion Agent Setup 0.2.0.exe`。未签名的安装包可能触发 SmartScreen；有 Authenticode 证书时可签名：

```powershell
$env:SIGNTOOL_CERT = "YourCertThumbprintOrPfxPath"
.\scripts\sign-installer.ps1
```

**Setup 选项：**

```bat
cli/setup.bat /ci                    REM 非交互，跳过 pause 与 Playwright（CI/自动化）
cli/setup.bat /nopause               REM 装完不等待按键
cli/setup.bat kb dashboard           REM 额外安装 KB + Dashboard 依赖
cli/setup.bat /skip-playwright       REM 不下载 Chromium
```

Linux/macOS：`bash cli/setup.sh`（默认 `[web,dashboard]`，无 Playwright 浏览器）。

**手动安装：**

```bash
cd d:\AGENT
pip install -e ".[web]"
copy .env.example .env
agent browser install
```

### 2. 配置

**方式一：CLI（推荐）**

```bash
agent config set --openai-api-key sk-... --default-model gpt-4o-mini
agent config show
```

**方式二：`.env` 文件**

将 `.env.example` 复制为 `.env`，并至少设置一个 API Key：

```bash
copy .env.example .env
```

```env
OPENAI_API_KEY=sk-...
DEFAULT_MODEL=deepseek/deepseek-chat
WORKSPACE_ROOT=d:\AGENT
```

CLI 保存的配置会写入 `.agent/settings.json`（优先级高于 `.env`）。

完整变量说明见下方 **[环境变量参考 (.env)](#环境变量参考-env)**。

```bash
# Clear a stored key
agent config clear --openai
```

### 3. CLI

默认使用 **OpenCode 风格全屏 TUI**（顶栏任务/用量、滚动活动日志、底部输入框）：

```bash
# Single task (TUI)
agent run "创建 hello.txt 并写入 Hello World"

# Interactive chat (TUI)
agent chat

# Session customization (persisted in .agent/sessions.db)
agent chat --prompt-profile analyst --output-format json
agent run "summarize README" --output-format table

# Legacy panel output
agent chat --plain
agent run "任务描述" --plain

# Keep TUI open after single run completes
agent run "任务描述" --no-exit-on-done

# Specify model
agent run "统计 src 目录行数" --model gpt-4o-mini
```

### 4. Desktop 桌面应用

WorkBuddy 风格 Electron 桌面 UI（左侧功能导航 + 流式对话），详见 [`DESKTOP.md`](DESKTOP.md)：

```bash
pip install -e ".[desktop]"
npm install
npm install --prefix frontend
npm run dev
```

仅启动 Desktop API：`agent desktop serve`（默认 `http://127.0.0.1:8770`）

**Desktop 对话栏：**

- **自动 / Goal**：每条消息发送前选择模式；发送后默认回到「自动」（不写入 localStorage）
- **Goal（Desktop）**：**单次任务**作用域——同一会话内每条 Goal 消息独立，本次 `run_stream` 结束后自动清除，不跨下一条消息
- **自定义模型**：在「设置」页配置模型 ID、API Base、API Key（支持 Ollama / OpenRouter 等）；对话栏也可临时添加

**TUI 快捷键：**

- `f2` / `ctrl+shift+m` — 选择模型（弹窗列表；终端中 `ctrl+m` 等同 Enter，不可用）
- `ctrl+o` — 选择历史对话（列表内 `d` 删除选中项）
- `ctrl+n` — 新建对话（自动保存当前会话）
- 长任务每 5 步自动 checkpoint 写入 `.agent/sessions.db`（`SESSION_CHECKPOINT_STEPS`，0 关闭），崩溃后可恢复
- `esc` — 请求中断当前步骤
- 点击底部 **「发送」** 或 **Ctrl+Enter** 提交（`Enter` 换行）
- 危险工具需批准时，点击 **「批准」** 或 **「拒绝」**
- `ctrl+c` — 退出

## Goal 机制

Goal（目标）是会话级「任务导航」：与单次 `finish_task` 不同，Goal 绑定整个对话会话，在 Agent 过早停止时会**自动续跑**，直到调用 `update_goal(status="complete")` 或触发预算/阻塞限制。

> **Desktop vs TUI / CLI**
>
> | | Desktop 对话栏 Goal | TUI / CLI `/goal` |
> |---|---|---|
> | 作用域 | **单次消息**（`run_stream` 结束即清除） | **整个会话**（跨多条消息） |
> | 启动方式 | 发送前选「Goal」模式 | `/goal start …` 或 `agent goal start` |
> | 模式选择 | 每条消息独立，发送后回到「自动」 | 会话内持续有效直至 cancel/complete |
> | 自动续跑 | 仅在当前这一次 stream 内 | 跨用户消息持续续跑 |

### Goal vs finish_task

| | Goal | finish_task |
|---|------|-------------|
| 作用域 | 整个会话 | 当前一轮任务 |
| 过早结束 | 自动续跑 | 直接结束 |
| 完成方式 | `update_goal(complete)` | 工具返回 summary |
| 预算 | Token 预算可配置 | 无 |

### 命令一览

**TUI 快捷键（无工具栏）：**

| 快捷键 | 说明 |
|--------|------|
| **F5** | Goal 菜单：启动 / 暂停 / 恢复 / 状态 / 取消 |
| **F6** | 暂停 Goal |
| **F7** | 恢复 Goal |
| **F3** | 附加文件（弹窗输入路径） |
| **F4** | 列出当前附件 |
| **F8** | Schedule 菜单：创建 / 启用 / 禁用 / 试跑 / 删除 |
| **F9** | 知识库菜单：上传 / 同步 / 检索提问 / 删除文档 |
| **F2** | 切换模型 |
| **Ctrl+O** | 切换历史会话 |
| **Ctrl+N** | 新建会话 |

仍支持斜杠命令（plain 模式或高级用户）。

**TUI / plain 斜杠命令（可选）：**

| 命令 | 说明 |
|------|------|
| `/goal start <描述> [+预算]` | 启动 Goal（如 `+500k`、`+2M`） |
| `/goal <描述>` | 简写，等同 `start` |
| `/goal pause` | 暂停自动续跑 |
| `/goal resume [+预算]` | 恢复并可选追加预算 |
| `/goal status` | 查看状态与 Token 用量 |
| `/goal cancel` | 取消 Goal |

```text
/goal start 修复 CI 配置 +500k
/goal 竞品周报调研 +2M
/goal status
/goal pause
/goal resume +500k
/goal cancel
```

**CLI：**

```bash
agent goal start "修复 CI 配置" --budget 500k
agent goal status
```

### 状态机

```mermaid
stateDiagram-v2
    [*] --> Active: start
    Active --> Paused: pause
    Paused --> Active: resume
    Active --> Blocked: 相同错误连续 3 次
    Active --> BudgetLimited: Token 预算耗尽
    Active --> Complete: update_goal(complete)
    Paused --> Complete: cancel / complete
    Blocked --> Active: resume + 新预算
    BudgetLimited --> Active: resume + 追加预算
    Complete --> [*]
```

| 状态 | 含义 |
|------|------|
| **Active** | 运行中，可自动续跑 |
| **Paused** | 用户暂停，不自动续跑 |
| **Blocked** | 相同阻塞错误连续 3 次 |
| **BudgetLimited** | Token 预算用尽 |
| **UsageLimited** | 日 token 限额用尽（`DAILY_TOKEN_LIMIT`） |
| **Complete** | 终态，不再续跑 |

### Token 预算

- 默认预算 **128K**（`128k`）
- 创建时可指定：`+500k`、`+2M`（大小写不敏感）
- `resume +500k` 在剩余预算上**追加**
- TUI 顶栏显示 Goal 状态行与 Token 进度条；创建时以当前会话 Token 为**基线**，仅统计基线之后的用量

### 自动续跑

当 Goal 为 **Active** 且 Agent 在未调用 `update_goal(complete)` 的情况下结束（如步数用尽、提前 `finish_task`），系统会自动注入续跑提示并继续执行。`resume_count` 递增；与 Skill 自动保存的「困难信号」相关（`resume_count ≥ 2`）。

### 典型场景

**长调研任务**

```text
/goal 整理三家竞品本周产品动态 +2M
```

**竞品周报**

```text
/goal start 生成本周竞品周报并写入 reports/ +1M
```

**CI 修复**

```bash
agent goal start "修复 main 分支 CI" --budget 500k
```

### TUI 与 CLI 对照

| 操作 | TUI | CLI |
|------|-----|-----|
| 启动 Goal | `/goal …` 或 `/goal start …` | `agent goal start "…" --budget 500k` |
| 查看状态 | `/goal status` | `agent goal status` |
| 切换对话 | `ctrl+o` | `agent sessions list` |
| 删除对话 | `ctrl+o` → `d` 删除选中 | `agent sessions delete <id> [-y]` |

### 删除对话

- **TUI**：`ctrl+o` 打开对话列表 → 方向键选中 → **`d` 删除** → 确认后**留在列表**（可继续删或切换）→ `Enter` 打开 / `n` 新建 / `Esc` 关闭
- 若删除的是当前会话，关闭列表（`Esc`）或切换到其他对话后才会离开；不会删完立刻新建对话
- **CLI**：`agent sessions list` 查看 id；`agent sessions delete <id>` 支持 id 前缀匹配；`-y` 跳过确认

## 内置工具

| 工具 | 说明 |
|------|------|
| `read_file` | 读取工作区内的文件 |
| `write_file` | 写入工作区内的文件 |
| `edit_file` | 替换文件中的文本（小范围编辑） |
| `list_directory` | 列出目录内容 |
| `search_files` | 按 glob 模式及可选关键词搜索 |
| `run_command` | 运行白名单内的 Shell 命令（可用时使用 Docker 沙箱） |
| `run_python` | 在工作区执行 Python 代码或脚本 |
| `http_request` | 发送 HTTP GET/POST 请求 |
| `ask_user` | 向用户提问并等待回答 |
| `list_skills` | 列出可用的工作流 Skill |
| `load_skill` | 将 Skill 指南加载到上下文 |
| `save_skill` | 将可复用工作流保存到 `.agent/skills/` |
| `spawn_subagent` | 将子任务委派给专业化子 Agent |
| `spawn_subagents` | 委派多个子任务（安全时并行执行） |
| `finish_task` | 以摘要标记任务完成 |
| `update_goal` | 标记会话 Goal 完成或记录进度 |
| `create_schedule` | 注册定时任务（Agent 可在对话中自动创建） |
| `list_schedules` | 列出已有定时任务 |
| `remove_schedule` | 删除定时任务（需用户批准） |

## Skills（技能）

Skills 是 Markdown 格式的工作流指南（兼容 Cursor `SKILL.md` 格式）。

**存放位置：**

- 项目级：`{WORKSPACE}/.agent/skills/<name>/SKILL.md`（可从本仓库 `skills/demo/` 复制）
- 用户级：`~/.agent/skills/<name>/SKILL.md`

**创建新 Skill：**

```bash
agent skills init deploy-app --description "Deploy when user asks about deployment"
agent skills list
agent skills show deploy-app
```

**`SKILL.md` 示例：**

```markdown
---
name: deploy-app
description: Deploy the app when user asks about deployment
---

# Deploy App
1. Run tests
2. Build
3. Deploy
```

Agent 可调用 `list_skills` / `load_skill`，或在 `SKILLS_AUTO_MATCH=true` 时自动匹配 Skill。

## 自动创建 Skill

当 Agent 解决了一个非平凡问题时，可将解决方案持久化为可复用 Skill，避免后续会话忘记如何处理类似任务。

**两种创建方式：**

1. **Agent 工具** — 任务执行中调用 `save_skill`，传入 `name`、`description` 及 Markdown 格式 `body`。
2. **自动创建** — 任务成功结束（`final` 事件）后，若启发式规则表明该工作值得保留，Agent 可能起草并保存 Skill。

**自动创建触发条件（满足任一即可）：**

- 至少 2 次工具失败（或工具返回失败结果），但任务最终仍成功
- 会话 Goal 处于 **Blocked** 状态，或完成前至少自动续跑 2 次
- 任务在步数上限附近完成（`max_steps - 1` 个工具步）
- 至少 `SKILLS_AUTO_CREATE_MIN_STEPS` 个工具步（默认 **8**）**且**至少一次工具失败

写入文件前会运行 LLM 门控（`should_persist_skill`）：即使启发式规则匹配，常规查询和简单编辑也会被跳过。

**跳过自动创建的情况：**

- `SKILLS_AUTO_CREATE=false`
- 同一会话中 Agent 已调用过 `save_skill`
- 会话未产生 `final` 答案即结束（中断、阻塞、步数用尽）
- 启发式规则不匹配（例如 10 步简单调研且无失败）
- LLM 门控返回 `persist: false`

**配置：**

```env
SKILLS_AUTO_CREATE=true
SKILLS_AUTO_CREATE_MIN_STEPS=8
SKILLS_AUTO_CREATE_MIN_TOOLS=4
```

`SKILLS_AUTO_CREATE_MIN_TOOLS` 预留给未来使用；难度判断依赖上述信号及 LLM 门控。

保存的 Skill 位于 `.agent/skills/<name>/SKILL.md`，可通过 `list_skills` 搜索（匹配 name、description 及正文）。

## Multi-Agent（多智能体协同）

主 Agent（orchestrator）通过 `spawn_subagent` / `spawn_subagents` 将子任务委派给**角色化子 Agent**。子 Agent 在隔离上下文中运行，工具集按角色过滤；**仅主 Agent（depth=0）可 spawn**，子 Agent 之间通过可选**消息总线**协作，冲突结果可经**仲裁工具**消解。

### 架构

```text
主 Agent (depth=0)
  ├─ spawn_subagents [retriever, retriever]  → 并行线程池
  ├─ AgentMessageBus (session 级，可选)
  ├─ arbitrate_subagent_results (可选)
  └─ 读取 consensus → spawn coder / creative / ops
```

### 角色对照

| 角色 | 分工 | 典型用途 |
|------|------|----------|
| `planner` | 规划 | 读代码结构，输出步骤计划 |
| `retriever` | 检索 | workspace + KB 语义检索，带引用 |
| `explorer` | 调研 | 只读文件/网页调研 |
| `coder` | 执行 | 改代码、跑命令；`CODER_CLI_ENABLED=true` 时走外部 Coder CLI |
| `reviewer` | 审查 | 只读代码审查 |
| `validator` | 校验 | 交叉核验、fact_check、输出冲突 |
| `creative` | 创意 | 多方案 brainstorm、草稿、图像/语音 |
| `ops` | 运维 | 命令、定时任务、部署类操作 |
| `general` | 通用 | 默认，工具面最广（仍不可 spawn） |

### 消息总线（`MULTI_AGENT_BUS_ENABLED=true`）

并行 spawn 批次共享 `run_id`。子 Agent 可用：

| 工具 | 说明 |
|------|------|
| `post_agent_message` | 向 topic 频道发帖（如 `research`、`review`） |
| `list_agent_messages` | 按 `run_id` / `topic` 读取消息 |

主 Agent 同样可用上述工具，且可读 `parent_only` 消息。

### 冲突仲裁（`MULTI_AGENT_ARBITRATION_ENABLED=true`）

| 工具 / 行为 | 说明 |
|-------------|------|
| `arbitrate_subagent_results` | 对比并行子 Agent summary，输出 consensus / conflicts / recommendation |
| `MULTI_AGENT_AUTO_ARBITRATE=true` | `spawn_subagents` 完成后自动附加 `--- Arbitration ---` 段 |

### 推荐多 Wave 编排

1. **Wave 1**：`spawn_subagents` → `[retriever, retriever]`，topic=`research`
2. **Wave 2**：`arbitrate_subagent_results` 或 spawn `validator`
3. **Wave 3**：基于 consensus spawn `coder` 或 `creative`
4. **Wave 4**（可选）：`ops` 处理部署/定时任务

### 工具示例

```json
{"tasks": [
  {"task": "Search KB for deploy steps", "role": "retriever", "context": "collection=ops"},
  {"task": "Find deploy scripts in repo", "role": "explorer"}
]}
```

### 配置

```env
MULTI_AGENT_ENABLED=true
SUBAGENT_MAX_STEPS=10
SUBAGENT_MAX_DEPTH=2
SUBAGENT_MAX_PARALLEL=3

# 消息总线（默认关）
MULTI_AGENT_BUS_ENABLED=false
MULTI_AGENT_BUS_PERSIST=false
MULTI_AGENT_BUS_MAX_MESSAGES=200

# 冲突仲裁（默认关）
MULTI_AGENT_ARBITRATION_ENABLED=false
MULTI_AGENT_AUTO_ARBITRATE=false
MULTI_AGENT_ARBITRATOR_MODEL=
MULTI_AGENT_ARBITRATION_MIN_CONFIDENCE=0.6
```

**说明：** 开启 `REQUIRE_TOOL_APPROVAL=true` 时，并行 spawn 自动退化为串行（与现行为一致）。MCP 对 explorer/reviewer/planner/retriever/validator 仍受限。

完整变量见 [环境变量参考 — 多智能体](#多智能体)。

## 扩展定制化

在 Skills、Schedule 模板与 Template packs 之上，补全 **Prompt 库**、**输出格式引擎**、**本地插件包**与 **Web 运维面板**。新能力默认兼容现有行为（`PROMPT_PROFILE=default`、`OUTPUT_FORMAT=markdown`、`PLUGINS_ENABLED=false`、`DASHBOARD_ENABLED=false`）。

### 能力速查

| 能力 | 状态 | 入口 |
|------|------|------|
| 工作流模板 | Skills + Schedule + Template packs | `agent skills` / `agent templates` |
| Prompt 角色库 | `.agent/prompts/` + `PROMPT_PROFILE` | `agent prompts list|init|install` |
| 输出格式 | `OUTPUT_FORMAT` + `format_output` 工具 | markdown / json / mindmap / table |
| 插件包 | `.agent/plugins/` + manifest | `agent plugins list|install|enable` |
| Trace 回放 | Rich CLI + TUI（Ctrl+Shift+R） | `agent runs replay` |
| 运维面板 | FastAPI + 静态页 | `agent dashboard serve`，TUI **F10** |

### Prompt 库

```powershell
agent prompts init
agent prompts list
agent prompts show analyst

# .env
PROMPT_PROFILE=analyst
```

Starter 配置：`analyst`、`writer`、`ops`。Profile 在 `build_system_prompt` 中注入 persona / instructions overlay。会话内可用 `apply_prompt_profile` 工具临时切换。

- **TUI F11**：切换 profile（同 F2 选模型）；顶栏显示当前 profile。
- **热重载**：编辑 `.agent/prompts/<name>/profile.json` 或 `system.md` 后，TUI idle 时自动刷新 system prompt；也可 `agent prompts watch` 独立监听。

### 输出格式

```powershell
# .env
OUTPUT_FORMAT=auto
OUTPUT_FORMAT_STRICT=false
```

| 格式 | 行为 |
|------|------|
| `markdown` | 默认，透传 |
| `auto` | 检测结构后再转换（散文保持 markdown，避免误生成 mindmap） |
| `json` | 解析或包装为 JSON |
| `mindmap` | 生成 Mermaid mindmap + 保存 `.agent/diagrams/` |
| `table` | 规范化为 GFM 表格 |

Agent 也可调用 `format_output` 工具显式转换文本（不含 `auto`）。

### 插件包

本地包目录或 zip 包 `plugins/demo-pack/`（含 skill + prompt + template）。安装后启用：

```powershell
agent plugins install plugins/demo-pack
agent plugins install pack.zip
agent plugins enable demo-pack
agent plugins search --refresh
```

可选远程 catalog：`PLUGINS_CATALOG_URL` 指向 JSON index；`agent plugins search` / `install <name>`。Catalog 缓存至 `.agent/plugins/catalog.cache.json`（`PLUGINS_CATALOG_TTL_SEC`）；catalog 条目可含 `sha256` 校验下载包。

### 运维面板

```powershell
TRACE_ENABLED=true
DASHBOARD_ENABLED=true
DASHBOARD_API_KEY=your-secret
agent dashboard serve
# 浏览器打开 http://127.0.0.1:8766/ ，输入 API key
```

面板四 tab：**Runs**（trace 时间线 + SSE）、**Sessions**（会话 turn 时间线）、**Schedules**（任务 + run 历史）、**Audit**（按 event 类型筛选）。与 KB API 相同，需 Bearer token。

- **实时 SSE**：选中 `status=running` 的 run 后，浏览器通过 `EventSource` 自动追加时间线事件（无需手动刷新）。本地 EventSource 不支持 Bearer header，可在 URL 加 `?key=<DASHBOARD_API_KEY>`。
- **子 Agent trace**：`TRACE_ENABLED=true` 时，每个 `spawn_subagent` 在 `.agent/runs/` 写入独立目录，`meta.json` 含 `kind=subagent` 与 `parent_run_id`；面板详情区显示 Subagent runs 列表。
- **TUI Trace replay**：`Ctrl+Shift+R` 选 run 后 **←/→** 单步浏览事件（非一次性 dump）。

### 与现有能力的关系

- **Template packs**（`TEMPLATES_ENABLED`）与插件 templates 目录可并存；插件 enable 时自动 install 到 `.agent/templates/packs/`。
- **MCP**：插件 manifest 的 `mcp_fragment` 合并进 `mcp.json`；冲突时 enable 报错。
- **Trace**：面板依赖 `TRACE_ENABLED=true`；CLI `agent runs replay --format text` 提供 Rich 视图。

完整变量见 [环境变量参考 — 扩展定制化](#扩展定制化-1)。

## 安全、权限与管控

在单用户 CLI/TUI 模型上提供工作区沙箱、工具审批、操作员角色、统一审计、运行时脱敏与内容 guardrails。新能力默认关闭，不影响现有行为。

### 现有能力速查

| 能力 | 配置 / 入口 |
|------|-------------|
| 工作区沙箱 | `WORKSPACE_ROOT`；路径越界拒绝 |
| 工具审批 | `REQUIRE_TOOL_APPROVAL=true` |
| 命令白名单 | `COMMAND_WHITELIST` |
| Docker 隔离 | `DOCKER_ENABLED=true`，`DOCKER_NETWORK=none` |
| SSRF 防护 | `HTTP_BLOCK_PRIVATE_HOSTS=true`；覆盖 `http_request`、`extract_page`、`browser_navigate` |
| 配置密钥展示脱敏 | `agent config show` 自动 mask |

### 操作员角色（`OPERATOR_ROLE`）

| 角色 | 说明 |
|------|------|
| `standard`（默认） | 日常开发；**不可**用 `execute_sqlite`、`forget_memory`、`remove_schedule` |
| `readonly` | 只读调研；禁止写文件、跑命令、spawn 等 |
| `admin` | 全部工具 |

```env
OPERATOR_ROLE=standard
```

运行时与 registry 双重校验；子 Agent 仍按 `multi/roles.py` 角色限制，不受此配置影响。

### 统一审计（`AUDIT_ENABLED=true`）

追加写入 `.agent/audit/events.jsonl`：

```bash
agent audit list --limit 20
agent audit tail -n 10
agent audit list --event tool_call
```

记录：`session_start`、`tool_call`、`tool_result`、`approval_decision`、`operator_denied`、`guardrail_block` 等。

### 运行时脱敏（`REDACT_ENABLED=true`）

对 tool 输出、trace、audit 中的 API key、Bearer token、邮箱、手机号等打码。可选 `REDACT_IN_LLM_CONTEXT=true` 在送入 LLM 前脱敏。

### 内容 Guardrails（`GUARDRAILS_ENABLED=true`）

- 规则层：内置 jailbreak 等模式 + `GUARDRAILS_BLOCKED_PATTERNS`
- 可选 LLM 层：`GUARDRAILS_LLM_ENABLED=true`
- 输入拦截在 `run_stream` 入口；输出拦截在 `final` / `finish_task` 前

### 配置示例

```env
OPERATOR_ROLE=standard
AUDIT_ENABLED=true
REDACT_ENABLED=true
GUARDRAILS_ENABLED=true
GUARDRAILS_BLOCK_INPUT=true
```

### 风险提示

- `SCHEDULE_AUTO_APPROVE=true` 时定时任务可绕过人工审批；生产环境建议 `false` 并审阅 job prompt。
- 审计文件会增长；可配合 `AUDIT_MAX_FILE_MB` 与外部 logrotate。
- Guardrails 规则层为零成本；LLM 层有延迟与 token 成本。

完整变量见 [环境变量参考 — 安全与管控](#安全与管控)。

## 定时任务（Cron）

让 Agent 按 **Cron 时间表**无人值守执行任务，完成后可将结果推送到 Webhook、钉钉、飞书、企业微信或邮件。

### 快速开始

```bash
# 1. 确保已配置模型 API Key
agent config show

# 2.（可选）添加推送渠道
agent push add webhook ops --url https://your-server/hook
agent push test ops --message "hello"

# 3. 创建定时任务（模板自带默认 cron）
agent schedule add "每日报告" --template daily_report --push ops

# 4. 立即试跑一次
agent schedule list
agent schedule run-once <job-id>

# 5. 启动调度守护进程（需保持运行）
agent schedule daemon
```

Windows 一键安装服务（需 [NSSM](https://nssm.cc/download) 在 PATH 中）：

```bat
cli/install-daemon.bat
```

守护进程使用 `SCHEDULE_TIMEZONE`（默认 `Asia/Shanghai`）解析所有 cron 表达式。修改 `.agent/schedules/jobs.json` 后，daemon 会自动热加载，无需重启。

### 对话中让 Agent 自动创建（推荐）

不必手写 `agent schedule add`。在 TUI 按 **F8** 打开 Schedule 菜单（创建 / 启用 / 禁用 / 试跑 / 删除），或在 `agent chat` 里直接说自然语言，Agent 会调用 **`create_schedule`** 工具写入任务：

```text
每天早上 8 点帮我整理科技新闻摘要，推送到 ops 渠道
```

Agent 会解析时间（如 `0 8 * * *`）、写好每次执行的 `prompt`，并返回 job id。你仍需：

1. **（可选）** 提前配置推送：`agent push add webhook ops --url ...`
2. **启动守护进程**：`agent schedule daemon`（否则到点不会执行）
3. **（建议）** 试跑：`agent schedule run-once <job-id>`

相关工具：`list_schedules`（查看已有任务）、`remove_schedule`（删除，需批准）。

**示例对话：**

```text
你> 以后每个工作日早上 8 点自动搜新闻写摘要，用 web_digest 模板，推到 ops

Agent> [调用 create_schedule]
       已创建定时任务 id=abc123，cron=0 8 * * 1-5 (Asia/Shanghai)…
       请保持 agent schedule daemon 运行。
```

### Cron 表达式

标准 **5 段**格式（与 Linux crontab 一致）：

```text
分  时  日  月  周
*   *   *   *   *
```

| 字段 | 范围 | 示例 |
|------|------|------|
| 分 | 0–59 | `0` = 整点 |
| 时 | 0–23 | `9` = 上午 9 点 |
| 日 | 1–31 | `*` = 每天 |
| 月 | 1–12 | `*` = 每月 |
| 周 | 0–7（0/7=周日） | `1-5` = 周一至周五 |

**常用示例：**

| 表达式 | 含义 |
|--------|------|
| `0 9 * * *` | 每天 9:00 |
| `0 8 * * 1-5` | 工作日 8:00 |
| `0 2 * * *` | 每天凌晨 2:00 |
| `0 10 * * 1` | 每周一 10:00 |
| `30 14 * * 3` | 每周三 14:30 |

**预设别名**（可直接传给 `--cron`）：

| 别名 | 等价表达式 |
|------|------------|
| `daily_9am` | `0 9 * * *` |
| `daily_8am` | `0 8 * * *` |
| `morning_brief` | `0 8 * * 1-5` |
| `nightly_2am` | `0 2 * * *` |
| `weekly_mon_10am` | `0 10 * * 1` |

```bash
# 使用预设
agent schedule add "早报" --cron morning_brief --prompt "检查今日待办" --push ops

# 使用自定义 cron + 自然语言任务
agent schedule add --cron "0 9 * * *" --prompt "汇总昨日 git 提交并生成简报" --push ops
```

### 内置模板

使用 `--template` 时可省略 `--prompt` 和 `--cron`（模板自带默认时间与任务说明）：

| 模板 | 默认 cron | 说明 |
|------|-----------|------|
| `daily_report` | `0 9 * * *` | 每日工作报告（git 活动、测试、调度历史） |
| `morning_brief` | `0 8 * * 1-5` | 工作日早报（工作区健康检查） |
| `nightly_backup` | `0 2 * * *` | 夜间备份 `.agent/` 目录 |
| `weekly_audit` | `0 10 * * 1` | 每周安全与维护审计 |
| `web_digest` | `0 9 * * *` | 联网摘要（`web_search` + 页面提取，需 `[web]` 依赖） |

```bash
agent schedule add "每日报告" --template daily_report --push ops,dev
agent schedule add "Web Digest" --template web_digest --push ops

# 在模板基础上追加说明
agent schedule add "定制日报" --template daily_report \
  --prompt "重点关注 src/agent 目录的变更" --push ops
```

### 命令一览

| 命令 | 说明 |
|------|------|
| `agent schedule add …` | 创建任务（需 `--template` 或 `--cron`；自定义任务需 `--prompt`） |
| `agent schedule list` | 列出 id、名称、cron、启用状态、上次结果 |
| `agent schedule run-once <id>` | 立即执行一次（不等到 cron 触发） |
| `agent schedule enable <id>` | 启用 |
| `agent schedule disable <id>` | 禁用（daemon 不再触发） |
| `agent schedule remove <id>` | 删除 |
| `agent schedule daemon` | 启动调度守护进程（阻塞运行，`Ctrl+C` 退出） |

**`schedule add` 常用参数：**

| 参数 | 说明 |
|------|------|
| `--template` / `-t` | 内置模板名 |
| `--cron` / `-c` | Cron 表达式或预设别名 |
| `--prompt` / `-p` | 自定义任务描述（无模板时必填） |
| `--push` | 推送渠道 id，逗号分隔（需先用 `agent push add` 创建） |
| `--model` / `-m` | 覆盖默认模型 |
| `--max-steps` | 覆盖单任务最大步数 |

### 推送渠道

```bash
agent push add webhook ops --url https://your-server/hook
agent push add dingtalk dev --webhook https://oapi.dingtalk.com/robot/send?access_token=... --secret SECRET
agent push add feishu team --webhook https://open.feishu.cn/open-apis/bot/v2/hook/...
agent push add wecom team --webhook https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...
agent push add email daily --host smtp.example.com --user you@example.com --password ... --to you@example.com
agent push list
agent push test ops --message "hello"
```

任务成功后，Agent 的 `finish_task` 摘要会推送到 `--push` 指定的渠道。

### 配置

```env
SCHEDULE_ENABLED=true              # 是否允许调度（默认开启）
SCHEDULE_AUTO_APPROVE=true         # 无人值守时自动批准危险工具
SCHEDULE_MAX_JOB_RUNTIME=600       # 单任务最长秒数，超时则中止
SCHEDULE_TIMEZONE=Asia/Shanghai    # Cron 时区
```

- 未指定时，定时任务使用 `default_model`；可在 `.env` 中设置 `SCHEDULE_DEFAULT_MODEL` 单独指定。
- `SCHEDULE_AUTO_APPROVE=false` 且 `REQUIRE_TOOL_APPROVAL=true` 时，需人工批准的工具在定时任务中会被拒绝。

### 数据与日志

| 路径 | 内容 |
|------|------|
| `.agent/schedules/jobs.json` | 任务定义（cron、prompt、推送渠道等） |
| `.agent/schedules/runs.jsonl` | 每次运行的状态、摘要、错误（追加写入） |

### Windows 后台常驻

`agent schedule daemon` 需长期运行。可用以下方式在 Windows 上后台启动：

1. **任务计划程序**：触发器选「用户登录时」，操作填 `agent schedule daemon` 的完整路径。
2. **NSSM**：将 `python -m agent.cli schedule daemon` 注册为 Windows 服务。

Linux/macOS 可用 `systemd`、`tmux` 或 `screen` 保持 daemon 运行。

### 安全提示

- `SCHEDULE_AUTO_APPROVE=true` 时，定时任务可**无人值守**执行 `run_command`、`write_file` 等危险工具，请仅在可信工作区、可信 prompt 下使用。
- `web_digest` 等模板会访问外网；结合 `browser_click` 时风险更高，勿对不可信站点开启自动批准。
- 推送 Webhook URL 含密钥，勿提交到版本库。

### 典型工作流

```mermaid
flowchart LR
    add[schedule add] --> jobs[jobs.json]
    daemon[schedule daemon] -->|cron 触发| run[run_scheduled_job]
    jobs --> daemon
    run --> agent[AgentLoop 无人值守]
    agent --> push[push 渠道]
    run --> log[runs.jsonl]
```

```bash
# 工作日早报 + 推送
agent schedule add "早报" --template morning_brief --push ops

# 每周一审计
agent schedule add --cron weekly_mon_10am --template weekly_audit --push dev

# 调试：先 run-once，确认无误后再开 daemon
agent schedule run-once <job-id>
agent schedule daemon
```

## 浏览器与 Web

安装可选 Web 依赖及 Chromium：

```bash
pip install -e ".[web]"
agent browser install
agent browser status
```

**工具：**

| 工具 | 说明 |
|------|------|
| `web_search` | 多后端搜索（Bing / Google / DuckDuckGo，无需 API Key） |
| `extract_page` | 静态 HTML 文章提取（`trafilatura`） |
| `browser_navigate` | 在无头 Chromium 中打开 URL |
| `browser_snapshot` | 可交互元素 + accessibility tree（先 snapshot 再 click） |
| `browser_screenshot` | 截取页面截图 |
| `browser_extract` | 从当前页面提取可见文本 |
| `browser_hover` / `browser_select` | 悬停菜单 / 下拉选择 |
| `browser_fill_form` | 批量填表 |
| `browser_evaluate` | 在页面执行 JavaScript |
| `browser_click` / `browser_type` | 与页面交互（需批准；可信域名可免审批） |
| `browser_close` | 关闭浏览器会话 |
| `analyze_image` | 视觉模型对图像文件进行问答 |
| `generate_image` | 通过 LiteLLM 文生图 |
| `text_to_speech` | LiteLLM TTS 或 edge-tts 回退 |
| `collaborative_reason` | Proposer + critic 多模型推理 |

**配置：**

```env
BROWSER_ENABLED=true
BROWSER_TRUSTED_HOSTS=localhost,127.0.0.1
WEB_SEARCH_ENABLED=true
WEB_SEARCH_BACKENDS=bing,google,duckduckgo
WEB_EXTRACT_MAX_CHARS=8000
VISION_MODEL=gpt-4o
IMAGE_MODEL=dall-e-3
TTS_PROVIDER=auto
TTS_VOICE=alloy
EDGE_TTS_VOICE=zh-CN-XiaoxiaoNeural
COLLABORATIVE_CRITIC_MODEL=claude-3-5-sonnet-20241022
```

**定时 Web 摘要：**

```bash
agent schedule add "Web Digest" --template web_digest --push ops
```

**安全提示：** `browser_click`、`browser_type`、`browser_select` 等可与实时网站交互。在 `.env` 中设置 `BROWSER_TRUSTED_HOSTS=localhost,127.0.0.1` 可对匹配域名跳过审批。

**Chrome DevTools MCP（操控已打开的 Chrome）：**

1. 用远程调试端口启动 Chrome（Windows 示例）：

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="$env:LOCALAPPDATA\Google\Chrome\User Data"
```

2. 将 `mcp.json.example` 中的 `chrome_devtools` 复制到 `.agent/mcp.json` 并设 `"enabled": true`
3. 验证：`agent mcp test chrome_devtools`

Agent 将获得 `mcp_chrome_devtools__*` 工具（console、network、click 等），适合已登录页面。与 Playwright `browser_*` 是不同会话。

远程集成应使用 MCP 或 CLI 脚本 — 桌面版可在右侧预览面板查看 Playwright Live Browser 截图。

## 多模态 I/O（CLI/TUI）

**没有**用于聊天或文件上传的 Web UI。多模态输入/输出通过 CLI、TUI 斜杠命令及 Agent 工具提供。

**向会话附加文件（TUI）：**

按 **F3** 附加文件（在弹窗中粘贴路径），或 **F4** 列出附件。

**CLI 导入 / 附加：**

```bash
agent ingest demo.pdf --session <id>
agent ingest notes.docx --index          # also upsert into RAG when RAG_ENABLED=true
agent attach voice.m4a --session <id>
```

文件会复制到 `.agent/inbox/<session_id>/`，发送消息时列在用户 Goal 上下文中。

**可选扩展：**

```bash
pip install -e ".[docs]"    # PDF, DOCX, XLSX parsing
pip install -e ".[media]"   # OCR (pytesseract + Pillow), edge-tts
```

**系统依赖：**

- **ffmpeg** — `analyze_video` 及音频提取所需（需单独安装；`ffmpeg` 须在 `PATH` 中）
- **Tesseract** — 可选本地 OCR；无 Tesseract 时 `ocr_image` 回退到视觉模型

**工具：**

| 工具 | 说明 |
|------|------|
| `parse_document` | PDF/DOCX/XLSX/HTML → 文本 |
| `transcribe_audio` | 语音转文字（通过 LiteLLM 调用 Whisper） |
| `ocr_image` | Tesseract 或视觉 OCR |
| `analyze_video` | 关键帧提取 + 视觉摘要 |
| `export_report` | 在 `.agent/reports/` 生成结构化 Markdown 报告 |
| `render_diagram` | 在 `.agent/diagrams/` 生成 Mermaid 图表 |

**自动召回**（可选，默认关闭）：

```env
MEMORY_AUTO_RECALL=false   # inject cross-session MEMORY.md excerpts
RAG_AUTO_RECALL=false      # inject semantic_search excerpts at session start
MEMORY_RECALL_MAX_CHARS=800
```

远程集成应使用 MCP 或 CLI 脚本 — 无内置浏览器聊天 UI。

## MCP 扩展

连接外部 [Model Context Protocol](https://modelcontextprotocol.io)（MCP，模型上下文协议）服务器以暴露更多工具。

1. 将 `mcp.json.example` 复制为 `.agent/mcp.json`
2. 配置 stdio 或 streamable HTTP 服务器
3. 工具以 `mcp_{server}__{tool_name}` 形式出现

```json
{
  "servers": {
    "filesystem": {
      "enabled": true,
      "transport": "stdio",
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/AGENT"]
    },
    "remote_api": {
      "enabled": false,
      "transport": "streamable_http",
      "url": "http://127.0.0.1:8080/mcp"
    }
  }
}
```

```bash
agent mcp list
agent mcp test filesystem
agent mcp test chrome_devtools
```

MCP 工具默认需用户批准（`mcp_*`）。只读集成可在各服务器设置 `"require_approval": false`。

**Chrome DevTools**（连接 `--remote-debugging-port=9222` 的 Chrome）：在 `.agent/mcp.json` 启用 `chrome_devtools` 服务器（见 `mcp.json.example`）。

## 工具执行层

可选工具，用于数学运算、工作区 SQLite、电子表格及更严格的参数校验。均为功能开关控制；默认行为不变，但 `calculate` / `calculate_stats`（只读，默认开启）除外。

| 能力 | 工具 | 启用方式 |
|------|------|----------|
| 数学表达式 | `calculate`、`calculate_stats` | `MATH_TOOLS_ENABLED=true`（默认开启） |
| 工作区 SQLite | `query_sqlite`、`execute_sqlite` | `SQLITE_TOOLS_ENABLED=true` |
| 电子表格写入 | `write_spreadsheet` | 始终注册；`.xlsx` 需 `[docs]` 扩展 |
| 文档读取 | `parse_document`、`read_file` | `INGEST_ENABLED=true`；PDF/DOCX/XLSX 需 `pip install -e ".[docs]"` |
| JSON Schema 校验 | 执行时校验所有工具 | `TOOL_SCHEMA_VALIDATION=true` |

**数学** — `calculate` 通过 AST 白名单求值安全表达式（无 `eval`、无 import）。`calculate_stats` 返回 mean、median、stdev、min、max、sum、count。

**SQLite** — 仅 `WORKSPACE_ROOT` 下的 `.db` / `.sqlite` 文件。`query_sqlite` 只读（`SELECT` / `WITH` / `EXPLAIN`）。`execute_sqlite` 处理写入且需批准。仅单条语句；`ATTACH` / `PRAGMA` 被阻止。

**电子表格** — `write_spreadsheet` 写入 `.csv`（stdlib）或 `.xlsx`（通过 `[docs]` 的 `openpyxl`）。

**Schema 校验** — 当 `TOOL_SCHEMA_VALIDATION=true` 时，`ToolRegistry.execute` 在 `tool.run()` 前用 jsonschema 校验参数。`SCHEMA_TRIM_ENABLED`（默认关闭）通过 `schema_selector` 裁剪发给 LLM 的工具 schema。

完整变量见 [环境变量参考 — 工具执行层](#工具执行层)。

## PAOR 执行循环

在现有 ReAct 步循环之上，显式实现 **Plan（规划）→ Act（行动）→ Observe（观察）→ Reflect（反思）→（Replan，重规划）** 循环。

| 阶段 | 行为 | 默认 |
|------|------|------|
| **Plan** | 会话启动规划器（`run_planning` / DAG） | `ENABLE_PLANNING=true` 时开启 |
| **Act** | 每步 LLM + 工具调用 | 始终开启 |
| **Observe** | 启发式汇总本步工具结果（无额外 LLM） | `PAOR_ENABLED=true` 时开启 |
| **Reflect** | 步评估注入 system prompt | 关闭 — `REFLECTION_ENABLED=true` |
| **Replan** | 增量 DAG 补丁或全量重规划 | 关闭 — `REPLAN_ENABLED=true` |

**Observe** 发出 `observe` 事件并将 `last_observation` 存储供下一步使用。**Reflect** 启用时可在成功或失败时运行。**Replan** 跳过被阻塞的活跃节点并添加替代方案；LLM reflect 可能请求**全量 replan**（已完成节点保留）。

Goal 自动续跑与 `MAX_STEPS` 不变 — PAOR 负责计划评估；Goal 负责未完成的会话目标。

动态任务推荐配置：`PAOR_ENABLED=true`、`DAG_PLANNING_ENABLED=true`、`REFLECTION_ENABLED=true`、`REPLAN_ENABLED=true`。

完整变量见 [环境变量参考 — PAOR 执行循环](#paor-执行循环) 与 [推理层](#推理层planning--dag--lessons)。

## 推理层（CLI/TUI）

可选推理增强（功能开关控制；默认保持现有扁平规划器行为）。

**CoT + DAG 规划** — 设置 `DAG_PLANNING_ENABLED=true`。规划器返回显式推理及依赖节点（`n1` → `n2`）。用 `update_plan_node` 标记节点完成；`finish_task` 推进活跃节点。

**模型路由修复** — `ROUTING_ENABLED=true` 时，循环将上一步的工具名传入 `pick_model`，重工具（如 `run_python`）在下一步路由到 `ROUTING_HEAVY_MODEL`。

**Reflection（反思）** — `REFLECTION_ENABLED=true` 在工具失败后注入简短 system 提示；`REFLECTION_LLM_ENABLED=true` 使用一次 LLM 调用获得更丰富的反思。

**Failure lessons（失败教训）** — 结构化 `.agent/LESSONS.md`，含 `read_lessons` / `record_lesson` 工具；`LESSONS_AUTO_RECALL=true` 在会话开始时注入摘录。

**轻量多方案推理** — `reason_alternatives` 工具（`REASONING_ALTERNATIVES_ENABLED=true` 启用）生成 2–3 个方案并 critic 评分。

**Fact checking（事实核查）** — `fact_check` 工具（需 `WEB_SEARCH_ENABLED=true`）通过 Web 搜索验证声明。

完整变量见 [环境变量参考 — 推理层](#推理层planning--dag--lessons) 与 [高级 / 差异化](#高级--差异化)。

## Knowledge Base（知识库）

企业级私有文档检索：按 **Collection（分库）** 组织文件，支持 CLI 上传、增量索引、可选 REST API、文件监视与 **KB QnA 强制问答模式**。与现有 workspace RAG（`agent index`）、跨会话 `MEMORY.md`、Skills **并存**；默认全部关闭（`KB_ENABLED=false`），不破坏现有行为。

### 架构概览

```text
上传入口                    存储                         检索
─────────                  ────                         ────
agent kb upload     →    .agent/kb/<collection>/    →   index.sqlite
POST /kb/upload          documents + chunks 表          kb_search / semantic_search
agent kb watch                                              kb_answer (QnA)
```

| 组件 | 路径 / 说明 |
|------|-------------|
| 物理文件 | `.agent/kb/<collection>/`（如 `ops/manual.pdf`） |
| 向量索引 | `.agent/rag/index.sqlite`（`documents` + `chunks` 表） |
| workspace 文件索引 | collection 名 `workspace`（经 `agent index`） |
| 跨会话记忆 | `.agent/MEMORY.md` → collection `memory`（`agent memory index`） |

### TUI 快捷键

在 `agent chat` TUI 中按 **F9** 打开知识库菜单（与 F8 Schedule 同级）：

| 操作 | 说明 |
|------|------|
| **Upload & index** | 输入本机或 workspace 内文件路径，复制到 `.agent/kb/<collection>/` 并立即向量化 |
| **Sync index** | 增量同步（对比 hash/mtime，仅更新变更文件） |
| **Ask agent** | 将问题注入当前对话，引导 Agent 调用 `kb_search` / `kb_answer` 并引用来源 |
| **Remove** | 删除选中文档（磁盘文件 + 索引条目） |
| **Index MEMORY.md** | 将 `.agent/MEMORY.md` 索引到 `memory` collection |
| **Refresh** | 刷新文档列表 |

弹窗内可按 collection 过滤列表；**Esc / F9 / Close** 关闭。任务运行中不可打开（与 Schedule 一致）。

### 快速开始

```bash
# 1. 安装可选依赖（REST + 文件监视）
pip install -e ".[kb]"

# 2. 配置 .env
KB_ENABLED=true
RAG_ENABLED=true          # 或仅 KB_ENABLED，Agent 可用 kb_search
KB_API_KEY=your-secret    # 仅 REST 需要

# 3. 上传并检索
agent kb upload manual.pdf --collection ops
agent kb list --collection ops
agent kb sync

# 4. TUI 中按 F9 管理，或对话中直接问：
#    「在 ops 知识库里查一下部署流程」
```

### Collection 分库

Collection 是逻辑隔离单位：上传时指定 `--collection`，检索时可限定范围。

| 文件路径示例 | collection |
|--------------|------------|
| `.agent/kb/ops/report.pdf` | `ops` |
| `.agent/kb/default/notes.md` | `default` |
| `src/main.py`（workspace 索引） | `workspace` |
| `.agent/MEMORY.md` | `memory` |

命名规则：字母、数字、`_`、`-`（如 `ops`、`hr-2024`）。

### CLI 命令一览

| 命令 | 说明 |
|------|------|
| `agent kb collections` | 列出各 collection 及文档数、stale 数 |
| `agent kb upload <files...> -c ops` | 复制到 `.agent/kb/ops/` 并 `index_file` |
| `agent kb list [-c ops]` | 已索引文档；源文件已删显示 `[stale]` |
| `agent kb remove <path>` | 删除文件与 chunks |
| `agent kb sync [-c ops]` | 增量同步，返回 added/updated/skipped/stale |
| `agent kb serve` | 启动本地 REST（`KB_API_HOST:KB_API_PORT`） |
| `agent kb watch` | 监视 `.agent/kb/` 变更并 debounce 索引 |
| `agent kb ask "问题" [-c ops] [--synthesize]` | 检索证据；`--synthesize` 用 LLM 总结 |
| `agent memory index` | 索引 MEMORY.md → `memory` |
| `agent ingest f.pdf --index -c ops` | 写入 inbox 后索引到指定 collection |
| `agent index [--full] [--incremental]` | 全量重建或增量同步 |

### 增量索引 vs 全量重建

| 模式 | 触发方式 | 行为 |
|------|----------|------|
| **增量**（默认） | `agent index`、`agent kb sync`；`KB_INCREMENTAL_ENABLED=true` | 对比 `content_hash` + `mtime`，未变跳过；删除源文件 → `stale=1` 并清除 chunks |
| **全量** | `agent index --full` 或 `KB_INCREMENTAL_ENABLED=false` | `DELETE` 全部 chunks/documents 后重建 |

扫描范围：workspace 内常见文本/代码/PDF 等 + `.agent/kb/**` + `.agent/MEMORY.md`；**跳过** `.agent/rag`、`sessions.db`、`skills/`、`schedules/` 等。

分块参数：`RAG_CHUNK_CHARS`（默认 800）+ `KB_CHUNK_OVERLAP`（默认 100 字符重叠）。

### REST API（`agent kb serve`）

仅绑定 `127.0.0.1`（可改 `KB_API_HOST`），**必须**设置 `KB_API_KEY`。所有请求需 Header：

```http
Authorization: Bearer <KB_API_KEY>
```

| 端点 | 方法 | 说明 |
|------|------|------|
| `/kb/upload` | POST | `multipart/form-data`：`file` + `collection` |
| `/kb/collections` | GET | collection 统计 |
| `/kb/documents?collection=` | GET | 文档元数据（含 stale） |
| `/kb/documents/{path}` | DELETE | 删除文档 |
| `/kb/search` | POST | JSON：`{"query":"...", "collection":"ops", "top_k":8}` |
| `/kb/sync` | POST | JSON：`{"collections":["ops"]}` 或 `{}` 全量 sync |

**上传示例（curl）：**

```bash
curl -X POST http://127.0.0.1:8765/kb/upload \
  -H "Authorization: Bearer your-secret" \
  -F "file=@manual.pdf" \
  -F "collection=ops"
```

**检索示例：**

```bash
curl -X POST http://127.0.0.1:8765/kb/search \
  -H "Authorization: Bearer your-secret" \
  -H "Content-Type: application/json" \
  -d '{"query":"部署流程","collection":"ops","top_k":5}'
```

### Agent 工具

启用 `KB_ENABLED=true` 或 `RAG_ENABLED=true` 后，Agent 可使用：

| 工具 | 说明 |
|------|------|
| `kb_search` | 带 collection 过滤；返回 path、chunk_index、score、content 引用块 |
| `kb_answer` | 检索 + 阈值判断；低于 `KB_QNA_MIN_SCORE` 返回「证据不足」 |
| `semantic_search` | 原有 workspace 语义检索；现支持 `collection` 参数 |

### KB QnA 强制问答模式

`.env` 设置 `KB_QNA_ENABLED=true` 后：

- Agent **仅注册只读工具子集**：`kb_search`、`kb_answer`、`read_file`、`parse_document`、`semantic_search`、`list_directory`、`finish_task`、`ask_user`
- System prompt 要求：**仅依据检索结果作答**；证据不足时明确拒答；引用 `path` + `chunk_index`
- `kb_answer` 最高分 `< KB_QNA_MIN_SCORE`（默认 `0.35`）时返回拒答提示，避免幻觉

适用场景：客服知识库、内部规章问答、合规文档查询。

### 与 RAG / MEMORY / Skills 的关系

| 能力 | 用途 | 是否入向量库 |
|------|------|--------------|
| **KB** | 显式上传的私有文档，按 collection 管理 | 是（`.agent/kb/`） |
| **RAG (`agent index`)** | 整个 workspace 代码/文档 | 是（collection=`workspace`） |
| **MEMORY.md** | 跨会话简短记忆 | 可选（`agent memory index` → `memory`） |
| **Skills** | 工作流指令 | 否（除非手动 upload） |

### 文件监视（可选）

```bash
# .env
KB_WATCH_ENABLED=true
KB_WATCH_DEBOUNCE_SEC=5
KB_WATCH_PATHS=docs,reports    # 可选：额外监视的 workspace 子目录

agent kb watch    # 前台阻塞，Ctrl+C 停止并做一次 sync
```

依赖 `watchdog`（`pip install -e ".[kb]"`）。

### 典型工作流

**1. 运维手册分库**

```bash
agent kb upload runbook.pdf deploy.md --collection ops
agent kb sync -c ops
# TUI F9 或对话：「根据 ops 知识库说明重启步骤」
```

**2. 内网脚本批量入库**

```bash
agent kb serve &
curl -H "Authorization: Bearer $KB_API_KEY" -F "file=@policy.docx" -F "collection=hr" \
  http://127.0.0.1:8765/kb/upload
```

**3. 严格合规问答**

```env
KB_ENABLED=true
KB_QNA_ENABLED=true
KB_QNA_MIN_SCORE=0.4
```

**4. 记忆 + 文档联合检索**

```bash
agent memory edit "用户偏好：简洁回答"
agent memory index
agent kb ask "结合 memory 和 ops 库，总结部署检查项" --collection ops
```

### 故障排查

| 现象 | 处理 |
|------|------|
| `No indexed results` | 运行 `agent kb upload` 或 `agent kb sync`；确认 `KB_ENABLED` / `RAG_ENABLED` |
| 文档显示 `[stale]` | 源文件已删除；`kb remove` 清理或重新上传 |
| REST 401 | 检查 `Authorization: Bearer <KB_API_KEY>` |
| `kb watch` 报错 | 安装 `[kb]` extra：`pip install -e ".[kb]"` |
| 检索慢 | MVP 为 SQLite 线性扫描；用 `collection` 缩小范围；大库后续可接 sqlite-vec |

完整环境变量见 [环境变量参考 — 知识库](#知识库)。

## 高级 / 差异化

可选能力（**默认全部关闭**）。在 `.env` 中或通过 `agent config set` 启用。

| 功能 | 启用方式 | CLI |
|------|----------|-----|
| Run trace & replay | `TRACE_ENABLED=true` | `agent runs list`、`agent runs show <id>`、`agent runs replay <id>` |
| Template packs | `TEMPLATES_ENABLED=true` | `agent templates list`、`install`、`apply` |
| Cross-session memory | `CROSS_MEMORY_ENABLED=true` | `agent memory show`、`agent memory edit` |
| Model routing | `ROUTING_ENABLED=true` | 通过 `ROUTING_FAST_MODEL` / `ROUTING_HEAVY_MODEL` 切换快/慢模型；使用上一步工具调用 |
| DAG planning | `DAG_PLANNING_ENABLED=true` | CoT + 依赖图；`update_plan_node` 工具 |
| Failure lessons | `LESSONS_ENABLED=true` | `.agent/LESSONS.md`；`read_lessons` / `record_lesson` |
| Semantic search (RAG) | `RAG_ENABLED=true` | `agent index`，然后 `semantic_search` 工具 |
| Knowledge base | `KB_ENABLED=true` | TUI **F9**；`agent kb upload`、`kb_search`；REST `agent kb serve` |

Trace 文件位于 `.agent/runs/<run_id>/`。Template packs 放在 `.agent/templates/packs/`。Memory 存储在 `.agent/MEMORY.md`。

## 环境变量参考 (.env)

复制 [`.env.example`](.env.example) 为 `.env` 后按需修改。变量名与 [`src/agent/config.py`](src/agent/config.py) 中的 `Settings` 字段一一对应（环境变量为大写 + 下划线）。

### 加载顺序

1. **`.env`** — 项目根目录，启动时自动读取
2. **`.agent/settings.json`** — 仅覆盖部分字段：`openai_api_key`、`anthropic_api_key`、`deepseek_api_key`、`default_model`、`workspace_root`、`max_steps`（通过 `agent config set` 写入，**优先级高于 .env**）
3. 修改 `.env` 后需**重启** TUI / daemon 进程才会生效

### LLM 与模型

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `OPENAI_API_KEY` | — | OpenAI 及多数 OpenAI 兼容 API 的密钥 |
| `ANTHROPIC_API_KEY` | — | Anthropic Claude |
| `DEEPSEEK_API_KEY` | — | DeepSeek |
| `DEFAULT_MODEL` | `deepseek/deepseek-chat` | 默认对话模型（LiteLLM 格式） |
| `LLM_TIMEOUT` | `300` | 硬上限：单次请求最多等这么久没有数据（秒）；连接失败仍会在 20 秒内快速报错 |
| `LLM_FIRST_BYTE_TIMEOUT` | `60` | 首字节超时：发出请求后这么久没收到任何数据就判定卡住并重试一次（秒）；`0` 关闭 |
| `LLM_RETRIES` | `1` | 超时 / 断连后的额外重试次数（由本程序显式执行，不再叠加 LiteLLM 内部重试） |
| `CONTEXT_MAX_CHARS` | `80000` | 单次请求发送给模型的历史总量上限（字符）；超出部分从最早处按「工具调用+结果」整块折叠成摘要。`0` 不限 |
| `CONTEXT_KEEP_RECENT_MESSAGES` | `40` | 折叠时始终原样保留的最近消息条数 |
| `LLM_STREAM_ENABLED` | `true` | TUI 流式输出 thought；关则等完整响应 |

### Agent 核心

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `WORKSPACE_ROOT` | 当前目录 | 工作区根路径；**所有文件/Shell 工具仅能访问此目录** |
| `MAX_STEPS` | `15` | 单轮任务最大 ReAct 步数；**`0` = 不限制** |
| `ENABLE_PLANNING` | `true` | 新会话是否尝试前置子任务规划 |
| `PLANNING_MIN_CHARS` | `80` | 目标描述低于此长度时跳过规划 |
| `PLANNING_REQUIRE_KEYWORD` | `true` | 需含规划触发词（implement/fix/调研等）才规划 |
| `SESSION_CHECKPOINT_STEPS` | `5` | 每 N 步写入 `.agent/sessions.db`；`0` 关闭 |
| `PROMPT_INCLUDE_SKILL_BODIES` | `false` | 为 `true` 时在 system prompt 嵌入完整 Skill 正文 |
| `MEMORY_KEEP_TURNS` | `8` | 上下文压缩时保留的最近对话轮数 |
| `MEMORY_COMPRESS_AFTER_STEPS` | `10` | 超过此步数后开始压缩历史消息 |
| `TOOL_RESULT_MAX_CHARS` | `2000` | 写入 LLM 上下文/tool 事件的单条结果截断长度 |
| `INCREMENTAL_COMPRESS_ENABLED` | `true` | 逐步压缩旧 tool 结果以省 token |
| `SHELL_TIMEOUT` | `30` | `run_command` 超时（秒） |

### Goal（会话级续跑）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `GOAL_DEFAULT_BUDGET` | `128000` | Goal 默认 token 预算 |
| `GOAL_MAX_AUTO_RESUMES` | `15` | 自动续跑最多次数 |
| `GOAL_BLOCKER_THRESHOLD` | `3` | 相同错误连续 N 次 → `Blocked` 状态 |
| `DAILY_TOKEN_LIMIT` | `0` | 全局日 token 上限；`0` 表示不限制 |

### 安全与沙箱

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `REQUIRE_TOOL_APPROVAL` | `true` | 危险工具需 TUI/CLI 批准 |
| `COMMAND_WHITELIST` | 见 `.env.example` | 允许执行的 shell 首词列表（逗号分隔） |
| `DOCKER_ENABLED` | `true` | 有 Docker 时 `run_command`/`run_python` 进容器 |
| `DOCKER_IMAGE` | `python:3.12-slim` | 沙箱镜像 |
| `DOCKER_NETWORK` | `none` | 容器网络模式 |
| `HTTP_ENABLED` | `true` | 是否注册 `http_request` 工具 |
| `HTTP_MAX_RESPONSE_BYTES` | `50000` | HTTP 响应体上限 |
| `HTTP_BLOCK_PRIVATE_HOSTS` | `true` | 阻止访问内网/localhost |
| `HTTP_ALLOWED_HOSTS` | 空 | 非空时仅允许列出的 host（逗号分隔） |
| `HTTP_REQUIRE_APPROVAL` | `false` | 为 `true` 时每次 HTTP 请求需批准 |

### 安全与管控

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `OPERATOR_ROLE` | `standard` | 操作员角色：`readonly` / `standard` / `admin` |
| `AUDIT_ENABLED` | `false` | 统一审计 `.agent/audit/events.jsonl` |
| `AUDIT_INCLUDE_TOOL_ARGS` | `false` | 审计记录完整工具参数（默认仅 hash） |
| `AUDIT_MIRROR_GOAL` | `false` | Goal 审计事件同步到统一 audit |
| `AUDIT_MAX_FILE_MB` | `50` | 审计文件大小上限（MB） |
| `REDACT_ENABLED` | `false` | tool 输出 / trace / audit 运行时脱敏 |
| `REDACT_IN_LLM_CONTEXT` | `false` | 送入 LLM 前脱敏消息内容 |
| `REDACT_EXTRA_PATTERNS` | — | 额外脱敏正则（逗号分隔） |
| `GUARDRAILS_ENABLED` | `false` | 内容安全 guardrails |
| `GUARDRAILS_BLOCK_INPUT` | `true` | 拦截用户输入 |
| `GUARDRAILS_BLOCK_OUTPUT` | `false` | 拦截 final 输出 |
| `GUARDRAILS_LLM_ENABLED` | `false` | LLM 分类层 |
| `GUARDRAILS_MODEL` | — | Guardrails LLM（默认 `DEFAULT_MODEL`） |
| `GUARDRAILS_BLOCKED_PATTERNS` | — | 额外拦截正则（逗号分隔） |

### 扩展定制化

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `PROMPT_PROFILE` | `default` | 主 Agent prompt overlay（analyst/writer/ops 等） |
| `PROMPT_PROFILES_ENABLED` | `true` | 启用 prompt 库发现与 `list_prompt_profiles` 工具 |
| `PROMPT_WATCH_DEBOUNCE_SEC` | `2` | Prompt profile 文件变更 debounce（秒） |
| `OUTPUT_FORMAT` | `markdown` | final 输出格式：auto / json / mindmap / table |
| `OUTPUT_FORMAT_STRICT` | `false` | 在 system prompt 中强约束 LLM 输出格式 |
| `PLUGINS_ENABLED` | `false` | 加载已 enable 的 `.agent/plugins/` 包 |
| `PLUGINS_CATALOG_URL` | — | 远程插件 catalog JSON URL |
| `PLUGINS_CATALOG_TTL_SEC` | `3600` | Catalog 本地缓存 TTL（秒） |
| `DASHBOARD_ENABLED` | `false` | 允许 `agent dashboard serve` |
| `DASHBOARD_API_KEY` | — | 面板 Bearer token（必填） |
| `DASHBOARD_API_HOST` | `127.0.0.1` | 面板监听地址 |
| `DASHBOARD_API_PORT` | `8766` | 面板端口 |
| `DASHBOARD_SSE_ENABLED` | `true` | 启用 run 时间线 SSE 流 |
| `DASHBOARD_SSE_POLL_MS` | `1000` | SSE 轮询间隔（毫秒） |

### Skills 与 MCP

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `MCP_ENABLED` | `true` | 加载 MCP 工具（`mcp_*`） |
| `SKILLS_AUTO_MATCH` | `true` | 根据目标自动 `load_skill` |
| `SKILLS_AUTO_CREATE` | `true` | 任务结束时可能自动 `save_skill` |
| `SKILLS_AUTO_CREATE_MIN_STEPS` | `8` | 自动保存 Skill 最少步数 |
| `SKILLS_AUTO_CREATE_MIN_TOOLS` | `4` | 自动保存 Skill 最少工具调用数 |

### 多 Agent（子 Agent）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `MULTI_AGENT_ENABLED` | `true` | 启用 `spawn_subagent` / `spawn_subagents` |
| `SUBAGENT_MAX_STEPS` | `10` | 子 Agent 单任务步数上限；**`0` = 不限制** |
| `SUBAGENT_MAX_DEPTH` | `2` | 嵌套 spawn 最大深度（子 Agent 仍不可 spawn） |
| `SUBAGENT_MAX_PARALLEL` | `3` | 并行子 Agent 上限 |
| `MULTI_AGENT_BUS_ENABLED` | `false` | 会话级 Agent 消息总线 |
| `MULTI_AGENT_BUS_PERSIST` | `false` | 总线消息持久化到 `.agent/multi/bus/` |
| `MULTI_AGENT_BUS_MAX_MESSAGES` | `200` | 总线内存消息上限 |
| `MULTI_AGENT_ARBITRATION_ENABLED` | `false` | `arbitrate_subagent_results` 工具 |
| `MULTI_AGENT_AUTO_ARBITRATE` | `false` | `spawn_subagents` 后自动仲裁段 |
| `MULTI_AGENT_ARBITRATOR_MODEL` | — | 仲裁 LLM（默认 `DEFAULT_MODEL`） |
| `MULTI_AGENT_ARBITRATION_MIN_CONFIDENCE` | `0.6` | 低于此置信度时建议重跑/ask_user |

### Coder CLI（外部编码子 Agent）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `CODER_CLI_ENABLED` | `true` | `spawn_subagent(role=coder)` 优先走外部 CLI |
| `CODER_CLI_BINARY` | `opencode` | CLI 可执行文件名（`cli/setup.bat` 通过 npm 安装） |
| `CODER_CLI_MODEL` | — | 传给 CLI 的模型；空则用 `DEFAULT_MODEL` |
| `CODER_CLI_TIMEOUT` | `600` | 单次运行超时（秒） |

`cli/setup.bat` 会安装 `opencode-ai` 并同步 Orion API Key 到 Coder CLI 凭证文件。自检：`agent coder check`。

### 定时任务 (Schedule)

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `SCHEDULE_ENABLED` | `true` | 注册 `create_schedule` 等工具 |
| `SCHEDULE_AUTO_APPROVE` | `true` | 无人值守运行时自动批准只读/安全工具 |
| `SCHEDULE_DEFAULT_MODEL` | — | 定时任务默认模型；空则用 `DEFAULT_MODEL` |
| `SCHEDULE_MAX_JOB_RUNTIME` | `600` | 单次 job 最长运行秒数 |
| `SCHEDULE_TIMEZONE` | `Asia/Shanghai` | cron 解析时区 |

### 浏览器与 Web

需 `pip install -e ".[web]"` 且 `agent browser install`。

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `BROWSER_ENABLED` | `true` | Playwright 浏览器工具 |
| `BROWSER_HEADLESS` | `true` | 无头模式 |
| `BROWSER_TIMEOUT_MS` | `30000` | 页面操作超时（毫秒） |
| `WEB_SEARCH_ENABLED` | `true` | `web_search`、`fact_check` |
| `WEB_SEARCH_MAX_RESULTS` | `5` | 单次搜索条数 |
| `WEB_SEARCH_BACKENDS` | `bing,google,duckduckgo` | 搜索后端顺序 |
| `WEB_SEARCH_TIMEOUT` | `25` | 搜索超时（秒） |
| `WEB_SEARCH_RETRIES` | `2` | 搜索重试 |
| `WEB_SEARCH_REGION` | `wt-wt` | DuckDuckGo 区域 |
| `WEB_EXTRACT_MAX_CHARS` | `8000` | `extract_page` 正文上限 |
| `VISION_MODEL` | `gpt-4o` | `analyze_image` 默认模型 |
| `IMAGE_MODEL` | `dall-e-3` | `generate_image` |
| `TTS_PROVIDER` | `auto` | `text_to_speech`：`auto` / `openai` / `edge` |
| `TTS_VOICE` | `alloy` | OpenAI TTS 音色 |
| `EDGE_TTS_VOICE` | `zh-CN-XiaoxiaoNeural` | Edge TTS 中文音色 |
| `COLLABORATIVE_CRITIC_MODEL` | `claude-3-5-sonnet-20241022` | `collaborative_reason` 批评模型 |

### 多模态 I/O

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `INGEST_ENABLED` | `true` | `parse_document`、TUI 附加文件 |
| `INGEST_MAX_FILE_MB` | `25` | 单文件大小上限 |
| `VIDEO_ENABLED` | `true` | `transcribe_audio`、`analyze_video` |
| `STT_MODEL` | `whisper-1` | 语音转文字模型 |
| `VIDEO_MAX_FRAMES` | `8` | 视频分析采样帧数 |
| `OCR_ENABLED` | `true` | `ocr_image` |
| `OUTPUT_TOOLS_ENABLED` | `true` | `export_report`、`render_diagram` |
| `MEMORY_AUTO_RECALL` | `false` | 会话开始时注入 `.agent/MEMORY.md` 摘要 |
| `RAG_AUTO_RECALL` | `false` | 会话开始时自动语义检索 |
| `MEMORY_RECALL_MAX_CHARS` | `800` | 召回注入 prompt 最大字符 |
| `LLM_MEMORY_SUMMARIZE_ENABLED` | `false` | 用 LLM 压缩跨会话记忆摘要 |

PDF/DOCX/XLSX 读取需 `pip install -e ".[docs]"`。

### PAOR 执行循环

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `PAOR_ENABLED` | `false` | 每步 Act 后启发式 **Observe**（无额外 LLM） |
| `REFLECTION_ENABLED` | `false` | **Reflect** 阶段：评估进度并写入 system prompt |
| `REFLECTION_LLM_ENABLED` | `false` | Reflect 使用额外 LLM 调用（JSON verdict） |
| `REPLAN_ENABLED` | `false` | 允许 **Replan** 动态修改计划 |
| `REPLAN_FAILURE_THRESHOLD` | `2` | 连续失败步数达此值 → 建议增量 replan |
| `REPLAN_MAX_COUNT` | `3` | 单会话最多 replan 次数 |
| `REPLAN_FULL_COOLDOWN_STEPS` | `2` | 两次全量 replan 之间最少间隔步数 |

推荐组合（复杂、易失败任务）：`PAOR_ENABLED=true` + `DAG_PLANNING_ENABLED=true` + `REFLECTION_ENABLED=true` + `REPLAN_ENABLED=true`。

### 推理层（Planning / DAG / Lessons）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `DAG_PLANNING_ENABLED` | `false` | CoT + DAG 规划；启用 `update_plan_node` |
| `LESSONS_ENABLED` | `true` | `read_lessons` / `record_lesson` 工具 |
| `LESSONS_AUTO_RECALL` | `false` | 会话开始注入 `.agent/LESSONS.md` |
| `LESSONS_MAX_CHARS` | `500` | Lessons 召回截断 |
| `REASONING_ALTERNATIVES_ENABLED` | `false` | `reason_alternatives` 工具 |
| `PLAN_WITH_ALTERNATIVES` | `false` | 规划前自动跑 alternatives 分析 |

### 工具执行层

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `TOOL_SCHEMA_VALIDATION` | `false` | jsonschema 校验工具参数（`run` 前） |
| `MATH_TOOLS_ENABLED` | `true` | `calculate`、`calculate_stats` |
| `SQLITE_TOOLS_ENABLED` | `false` | workspace 内 `query_sqlite` / `execute_sqlite` |
| `SQLITE_MAX_ROWS` | `200` | SQL 查询结果最大行数 |
| `SQLITE_QUERY_TIMEOUT` | `30` | SQLite 连接超时（秒） |
| `SCHEMA_TRIM_ENABLED` | `false` | 按意图裁剪发给 LLM 的工具 schema |
| `SCHEMA_MCP_MAX_TOOLS` | `12` | schema 裁剪时 MCP 工具最多保留数 |

### 高级 / 差异化

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `TRACE_ENABLED` | `false` | 写入 `.agent/runs/<id>/` 供 replay |
| `TEMPLATES_ENABLED` | `false` | 模板包 `agent templates` |
| `CROSS_MEMORY_ENABLED` | `false` | 跨会话 `.agent/MEMORY.md` |
| `MEMORY_SUMMARY_MAX_CHARS` | `500` | 跨会话记忆摘要长度 |
| `ROUTING_ENABLED` | `false` | 按上一步工具名切换快/慢模型 |
| `ROUTING_FAST_MODEL` | `gpt-4o-mini` | 轻量步骤模型 |
| `ROUTING_HEAVY_MODEL` | `gpt-4o` | 重工具/错误后模型 |
| `ROUTING_BUDGET_BLOCK_PCT` | `80` | Goal 预算使用超此百分比时倾向 fast 模型 |
| `RAG_ENABLED` | `false` | `semantic_search`；需先 `agent index` |
| `RAG_CHUNK_CHARS` | `800` | 索引分块大小 |
| `RAG_EMBEDDING_MODEL` | `text-embedding-3-small` | 向量模型 |

### 知识库

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `KB_ENABLED` | `false` | Collection 知识库；`kb_search` / `agent kb` CLI |
| `KB_DEFAULT_COLLECTION` | `default` | 默认 collection 名 |
| `KB_API_KEY` | — | REST 鉴权（`agent kb serve` 必填） |
| `KB_API_HOST` | `127.0.0.1` | REST 绑定地址 |
| `KB_API_PORT` | `8765` | REST 端口 |
| `KB_INCREMENTAL_ENABLED` | `true` | `agent index` 默认增量，不 wipe 全表 |
| `KB_WATCH_ENABLED` | `false` | `agent kb watch` 文件监视 |
| `KB_WATCH_DEBOUNCE_SEC` | `5` | 监视 debounce 秒数 |
| `KB_WATCH_PATHS` | — | 额外监视路径（逗号分隔，相对 workspace） |
| `KB_QNA_ENABLED` | `false` | 强制 KB 问答模式（只读工具 + 证据不足拒答） |
| `KB_QNA_MIN_SCORE` | `0.35` | `kb_answer` 最低相关度阈值 |
| `KB_CHUNK_OVERLAP` | `100` | 索引分块重叠字符数 |
| `KB_SEARCH_MAX_CHARS` | `2000` | 检索结果 `content` 字段最大长度 |

### 常用配置示例

**最小可用（DeepSeek）：**

```env
DEEPSEEK_API_KEY=sk-...
DEFAULT_MODEL=deepseek/deepseek-chat
WORKSPACE_ROOT=d:\AGENT
```

**长任务 + Goal + DAG + PAOR：**

```env
MAX_STEPS=30
GOAL_DEFAULT_BUDGET=500000
DAG_PLANNING_ENABLED=true
PAOR_ENABLED=true
REFLECTION_ENABLED=true
REPLAN_ENABLED=true
```

**省 token / 本地调试：**

```env
LLM_STREAM_ENABLED=false
SCHEMA_TRIM_ENABLED=true
INCREMENTAL_COMPRESS_ENABLED=true
PAOR_ENABLED=false
REFLECTION_ENABLED=false
```

**无人值守定时任务：**

```env
SCHEDULE_ENABLED=true
SCHEDULE_AUTO_APPROVE=true
SCHEDULE_TIMEZONE=Asia/Shanghai
# 另需终端常驻: agent schedule daemon
```

## 安全

文件与 Shell 工具限制在 `WORKSPACE_ROOT` 内。

- **工具审批**：危险工具（`write_file`、`edit_file`、`run_command`、`run_python`）在 `REQUIRE_TOOL_APPROVAL=true` 时需在 TUI 或 CLI 中获得用户批准。
- **命令白名单**：仅允许首词在 `COMMAND_WHITELIST` 中的命令。`git` 限制为只读子命令（`status`、`log`、`diff` 等）。
- **黑名单**：危险 Shell 模式（如 `rm -rf /`）被阻止。
- **Docker 沙箱**：Docker Desktop 可用时，`run_command` 和 `run_python` 默认在 `--network none` 的容器内运行。

完整变量见 [环境变量参考 — 安全与沙箱](#安全与沙箱)。

生产环境请保持 Docker 启用并限制工作区访问。

## 项目结构

```
src/agent/     # Python agent 核心与 CLI
skills/        # 示例 Skill 模板
```
