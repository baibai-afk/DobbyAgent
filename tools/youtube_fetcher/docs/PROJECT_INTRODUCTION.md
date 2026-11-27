# YouTube Fetcher 项目介绍（新人版）

> 面向刚接触本仓库的同学：它是什么、怎么跑起来、代码怎么分层、测试怎么做。
> 文中"已核实"项都来自本机实际阅读源码与执行命令；未核实的会明确标注。
> 版本：`youtube_fetcher.__version__ = "0.1.0"`。

---

## 1. 这是什么 / 解决什么问题

**一句话**：一个**无头（headless，不依赖浏览器、不跑 Selenium/Playwright）的 YouTube 搜索 + MP4 下载微服务**。
对外是一套 HTTP API（FastAPI），背后全部通过 yt-dlp 的 **Python API**（不是 `subprocess`）完成解析与下载。

它面向的典型场景（从代码与部署文件推断）：

- 需要一个**可容器化、可跑在 Kubernetes/AKS Pod 里**的"给个关键词就给我一个 mp4 文件"的服务；
- 下游自动化流程（如数据/报表流水线）按"主题 + 时长"挑视频，下载成 MP4 再消费，
  代码注释里提到偏好 H.264/AAC 是为了"在 QuickTime 和 PowerBI/Office 预览里都能播"；
- 服务必须自证健康（`/healthz` 检查 ffmpeg、下载目录可写、yt-dlp 版本），适合做探针。

核心能力：

| 能力 | 说明 |
|---|---|
| 搜索 | `POST /v1/search`，支持"目标时长 ±10%"过滤（如"要一个 5 分钟讲 X 的视频"） |
| 单集下载 | `POST /v1/download`，**保证产出 `.mp4`**（必要时 remux 甚至重编码） |
| 批量下载 | `POST /v1/download/batch`，并发执行、单项失败隔离 |
| 进度查询 | `GET /v1/progress/{video_id}`，轮询字节数/百分比/速度/ETA |
| 文件管理 | 列表 / 下载（FileResponse 流式）/ 删除（需显式开启） |
| 健康检查 | `GET /healthz`，不触网 |
| 内置网页 | `GET /` 返回单页 UI（浏览器在用户机器上跑，Pod 保持无头） |

⚠️ **合规提醒**（项目自身 `USAGE.md` 末尾也有）：批量下载 YouTube 视频可能违反 YouTube ToS / 第三方版权，仅用于自有内容、CC 授权内容或已获授权的内容。

---

## 2. 技术栈

| 层 | 选型 | 备注 |
|---|---|---|
| 语言/运行时 | Python 3.11+（`pyproject.toml` 要求 `>=3.11`） | 全量 `from __future__ import annotations` + 现代类型标注 |
| Web 框架 | FastAPI | 所有路由**故意写成同步 `def`**：yt-dlp 是阻塞的，FastAPI 会丢到线程池执行 |
| 数据校验 | Pydantic v2（`BaseModel`/`Field`） | 请求/响应模型集中在 `models.py` |
| 数据获取 | yt-dlp（Python API） | 搜索用 `ytsearchN:` 伪 URL，下载用 `YoutubeDL.extract_info(download=True)` |
| 媒体处理 | ffmpeg + ffprobe | 合并/remux/重编码，保证 `.mp4` |
| 并发 | `concurrent.futures.ThreadPoolExecutor` + 每视频一把 `threading.Lock` | 单进程单 worker 假设，见第 4 节 |
| 配置 | 环境变量 → 冻结 `dataclass`（`YTF_*` 前缀，共 25 个） | 单例 `get_settings(refresh=...)` |
| 前端 | 单文件 `youtube_fetcher/static/index.html`（约 317 行，原生 JS，无构建步骤） | Token 由页面输入框填写，请求带 `Authorization: Bearer` |
| 测试 | pytest（+ httpx / Starlette TestClient），**全部离线、yt-dlp 打桩** | 见第 6 节 |
| 部署 | Dockerfile（含 HEALTHCHECK）+ `deploy/aks.yaml`（ConfigMap + PVC + Deployment + Service） | 面向 AKS |

---

## 3. 目录结构

