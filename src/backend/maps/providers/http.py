"""Shared HTTP plumbing for key-based map providers (Goong, GoGoDuk).

Customer addresses are PII: they go upstream because that is what a geocoder is for,
but they are never logged here. Only provider name, path and HTTP status are.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from src.backend.maps.contracts import MapProviderTimeoutError, MapProviderUnavailableError

logger = logging.getLogger(__name__)


async def get_json(
    *,
    provider: str,
    base_url: str,
    path: str,
    params: dict[str, str],
    headers: dict[str, str] | None,
    timeout: float,
    client: httpx.AsyncClient | None,
) -> Any:
    url = f"{base_url}{path}"
    try:
        if client is not None:
            response = await client.get(url, params=params, headers=headers, timeout=timeout)
        else:
            async with httpx.AsyncClient(timeout=timeout) as owned:
                response = await owned.get(url, params=params, headers=headers)
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException as exc:
        raise MapProviderTimeoutError(f"{provider} timed out after {timeout}s") from exc
    except httpx.HTTPStatusError as exc:
        logger.warning("%s upstream error status=%s path=%s", provider, exc.response.status_code, path)
        raise MapProviderUnavailableError(f"{provider} returned HTTP {exc.response.status_code}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise MapProviderUnavailableError(f"{provider} request failed") from exc
