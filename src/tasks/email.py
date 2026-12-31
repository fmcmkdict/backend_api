"""Taskiq tasks for asynchronous email dispatching using the Mailtrap API."""

import logging
from html import escape
from uuid import UUID

from mailtrap.exceptions import MailtrapError
from sqlalchemy import select, update

from src.core.config import settings
from src.core.database import asyncSessionLocal
from src.core.email import mailtrap_client
from src.core.security import create_activation_token, utc_now
from src.core.taskiq import broker
from src.models.onboarding import AccountActivationToken
from src.models.user import User

logger = logging.getLogger(__name__)


@broker.task(
    task_name="send_activation_email",
    queue_name="emails",
    retry_on_error=True,
    retry_count=5,
)
async def send_activation_email(invitation_id: str) -> None:
    """Skip stale jobs and keep the bearer credential out of Redis."""
    invitation = AccountActivationToken
    token_id = UUID(invitation_id)
    async with asyncSessionLocal() as db:
        recipient = (await db.execute(
            select(User.email, User.first_name, User.sur_name)
            .join(invitation, invitation.user_id == User.id)
            .where(
                invitation.id == token_id, invitation.sent_at.is_(None),
                invitation.used_at.is_(None), invitation.revoked_at.is_(None),
                invitation.expires_at > utc_now(), invitation.issued_to == User.email,
                User.is_active.is_(True), User.activated_at.is_(None),
                User.activation_method == "EMAIL_TOKEN",
            )
        )).one_or_none()
    if not recipient:
        return
    to_email, first_name, sur_name = recipient
    full_name = f"{first_name} {sur_name}"
    activation_token = create_activation_token(token_id)
    activation_link = (
        f"{settings.frontend_url.rstrip('/')}{settings.api_prefix}/auth/activate"
        f"?token={activation_token}"
    )

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333333; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #1e3a8a;">Welcome aboard the FMC Makurdi Staff e-portal, {escape(full_name)}!</h2>
        <p>Your staff account has been created on the enterprise platform.</p>
        <p>Note that your username is your : <strong>IPPIS number</strong></p>
        <p>Please click the button below to set up your password and access your staff portal:</p>
        <p>Do not share this link and your credentials with anyone. It is unique to you and will expire in 7 days.</p>
        <p style="margin: 25px 0;">
            <a href="{activation_link}" 
               style="background-color: #2563eb; color: #ffffff; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">
                Activate Account & Set Password
            </a>
        </p>
        <p style="color: #64748b; font-size: 14px;">
            This link is valid for 7 days. If the button does not work, copy and paste the following URL into your browser:<br>
            <a href="{activation_link}" style="color: #2563eb;">{activation_link}</a>
        </p>
        <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 20px 0;">
        <p style="color: #94a3b8; font-size: 12px;">If you did not expect this invitation, please contact your Human Resources department.</p>
    </body>
    </html>
    """

    text_content = f"""Welcome to FMC Makurdi Enterprise Platform, {full_name}!

Your staff account has been created. Set up your password using the activation link below:
{activation_link}

This link is valid for 7 days.
"""

    try:
        result = await mailtrap_client.send_email(
            to_email=to_email,
            subject="Activate your ALIS Staff Account",
            html_body=html_content,
            text_body=text_content,
        )
    except (OSError, RuntimeError, MailtrapError):
        logger.error("Activation delivery failed for invitation %s", invitation_id)
        raise RuntimeError("Activation delivery failed") from None
    if result.get("message_ids") == [] and settings.dev:
        return
    async with asyncSessionLocal() as db:
        await db.execute(update(invitation).where(
            invitation.id == token_id, invitation.sent_at.is_(None)
        ).values(sent_at=utc_now()))
        await db.commit()
