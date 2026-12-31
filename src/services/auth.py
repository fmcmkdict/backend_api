"""
Auth service — the business logic of registering and logging in.

THE SERVICE LAYER sits between routers and repositories. It enforces the
rules of your application: "email must be unique", "password must match",
"new users get the employee role". It uses the repository to read/write and
uses the security module to hash/verify passwords and mint tokens.

Routers stay thin (just HTTP), repositories stay dumb (just queries), and all
the real decisions happen here where they're easy to find and test.

Note: we raise FastAPI's HTTPException directly from the service for brevity.
In a larger codebase you might raise your own domain exceptions and translate
them to HTTP responses in one place. Either is fine; this keeps the tutorial short.
"""
import secrets
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from src.core.security import (
    utc_now,
    create_access_token,
    create_refresh_token,
    verify_password,
    hash_password
)
from src.models.dept import Department
from src.models.unit import Unit
from src.models.user import User
from src.repositories.user import UserRepository
from src.schemas.user import UserCreate
from src.services.activation import consume_activation, enqueue_activation, lock_user, prepare_activation
from src.services.location import require_valid_origin
from src.services.onboarding import generate_temp_password

# New sign-ups get this role by default. The seed script creates it.
DEFAULT_ROLE = "staff"


@dataclass(frozen=True)
class RegistrationResult:
    """Created account plus the one-time credential handed back to the admin."""

    user: User
    temporary_password: str | None = None
    activation_email_sent: bool = False


class AuthService:
    def __init__(self, users: UserRepository) -> None:
        self.users = users

    async def register(self, data: UserCreate, created_by_id: int) -> RegistrationResult:
        """Onboard one staff account from UserCreate.

        A user with an email gets an activation link and an unknown password.
        A user without an email gets a temporary password that must be changed
        at next login; that password is returned once so an admin can copy it.
        """
        return await self._register(data, created_by_id=created_by_id)

    async def register_demo_user(self, data: UserCreate) -> RegistrationResult:
        """Create a demo account without an authenticated creating user."""
        return await self._register(data, created_by_id=None)

    async def _register(
        self,
        data: UserCreate,
        created_by_id: int | None,
    ) -> RegistrationResult:
        await self._reject_duplicates(data)
        await self._require_org_units(data)
        await require_valid_origin(
            self.users.db, data.state_of_origin_id, data.local_govt_id
        )

        if data.email:
            # Unusable until the activation link sets a password the user chose.
            plain_password = secrets.token_urlsafe(16)
            must_change_password = False
            temporary_password = None
        else:
            plain_password = generate_temp_password(12)
            must_change_password = True
            temporary_password = plain_password

        user = User(
            **data.model_dump(),
            username=data.ippis_number,
            hashed_password=hash_password(plain_password),
            must_change_password=must_change_password,
            is_active=True,
            created_by_id=created_by_id,
        )

        invitation = prepare_activation(user)
        role = await self.users.get_role_by_name(DEFAULT_ROLE)
        if role is not None:
            user.roles.append(role)

        try:
            if created_by_id is None:
                user = await self.users.create_demo_user(user)
            else:
                user = await self.users.create(user)
        except IntegrityError:
            await self.users.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with one of these unique values already exists.",
            )

        activation_email_sent = False
        if invitation:
            activation_email_sent = await enqueue_activation(invitation.id)

        return RegistrationResult(
            user=user,
            temporary_password=temporary_password,
            activation_email_sent=activation_email_sent,
        )

    async def _reject_duplicates(self, data: UserCreate) -> None:
        if await self.users.get_by_ippi_number(data.ippis_number) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this IPPIS number already exists.",
            )
        # Another account may hold this value as a username without this IPPIS number.
        if await self.users.username_exists(data.ippis_number):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this username (the IPPIS number) already exists.",
            )
        if data.email and await self.users.get_by_email(data.email) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists.",
            )
        if data.file_number and await self.users.get_by_file_number(data.file_number) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this file number already exists.",
            )
        if data.pfa_pin and await self.users.get_by_pfa_pin(data.pfa_pin) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this PFA PIN already exists.",
            )

    async def _require_org_units(self, data: UserCreate) -> None:
        if data.department_id is not None and await self.users.db.get(Department, data.department_id) is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Department does not exist.",
            )
        if data.unit_id is not None and await self.users.db.get(Unit, data.unit_id) is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unit does not exist.",
            )

    async def authenticate(self, username: str, password: str) -> User:
        """Check credentials and return the user, or raise 401."""
        user = await self.users.get_by_username(username)

        # Same error whether the username is unknown or the password is wrong —
        # this avoids telling an attacker which usernames are registered.
        if user is None or not verify_password(password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect username or password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if user.activation_method == "EMAIL_TOKEN" and not user.activated_at:
            raise HTTPException(403, "Email activation required.")
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is inactive.",
            )
        if user.activation_method == "ADMIN_ASSISTED" and user.must_change_password:
            # Another login or admin action may have won while we verified the password.
            version = user.session_version
            user = await lock_user(self.users.db, user.id)
            now = utc_now()
            if (not user or not user.is_active or user.session_version != version
                    or user.temporary_password_claimed_at is not None
                    or not user.temporary_password_expires_at or user.temporary_password_expires_at <= now):
                raise HTTPException(401, "Temporary password expired or already used.")
            user.temporary_password_claimed_at = now
            await self.users.db.commit()
        return user

    async def activate_account(self, token: str, password: str) -> User:
        """Set a password from an onboarding activation token and return the user."""
        return await consume_activation(self.users.db, token, password)

    async def change_password(
        self, user: User, current_password: str, new_password: str
    ) -> User:
        """Replace the caller's password after they prove they know the current one."""
        version = user.session_version
        user = await lock_user(self.users.db, user.id)
        if not user or not user.is_active or user.session_version != version:
            raise HTTPException(401, "Session has expired.")
        if user.activation_method == "ADMIN_ASSISTED" and user.must_change_password:
            if (not user.temporary_password_claimed_at or not user.temporary_password_expires_at
                    or user.temporary_password_expires_at <= utc_now()):
                raise HTTPException(401, "Temporary password expired or login required.")
        if not verify_password(current_password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Current password is incorrect.",
            )
        if verify_password(new_password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="New password must be different from the current password.",
            )

        user.hashed_password = hash_password(new_password)
        if user.must_change_password and user.activation_method in {"ADMIN_ASSISTED", "TEMPORARY_PASSWORD"}:
            user.activated_at = utc_now()
            user.temporary_password_expires_at = None
        user.session_version += 1
        user.must_change_password = False
        return await self.users.save(user)

    def issue_tokens(self, user: User) -> tuple[str, str]:
        """Create a fresh (access, refresh) pair for a user."""
        return (
            create_access_token(user_id=user.id, session_version=user.session_version),
            create_refresh_token(user_id=user.id, session_version=user.session_version),
        )
