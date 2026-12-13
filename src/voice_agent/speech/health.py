"""Is a local speech service up, and does it have room for another call?"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import httpx


@dataclass(frozen=True)
class LocalServiceStatus:
    configured: bool
    ready: bool
    #: Slots a new call could use right now. ``None`` when the service does not say.
    free_slots: int | None = None
    queue_depth: int | None = None
    detail: str = ""

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


NOT_CONFIGURED = LocalServiceStatus(configured=False, ready=False, detail="chưa cấu hình URL")


async def probe_local_service(
    url: str, *, path: str = "/health/ready", timeout: float = 1.5, client: httpx.AsyncClient | None = None
) -> LocalServiceStatus:
    """Ask a local service about itself. A service that cannot answer quickly counts as not ready."""

    if not url:
        return NOT_CONFIGURED
    owns = client is None
    http = client or httpx.AsyncClient(timeout=timeout)
    try:
        response = await http.get(url.rstrip("/") + path)
    except httpx.HTTPError as error:
        return LocalServiceStatus(configured=True, ready=False, detail=type(error).__name__)
    finally:
        if owns:
            await http.aclose()
    if response.status_code != 200:
        return LocalServiceStatus(configured=True, ready=False, detail=f"HTTP {response.status_code}")
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    free = body.get("free_slots")
    queue = body.get("queue_depth")
    return LocalServiceStatus(
        configured=True,
        ready=bool(body.get("ready", True)),
        free_slots=free if isinstance(free, int) else None,
        queue_depth=queue if isinstance(queue, int) else None,
    )
