import uvicorn

from .app import create_app
from .config import Settings


def run() -> None:
    """Entry point for `uv run api`."""
    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.port)  # noqa: S104