```
D:\AGENT\tools\youtube_fetcher\
├─ youtube_fetcher/          # 主包（约 1200 行）
│  ├─ __init__.py    (12)    # 仅导出 __version__
│  ├─ settings.py    (193)   # 环境变量解析/校验、ffmpeg 定位、目录准备
│  ├─ options.py      (81)   # Settings -> yt-dlp 选项字典（纯函数，可离线单测）
│  ├─ service.py     (516)   # 核心：搜索/下载/批量/进度/文件 + 错误分类（业务逻辑都在这里）
│  ├─ models.py      (101)   # Pydantic 请求/响应模型
│  ├─ api.py         (275)   # FastAPI 应用、路由、Bearer 鉴权、健康检查、console 入口
│  └─ static/index.html(317) # 内置单页 UI
├─ tests/
│  ├─ test_api.py              (317)  # HTTP 面 + 配置项 + 搜索超采样逻辑（24 个用例 + 2 个参数化）
│  └─ test_concurrent_download.py     # 并发下载串行化 / .part 唯一命名（3 个用例）
├─ deploy/aks.yaml            # AKS 部署清单
├─ Dockerfile                # 镜像构建 + HEALTHCHECK /healthz
├─ pyproject.toml            # 依赖、console script、pytest 配置
├─ README.md                 # 概览 + 快速开始 + AKS 部署
├─ USAGE.md                  # 完整使用手册（API/UI/Python 调用/排错）
├─ start.bat / check.bat / demo*.bat   # Windows 本地启动与演示脚本
├─ export_cookies.js / make-cookies.bat # 导出 cookies（应对登录/风控）
├─ cookies.txt               # ⚠️ 已被 .gitignore 忽略，切勿提交
└─ downloads/                # 运行时产物（已 gitignore）
```

`.gitignore` 已忽略：`cookies.txt`、`downloads/`、`*.mp4`、`demo_*.json`、`__pycache__/`、`.pytest_cache/`。

### 请求链路（看懂这条线就看懂了项目）

```
HTTP 请求
  → api.py 路由（Pydantic 校验 body，require_token 校验 Bearer Token）
    → service.YouTubeService（阻塞调用，跑在 FastAPI 线程池）
      → options.xxx_options(settings)  # 翻译成 yt-dlp 参数字典
        → yt_dlp.YoutubeDL(...).extract_info(...)   # 真正的网络出口
      ← 结果封装成 VideoResult / DownloadResult
    ← Pydantic Response（错误统一转 FetchError → HTTPException）
```

关键设计点（新人最容易踩的）：

1. **错误分类驱动 HTTP 状态码**：`FetchError(msg, retryable=...)` → 单集下载 `retryable=True` 返回 **503**（值得重试，如 age-gate/风控抖动），否则 **422**（别重试）。`_is_retryable()` 依据错误文本匹配 timeout/connection/5xx/429 等。
2. **保证 `*.mp4`**：`merge_output_format` → `remuxvideo` → `recodevideo` 三级兜底；`_pick_output()` 再从临时目录里挑出最终文件。
3. **原子发布**：先下载到 `downloads/.ytf-*/` 临时目录，再 `shutil.move` 到 `.{vid}.{uuid}.part`，最后 `replace()` 重命名为 `{vid}.mp4`。读者永远不会看到半个文件。
4. **并发控制**：`download_queued()` 把下载提交到 `ThreadPoolExecutor(max_workers=YTF_CONCURRENT_DOWNLOADS)`，避免 FastAPI 线程池（~40 线程）打爆出口 IP；每个 video_id 一把锁，同一视频的并发请求串行化、共享一次下载。
5. **超时靠 progress hook**：yt-dlp 没有"总超时"参数，所以用 `_deadline_hook(deadline)` 在每个分片回调里检查 `YTF_DOWNLOAD_TIMEOUT`，超时抛 `DownloadError`。
6. **搜索超采样**：按时长过滤时会按 `YTF_SEARCH_OVERSAMPLE_FACTOR`（默认 3）多取候选（受 `YTF_MAX_RESULTS_CAP` 限制），对缺失 duration 的 flat 条目在 `duration_probe_limit` 内补探测，再按 ±10% 过滤后截断到 `limit`。
7. **单进程假设**：锁是进程内 `dict`，注释明确说"镜像只跑一个 uvicorn worker"，跨进程安全只靠 `.part` 唯一名。

### API 一览（`api.py` 实测统计）

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | `/` | — | 返回内置 UI |
| GET | `/healthz` | — | 健康检查（ffmpeg / 目录可写 / yt-dlp 版本），**不触网** |
| POST | `/v1/search` | Bearer | 搜索，支持 `length_s` ±10%、`limit` ≤ 50 |
| POST | `/v1/download` | Bearer | 单集下载，503=可重试 / 422=不可重试 |
| POST | `/v1/download/batch` | Bearer | 批量并发下载，单项失败不影响整体 |
| GET | `/v1/progress/{video_id}` | Bearer | 进度快照；404 表示没有进行中的任务 |
| GET | `/v1/files` | Bearer | 列出已下载 MP4 |
| GET | `/v1/files/{video_id}` | Bearer | 流式返回 MP4（`video/mp4`） |
| DELETE | `/v1/files/{video_id}` | Bearer | 删除；需 `YTF_ALLOW_DELETE=1`，否则 403 |

> 鉴权是"**可选**"的：仅当设置了 `YTF_API_TOKEN` 才强制 `Authorization: Bearer <token>`，否则所有接口裸奔（本地开发方便，公网部署务必设置）。

