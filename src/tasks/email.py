"""Taskiq tasks for asynchronous email dispatching using the Mailtrap API."""

import logging

from mailtrap.exceptions import MailtrapError

from src.core.config import settings
from src.core.email import mailtrap_client
from src.core.taskiq import broker

logger = logging.getLogger(__name__)


@broker.task(
    task_name="send_activation_email",
    queue_name="emails",
    retry_on_error=True,
    retry_count=5,
)
async def send_activation_email(
    to_email: str,
    full_name: str,
    activation_token: str,
) -> None:
    """Dispatches user account activation email with the Mailtrap API."""
    activation_link = (
        f"{settings.frontend_url.rstrip('/')}{settings.api_prefix}/auth/activate"
        f"?token={activation_token}"
    )

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333333; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #1e3a8a;">Welcome to ALIS, {full_name}!</h2>
        <p>Your staff account has been created on the Automated Leave & Information System (ALIS).</p>
        <p>Please click the button below to set up your password and access your staff profile and payslips:</p>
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
        await mailtrap_client.send_email(
            to_email=to_email,
            subject="Activate your ALIS Staff Account",
            html_body=html_content,
            text_body=text_content,
        )
        logger.info(f"Activation email dispatched to {to_email}")
    except (OSError, RuntimeError, MailtrapError) as exc:
        logger.error(f"Mailtrap delivery error for {to_email}: {exc}")
        raise
