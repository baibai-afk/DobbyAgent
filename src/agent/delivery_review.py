"""One-shot pre-delivery review.

Why a single completion instead of the reviewer sub-agent: a sub-agent has to
plan, read files, call ``git_diff`` and loop through several model round-trips
before it can answer — that was by far the slowest step in the finish path, and
the user felt it. The same verdict is reachable in *one* round-trip if the diff
(or the final file text) is already inlined into the prompt.

Everything here is best-effort: a slow or broken review must never block
delivery, so timeouts and errors degrade to ``verdict="unknown"`` (which the
caller treats as "let it through").
"""

from __future__ import annotations

import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as _FutureTimeout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.delivery import parse_review_verdict, review_reason

# Budget for the whole review prompt body. The reviewer only needs enough to
# spot broken references / obvious bugs; a full repo dump would just be slower
# and more expensive.
REVIEW_CONTEXT_MAX_CHARS = 14_000
PER_FILE_MAX_CHARS = 6_000
GIT_DIFF_TIMEOUT_S = 15.0

# Extensions worth inlining when there is no git diff (new/untracked files).
_TEXT_SUFFIXES = frozenset(
    {
        ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json",
        ".md", ".txt", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".css",
        ".scss", ".html", ".vue", ".svelte", ".sql", ".sh", ".bat", ".ps1",
        ".go", ".rs", ".java", ".kt", ".rb", ".php", ".c", ".h", ".cpp",
        ".hpp", ".cs", ".swift", ".m", ".r", ".lua", ".dart",
        ".csv", ".tsv", ".jsonl",
    }
)


@dataclass
class ReviewOutcome:
    """Result of a pre-delivery review."""

    verdict: str  # pass | fail | unknown
    reason: str = ""
    text: str = ""
    elapsed_ms: int = 0
    note: str = ""  # timeout / error detail, empty on a clean run
    reviewed_files: list[str] = field(default_factory=list)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… [truncated, {len(text) - limit} more chars]"


def format_elapsed(ms: int) -> str:
    """Human-friendly duration for status lines."""
    if ms < 1000:
        return f"{max(ms, 0)}ms"
    return f"{ms / 1000:.1f}s"


def _git_diff(paths: list[str], workspace: Path | None) -> str:
    """Unified diff of the changed paths, or '' when unavailable."""
    if not paths:
        return ""
    cwd = str(workspace) if workspace is not None else None
    try:
        proc = subprocess.run(
            ["git", "diff", "--no-color", "--unified=3", "--", *paths],
            cwd=cwd,
            capture_output=True,
            timeout=GIT_DIFF_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    # Decode explicitly: ``text=True`` uses the locale codec (cp936/GBK on
    # Windows) and silently yields ``None`` when the decode thread dies on a
    # non-UTF-8 byte, which then explodes at ``diff.strip()`` in the caller.
    return (proc.stdout or b"").decode("utf-8", errors="replace")


def _read_file(path: str, workspace: Path | None) -> str:
    target = Path(path)
    if not target.is_absolute() and workspace is not None:
        target = Path(workspace) / path
    if not target.is_file() and workspace is not None:
        # The recorded path can be stale (different cwd, moved file). A unique
        # basename inside the workspace is good enough for a static review.
        found = _find_by_name(Path(path).name, Path(workspace))
        if found is not None:
            target = found
    try:
        if not target.is_file() or target.stat().st_size > 400_000:
            return ""
        if target.suffix.lower() not in _TEXT_SUFFIXES:
            return ""
        return target.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def _find_by_name(name: str, workspace: Path) -> Path | None:
    """Best-effort lookup of a file by basename, skipping heavy directories."""
    if not name:
        return None
    skip = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".agent"}
    scanned = 0
    try:
        for candidate in workspace.rglob(name):
            scanned += 1
            if scanned > 20_000:
                return None
            if any(part in skip for part in candidate.parts):
                continue
            if candidate.is_file():
                return candidate
    except (OSError, ValueError):
        return None
    return None


EMPTY_CONTEXT_HINT = "No diff or readable file content was available for:"


@dataclass
class ReviewContext:
    """Review body plus whether it actually carries a diff or file text.

    ``has_content`` is explicit rather than sniffed from the body: reviewing a file
    that contains the placeholder text (this module, for one) would otherwise look
    like an empty review.
    """

    body: str
    has_content: bool
    files: list[str] = field(default_factory=list)


