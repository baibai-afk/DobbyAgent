from __future__ import annotations

import logging
from collections.abc import Callable

from agent.config import get_settings
from agent.memory_system.vector.base import VectorStore
from agent.memory_system.vector.sqlite_store import SqliteVectorStore

logger = logging.getLogger(__name__)

_BACKEND_FACTORIES: dict[str, Callable[[], VectorStore]] = {
    "sqlite": SqliteVectorStore,
}

_store_cache: VectorStore | None = None


def register_backend(name: str, factory: Callable[[], VectorStore]) -> None:
    _BACKEND_FACTORIES[name.lower()] = factory


def _try_register_optional_backends() -> None:
    try:
        from agent.memory_system.vector.chroma_store import ChromaVectorStore

        register_backend("chroma", ChromaVectorStore)
    except ImportError:
        pass
    try:
        from agent.memory_system.vector.qdrant_store import QdrantVectorStore

        register_backend("qdrant", QdrantVectorStore)
    except ImportError:
        pass
    try:
        from agent.memory_system.vector.lancedb_store import LanceDBVectorStore

        register_backend("lancedb", LanceDBVectorStore)
    except ImportError:
        pass


def get_vector_store(*, force_refresh: bool = False) -> VectorStore:
    global _store_cache
    if _store_cache is not None and not force_refresh:
        return _store_cache

    _try_register_optional_backends()
    settings = get_settings()
    backend = (settings.memory_vector_backend or "sqlite").lower().strip()
    factory = _BACKEND_FACTORIES.get(backend)
    if factory is None:
        logger.warning("Unknown memory vector backend %r; falling back to sqlite", backend)
        factory = _BACKEND_FACTORIES["sqlite"]

    try:
        store = factory()
    except Exception as exc:  # noqa: BLE001 - logged
        logger.warning("Failed to init vector backend %r: %s; falling back to sqlite", backend, exc)
        store = SqliteVectorStore()

    _store_cache = store
    return store


def reset_vector_store_cache() -> None:
    global _store_cache
    _store_cache = None