---

## 4. 如何运行

### 4.1 安装（开发模式）

```bash
# 项目根目录
pip install -e ".[dev]"     # 若只需运行可 pip install -e .
# 系统需要 ffmpeg/ffprobe 在 PATH；否则代码会回退到 imageio-ffmpeg 自带二进制
```

ffmpeg 解析顺序（`settings.resolve_ffmpeg`）：`YTF_FFMPEG` → PATH → 内置 `imageio_ffmpeg`。

### 4.2 启动服务

```bash
# 方式一：console script（pyproject 里的 youtube-fetcher 入口 = api:main）
youtube-fetcher

# 方式二：uvicorn
uvicorn youtube_fetcher.api:app --host 0.0.0.0 --port 8080

# Windows 便捷脚本（本仓库自带，未逐行核实内容）
start.bat
```

然后用浏览器打开 `http://localhost:8080/` 使用内置 UI；OpenAPI 文档在 `/docs`（FastAPI 默认）。

### 4.3 冒烟调用

```bash
curl http://localhost:8080/healthz

curl -X POST http://localhost:8080/v1/search \
  -H "Content-Type: application/json" \
  -d '{"query":"kubectl tutorial","length_s":300,"limit":5}'

curl -X POST http://localhost:8080/v1/download \
  -H "Content-Type: application/json" \
  -d '{"video_id":"dQw4w9WgXcQ"}'
# 返回里的 download_url = /v1/files/{id}，可直接 curl -o out.mp4 拉文件
```

设置了 Token 时，所有 `/v1/*` 请求加 `-H "Authorization: Bearer $YTF_API_TOKEN"`。
`video_id` 字段接受纯 11 位 ID，也接受各种 YouTube URL 形态（`normalize_video_id()` 会解析 `?v=` 等）。

### 4.4 Docker / AKS

```bash
docker build -t youtube-fetcher .
docker run -p 8080:8080 -v $PWD/downloads:/data/downloads youtube-fetcher
kubectl apply -f deploy/aks.yaml     # ConfigMap + PVC + Deployment + Service
```

---

## 5. 配置速查（`YTF_*` 环境变量，实现见 `settings.py`）

25 个变量，按用途分组（具体默认值请以 `settings.py` 为准，这里只列名与用途）：

- **绑定/鉴权**：`YTF_HOST`、`YTF_PORT`、`YTF_API_TOKEN`、`YTF_CORS_ORIGINS`（设置了才挂 CORS 中间件）
- **存储**：`YTF_DOWNLOAD_DIR`、`YTF_ALLOW_DELETE`
- **并发/超时**：`YTF_CONCURRENT_DOWNLOADS`、`YTF_DOWNLOAD_TIMEOUT`、`YTF_SOCKET_TIMEOUT`、`YTF_RETRIES`
- **搜索**：`YTF_MAX_RESULTS_CAP`、`YTF_SEARCH_OVERSAMPLE_FACTOR`、`YTF_DURATION_PROBE_LIMIT`
- **画质/格式**：`YTF_FORMAT`、`YTF_MAX_HEIGHT`、`YTF_MERGE_FORMAT`、`YTF_REMUX_VIDEO`、`YTF_RECODE_VIDEO`、`YTF_MAX_FILESIZE_MB`
- **风控/网络**：`YTF_COOKIE_FILE`、`YTF_PROXY`、`YTF_PLAYER_CLIENTS`、`YTF_POT_BASE_URL`（PO token provider）、`YTF_SLEEP_REQUESTS`
- **其他**：`YTF_FFMPEG`、`YTF_LOG_LEVEL`

> 说明：上面 25 个变量名已逐一对照 `settings.py`（`re.findall(r"YTF_...")` 去重后正好 25 个）。新增变量时请同步更新本节。

---

## 6. 测试与开发流程

### 6.1 运行测试（**已实测通过**）

```bash
python -m pytest -q
# 实测结果：27 passed, 1 warning in 6.43s
# 唯一 warning：StarletteDeprecationWarning（TestClient 建议改用 httpx2），不影响结果
```

测试**完全离线**：`tests/test_api.py` 用 `FakeService` / 打桩的 yt-dlp，`tests/test_concurrent_download.py` 用 `_SlowYDL` 假实现，不需要网络，也不需要 ffmpeg。

覆盖点：

- `test_api.py`：`/healthz`、搜索、单集下载（503/422 分支）、批量、文件 404、删除 403（未开启）、Token 鉴权、搜索超采样/裁剪/时长补探测、`YTF_SEARCH_OVERSAMPLE_FACTOR` 参数校验与默认值、进度接口、首页渲染、非法整数配置被拒。
- `test_concurrent_download.py`：同一视频并发下载被串行化且文件完整、每次尝试 `.part` 名唯一、不同视频不共享 `.part` 路径。
- 另外单测了 `options.download_options` 的"强制 mp4 + 指定 ffmpeg"与 `resolve_ffmpeg` 返回二进制而非目录。

