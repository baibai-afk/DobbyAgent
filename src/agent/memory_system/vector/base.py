from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class VectorStore(Protocol):
    name: str

    def search(
        self,
        query: str,
        *,
        top_k: int = 8,
        collection: str | None = None,
        include_content: bool = False,
    ) -> list[dict[str, Any]]: ...

    def stats(self) -> dict[str, int]: ...

    def export_snapshot(self, dest_dir: Path) -> list[str]: ...

    def import_snapshot(self, src_dir: Path, *, merge: bool = True) -> dict[str, int]: ...
