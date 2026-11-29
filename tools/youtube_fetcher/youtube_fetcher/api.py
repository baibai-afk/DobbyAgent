"""FastAPI application exposing search + MP4 download over HTTP.

Run it with ``uvicorn youtube_fetcher.api:app --host 0.0.0.0 --port 8080`` or
through the ``youtube-fetcher`` console script.

Every endpoint is synchronous on purpose: yt-dlp is blocking, so FastAPI runs
these handlers in its threadpool. Long downloads are bounded by the
``YTF_DOWNLOAD_TIMEOUT`` setting rather than by an async client timeout.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import yt_dlp
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from . import __version__
from .models import (
    BatchDownloadRequest,
    BatchItem,
    BatchResponse,
    ControlResponse,
    DownloadRequest,
    DownloadResponse,
    FileListResponse,
    HealthResponse,
    InterruptedResponse,
    StoredFile,
    SearchRequest,
    SearchResponse,
    Video,
)
from .service import (
    FetchError,
    InterruptedResult,
    YouTubeService,
    ffmpeg_health,
    resolve_target,
)
from .settings import Settings, get_settings

log = logging.getLogger(__name__)

_service: YouTubeService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _service
    settings = get_settings()
    settings.ensure_dirs()
    _service = YouTubeService(settings)
    log.info("youtube-fetcher %s ready, downloads -> %s", __version__, settings.download_dir)
    try:
        yield
    finally:
        _service.shutdown()
        _service = None


app = FastAPI(
    title="YouTube Fetcher",
    version=__version__,
    summary="Headless YouTube search and MP4 download service (no browser required)",
    lifespan=lifespan,
)

# CORS was configurable (YTF_CORS_ORIGINS) but never wired up; add the
# middleware at import time, before the app starts serving.
if get_settings().cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def get_service(request: Request) -> YouTubeService:
    """Return the process-wide service, creating it lazily for tests/workers."""
    global _service
    if _service is None:
        settings = get_settings()
        settings.ensure_dirs()
        _service = YouTubeService(settings)
    return _service


def require_token(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Enforce ``Authorization: Bearer <token>`` when ``YTF_API_TOKEN`` is set."""
    if not settings.api_token:
        return
    header = request.headers.get("authorization", "")
    scheme, _, credentials = header.partition(" ")
    if scheme.lower() != "bearer" or credentials.strip() != settings.api_token:
        raise HTTPException(status_code=401, detail="invalid or missing API token",
                            headers={"WWW-Authenticate": "Bearer"})


Service = Annotated[YouTubeService, Depends(get_service)]
Guard = Annotated[None, Depends(require_token)]


def _download_url(settings: Settings, video_id: str) -> str:
    return f"/v1/files/{video_id}"


_STATIC_INDEX = Path(__file__).parent / "static" / "index.html"


@app.get("/", include_in_schema=False, response_class=FileResponse)
def index() -> FileResponse:
    """Serve the bundled single-page UI. The pod itself stays headless —
    the browser runs on the user's machine, not in the container.

    ``no-cache`` on purpose: FileResponse adds ETag/Last-Modified, and without
    an explicit Cache-Control the browser applies heuristic caching and keeps
    showing an old UI after the file changes (looked like "the new feature is
    missing" every time we shipped a change). Revalidation still makes the
    repeat load a cheap 304.
    """
    return FileResponse(_STATIC_INDEX, media_type="text/html",
                        headers={"Cache-Control": "no-cache, must-revalidate"})


def _to_download_response(settings: Settings, payload: dict) -> DownloadResponse:
    return DownloadResponse(
        **{k: v for k, v in payload.items() if k != "path"},
        download_url=_download_url(settings, payload["video_id"]),
    )


