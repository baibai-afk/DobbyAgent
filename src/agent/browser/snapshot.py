from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_SNAPSHOT_SCRIPT = """
(maxItems) => {
  const items = [];
  const seen = new Set();
  const pickSelector = (el) => {
    if (el.id) return `#${CSS.escape(el.id)}`;
    const name = el.getAttribute("name");
    if (name) return `${el.tagName.toLowerCase()}[name="${name.replace(/"/g, '\\\\"')}"]`;
    const testId = el.getAttribute("data-testid");
    if (testId) return `[data-testid="${testId.replace(/"/g, '\\\\"')}"]`;
    const ariaLabel = el.getAttribute("aria-label");
    if (ariaLabel) {
      return `${el.tagName.toLowerCase()}[aria-label="${ariaLabel.replace(/"/g, '\\\\"')}"]`;
    }
    const placeholder = el.getAttribute("placeholder");
    if (placeholder && (el.tagName === "INPUT" || el.tagName === "TEXTAREA")) {
      return `${el.tagName.toLowerCase()}[placeholder="${placeholder.replace(/"/g, '\\\\"')}"]`;
    }
    const role = el.getAttribute("role");
    if (role) {
      const nodes = Array.from(document.querySelectorAll(`[role="${role}"]`));
      const idx = nodes.indexOf(el);
      if (idx >= 0) return `[role="${role}"]:nth-match(${idx + 1})`;
    }
    return "";
  };
  const push = (role, el) => {
    if (items.length >= maxItems) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const selector = pickSelector(el);
    const explicitRole = el.getAttribute("role") || role;
    const text = (
      el.innerText ||
      el.value ||
      el.getAttribute("aria-label") ||
      el.getAttribute("placeholder") ||
      el.getAttribute("title") ||
      ""
    ).trim().replace(/\\s+/g, " ").slice(0, 100);
    const href = el.href || el.getAttribute("href") || "";
    const key = `${explicitRole}|${selector}|${text}|${href}`;
    if (seen.has(key)) return;
    seen.add(key);
    items.push({
      role: explicitRole,
      text,
      selector,
      href,
      tag: el.tagName.toLowerCase(),
    });
  };
  document.querySelectorAll("a[href]").forEach((el) => push("link", el));
  document.querySelectorAll("button, [role='button'], input[type='submit'], input[type='button']").forEach((el) => push("button", el));
  document.querySelectorAll("input, textarea, select").forEach((el) => {
    const type = (el.getAttribute("type") || "text").toLowerCase();
    if (type === "hidden") return;
    push(type === "submit" || type === "button" ? "button" : "input", el);
  });
  document.querySelectorAll("[role='menuitem'], [role='tab'], [role='checkbox'], [role='radio']").forEach((el) => {
    push(el.getAttribute("role") || "item", el);
  });
  return items;
}
"""


def _try_aria_snapshot(page: Any) -> str | None:
    try:
        locator = page.locator("body")
        if hasattr(locator, "aria_snapshot"):
            snapshot = locator.aria_snapshot()
            if isinstance(snapshot, str) and snapshot.strip():
                return snapshot.strip()
    except Exception:
        logger.debug("aria snapshot unavailable; falling back to DOM scan", exc_info=True)
        return None
    return None


def collect_interactive_elements(page: Any, *, max_items: int = 40) -> list[dict[str, str]]:
    raw = page.evaluate(_SNAPSHOT_SCRIPT, max_items)
    if not isinstance(raw, list):
        return []
    cleaned: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        cleaned.append({
            "role": str(item.get("role") or ""),
            "text": str(item.get("text") or ""),
            "selector": str(item.get("selector") or ""),
            "href": str(item.get("href") or ""),
            "tag": str(item.get("tag") or ""),
        })
    return cleaned


def format_interactive_snapshot(
    *,
    url: str,
    title: str,
    elements: list[dict[str, str]],
    max_lines: int = 40,
    aria_tree: str | None = None,
) -> str:
    lines = [f"URL: {url}", f"Title: {title}", ""]
    if aria_tree:
        lines.extend(["Accessibility tree:", aria_tree, ""])
    lines.append("Interactive elements (use ref selector for browser_click/browser_type):")
    if not elements:
        lines.append("(none visible)")
        return "\n".join(lines)
    for index, item in enumerate(elements[:max_lines], start=1):
        role = item.get("role") or "item"
        text = item.get("text") or "(no label)"
        selector = item.get("selector") or "(no stable selector — use browser_screenshot + analyze_image)"
        href = item.get("href") or ""
        suffix = f" href={href}" if href else ""
        lines.append(f"[{index}] {role} {text!r} → {selector}{suffix}")
    if len(elements) > max_lines:
        lines.append(f"... ({len(elements) - max_lines} more)")
    return "\n".join(lines)


def build_page_snapshot(page: Any, *, max_items: int = 40, max_lines: int = 40) -> str:
    url = page.url
    title = page.title()
    aria_tree = _try_aria_snapshot(page)
    if aria_tree and len(aria_tree) > 6000:
        aria_tree = aria_tree[:5980] + "\n...(truncated)"
    elements = collect_interactive_elements(page, max_items=max_items)
    return format_interactive_snapshot(
        url=url,
        title=title,
        elements=elements,
        max_lines=max_lines,
        aria_tree=aria_tree,
    )