def collect_review_context_ex(
    paths: list[str],
    workspace: Path | None,
    *,
    max_chars: int = REVIEW_CONTEXT_MAX_CHARS,
) -> ReviewContext:
    """Build the review body: git diff when available, else file text.

    Both are capped so a huge change cannot blow up the prompt.
    """
    sections: list[str] = []
    diff = _git_diff(paths, workspace) or ""
    if diff.strip():
        sections.append("### git diff\n```diff\n" + _truncate(diff, max_chars) + "\n```")

    remaining = max_chars - sum(len(s) for s in sections)
    for path in paths:
        if remaining <= 200:
            break
        body = _read_file(path, workspace)
        if not body:
            continue
        # A diff already shows the change; only inline full text when the diff does
        # not cover this path (e.g. a new untracked file).
        if diff.strip() and _diff_covers(diff, path):
            continue
        block = f"### {path}\n```\n{_truncate(body, min(PER_FILE_MAX_CHARS, remaining))}\n```"
        sections.append(block)
        remaining -= len(block)

    if not sections:
        listing = ", ".join(paths[:8]) or "the edited files"
        return ReviewContext(
            body=(
                f"{EMPTY_CONTEXT_HINT} {listing}. "
                "Judge only from the verification result below."
            ),
            has_content=False,
            files=list(paths),
        )
    return ReviewContext(body="\n\n".join(sections), has_content=True, files=list(paths))


def collect_review_context(
    paths: list[str],
    workspace: Path | None,
    *,
    max_chars: int = REVIEW_CONTEXT_MAX_CHARS,
) -> str:
    """Backwards-compatible string form of :func:`collect_review_context_ex`."""
    return collect_review_context_ex(paths, workspace, max_chars=max_chars).body


def _diff_covers(diff: str, path: str) -> bool:
    """True when the unified diff actually contains hunks for ``path``."""
    normalized = path.replace("\\", "/").lstrip("./")
    name = Path(normalized).name
    return (
        normalized in diff
        or f"a/{normalized}" in diff
        or f"b/{normalized}" in diff
        or f" b/{name}" in diff
        or f"--- a/{name}" in diff
    )


def build_review_messages(
    context_body: str,
    *,
    changed: list[str],
    verification_detail: str,
    locale: str = "en",
    data_paths: list[str] | None = None,
    provenance_summary: str = "",
) -> list[dict[str, str]]:
    """System + user messages for the one-shot reviewer.

    ``data_paths`` switches the substance of the check: code review criteria
    (imports, error handling, TODO) say nothing about whether a table's rows are
    real. When a deliverable holds data, the reviewer is told to verify that its
    identifiers are traceable and not template-generated.

    ``provenance_summary`` carries the machine-audited count of untraced ids —
    hard evidence the reviewer can act on instead of eyeballing the diff.
    """
    from agent.delivery import is_data_deliverable

    listing = ", ".join(changed[:8]) or "the edited files"
    evidence = verification_detail or "not reported"
    if provenance_summary:
        evidence += f"\nProvenance audit (machine-checked): {provenance_summary}"
    data_paths = [
        p for p in (data_paths if data_paths is not None else changed)
        if is_data_deliverable(p)
    ]
    data_listing = ", ".join(data_paths[:6])
    if locale == "zh":
        system = (
            "你是独立的交付前复核者。只做静态审查，不改代码、不调用工具。"
            "你的唯一产出是最后一行判定。"
        )
        ask = (
            "复核以下改动是否可交付。重点看：明显的逻辑错误、失效的引用或导入、"
            "遗留的 TODO/FIXME、新代码路径缺少错误处理、以及声称的验证是否真的覆盖了改动。\n\n"
            "判断依据就是下面给出的改动内容本身。只要内容足够看出改动，就据实判定；"
            "不要仅因为验证命令覆盖范围不明确、或你没看到完整仓库就判 FAIL——"
            "只有发现具体问题时才 FAIL。\n\n"
            f"改动文件：{listing}\n验证结果：{evidence}\n\n{context_body}\n\n"
        )
        if data_paths:
            ask += (
                f"**这批交付包含数据产物（{data_listing}），必须额外核对：**\n"
                "- 每一行的链接 / 编号 / 标识符，是否能在这里给出的内容中找到出处？"
                "找不到出处、或形如按模板拼接、自增、被截断的，就是编造，必须 FAIL 并点名。\n"
                "- 是否有占位符、示例值、重复行，或行数/字段数与声称的不符？\n"
                "- 如果声称的验证只是跑项目测试（verify_project），它不检查数据内容，"
                "不能算作这批数据被验证过。\n\n"
            )
        if provenance_summary:
            ask += (
                "**来源核对已经给出了机器统计结果**（见上方 Provenance audit）："
                "未溯源标识符数 ≥2 时应判 FAIL，并在 FAIL 原因里点名这些标识符。\n\n"
            )
        ask += (
            "请先用两三句话说明判断依据，然后以单独一行结束，且必须是下面两种之一：\n"
            "VERDICT: PASS\n"
            "VERDICT: FAIL — <一句话原因和具体问题>"
        )
    else:
        system = (
            "You are an independent pre-delivery reviewer. "
            "Static review only — do not modify code and do not call tools. "
            "Your single deliverable is the final verdict line."
        )
        ask = (
            "Review whether these changes are safe to deliver. Look for: obvious "
            "logic errors, broken references or imports, leftover TODO/FIXME, "
            "missing error handling on new code paths, and whether the claimed "
            "verification really exercises the change.\n\n"
            "Judge from the change content given below. If that content is enough to "
            "see the change, decide on its merits; do not return FAIL merely because "
            "the verification command's coverage is unclear or you cannot see the "
            "whole repository. FAIL only for a concrete problem you can name.\n\n"
            f"Changed files: {listing}\nVerification: {evidence}\n\n{context_body}\n\n"
        )
        if data_paths:
            ask += (
                f"**This delivery contains data files ({data_listing}) — you must "
                "additionally check:**\n"
                "- Can every link / id / identifier in the rows be traced to something "
                "in the content shown here? Anything untraceable, template-generated, "
                "auto-incremented or truncated is fabricated — FAIL and name it.\n"
                "- Placeholders, sample values, duplicated rows, or a row/column count "
                "that contradicts the claim?\n"
                "- If the only verification was running the project's tests "
                "(verify_project), that does not check data content and does not count "
                "as verifying this data.\n\n"
            )
        if provenance_summary:
            ask += (
                "**The provenance audit already machine-counted untraceable ids** "
                "(see Provenance audit above): treat a count ≥ 2 as FAIL and name "
                "those identifiers in the reason.\n\n"
            )
        ask += (
            "Explain your reasoning in two or three sentences, then end with a "
            "single final line that must be exactly one of:\n"
            "VERDICT: PASS\n"
            "VERDICT: FAIL — <one-sentence reason and the concrete problem>"
        )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": ask},
    ]


