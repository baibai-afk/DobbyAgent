from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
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
        backend_list = ["duckduckgo", "bing", "google"]

    errors: list[str] = []
    overall_timeout = max(4.0, float(timeout))

    for attempt in range(retries + 1):
        results, attempt_errors = _search_parallel(
            query,
            backends=backend_list,
            max_results=max_results,
            timeout=overall_timeout,
            region=region,
        )
        errors.extend(attempt_errors)
        if results:
            return results
        if attempt < retries:
            time.sleep(0.4 + attempt * 0.4)

    detail = "; ".join(errors[-4:]) if errors else "unknown error"
    raise RuntimeError(f"All search backends failed ({detail})")


def _search_parallel(
    query: str,
    *,
    backends: list[str],
    max_results: int,
    timeout: float,
    region: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not backends:
        return [], []

    if len(backends) == 1:
        backend = backends[0]
        try:
            results = _search_with_backend(
                query,
                backend=backend,
                max_results=max_results,
                timeout=_per_backend_timeout(timeout),
                region=region,
            )
            if results:
                return results, []
            return [], [f"{backend}: no results"]
        except ImportError as exc:
            raise RuntimeError(
                'Web search dependency missing. Run: pip install -e ".[web]"'
            ) from exc
        except Exception as exc:  # noqa: BLE001 - surfaced to caller
            return [], [f"{backend}: {exc}"]

    errors: list[str] = []
    deadline = time.monotonic() + timeout
    per_backend_timeout = _per_backend_timeout(timeout)
    workers = min(len(backends), 3)
    executor = ThreadPoolExecutor(max_workers=workers)
    future_to_backend = {
        executor.submit(
            _search_with_backend,
            query,
            backend=backend,
            max_results=max_results,
            timeout=per_backend_timeout,
            region=region,
        ): backend
        for backend in backends
    }

    try:
        while future_to_backend:
            remaining = max(0.1, deadline - time.monotonic())
            if remaining <= 0:
                break
            try:
                for future in as_completed(future_to_backend, timeout=remaining):
                    backend = future_to_backend.pop(future, "unknown")
                    try:
                        results = future.result()
                        if results:
                            return results, errors
                        errors.append(f"{backend}: no results")
                    except Exception as exc:  # noqa: BLE001 - intentional fallback
                        errors.append(f"{backend}: {exc}")
                    break
            except TimeoutError:
                break
        return [], errors
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _per_backend_timeout(overall_timeout: float) -> int:
    # Each backend gets a short budget; parallel race finishes within overall_timeout.
    return max(4, min(10, int(overall_timeout)))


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
            region=region,
        )


def _legacy_duckduckgo_search(
    query: str,
    *,
    max_results: int,
    timeout: int,
    backend: str,
    region: str,
) -> list[dict[str, Any]]:
    from duckduckgo_search import DDGS

    with DDGS(timeout=timeout) as ddgs:
        return list(ddgs.text(query, max_results=max_results, backend=backend, region=region))
