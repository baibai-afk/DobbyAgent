from __future__ import annotations

from agent.config import ensure_default_workspace, get_settings
from agent.desktop.api import create_app


def serve() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            'uvicorn is required. Install with: pip install -e ".[desktop]"'
        ) from exc

    # Must run before get_settings() caches the Settings object: on a first
    # launch this pins the workspace to ~/OrionWorkspace so agent output never
    # lands in whatever directory the app happened to be started from.
    ensure_default_workspace()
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
