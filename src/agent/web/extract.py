from __future__ import annotations

import re
from typing import Any

from agent.web.http_client import fetch_url


def extract_page_content(url: str, *, timeout: float = 30.0) -> tuple[str, str]:
    errors: list[str] = []

    try:
        title, body = _extract_with_ddgs(url, timeout=timeout)
        if body.strip():
            return title, body
        errors.append("ddgs: empty content")
    except ImportError:
        errors.append("ddgs not installed")
    except Exception as exc:  # noqa: BLE001 - intentional fallback
        errors.append(f"ddgs: {exc}")

    try:
        title, body = _extract_with_trafilatura(url, timeout=timeout)
        if body.strip():
            return title, body
        errors.append("trafilatura: empty content")
    except ImportError:
        errors.append("trafilatura not installed")
    except Exception as exc:  # noqa: BLE001 - intentional fallback
        errors.append(f"trafilatura: {exc}")

    try:
        title, body = _extract_with_httpx(url, timeout=timeout)
        if body.strip():
            return title, body
        errors.append("httpx: empty content")
    except Exception as exc:  # noqa: BLE001 - intentional fallback
        errors.append(f"httpx: {exc}")

    detail = "; ".join(errors)
    raise RuntimeError(f"Could not extract page content ({detail})")


def _extract_with_ddgs(url: str, *, timeout: float) -> tuple[str, str]:
    from ddgs import DDGS

    result: dict[str, Any] = DDGS(timeout=int(timeout)).extract(url, fmt="text_markdown")
    content = str(result.get("content", "")).strip()
    title_match = re.search(r"^#\s+(.+)$", content, flags=re.MULTILINE)
    title = title_match.group(1).strip() if title_match else ""
    return title, content


def _extract_with_trafilatura(url: str, *, timeout: float) -> tuple[str, str]:
    import trafilatura

    response = fetch_url(url, timeout=timeout)
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}")
    html = response.text
    extracted = trafilatura.extract(html, url=url, include_comments=False)
    if not extracted:
        return "", ""
    metadata = trafilatura.extract_metadata(html)
    title = getattr(metadata, "title", None) or ""
    return title, extracted


def _extract_with_httpx(url: str, *, timeout: float) -> tuple[str, str]:
    response = fetch_url(url, timeout=timeout)
    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}")
    html = response.text
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
    title = _strip_tags(title_match.group(1)) if title_match else ""
    body = _html_to_text(html)
    return title, body


def _html_to_text(html: str) -> str:
    html = re.sub(r"<script[^>]*>.*?</script>", " ", html, flags=re.IGNORECASE | re.DOTALL)
    html = re.sub(r"<style[^>]*>.*?</style>", " ", html, flags=re.IGNORECASE | re.DOTALL)
    html = re.sub(r"<noscript[^>]*>.*?</noscript>", " ", html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _strip_tags(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value).strip()
