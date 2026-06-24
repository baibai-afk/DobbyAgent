from __future__ import annotations

import time
from typing import Any


def search_web(
    query: str,
    *,
    max_results: int,
    backends: str,
    timeout: int,
    retries: int,
    region: str,
) -> list[dict[str, Any]]:
    backend_list = [part.strip() for part in backends.split(",") if part.strip()]
    if not backend_list:
        backend_list = ["bing", "google", "duckduckgo"]

    errors: list[str] = []

    for attempt in range(retries + 1):
        for backend in backend_list:
            try:
                results = _search_with_backend(
                    query,
                    backend=backend,
                    max_results=max_results,
                    timeout=timeout,
                    region=region,
                )
                if results:
                    return results
                errors.append(f"{backend}: no results")
            except ImportError as exc:
                raise RuntimeError(
                    'Web search dependency missing. Run: pip install -e ".[web]"'
                ) from exc
            except Exception as exc:
                errors.append(f"{backend}: {exc}")
        if attempt < retries:
            time.sleep(1.0 + attempt)

    detail = "; ".join(errors[-4:]) if errors else "unknown error"
    raise RuntimeError(f"All search backends failed ({detail})")


def _search_with_backend(
    query: str,
    *,
    backend: str,
    max_results: int,
    timeout: int,
    region: str,
) -> list[dict[str, Any]]:
    try:
        from ddgs import DDGS

        return DDGS(timeout=timeout).text(
            query,
            max_results=max_results,
            backend=backend,
            region=region,
        )
    except ImportError:
        return _legacy_duckduckgo_search(
            query,
            max_results=max_results,
            timeout=timeout,
            backend=backend,
        )


def _legacy_duckduckgo_search(
    query: str,
    *,
    max_results: int,
    timeout: int,
    backend: str,
) -> list[dict[str, Any]]:
    from duckduckgo_search import DDGS

    with DDGS(timeout=timeout) as ddgs:
        return list(ddgs.text(query, max_results=max_results, backend=backend))
