from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ParseResult:
    text: str
    format: str
    pages: int | None = None
    truncated: bool = False
    warnings: list[str] = field(default_factory=list)


def parse_document(path: Path, *, max_chars: int = 12000) -> ParseResult:
    path = path.resolve()
    suffix = path.suffix.lower()
    warnings: list[str] = []

    if suffix == ".pdf":
        text, pages = _parse_pdf(path, warnings)
        fmt = "pdf"
    elif suffix == ".docx":
        text, pages = _parse_docx(path, warnings)
        fmt = "docx"
    elif suffix in {".xlsx", ".xls"}:
        text, pages = _parse_xlsx(path, warnings)
        fmt = "xlsx"
    elif suffix in {".html", ".htm"}:
        text, pages = _parse_html(path, warnings)
        fmt = "html"
    elif suffix in {".md", ".txt", ".csv"}:
        text = path.read_text(encoding="utf-8", errors="replace")
        pages = None
        fmt = suffix.lstrip(".")
    else:
        raise ValueError(f"Unsupported document format: {suffix}")

    truncated = len(text) > max_chars
    if truncated:
        text = text[: max_chars - 40].rstrip() + "\n...(truncated, use RAG index for full text)"
    return ParseResult(text=text, format=fmt, pages=pages, truncated=truncated, warnings=warnings)


def is_document_path(path: Path) -> bool:
    return path.suffix.lower() in {".pdf", ".docx", ".xlsx", ".xls", ".html", ".htm"}


def _parse_pdf(path: Path, warnings: list[str]) -> tuple[str, int | None]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("Install docs extra: pip install -e '.[docs]'") from exc
    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        parts.append(page.extract_text() or "")
    return "\n\n".join(parts).strip(), len(reader.pages)


def _parse_docx(path: Path, warnings: list[str]) -> tuple[str, int | None]:
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("Install docs extra: pip install -e '.[docs]'") from exc
    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip()), None


def _parse_xlsx(path: Path, warnings: list[str]) -> tuple[str, int | None]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("Install docs extra: pip install -e '.[docs]'") from exc
    wb = load_workbook(str(path), read_only=True, data_only=True)
    sheet = wb.active
    rows: list[str] = []
    for row in sheet.iter_rows(max_row=500, values_only=True):
        cells = [str(c) if c is not None else "" for c in row]
        if any(cells):
            rows.append("\t".join(cells))
    wb.close()
    return "\n".join(rows), None


def _parse_html(path: Path, warnings: list[str]) -> tuple[str, int | None]:
    try:
        import trafilatura
    except ImportError:
        warnings.append("trafilatura not installed; returning raw HTML text")
        return path.read_text(encoding="utf-8", errors="replace"), None
    downloaded = path.read_text(encoding="utf-8", errors="replace")
    text = trafilatura.extract(downloaded) or downloaded
    return text, None
