from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from agent.config import get_settings
from agent.prompts.profiles import prompts_root

logger = logging.getLogger(__name__)

ProfileChangedCallback = Callable[[str], None]


def _profile_name_from_path(path: Path, root: Path) -> str | None:
    try:
        rel = path.resolve().relative_to(root.resolve())
    except ValueError:
        return None
    parts = rel.parts
    if not parts:
        return None
    if parts[-1] in {"profile.json", "system.md"}:
        return parts[0] if len(parts) >= 2 else None
    return None


def _debounced_notify(
    pending: dict[str, float],
    lock: threading.Lock,
    debounce_sec: float,
    callback: ProfileChangedCallback,
) -> None:
    while True:
        time.sleep(debounce_sec)
        with lock:
            if not pending:
                continue
            names = list(pending.keys())
            pending.clear()
        for name in names:
            try:
                callback(name)
            except Exception as exc:  # noqa: BLE001 - logged
                logger.warning("Profile reload callback failed for %s: %s", name, exc)


def run_watcher(
    callback: ProfileChangedCallback,
    *,
    stop_event: threading.Event | None = None,
) -> None:
    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError as exc:
        raise RuntimeError(
            'watchdog is required for prompt watch. Install with: pip install -e ".[kb]"'
        ) from exc

    settings = get_settings()
    root = prompts_root()
    root.mkdir(parents=True, exist_ok=True)
    debounce_sec = max(settings.prompt_watch_debounce_sec, 1)
    pending: dict[str, float] = {}
    lock = threading.Lock()

    class Handler(FileSystemEventHandler):
        def on_any_event(self, event) -> None:
            if event.is_directory:
                return
            name = _profile_name_from_path(Path(event.src_path), root)
            if not name:
                return
            with lock:
                pending[name] = time.time()

    observer = Observer()
    observer.schedule(Handler(), str(root), recursive=True)
    logger.info("Prompt profile watcher started on %s", root)

    debounce_thread = threading.Thread(
        target=_debounced_notify,
        args=(pending, lock, debounce_sec, callback),
        daemon=True,
    )
    debounce_thread.start()
    observer.start()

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
        logger.info("Prompt profile watcher stopped")


def start_background_watcher(
    callback: ProfileChangedCallback,
) -> tuple[threading.Thread, threading.Event]:
    stop_event = threading.Event()
    thread = threading.Thread(
        target=run_watcher,
        args=(callback,),
        kwargs={"stop_event": stop_event},
        daemon=True,
        name="prompt-profile-watcher",
    )
    thread.start()
    return thread, stop_event
