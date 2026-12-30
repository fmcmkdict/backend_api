"""
Dependencies — the glue that makes auth and authorization reusable.

A FastAPI "dependency" is just a function you declare as a parameter with
`Depends(...)`. FastAPI runs it before your endpoint and passes in the result.
This file builds a small ladder of dependencies:

    get_db                -> a database session
    get_*_service         -> a ready-to-use service (wired to its repository)
    get_current_user      -> decode the JWT, load the User   (AUTHENTICATION)
    get_current_active_user -> ...and make sure they're active
    reject_password_change_required -> ...and block use until a temporary password is replaced
    require_permission(...) -> ...and make sure they hold a required permission
    require_role(...)       -> ...and make sure they hold an allowed role

AUTHENTICATION answers "who are you?" (get_current_user).
AUTHORIZATION answers "are you allowed to do this?" (require_permission / require_role).
"""
from collections.abc import AsyncGenerator, Sequence
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import decode_token, utc_now
from src.models.user import User
from src.repositories.location import LocationRepository
from src.repositories.onboarding import OnboardingRepository
from src.repositories.rbac import RbacRepository
from src.repositories.dept import DepartmentRepository
# from src.repositories.todo import TodoRepository
from src.repositories.unit import UnitRepository
from src.repositories.user import UserRepository
from src.repositories.workspace import WorkspaceRepository
from src.services.auth import AuthService
from src.services.location import LocationService
from src.services.onboarding import OnboardingService
from src.services.rbac import RbacService
from src.services.dept import DepartmentService
from src.services.unit import UnitService
from src.services.workspace import WorkspaceService
# from src.services.todo import TodoService
from src.services.user import UserService
from src.payslips.repository import PayslipRepository
from src.payslips.service import PayslipService

# A short alias so signatures stay readable.
AsyncDbSession = Annotated[AsyncSession, Depends(get_db)]


# ---------------------------------------------------------------------------
# Service providers — build a service with its repository already wired in.
# ---------------------------------------------------------------------------
def get_auth_service(db: AsyncDbSession) -> AuthService:
    return AuthService(UserRepository(db))


def get_user_service(db: AsyncDbSession) -> UserService:
    return UserService(UserRepository(db))


# def get_todo_service(db: DbSession) -> TodoService:
#     return TodoService(TodoRepository(db))


def get_rbac_service(db: AsyncDbSession) -> RbacService:
    return RbacService(RbacRepository(db))


def get_workspace_service(db: AsyncDbSession) -> WorkspaceService:
    return WorkspaceService(WorkspaceRepository(db), RbacRepository(db))


def get_department_service(db: AsyncDbSession) -> DepartmentService:
    return DepartmentService(DepartmentRepository(db))


def get_unit_service(db: AsyncDbSession) -> UnitService:
    return UnitService(UnitRepository(db), DepartmentRepository(db))


def get_location_service(db: AsyncDbSession) -> LocationService:
    return LocationService(LocationRepository(db))


def get_onboarding_service(db: AsyncDbSession) -> OnboardingService:
    return OnboardingService(OnboardingRepository(db), db)


def get_payslip_service(db: AsyncDbSession) -> PayslipService:
    return PayslipService(PayslipRepository(db))


# ---------------------------------------------------------------------------
# Authentication: turn a token into a User.
# ---------------------------------------------------------------------------
async def get_current_user(
    db: AsyncDbSession,
    access_token: Annotated[
        str | None,
        Cookie(alias=settings.access_cookie_name),
    ] = None,
) -> User:
    """Load the caller from the access-token cookie.

    Login sets that cookie. The browser sends it on GET /users/me and every
    other route that depends on CurrentUser or ActiveUser. There is no
    Authorization header.
    """
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
    )

    if access_token is None:
        raise credentials_error

    # 1. Decode & verify the signature + expiry.
    try:
        payload = decode_token(access_token)
    except jwt.PyJWTError:
        raise credentials_error

    # 2. It must be an access token (not a refresh token).
    # 3. Pull the user id out of the "sub" claim.
    if payload.get("type") != "access" or payload.get("sub") is None:
        raise credentials_error

    # 4. Load the user from the database (so a deleted user can't keep access).
    user = await UserRepository(db).get_by_id(int(payload.get("sub")))
    if user is None or payload.get("sv", 0) != user.session_version:
        raise credentials_error
    if user.activation_method == "EMAIL_TOKEN" and not user.activated_at:
        raise credentials_error
    if user.temporary_password_expires_at and user.temporary_password_expires_at <= utc_now():
        raise credentials_error
    return user

async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user."
        )
    return current_user


async def reject_password_change_required(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    """Refuse API access until a temporary password has been replaced.

    Login still succeeds, so the client can read its profile and call
    change-password. Every other protected route uses this check.
    """
    if current_user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change required.",
        )
    return current_user


# Active user, including one who still has to replace a temporary password.
# Only GET /users/me and POST /auth/change-password should use this.
ActiveUser = Annotated[User, Depends(get_current_active_user)]

# Default for protected routes: the account is active and the password is current.
CurrentUser = Annotated[User, Depends(reject_password_change_required)]


# ---------------------------------------------------------------------------
# Authorization: dependency FACTORIES.
#
# require_permission("todo:create") RETURNS a dependency. We can't pass
# arguments to a dependency directly, so we make a function that builds one.
# ---------------------------------------------------------------------------
def _normalize_requirements(
    values: str | Sequence[str | Sequence[str]],
    requirement_type: str,
) -> tuple[str, ...]:
    values = (values,) if isinstance(values, str) else values
    requirements = tuple(
        requirement
        for value in values
        for requirement in ((value,) if isinstance(value, str) else value)
    )
    if not requirements or any(not value.strip() for value in requirements):
        raise ValueError(f"At least one non-empty {requirement_type} is required")
    return requirements


def require_permission(*permissions: str | Sequence[str]):
    """Require at least one listed permission; superusers pass automatically."""
    required_permissions = _normalize_requirements(permissions, "permission")

    async def checker(current_user: CurrentUser) -> User:
        if current_user.is_superuser:
            return current_user

        if not any(
            current_user.has_permission(permission)
            for permission in required_permissions
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires at least one of these permissions: {', '.join(required_permissions)}",
            )
        return current_user

    return checker


def require_role(*role_names: str | Sequence[str]):
    """Require at least one listed role; superusers pass automatically."""
    required_roles = _normalize_requirements(role_names, "role")

    async def checker(current_user: CurrentUser) -> User:
        if current_user.is_superuser or any(
            current_user.has_role(role_name) for role_name in required_roles
        ):
            return current_user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Requires one of these roles: {', '.join(required_roles)}",
        )

    return checker


def require_role_and_permission(
    role_names: str | Sequence[str],
    permissions: str | Sequence[str],
):
    """Require one listed role and one listed permission; superusers bypass both."""
    required_roles = _normalize_requirements(role_names, "role")
    required_permissions = _normalize_requirements(permissions, "permission")

    async def checker(current_user: CurrentUser) -> User:
        if current_user.is_superuser:
            return current_user

        if not any(current_user.has_role(role) for role in required_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of these roles: {', '.join(required_roles)}",
            )

        if not any(
            current_user.has_permission(permission)
            for permission in required_permissions
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires at least one of these permissions: {', '.join(required_permissions)}",
            )

        return current_user

    return checker