@app.get("/healthz", response_model=HealthResponse, tags=["ops"])
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Liveness/readiness probe for AKS. Never touches the network."""
    ffmpeg_ok, ffmpeg_version = ffmpeg_health(settings)
    try:
        settings.download_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.download_dir / ".healthcheck"
        probe.write_bytes(b"")
        probe.unlink()
        writable = True
    except OSError as exc:
        log.warning("download dir %s is not writable: %s", settings.download_dir, exc)
        writable = False
    return HealthResponse(
        status="ok" if (ffmpeg_ok and writable) else "degraded",
        yt_dlp_version=yt_dlp.version.__version__,
        ffmpeg=ffmpeg_ok,
        ffmpeg_version=ffmpeg_version,
        download_dir=str(settings.download_dir),
        writable=writable,
        cookies=bool(settings.cookie_file and settings.cookie_file.is_file()),
        proxy=bool(settings.proxy),
        concurrent_downloads=settings.concurrent_downloads,
    )


@app.post("/v1/search", response_model=SearchResponse, tags=["search"])
def search(body: SearchRequest, service: Service, _: Guard) -> SearchResponse:
    """Search YouTube and optionally filter by target length.

    ``length_s`` keeps only videos within 10% of the target duration, so the
    caller can ask for "a 5 minute video about X" in one round trip.
    """
    try:
        results = service.search(body.query, length_s=body.length_s, limit=body.limit)
    except FetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return SearchResponse(
        query=body.query,
        length_s=body.length_s,
        count=len(results),
        results=[Video(**r.to_dict()) for r in results],
    )


@app.post(
    "/v1/download",
    response_model=DownloadResponse | InterruptedResponse,
    tags=["download"],
)
def download(
    body: DownloadRequest,
    service: Service,
    settings: Annotated[Settings, Depends(get_settings)],
    _: Guard,
) -> DownloadResponse | InterruptedResponse:
    """Download one video and return its MP4 filename plus a fetchable URL.

    If the caller pauses or cancels it while the request is in flight, the
    answer is a 200 with ``status: paused | cancelled`` — a deliberate stop is
    not an error.
    """
    try:
        result = service.download_queued(body.video_id)
    except FetchError as exc:
        # 503 invites a client retry (age-gate/token blips); 422 means "don't bother".
        raise HTTPException(
            status_code=503 if exc.retryable else 422,
            detail={"error": str(exc), "retryable": exc.retryable},
        ) from exc
    if isinstance(result, InterruptedResult):
        return InterruptedResponse(**result.to_dict())
    return _to_download_response(settings, result.to_dict())


def _control(service: YouTubeService, video_id: str, action: str) -> ControlResponse:
    """Run a pause/resume/cancel call and map its failures onto HTTP codes."""
    try:
        if action == "pause":
            payload = service.pause(video_id)
        elif action == "resume":
            payload = service.resume(video_id)
        else:
            payload = service.cancel(video_id)
    except FetchError as exc:
        code = 422 if "not a YouTube video id" in str(exc) else 409
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    return ControlResponse(**payload)


@app.post("/v1/download/{video_id}/pause", response_model=ControlResponse, tags=["download"])
def pause_download(video_id: str, service: Service, _: Guard) -> ControlResponse:
    """Pause a running download at the next chunk; the bytes fetched so far stay."""
    return _control(service, video_id, "pause")


@app.post("/v1/download/{video_id}/resume", response_model=ControlResponse, tags=["download"])
def resume_download(video_id: str, service: Service, _: Guard) -> ControlResponse:
    """Restart a paused download, continuing from its partial file."""
    return _control(service, video_id, "resume")


@app.post("/v1/download/{video_id}/cancel", response_model=ControlResponse, tags=["download"])
def cancel_download(video_id: str, service: Service, _: Guard) -> ControlResponse:
    """Abort a download (paused or running) and delete its partial data."""
    return _control(service, video_id, "cancel")


@app.post("/v1/download/batch", response_model=BatchResponse, tags=["download"])
def download_batch(
    body: BatchDownloadRequest,
    service: Service,
    settings: Annotated[Settings, Depends(get_settings)],
    _: Guard,
) -> BatchResponse:
    """Download up to 25 videos concurrently; per-item failures are isolated."""
    try:
        # Validate up front so one bad id fails the request with a 422 instead
        # of an opaque per-item error. The raw input is passed through -
        # download() resolves it, so any supported site works.
        for value in body.video_ids:
            resolve_target(value)
    except (FetchError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    raw = service.download_many(list(body.video_ids))

    items: list[BatchItem] = []
    for item in raw:
        if item["ok"]:
            items.append(BatchItem(
                ok=True,
                video_id=item["video_id"],
                title=item["title"],
                filename=item["filename"],
                size_bytes=item["size_bytes"],
                download_url=_download_url(settings, item["video_id"]),
            ))
        else:
            items.append(BatchItem(ok=False, video_id=item["video_id"],
                                   error=item["error"], retryable=item["retryable"],
                                   status=item.get("status")))
    return BatchResponse(count=len(items), succeeded=sum(i.ok for i in items), results=items)


@app.get("/v1/progress/{video_id}", tags=["download"])
def get_progress(video_id: str, service: Service, _: Guard) -> dict:
    """Live progress snapshot for a download (bytes, percent, speed, eta).

    404 means nothing is (or was recently) running for this id. Poll it while
    a POST /v1/download is in flight. Input that is not a video id or URL is a
    client error (422), not a 500 - the UI polls with whatever key it queued.
    """
    try:
        snap = service.get_progress(video_id)
    except (FetchError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if snap is None:
        raise HTTPException(404, f"no download in progress for {video_id}")
    total, done = snap.get("total_bytes"), snap.get("downloaded_bytes") or 0
    # The service already reports a whole-download percentage (it is the only
    # layer that knows a merged download is two files). Only fall back to the
    # plain byte ratio when it did not supply one.
    if snap.get("percent") is None:
        snap["percent"] = round(done * 100 / total, 1) if total else None
    return snap


@app.get("/v1/files", response_model=FileListResponse, tags=["files"])
def list_files(service: Service, _: Guard) -> FileListResponse:
    files = [StoredFile(**f) for f in service.list_downloads()]
    return FileListResponse(count=len(files), files=files)


@app.get("/v1/files/{video_id}", tags=["files"], response_class=FileResponse)
def get_file(video_id: str, service: Service, _: Guard) -> FileResponse:
    """Stream a downloaded MP4 out of the pod (used by downstream jobs)."""
    try:
        path = service.get_file(video_id)
    except FetchError as exc:
        raise HTTPException(status_code=404 if "not been downloaded" in str(exc) else 422,
                            detail=str(exc)) from exc
    return FileResponse(path, media_type="video/mp4", filename=path.name)


@app.delete("/v1/files/{video_id}", tags=["files"])
def delete_file(video_id: str, service: Service, _: Guard) -> dict:
    """Delete a stored MP4. Requires ``YTF_ALLOW_DELETE=1``."""
    try:
        service.delete(video_id)
    except FetchError as exc:
        raise HTTPException(status_code=403 if "disabled" in str(exc) else 404,
                            detail=str(exc)) from exc
    return {"deleted": video_id}


def main() -> None:
    """Console entry point: serve on ``YTF_HOST``:``YTF_PORT``."""
    import uvicorn

    settings = get_settings()
    uvicorn.run(app, host=settings.bind_host, port=settings.bind_port,
                log_level=os.environ.get("YTF_LOG_LEVEL", "info").lower())


if __name__ == "__main__":
    main()