def run_delivery_review(
    *,
    llm: Any,
    changed: list[str],
    workspace: Path | None,
    verification_detail: str = "",
    locale: str = "en",
    timeout_s: float = 60.0,
    max_chars: int = REVIEW_CONTEXT_MAX_CHARS,
    provenance_summary: str = "",
) -> ReviewOutcome:
    """Run the review in one completion, bounded by ``timeout_s``.

    Never raises: any failure degrades to ``verdict="unknown"`` so delivery is
    not blocked by a broken reviewer.
    """
    started = time.monotonic()

    def _elapsed_ms() -> int:
        return int((time.monotonic() - started) * 1000)

    context = collect_review_context_ex(changed, workspace, max_chars=max_chars)
    if not context.has_content:
        # Nothing to inspect: a FAIL here would be a bogus verdict that only sends
        # the agent into a repair loop it cannot satisfy. Degrade to a skip.
        return ReviewOutcome(
            verdict="unknown",
            elapsed_ms=_elapsed_ms(),
            note="no reviewable content",
            reviewed_files=list(changed),
        )
    context_body = context.body
    messages = build_review_messages(
        context_body,
        changed=changed,
        verification_detail=verification_detail,
        locale=locale,
        provenance_summary=provenance_summary,
    )

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = pool.submit(lambda: llm.complete(messages, None, prepared=True))
        try:
            response = future.result(timeout=timeout_s)
        except _FutureTimeout:
            return ReviewOutcome(
                verdict="unknown",
                elapsed_ms=_elapsed_ms(),
                note=f"timeout after {timeout_s:.0f}s",
                reviewed_files=list(changed),
            )
        except Exception as exc:  # noqa: BLE001 - reviewer must never break delivery
            return ReviewOutcome(
                verdict="unknown",
                elapsed_ms=_elapsed_ms(),
                note=f"error: {exc}",
                reviewed_files=list(changed),
            )
    finally:
        # The worker cannot be cancelled; let it drain in the background.
        pool.shutdown(wait=False)

    text = str((response or {}).get("content") or "")
    verdict = parse_review_verdict(text)
    reason = review_reason(text) if verdict == "fail" else ""
    return ReviewOutcome(
        verdict=verdict,
        reason=reason,
        text=text,
        elapsed_ms=_elapsed_ms(),
        reviewed_files=list(changed),
    )
