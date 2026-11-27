from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from agent.config import get_settings
from agent.rag.index import index_file, sync_index

logger = logging.getLogger(__name__)


def _watch_paths() -> list[Path]:
    settings = get_settings()
    root = settings.resolve_workspace()
    paths = [root / ".agent" / "kb"]
    extra = settings.kb_watch_paths.strip()
    if extra:
        for part in extra.split(","):
            part = part.strip()
            if part:
                paths.append((root / part).resolve())
    return paths


def _debounced_index(
    pending: dict[str, float],
    lock: threading.Lock,
    debounce_sec: float,
) -> None:
    while True:
        time.sleep(debounce_sec)
        with lock:
            if not pending:
                continue
            paths = list(pending.keys())
            pending.clear()
        for rel in paths:
            try:
                index_file(rel)
                logger.info("Indexed %s", rel)
            except Exception as exc:  # noqa: BLE001 - logged
                logger.warning("Failed to index %s: %s", rel, exc)


def run_watcher(*, stop_event: threading.Event | None = None) -> None:
    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError as exc:
        raise RuntimeError(
            "watchdog is required for kb watch. Install with: pip install -e \".[kb]\""
        ) from exc

    settings = get_settings()
    root = settings.resolve_workspace().resolve()
    debounce_sec = max(settings.kb_watch_debounce_sec, 1)
    pending: dict[str, float] = {}
    lock = threading.Lock()

    class Handler(FileSystemEventHandler):
        def on_any_event(self, event) -> None:
            if event.is_directory:
                return
            src = Path(event.src_path).resolve()
            try:
                rel = str(src.relative_to(root))
            except ValueError:
                return
            if not rel.replace("\\", "/").startswith(".agent/kb/"):
                watch_extra = settings.kb_watch_paths.strip()
                if watch_extra:
                    allowed = False
                    for part in watch_extra.split(","):
                        part = part.strip().replace("\\", "/")
                        if rel.replace("\\", "/").startswith(part):
                            allowed = True
                            break
                    if not allowed:
                        return
                else:
                    return
            with lock:
                pending[rel] = time.time()

    observer = Observer()
    for path in _watch_paths():
        if path.exists():
            observer.schedule(Handler(), str(path), recursive=True)
            logger.info("Watching %s", path)

    debounce_thread = threading.Thread(
        target=_debounced_index,
        args=(pending, lock, debounce_sec),
        daemon=True,
    )
    debounce_thread.start()
    observer.start()
    logger.info("KB watcher started (debounce=%ss)", debounce_sec)

    try:
        if stop_event is None:
            while True:
                time.sleep(1)
        else:
            while not stop_event.is_set():
                time.sleep(0.5)
    finally:
        observer.stop()
        observer.join()
        sync_index()
        logger.info("KB watcher stopped")
