# @domain:   machine
# @module:   auth
# @loc:      gh_main
# @status:   stable
# @depends:  spec1_core, cls_db

"""Optional API-key authentication middleware for spec1_api.

Enabled by setting ``SPEC1_API_KEY`` in the environment.  When set, every
request that is *not* on the excluded paths must supply the key via one of:

- HTTP header ``X-API-Key: <key>``
- Query parameter ``?api_key=<key>``

If the key is wrong a ``403 Forbidden`` is returned.
If ``SPEC1_API_KEY`` is unset the middleware is a no-op (open access).

An unset key is only allowed on a loopback bind. ``check_bind_auth`` runs before
the server starts (``spec1_api.main.run`` and the app lifespan): it refuses to
start when the key is blank and the API would listen on anything other than
loopback, and logs a WARNING when the key is blank on loopback, so an open API
is never silent. (CLS-1000 audit F-04/F-05; same rule as pdx-1i's
``pdx1.api.auth.check_bind_auth``.)

Excluded paths (no key required):
- ``/health``, ``/api/v1/health``
- ``/metrics``
- ``/`` (UI root)
- ``/docs``, ``/redoc``, ``/openapi.json``
"""

from __future__ import annotations

import ipaddress
import logging
import os
import secrets
from typing import Optional

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

# Paths that never require authentication
_PUBLIC_PATHS = frozenset({
    "/",
    "/desk/legislative",      # page shell only; its data calls carry the key
    "/desk/legislative/",
    "/desk/narrative",         # page shell only; generate/publish still need the key
    "/desk/narrative/",
    "/health",
    "/api/v1/health",          # legacy spec1_core.api path, kept for old clients
    "/metrics",
    "/metrics/json",
    "/docs",
    "/redoc",
    "/openapi.json",
})

# Prefix exemptions (e.g. static assets)
_PUBLIC_PREFIXES = ("/static/",)

logger = logging.getLogger(__name__)


class BindAuthError(RuntimeError):
    """The API would listen off-loopback with no ``SPEC1_API_KEY``."""


def _get_configured_key() -> Optional[str]:
    """Return the configured API key, or None if auth is disabled."""
    key = os.environ.get("SPEC1_API_KEY", "").strip()
    return key if key else None


def is_loopback(host: str) -> bool:
    """True when *host* only accepts connections from this machine."""
    name = host.strip().strip("[]").lower()
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def check_bind_auth(host: str) -> None:
    """Refuse a non-loopback bind with no API key; warn about a blank key on loopback.

    Raises ``BindAuthError`` when ``SPEC1_API_KEY`` is blank and *host* is not
    loopback, because every route, including ``POST /api/v1/cycle/run``, would
    then be open to anything that can reach the address.
    """
    if _get_configured_key() is not None:
        return
    if not is_loopback(host):
        raise BindAuthError(
            f"SPEC1_API_KEY is not set and the API would listen on {host!r}, which is not "
            "loopback. Every route, including POST /api/v1/cycle/run, would be open to "
            "anything that can reach it. Set SPEC1_API_KEY, or set SPEC1_API_HOST=127.0.0.1."
        )
    logger.warning(
        "SPEC1_API_KEY is not set: API auth is off. Safe only while bound to loopback (%s).",
        host,
    )


class ApiKeyMiddleware(BaseHTTPMiddleware):
    """Starlette middleware that enforces API-key authentication.

    The middleware is a no-op when ``SPEC1_API_KEY`` is not set.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        required_key = _get_configured_key()

        # Auth disabled — pass through
        if required_key is None:
            return await call_next(request)

        path = request.url.path

        # Public paths — pass through
        if path in _PUBLIC_PATHS:
            return await call_next(request)
        if any(path.startswith(p) for p in _PUBLIC_PREFIXES):
            return await call_next(request)

        # Check header first, then query param
        supplied = (
            request.headers.get("X-API-Key")
            or request.query_params.get("api_key")
        )

        if supplied and secrets.compare_digest(supplied.encode(), required_key.encode()):
            return await call_next(request)

        return JSONResponse(
            status_code=403,
            content={"detail": "Invalid or missing API key"},
        )
