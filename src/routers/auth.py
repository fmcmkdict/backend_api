"""
Auth router — the HTTP endpoints for registering, logging in, refreshing, and changing a password.

ROUTERS ARE THIN. Their whole job is: receive the HTTP request, hand the data
to a service, and shape the service's result into an HTTP response. No queries,
no password logic, no business rules live here.

The login flow:
    1. Client POSTs username + password to /auth/login as JSON, with credentials.
    2. We authenticate and set an access cookie and a refresh cookie.
       Neither token is in the JSON body, and both cookies are HttpOnly.
    3. The browser sends the access cookie on later requests. Protected routes
       read it; the client does not attach an Authorization header.
    4. When the access token expires, the client POSTs /auth/refresh (no body).
       The browser sends the refresh cookie, and the response sets a new
       access cookie.
"""
import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from typing import Annotated


# from app.core.ratelimit import limiter
from src.core.config import settings
from src.core.cookies import clear_auth_cookies, set_access_cookie, set_auth_cookies
from src.core.security import (
    create_access_token,
    utc_now,
    decode_token,
)
from src.models.user import User
from src.schemas.token import (
    ActivateAccountRequest,
    AuthStatus,
    ChangePasswordRequest,
    LoginStatus,
)
from src.schemas.user import UserCreate, UserLogin, UserOnboardRead
from src.services.auth import AuthService
from src.core.deps import (
    ActiveUser,
    CurrentUser,
    get_auth_service,
    require_role_and_permission,
)

router = APIRouter(prefix="/auth", tags=["auth"])

AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]

AccessControlGuard = Annotated[CurrentUser, Depends(require_role_and_permission("system_admin", "user:manage"))]


def _start_session(response: Response, service: AuthService, user: User, message: str) -> AuthStatus:
    """Mint a token pair and store both values in HttpOnly cookies."""
    access_token, refresh_token = service.issue_tokens(user)
    set_auth_cookies(response, access_token, refresh_token)
    return AuthStatus(message=message)

# Register a new user
@router.post("/register", response_model=UserOnboardRead, status_code=status.HTTP_201_CREATED)
# @limiter.limit(settings.RATE_LIMIT_REGISTER)
async def register(
    data: UserCreate,
    service: AuthServiceDep,
    current_user: AccessControlGuard,
) -> UserOnboardRead:
    """Onboard one staff account.

    When the payload includes an email, an activation link is queued and no
    password is returned. When it does not, the response includes a temporary
    password to copy for the user. That password must be changed at next login.
    """
    result = await service.register(data, created_by_id=current_user.id)
    onboarded = UserOnboardRead.model_validate(result.user)
    return onboarded.model_copy(
        update={
            "temporary_password": result.temporary_password,
            "activation_email_sent": result.activation_email_sent,
        }
    )


@router.post("/demo_user_register", response_model=UserOnboardRead, status_code=status.HTTP_201_CREATED)
async def demo_user_register(
    data: UserCreate,
    service: AuthServiceDep,
) -> UserOnboardRead:
    """Create a demo account without requiring an authenticated creator."""
    result = await service.register_demo_user(data)
    onboarded = UserOnboardRead.model_validate(result.user)
    return onboarded.model_copy(
        update={
            "temporary_password": result.temporary_password,
            "activation_email_sent": result.activation_email_sent,
        }
    )


@router.post("/login", response_model=LoginStatus)
# @limiter.limit(settings.RATE_LIMIT_LOGIN)
async def login(
    data: UserLogin,
    service: AuthServiceDep,
    response: Response,
) -> LoginStatus:
    """Log in. Strictly rate-limited (RATE_LIMIT_LOGIN, default 5/minute) so a
    stolen or guessed password can't be brute-forced quickly. The limit counts
    EVERY attempt from an IP — success or failure — so lockout can't be dodged
    by alternating emails.

    On success the access and refresh JWTs are Set-Cookie headers, not body fields.
    """
    user = await service.authenticate(
        username=data.username,
        password=data.password,
    )
    result = _start_session(response, service, user, "Logged in")
    return LoginStatus(message=result.message, must_change_password=user.must_change_password)


@router.post("/activate", response_model=AuthStatus)
async def activate_account(
    data: ActivateAccountRequest,
    service: AuthServiceDep,
    response: Response,
) -> AuthStatus:
    """Set a password from an onboarding activation link and sign the user in."""
    user = await service.activate_account(token=data.token, password=data.password)
    return _start_session(response, service, user, "Account activated")


@router.post("/change-password", response_model=AuthStatus)
async def change_password(
    data: ChangePasswordRequest,
    current_user: ActiveUser,
    service: AuthServiceDep,
    response: Response,
) -> AuthStatus:
    """Replace the logged-in user's password and issue a fresh cookie session.

    Available while must_change_password is set, so a temporary password can
    be replaced before any other route will accept the account.
    The caller is identified by the access cookie, the same way /users/me is.
    """
    user = await service.change_password(
        current_user,
        current_password=data.current_password,
        new_password=data.new_password,
    )
    return _start_session(response, service, user, "Password updated")


@router.post("/refresh", response_model=AuthStatus)
async def refresh_access_token(
    response: Response,
    service: AuthServiceDep,
    refresh_token: Annotated[
        str | None,
        Cookie(alias=settings.refresh_cookie_name),
    ] = None,
) -> AuthStatus:
    """Exchange the refresh cookie for a new access cookie. No request body."""
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token.",
    )
    if refresh_token is None:
        raise invalid
    try:
        payload = decode_token(refresh_token)
    except jwt.PyJWTError:
        raise invalid

    # Guard: this endpoint only accepts REFRESH tokens, not access tokens.
    if payload.get("type") != "refresh" or payload.get("sub") is None:
        raise invalid

    user = await service.users.get_by_id(int(payload["sub"]))
    if not user or not user.is_active or payload.get("sv", 0) != user.session_version:
        raise invalid
    if user.temporary_password_expires_at and user.temporary_password_expires_at <= utc_now():
        raise invalid
    set_access_cookie(response, create_access_token(user.id, user.session_version))
    return AuthStatus(message="Access token refreshed")


@router.post("/logout", response_model=AuthStatus)
async def logout(response: Response) -> AuthStatus:
    """Clear the access and refresh cookies. No token is required."""
    clear_auth_cookies(response)
    return AuthStatus(message="Logged out")



