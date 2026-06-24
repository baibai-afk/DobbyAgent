from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from agent.config import get_settings
from agent.kb.store import remove_kb_document, upload_to_collection
from agent.rag.index import delete_indexed_document, list_collections, list_documents, semantic_search, sync_index

security = HTTPBearer(auto_error=False)


def _require_api_key(credentials: HTTPAuthorizationCredentials | None = Depends(security)) -> None:
    settings = get_settings()
    expected = settings.kb_api_key
    if not expected:
        raise HTTPException(status_code=503, detail="KB_API_KEY is not configured")
    if credentials is None or credentials.credentials != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


class SearchRequest(BaseModel):
    query: str
    collection: str | None = None
    top_k: int = Field(default=8, ge=1, le=50)


class SyncRequest(BaseModel):
    collections: list[str] | None = None


def create_app() -> FastAPI:
    app = FastAPI(title="Agent Knowledge Base API", version="1.0.0")

    @app.post("/kb/upload", dependencies=[Depends(_require_api_key)])
    async def upload(
        file: UploadFile = File(...),
        collection: str = Form("default"),
    ) -> dict[str, Any]:
        import tempfile

        suffix = Path(file.filename or "upload").suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            content = await file.read()
            tmp.write(content)
            tmp_path = Path(tmp.name)
        try:
            rel = upload_to_collection(tmp_path, collection=collection)
        finally:
            tmp_path.unlink(missing_ok=True)
        return {"path": rel, "collection": collection}

    @app.get("/kb/collections", dependencies=[Depends(_require_api_key)])
    def collections() -> list[dict[str, Any]]:
        return list_collections()

    @app.get("/kb/documents", dependencies=[Depends(_require_api_key)])
    def documents(collection: str | None = None) -> list[dict[str, Any]]:
        return list_documents(collection=collection)

    @app.delete("/kb/documents/{path:path}", dependencies=[Depends(_require_api_key)])
    def delete_document(path: str) -> dict[str, str]:
        if remove_kb_document(path):
            return {"status": "deleted", "path": path}
        delete_indexed_document(path)
        return {"status": "removed_from_index", "path": path}

    @app.post("/kb/search", dependencies=[Depends(_require_api_key)])
    def search(body: SearchRequest) -> list[dict[str, Any]]:
        return semantic_search(
            body.query,
            top_k=body.top_k,
            collection=body.collection,
            include_content=True,
        )

    @app.post("/kb/sync", dependencies=[Depends(_require_api_key)])
    def sync(body: SyncRequest | None = None) -> dict[str, int]:
        collections = body.collections if body else None
        return sync_index(collections=collections)

    return app


def serve() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            "uvicorn is required for kb serve. Install with: pip install -e \".[kb]\""
        ) from exc

    settings = get_settings()
    if not settings.kb_api_key:
        raise RuntimeError("Set KB_API_KEY before starting the KB API server")
    app = create_app()
    uvicorn.run(app, host=settings.kb_api_host, port=settings.kb_api_port, log_level="info")
