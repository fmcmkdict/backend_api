"""CSRF protection for the cookie-based session.

The browser attaches the auth cookies by itself, so a valid cookie does not
prove that our frontend made the request. SameSite helps, but it does not stop
a sibling subdomain (same "site"), and COOKIE_SAMESITE=none turns it off. CORS
does not help either: it hides the response, it does not stop a form POST from
running.

So every state-changing request must come from an origin we trust. Browsers set
the Origin and Sec-Fetch-Site headers themselves and page scripts cannot forge
them. Clients that are not browsers (curl, api.http, server jobs) send neither;
they are let through, because CSRF only works through a victim's browser.

GET, HEAD and OPTIONS are not checked, so they must never change data.
"""
from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_origin(url: str) -> str | None:
    """Reduce a URL to scheme://host[:port], the form of the Origin header."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in DEFAULT_PORTS or not parts.hostname:
        return None
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if port is not None and port != DEFAULT_PORTS[parts.scheme]:
        host = f"{host}:{port}"
    return f"{parts.scheme}://{host}"


class CSRFOriginMiddleware:
    def __init__(self, app: ASGIApp, trusted_origins: Iterable[str]) -> None:
        self.app = app
        self.trusted_origins = {normalize_origin(o) for o in trusted_origins} - {None}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self._is_allowed(scope):
            response = JSONResponse(
                {"detail": "Cross-site request blocked."}, status_code=403
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _is_allowed(self, scope: Scope) -> bool:
        if scope["method"] in SAFE_METHODS:
            return True

        headers = Headers(scope=scope)
        fetch_site = headers.get("sec-fetch-site")
        # The API's own pages, such as Swagger UI at /docs.
        if fetch_site == "same-origin":
            return True

        # Referer is the fallback for a browser that leaves Origin out.
        source = headers.get("origin") or headers.get("referer")
        if source is None:
            return fetch_site in (None, "none")

        origin = normalize_origin(source)  # "null" becomes None
        if origin is None:
            return False
        own_origin = normalize_origin(f"{scope['scheme']}://{headers.get('host', '')}")
        return origin in self.trusted_origins or origin == own_origin
