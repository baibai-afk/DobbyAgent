# 变更说明 — 2026-11-27

> 范围：`54d4884` 之后的 15 个主题提交（347 个文件，+13.5k / -4.1k 行）。
> 本轮主线：执行「Agent 能力改进清单」九项任务（任务 51–59），全部完成并通过回归。

## 验证结果

- 后端全量回归：**821 passed, 1 skipped, 4 subtests**（拆分前后各跑一次，零回归）
- ruff 全仓 **0 告警**（E/F/B/BLE 规则集，tools/ 独立项目已排除）
- CI 统一为 pytest + tsc + vitest，unittest discover 已废弃

---

## 一、交付质量闭环（核心新增）

### 1. 交付质量闸门 + reviewer 复核互通
- final answer 前强制 reviewer 复核；数据产物（CSV/JSON）检查结果作为证据喂给 reviewer。
- 溯源审计摘要（`provenance_summary`）注入 reviewer 提示词，FAIL 原因结构化并附带恢复提示。

### 2. 溯源审计升级为双 pass
- **id 级**：URL / 长数字标识符与检索语料比对（原有能力）。
- **字段级（新）**：对表格文件抽样单元格，与源语料 casefold 比对，覆盖「软信息」（标题、预算等非 id 字段）伪造。
- 用户消息中的值视为合法来源，避免误报用户自供数据；两个 pass 独立触发，互不误伤。

### 3. JSONL 结构化运行日志
- `run_log.py`：事件流镜像到 JSONL（thought / transient 心跳过滤），便于事后审计与回放。

## 二、Agent Loop 重构与韧性

### 4. 2500 行 `loop.py` 拆分
- 模块级拆出 `loop_support.py` / `loop_steps.py` / `loop_nudges.py`。
- `_run_stream_body`（约 480 行）进一步拆为编排器 + 5 个单一职责方法：
  `_init_new_run`（新运行初始化）→ `_run_stream_step`（单步执行）→
  `_call_model_step`（LLM 调用与空响应重试）→ `_dispatch_model_output`（输出路由）→
  `_handle_step_limit`（步数上限收尾）。逻辑逐行保留，行为不变。

### 5. 步进引擎加固
- 模型空补全（无文本无 tool_call）有限重试（2 次，附 nudge），usage 聚合后只发一条事件。
- 子 Agent：新增墙钟预算 `subagent_timeout_s`（默认 600s，0 = 不限），超时保留 `infer_final_answer()` 部分产出；
  子 Agent 继承父级 `client_locale`。
- 上下文预算折叠按原子块（assistant tool_calls + 对应结果）进行，兼容并行工具调用历史修复。
- 心跳类事件统一 `metadata.transient = True` 且不进时间线，活动行不再冻结在陈旧工具上。

## 三、工具与安全

### 6. 新工具
- **git 工具箱**（status/diff/add/commit/log/branch，带安全限制）。
- **文件快照回滚**：write/edit 前快照到 `<workspace>/.agent/backups/`，`revert_file` 单级撤销。
- **失败自愈诊断**（`diagnostics.py`）：结构化失败规则 + 恢复提示。
- **Windows heredoc 兼容**：`run_command` 检测 heredoc 时改写为临时文件重定向（支持 `<<-` tab 剥离、多 heredoc）。
- `.part` 下载残留启动清扫。

### 7. 安全
- `command_guard` 危险命令硬拦截（执行前）。
- 审批事件携带逐工具风险码；READONLY/DANGEROUS/FILE_EDIT 集合随新工具同步扩展。

## 四、成本与调度

### 8. 预算熔断与模型路由
- `budget.py`：会话 token 熔断，触顶降级/停止；按 goal 统计。
- 路由器按步复杂度、失败、预算压力选择 fast/heavy 模型；自定义模型连通性探测。
- litellm 直连 HTTP 路径 + 首字节/超时处理 + 本地化友好报错（`_friendly_llm_error`）。

## 五、桌面端与前端

### 9. desktop API 与存储
- 环境变量驱动的设置面、工作区 PATCH、会话搜索/回放端点。
- `session_store`：外键 pragma、`user_version` 孤儿行迁移、草稿会话 `INSERT OR IGNORE`。

### 10. 前端
- ChatStream 拆分为 `components/chat/*`；清爽时间线 + 可折叠步骤行 + 内嵌审批卡片。
- 全量 i18n（LocaleContext）；浅色主题打磨。
- 剪贴板捕获队列（electron 侧车 + 密钥脱敏）、右键上下文启动器、窗口感知、全局快捷键、终端面板。
- ask_user 表单与后端参数归一化对齐；ErrorBoundary；会话搜索/回放；计划进度与用量组件。

## 六、工程化

### 11. 测试基建
- `tests/conftest.py` autouse fixture：快照/还原 `.agent/settings.json`、`.agent/mcp.json`、`.env`，测试不再污染真实文件。
- 自研 AST import 遮蔽扫描器（`import_shadow_scan.py`）+ 回归测试——针对函数内局部 import 导致的
  `UnboundLocalError`（此前两次线上事故根因）。
- `tests/__init__.py` 防 site-packages `tests` 包遮蔽。

### 12. 其他
- 门禁 loop 级集成回归（`test_gate_integration.py`，_ScriptedLLM 端到端驱动）。
- eval 基线 harness + E2E 冒烟。
- `scripts/sync_installed.py`：安装版热更新脚本化（备份 → 后端 tar 同步 + compileall → 前端构建 →
  asar 重打包并 extract 校验 `electron/dist/main.js` → 回滚支持）。
- 内置技能包（code-review / coding / debug / explore / git-commit / readme-docs / write-tests）。
- 新增独立工具项目 `tools/youtube_fetcher`（yt-dlp 下载/字幕管线，凭证与产物已 gitignore）、`tools/orion-context`。

## 修复清单（本轮新发现/修复）

| 问题 | 修复 |
|---|---|
| `sync_installed.py` 引用 `NoReturn` 未导入（真 bug，运行即崩） | 从 `typing` 导入并删未用的 `json` |
| `.gitignore` 的 `desktop/` 无根锚定，误匹配 `src/agent/desktop/` 导致其被忽略 | 改为 `/desktop/` |
| youtube_fetcher 内 `cookies_ok.js`、`export_cookies.js` 含凭证未 ignore | 补充内层 `.gitignore` |
| 溯源字段级 pass 曾被 id 级 `MIN_IDENTIFIERS` 守卫误挡（中间残留提前 return） | 双 pass 独立化并删除残留 |

## 遗留事项

- `scripts/sync_installed.py` 修复后未实测（`--verify` 全流程待跑一次）。
- 安装版（Windows）自 2026-11-07 后未同步，本轮改动未进安装包；需要时运行
  `python scripts/sync_installed.py --verify`（自动备份、支持 `--rollback`）。
- 分支领先 `origin/main` 16 个提交，尚未 push。
