from __future__ import annotations

from agent.config import get_settings
from agent.desktop.api import create_app


def serve() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            'uvicorn is required. Install with: pip install -e ".[desktop]"'
        ) from exc

    settings = get_settings()
    app = create_app()
    uvicorn.run(
        app,
        host=settings.desktop_api_host,
        port=settings.desktop_api_port,
        log_level="info",
    )


if __name__ == "__main__":
    serve()
