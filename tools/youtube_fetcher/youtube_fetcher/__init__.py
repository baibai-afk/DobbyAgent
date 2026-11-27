"""Headless YouTube search + MP4 download service.

No browser is involved anywhere in this package: searching uses the YouTube web
endpoints through plain HTTP (yt-dlp's own extractor), and downloading uses the
yt-dlp Python API with its built-in HTTP clients.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
