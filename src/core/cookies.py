"""HttpOnly cookie transport for access and refresh JWTs.

security.py only builds and reads token strings. This module is the HTTP
piece: it writes those strings onto the response and clears them on logout.
JavaScript cannot read an HttpOnly cookie, so a page script cannot steal it.
"""
from fastapi import Response

from src.core.config import settings


def _secure() -> bool:
    # Browsers drop SameSite=None cookies that are not also Secure.
    return settings.cookie_secure or settings.cookie_samesite == "none"


def _domain() -> str | None:
    return settings.cookie_domain or None


def _cookie_kwargs(*, path: str) -> dict:
    return {
        "httponly": True,
        "secure": _secure(),
        "samesite": settings.cookie_samesite,
        "path": path,
        "domain": _domain(),
    }


def refresh_cookie_path() -> str:
    """Send the refresh cookie only to the auth routes, not every API call."""
    prefix = settings.api_prefix.rstrip("/")
    return f"{prefix}/auth"


def set_access_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.access_cookie_name,
        value=token,
        max_age=settings.access_token_expire_minutes * 60,
        **_cookie_kwargs(path="/"),
    )


def set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        **_cookie_kwargs(path=refresh_cookie_path()),
    )


def set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    set_access_cookie(response, access_token)
    set_refresh_cookie(response, refresh_token)


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(
        key=settings.access_cookie_name,
        **_cookie_kwargs(path="/"),
    )
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        **_cookie_kwargs(path=refresh_cookie_path()),
    )
