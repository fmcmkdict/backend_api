"""Issue and consume onboarding invitations. Both operations lock the user first."""
import logging
import secrets
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import hash_password, utc_now, verify_activation_token
from src.models.onboarding import AccountActivationToken, OnboardingRecovery
from src.models.user import User
from src.schemas.onboarding import (
    ActivationResend, ChangeActivationEmail, RecoveryRequest, TemporaryPasswordIssued,
)

logger = logging.getLogger(__name__)


def prepare_activation(user: User) -> AccountActivationToken | None:
    """Attach the first invitation to the same insert transaction as the user."""
    if not user.email:
        user.activation_method = "TEMPORARY_PASSWORD"
        return None
    user.activation_method = "EMAIL_TOKEN"
    invitation = new_invitation(user.email)
    user.activation_tokens.append(invitation)
    return invitation


def new_invitation(email: str) -> AccountActivationToken:
    now = utc_now()
    return AccountActivationToken(
        issued_to=email, issued_at=now, expires_at=now + timedelta(days=7)
    )


async def enqueue_activation(invitation_id: UUID) -> bool:
    try:
        from src.tasks.email import send_activation_email

        await send_activation_email.kiq(invitation_id=str(invitation_id))
    except Exception:
        logger.exception("Failed to queue invitation %s", invitation_id)
        return False
    return True


async def lock_user(db: AsyncSession, user_id: int) -> User | None:
    return await db.scalar(
        select(User).where(User.id == user_id).with_for_update()
        .execution_options(populate_existing=True)
    )


async def current_invitation(db: AsyncSession, user_id: int) -> AccountActivationToken | None:
    return await db.scalar(
        select(AccountActivationToken).where(
            AccountActivationToken.user_id == user_id,
            AccountActivationToken.revoked_at.is_(None),
            AccountActivationToken.used_at.is_(None),
        ).execution_options(populate_existing=True)
    )


async def consume_activation(db: AsyncSession, token: str, password: str) -> User:
    invitation_id = verify_activation_token(token)
    invalid = HTTPException(401, "Invalid or expired activation token.")
    user_id = await db.scalar(select(AccountActivationToken.user_id).where(
        AccountActivationToken.id == invitation_id
    ))
    if user_id is None:
        raise invalid
    user = await lock_user(db, user_id)
    if not user or user.activation_method != "EMAIL_TOKEN" or user.activated_at:
        raise invalid
    invitation = await current_invitation(db, user_id)
    now = utc_now()
    if (not invitation or invitation.id != invitation_id
            or invitation.expires_at <= now or invitation.issued_to != user.email):
        raise invalid
    if not user.is_active:
        raise HTTPException(403, "This account is inactive.")

    user.hashed_password = hash_password(password)
    user.must_change_password = False
    user.activated_at = invitation.used_at = now
    await db.commit()
    return user


async def resend_activation(db: AsyncSession, user_id: int) -> ActivationResend:
    user = await lock_user(db, user_id)
    if not user:
        raise HTTPException(404, "User not found.")
    if not user.email:
        raise HTTPException(400, "This account has no registered email address.")
    if user.activated_at:
        raise HTTPException(409, "Account already activated.")
    if user.activation_method != "EMAIL_TOKEN" or not user.is_active:
        raise HTTPException(409, "Account is ineligible for email activation.")

    await revoke_invitation(db, user_id)
    return await send_replacement(db, user)


async def revoke_invitation(db: AsyncSession, user_id: int) -> None:
    previous = await current_invitation(db, user_id)
    if previous:
        previous.revoked_at = utc_now()
        await db.flush()


async def send_replacement(db: AsyncSession, user: User) -> ActivationResend:
    user_id = user.id
    invitation = new_invitation(user.email)
    invitation.user_id = user.id
    db.add(invitation)
    await db.commit()
    if not await enqueue_activation(invitation.id):
        raise HTTPException(503, "Replacement link created but email queue failed. Retry resend.")
    return ActivationResend(
        message="Activation email queued.",
        user_id=user_id,
        issued_at=invitation.issued_at,
        expires_at=invitation.expires_at,
    )


async def begin_recovery(
    db: AsyncSession, user_id: int, admin: User, request: RecoveryRequest, action: str
) -> User:
    """Serialize with link consumption, resends, first login and password changes."""
    if not request.identity_verified:
        raise HTTPException(400, "Verify the user's identity before recovery.")
    if admin.id == user_id:
        raise HTTPException(403, "You cannot recover your own account.")
    user = await lock_user(db, user_id)
    if not user:
        raise HTTPException(404, "User not found.")
    protected = user.has_permission("user:manage") or any(
        user.has_role(role) for role in ("system_admin", "super_admin", "hr_admin")
    )
    if user.is_superuser or (protected and not admin.is_superuser):
        raise HTTPException(403, "Insufficient privileges for this account.")
    if not user.is_active or user.activated_at:
        raise HTTPException(409, "Only enabled accounts awaiting initial setup are eligible.")
    if user.activation_method == "UNKNOWN":
        if not admin.is_superuser or not request.legacy_reviewed:
            raise HTTPException(409, "A superuser must confirm the first-time setup review.")
    elif user.activation_method != "EMAIL_TOKEN" and not (
        user.activation_method in {"TEMPORARY_PASSWORD", "ADMIN_ASSISTED"}
        and user.must_change_password
    ):
        raise HTTPException(409, "Initial setup has already been completed.")

    await revoke_invitation(db, user_id)
    db.add(OnboardingRecovery(
        user_id=user.id, admin_id=admin.id, action=action, reason=request.reason,
        previous_method=user.activation_method, legacy_reviewed=request.legacy_reviewed,
    ))
    user.session_version += 1
    user.temporary_password_claimed_at = None
    return user


async def issue_temporary_password(
    db: AsyncSession, user_id: int, admin: User, request: RecoveryRequest
) -> TemporaryPasswordIssued:
    user = await begin_recovery(db, user_id, admin, request, "ISSUE_TEMPORARY_PASSWORD")
    password = secrets.token_urlsafe(18)
    user.hashed_password = hash_password(password)
    user.activation_method = "ADMIN_ASSISTED"
    user.must_change_password = True
    user.temporary_password_expires_at = utc_now() + timedelta(hours=24)
    await db.commit()
    return TemporaryPasswordIssued(
        user_id=user.id, temporary_password=password,
        expires_at=user.temporary_password_expires_at, must_change_password=True,
    )


async def change_activation_email(
    db: AsyncSession, user_id: int, admin: User, request: ChangeActivationEmail
) -> ActivationResend:
    user = await begin_recovery(db, user_id, admin, request, "CHANGE_ACTIVATION_EMAIL")
    email = request.email.lower()
    if len(email) > 255:
        raise HTTPException(422, "Email address exceeds 255 characters.")
    if user.email and user.email.lower() == email:
        raise HTTPException(409, "Supply a different email address.")
    if await db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, "Email address already registered.")

    user.email = email
    user.activation_method = "EMAIL_TOKEN"
    user.hashed_password = hash_password(secrets.token_urlsafe(24))
    user.must_change_password = False
    user.temporary_password_expires_at = None
    try:
        return await send_replacement(db, user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Email address already registered.") from None
