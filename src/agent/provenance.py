"""Trace delivered identifiers back to what the session actually observed.

The delivery gate could only answer "were the tests green?", which says nothing
about whether the *content* of a deliverable is real.  A task like "find 20 job
postings on <site>" can end with a CSV where the URLs were assembled from a
title template instead of copied from a scrape, and every existing check still
passes: the file was written, the project's tests are unrelated but green, and
nothing compares the deliverable against the data the session saw.

This module does that comparison.  It extracts externally-checkable identifiers
(URLs, platform ids) from files written this session and asks whether each one
appears anywhere in what the session observed: tool output, or another file this
session produced.  Anything that appears out of nowhere is reported so the final
answer can say so out loud instead of silently shipping it.

Deliberately conservative: it only reports when it has enough evidence to be
worth a user's attention, because a false "you made this up" is worse than
silence.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# Files a user actually reads and can be misled by.  JSON/YAML are excluded on
# purpose: they are usually the raw scrape/dump itself, i.e. the *evidence*, and
# auditing them against the evidence would flag every row that only exists there.
AUDITED_SUFFIXES = frozenset({".csv", ".tsv", ".md", ".txt"})
# Everything else written this session can serve as evidence for the above.
EVIDENCE_SUFFIXES = frozenset({".json", ".jsonl", ".yaml", ".yml", ".xml", ".log", ".html"})

# Files bigger than this are skipped: scanning them costs more than it is worth
# and they are rarely hand-curated deliverables.
MAX_FILE_BYTES = 2_000_000
# Cap the observation corpus so a long session cannot blow up memory.
MAX_SOURCE_CHARS = 4_000_000
# Below this many identifiers a file is too small to judge.
MIN_IDENTIFIERS = 5
# A single stray id is usually a normalisation difference, not fabrication.
MIN_MISSING_TO_REPORT = 2
MAX_SAMPLES = 3

# Field-level (soft-value) audit: rows of a table are compared against the
# evidence corpus even when they carry no id. Inferred fields ("Level: Expert")
# and summarised text can miss, so this only speaks up when a large sample is
# largely untraceable — a conservative "the table was not assembled from the data".
FIELD_MIN_SAMPLED = 20
FIELD_MISSING_RATIO = 0.35
FIELD_MAX_CELLS = 200

_URL_RE = re.compile(r"https?://[^\s\"'<>\)\]\},]+", re.IGNORECASE)
# Platform ids look like upwork's "~012345678901234567890/" and, more loosely,
# any 15+ digit run (job ids, listing ids, product ids).
_TILDE_ID_RE = re.compile(r"~(\d{15,25})")
_LONG_DIGITS_RE = re.compile(r"(?<!\d)(\d{15,25})(?!\d)")
_QUERY_RE = re.compile(r"\?.*$")


@dataclass
class AuditReport:
    """What the audit found, in terms a user can act on."""

    checked_files: list[str] = field(default_factory=list)
    total: int = 0
    traced: int = 0
    missing_samples: list[str] = field(default_factory=list)
    # Field-level audit: informative cell values in tabular deliverables.
    field_total: int = 0
    field_missing: int = 0
    field_samples: list[str] = field(default_factory=list)

    @property
    def missing(self) -> int:
        return max(0, self.total - self.traced)

    @property
    def worth_reporting(self) -> bool:
        return self.missing >= MIN_MISSING_TO_REPORT and bool(self.missing_samples)

    @property
    def field_worth_reporting(self) -> bool:
        if self.field_total < FIELD_MIN_SAMPLED or not self.field_samples:
            return False
        return self.field_missing / self.field_total >= FIELD_MISSING_RATIO


def _normalize_url(url: str) -> str:
    """Compare URLs by identity, not by tracking parameters."""
    return _QUERY_RE.sub("", url).rstrip("/")


def identifiers_in(text: str) -> set[str]:
    """Extract externally-checkable identifiers from free text."""
    found: set[str] = set()
    for raw in _URL_RE.findall(text):
        normalized = _normalize_url(raw)
        if not normalized:
            continue
        tilde = _TILDE_ID_RE.search(normalized)
        # Prefer the platform id: the same listing may appear under several URL
        # shapes (search results, feed, deep link) while sharing one id.
        found.add(f"id:{tilde.group(1)}" if tilde else f"url:{normalized}")
    for digits in _LONG_DIGITS_RE.findall(text):
        found.add(f"id:{digits}")
    return found


def _read_text(path: Path, workspace: Path | None, suffixes: frozenset[str]) -> str:
    target = path if path.is_absolute() else (workspace or Path.cwd()) / path
    try:
        if not target.is_file() or target.stat().st_size > MAX_FILE_BYTES:
            return ""
        if target.suffix.lower() not in suffixes:
            return ""
        return target.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def _observed_text(mem: Any) -> str:
    """Everything this session actually saw: tool output plus produced files.

    User messages count as evidence too — data the user supplied is a legitimate
    source, and flagging values the user dictated would be a false alarm.
    """
    chunks: list[str] = []
    size = 0
    for event in getattr(mem, "events", []) or []:
        if getattr(event, "type", "") not in {"tool_result", "tool_output"}:
            continue
        content = getattr(event, "content", "") or ""
        if not content:
            continue
        chunks.append(content)
        size += len(content)
        if size >= MAX_SOURCE_CHARS:
            break
    for message in getattr(mem, "messages", []) or []:
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = str(message.get("content") or "")
        if not content:
            continue
        chunks.append(content)
        size += len(content)
        if size >= MAX_SOURCE_CHARS:
            break
    return "\n".join(chunks)


def _tabular_cells(body: str, suffix: str) -> list[str]:
    """Informative cell values from a csv/tsv deliverable, header row skipped.

    URLs and bare numbers are skipped: URLs are covered by the identifier
    audit, and counters/indices are never evidence of fabrication.
    """
    import csv
    import io

    delimiter = "\t" if suffix == ".tsv" else ","
    try:
        rows = list(csv.reader(io.StringIO(body), delimiter=delimiter))
    except Exception:  # noqa: BLE001 - malformed table: nothing to audit
        return []
    cells: list[str] = []
    for row in rows[1:]:
        for value in row:
            v = value.strip()
            if len(v) < 5 or v.lower().startswith("http"):
                continue
            if v.replace(".", "").replace(",", "").replace("%", "").isdigit():
                continue
            cells.append(v)
    return cells


def audit_deliverables(
    mem: Any,
    workspace: Path | None = None,
    *,
    exclude: Iterable[str] = (),
) -> AuditReport:
    """Check that ids in this session's written files have a visible source.

    ``exclude`` holds paths that must not be used as evidence for themselves.
    """
    written = [p for p in (getattr(mem, "files_changed", set()) or set()) if p]
    if not written:
        return AuditReport()

    excluded = {str(item).replace("\\", "/").lstrip("./") for item in exclude}
    targets: list[tuple[str, str]] = []
    evidence: list[str] = []
    for path in written:
        key = str(path).replace("\\", "/").lstrip("./")
        if key in excluded:
            continue
        target_body = _read_text(Path(path), workspace, AUDITED_SUFFIXES)
        if target_body:
            targets.append((key, target_body))
            continue
        # Raw dumps are the source of truth, never the thing being checked.
        source_body = _read_text(Path(path), workspace, EVIDENCE_SUFFIXES)
        if source_body:
            evidence.append(source_body)
    if not targets:
        return AuditReport()

    report = AuditReport(checked_files=[key for key, _ in targets])
    observed_corpus = _observed_text(mem)
    for body in evidence:
        observed_corpus += "\n" + body
    observed = identifiers_in(observed_corpus)
    observed_fold = observed_corpus.casefold()

    # Identifier pass: only meaningful when the corpus actually holds ids; a
    # writing task with no retrieved data would flag every cited link.
    if len(observed) >= MIN_IDENTIFIERS:
        for _, body in targets:
            ids = identifiers_in(body)
            if len(ids) < MIN_IDENTIFIERS:
                continue
            report.total += len(ids)
            for item in ids:
                if item in observed:
                    report.traced += 1
                elif len(report.missing_samples) < MAX_SAMPLES:
                    report.missing_samples.append(item.split(":", 1)[-1])

    # Field-level pass for tabular deliverables; has its own sample thresholds.
    for key, body in targets:
        suffix = "." + key.rsplit(".", 1)[-1].lower() if "." in key else ""
        if suffix not in {".csv", ".tsv"}:
            continue
        cells = _tabular_cells(body, suffix)[:FIELD_MAX_CELLS]
        if len(cells) < FIELD_MIN_SAMPLED:
            continue
        missing_cells = [c for c in cells if c.casefold() not in observed_fold]
        report.field_total += len(cells)
        report.field_missing += len(missing_cells)
        for cell in missing_cells:
            if len(report.field_samples) < MAX_SAMPLES and cell not in report.field_samples:
                # Flatten newlines: samples are quoted verbatim into the caveat
                # block, so a cell must not be able to forge caveat lines.
                report.field_samples.append(cell[:80].replace("\r", " ").replace("\n", " "))
    return report


def format_audit_caveat(report: AuditReport) -> str:
    """System-generated warning block; prepended so the model cannot drop it."""
    if not report.worth_reporting and not report.field_worth_reporting:
        return ""
    files = ", ".join(report.checked_files[:4]) or "the deliverable"
    lines: list[str] = []
    if report.worth_reporting:
        samples = "、".join(report.missing_samples)
        lines.append(
            f"> ⚠️ 来源核对未通过：{files} 中的 {report.total} 个标识符里，"
            f"有 {report.missing} 个在本次会话的工具输出和已产出文件里找不到出处"
            f"（例如 {samples}）。"
        )
    if report.field_worth_reporting:
        samples = "、".join(report.field_samples)
        lines.append(
            f"> 字段级核对：表格抽样的 {report.field_total} 个单元格值里，"
            f"{report.field_missing} 个（{report.field_missing / report.field_total:.0%}）"
            f"在会话见过的数据里找不到，例如 {samples}。"
        )
    lines.append(
        "> 这些条目可能是推测或拼接出来的，请勿直接采信；"
        "需要的话我可以逐个回到来源重新核对。"
    )
    return "\n".join(lines)


def build_delivery_audit_caveat(mem: Any, workspace: Path | None = None) -> str:
    """Convenience wrapper for the final-answer path: never raises."""
    try:
        return format_audit_caveat(audit_deliverables(mem, workspace))
    except Exception:  # noqa: BLE001 - an audit failure must not block delivery
        logger.debug("deliverable provenance audit failed", exc_info=True)
        return ""


def build_provenance_nudge(report: AuditReport, locale: str = "en") -> str:
    """Instruction injected as an internal turn when the audit blocks delivery.

    Kept separate from :func:`format_audit_caveat` on purpose: the caveat tells the
    *user* what is untrustworthy, this tells the *model* what to do about it.
    """
    files = ", ".join(report.checked_files[:4]) or "the deliverable"
    samples = ", ".join(report.missing_samples)
    if locale == "zh":
        return (
            f"来源核对未通过：{files} 中 {report.total} 个标识符里有 {report.missing} 个"
            f"在本会话的工具输出和已产出文件里找不到出处（例如 {samples}）。\n\n"
            "不要直接交付。请按下面的顺序处理：\n"
            "1. 逐个回到来源核对：这些链接/编号是从哪一条工具输出或哪个中间数据文件来的？"
            "把它们复制出来对照，不要凭标题或规则重新拼一个。\n"
            "2. 能查到真实值的，改正产物文件后重新生成。\n"
            "3. 确实查不到的，把这些行删掉或明确标注「来源未确认」，"
            "并在交付说明里写清哪几行没核实过、为什么。\n"
            "4. 如果核对后确认这些标识符都有出处（例如来自本会话之外的既有文件），"
            "请说明出处在哪里，然后调用 finish_task。\n\n"
            "不要只重新跑一次测试就交——项目测试不检查数据内容。"
        )
    return (
        f"Provenance check failed: {report.missing} of {report.total} identifiers in "
        f"{files} cannot be traced to any tool output or produced file in this session "
        f"(for example {samples}).\n\n"
        "Do not deliver this as-is. In order:\n"
        "1. Trace each one back: which tool output or intermediate data file did this "
        "link/id come from? Copy it from there; never rebuild it from a title or a rule.\n"
        "2. Where a real value exists, correct the file and regenerate it.\n"
        "3. Where it cannot be found, drop those rows or mark them 'unverified', and "
        "state in your summary which rows you could not confirm and why.\n"
        "4. If the ids do come from outside this session (an existing file, say), state "
        "that source explicitly and then call finish_task.\n\n"
        "Do not just re-run the tests — project tests do not check data content."
    )
