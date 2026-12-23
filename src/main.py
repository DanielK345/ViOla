"""Stable ASGI entrypoint for tooling and tests.

The application lives in ``src.backend``; this module preserves the standard
``src.main:app`` import path used by the test suite and deployment commands.
"""

from src.backend.main import app

__all__ = ["app"]


if __name__ == "__main__":
    import uvicorn

    from src.backend.config import get_settings

    uvicorn.run("src.main:app", host="127.0.0.1", port=get_settings().app_port, reload=True)