### 6.2 开发流程建议

1. 改 `service.py` 的业务逻辑 → 先在 `test_api.py` 里用 `FakeService` 补一条用例，再跑 `python -m pytest -q`；
2. 改动 yt-dlp 参数 → 改 `options.py`（保持纯函数），可直接断言选项字典，无需联网；
3. 改动环境变量 → `settings.py` 增加解析 + 校验，同时在 `test_api.py` 里补"非法值被拒"的用例；
4. **不要**在 `service.py` 里起 `subprocess` 调 yt-dlp 命令行，项目约定只走 Python API；
5. 涉及并发/落盘的改动 → 必须跑 `test_concurrent_download.py`。

### 6.3 CI 现状（**没有真正的 CI**）

- 仓库内**没有** `.github/workflows/`、Makefile、tox/nox、pre-commit 配置（已实测 `list_directory` 与文件搜索确认）。
- 实际"持续验证"依赖两处：Dockerfile 的 `HEALTHCHECK`（打 `/healthz`）和 AKS 的探针；发布流程是手工的 `docker build/push` + `kubectl apply`。
- **建议**：把 `python -m pytest -q` 接入 CI（GitHub Actions 一行即可），并在合并前跑。

---

## 7. 已知的不明确 / 缺失信息（新人请注意）

| # | 问题 | 证据 | 影响 / 建议 |
|---|---|---|---|
| 1 | **文档与实测不一致**：README 写"26 passed"，实测 **27 passed** | `README.md` §Verify vs `pytest -q` | 改测试后顺手修正 README（或用脚本文档化） |
| 2 | **没有真正的 CI** | 无 `.github/workflows`、无 Makefile | 把 pytest 接入 CI，把 healthz 冒烟也加进去 |
| 3 | **鉴权是可选的**，默认 `YTF_API_TOKEN` 为空即无鉴权 | `api.require_token`：`if not settings.api_token: return` | 公网/共享集群务必注入 Token；否则任何人都能消耗出口带宽 |
| 4 | **单进程假设未在代码中强校验** | `service.py` 注释："单 uvicorn worker（见 Dockerfile）" | 若把 worker 数调大，进程内锁失效、`/v1/progress` 也只反映本进程；需要改成外部锁/共享状态 |
| 5 | **没有持久化元数据**：文件列表靠 `glob("*.mp4")` + `stat` 现算 | `list_downloads()` | 没有 DB/索引，标题等元信息仅存在于下载返回体 |
| 6 | **进度表无过期/清理** | `self._progress` 只在 `_set_progress` 写入 | 长跑进程内存会缓慢增长；且只有 `done/error/preparing/downloading` 状态 |
| 7 | **错误分类依赖字符串匹配** | `_classify_error()`/`_is_retryable()` 匹配文本关键字（含提示配置 Cookie 或 PO token provider） | yt-dlp 错误文案一变，映射就会漂移；单测目前未直接覆盖这两个函数 |
| 8 | **风控/年龄限制需外部凭据** | `YTF_COOKIE_FILE`、`YTF_POT_BASE_URL` | 本机 `cookies.txt` 存在但被 gitignore；CI/容器里需自行挂载 |
| 9 | **Windows 便捷脚本未核实** | `start.bat`/`check.bat`/`demo*.bat`/`make-cookies.bat` 未逐一阅读执行 | 新人优先用 `uvicorn`/`pytest` 命令，脚本仅作参考 |
| 10 | **`downloads/`、`demo_*.json` 等运行残留存在** | 工作区实际文件列表 | 均已在 `.gitignore`，提交前确认 `git status` 干净 |
| 11 | **合规边界不明**：项目未内建任何授权校验 | `USAGE.md` 末尾备注 | 只用于授权内容；给下游使用者做合规提示 |
| 12 | **版本单一（0.1.0）且无 CHANGELOG** | `__init__.py` | 发布管理需自行约定 |

---

## 8. 新人上手 30 分钟路线

1. 读 `README.md` 的 "Why it fits a pod" → 明白它为什么不用 Selenium；
2. 读 `settings.py` 顶部注释与字段 → 掌握所有可调旋钮；
3. 读 `options.py`（最短、纯函数）→ 理解"配置如何落到 yt-dlp"；
4. 读 `service.py` 的 `search()` → `_download_locked()` 两条主路径；
5. 读 `api.py` 的 9 个路由 → 对照第 3 节表格；
6. `pip install -e ".[dev]"` → `python -m pytest -q`（应看到 **27 passed**）→ `uvicorn youtube_fetcher.api:app --port 8080` → 打开 `/` 点一次搜索。
