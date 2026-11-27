"""Pydantic request/response models for the HTTP API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=300, description="Free-text search")
    length_s: int | None = Field(
        None,
        ge=1,
        le=36000,
        description="Target duration in seconds, matched within 10% tolerance",
    )
    limit: int = Field(10, ge=1, le=50, description="Max results to return")


class Video(BaseModel):
    video_id: str
    title: str
    url: str
    duration_s: int | None = None
    channel: str | None = None
    thumbnail: str | None = None
    upload_date: str | None = None


class SearchResponse(BaseModel):
    query: str
    length_s: int | None
    count: int
    results: list[Video]


class DownloadRequest(BaseModel):
    video_id: str = Field(..., min_length=1, max_length=500,
                          description="Video id, short URL, or full watch URL")


class BatchDownloadRequest(BaseModel):
    video_ids: list[str] = Field(..., min_length=1, max_length=25)


class DownloadResponse(BaseModel):
    video_id: str
    title: str
    filename: str
    size_bytes: int
    duration_s: int | None
    container: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    vcodec: str | None = None
    acodec: str | None = None
    channel: str | None = None
    webpage_url: str | None = None
    elapsed_s: float
    download_url: str


class InterruptedResponse(BaseModel):
    """A download the caller stopped on purpose, so not an error response."""

    video_id: str
    status: str = Field(..., description='Either "paused" or "cancelled"')
    message: str
    partial_bytes: int = 0
    percent: float | None = None


class ControlResponse(BaseModel):
    """Answer to pause / resume / cancel."""

    video_id: str
    status: str = Field(..., description="pausing | paused | cancelling | cancelled | queued")
    message: str


class BatchItem(BaseModel):
    ok: bool
    video_id: str
    title: str | None = None
    filename: str | None = None
    size_bytes: int | None = None
    download_url: str | None = None
    error: str | None = None
    retryable: bool | None = None
    status: str | None = None


class BatchResponse(BaseModel):
    count: int
    succeeded: int
    results: list[BatchItem]


class StoredFile(BaseModel):
    video_id: str
    filename: str
    size_bytes: int
    modified: str


class FileListResponse(BaseModel):
    count: int
    files: list[StoredFile]


class HealthResponse(BaseModel):
    status: str
    yt_dlp_version: str
    ffmpeg: bool
    ffmpeg_version: str | None
    download_dir: str
    writable: bool
    cookies: bool
    proxy: bool
    concurrent_downloads: int
