"""Shared geocoding helpers."""

import os
import time

import httpx


DEFAULT_NOMINATIM_USER_AGENT = (
    "sasecloudmap-provider-data/0.1 (https://sasecloudmap.com/; provider data refresh)"
)


def nominatim_headers() -> dict[str, str]:
    """Return a descriptive Nominatim User-Agent."""
    return {
        "User-Agent": os.getenv(
            "NOMINATIM_USER_AGENT",
            DEFAULT_NOMINATIM_USER_AGENT,
        )
    }


def nominatim_get(url: str, **kwargs) -> httpx.Response:
    """GET Nominatim with the application-identifying headers it requires."""
    headers = {**nominatim_headers(), **kwargs.pop("headers", {})}
    for attempt in range(4):
        delay = 5 * (attempt + 1)
        try:
            response = httpx.get(url, headers=headers, **kwargs)
        except httpx.ProxyError as exc:
            # Proxy IP allowlist updates can outlast the workflow's initial wait.
            if str(exc) != "403 Forbidden" or attempt == 3:
                raise
            print(f"Proxy connection denied; retrying in {delay}s.")
        else:
            if response.status_code not in {502, 503, 504} or attempt == 3:
                return response
            print(f"Nominatim HTTP {response.status_code}; retrying in {delay}s.")
        time.sleep(delay)
