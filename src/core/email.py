"""Mailtrap and legacy Postmark email integrations."""

import asyncio
import logging
from typing import Any

import httpx
import mailtrap as mt

from src.core.config import settings

logger = logging.getLogger(__name__)


class MailtrapClient:
    """Official Mailtrap SDK client, switched between sandbox and production by env."""

    def __init__(self) -> None:
        self.api_key = settings.mailtrap_api_key
        self.use_sandbox = settings.mailtrap_use_sandbox
        self.sandbox_id = settings.mailtrap_sandbox_id
        self.sender_email = settings.mailtrap_sender_email
        self.sender_name = settings.mailtrap_sender_name
        self._client = self._build_client()

    def _build_client(self) -> mt.MailtrapClient | None:
        if not self.api_key:
            return None
        return mt.MailtrapClient(
            token=self.api_key,
            sandbox=self.use_sandbox,
            sandbox_id=self.sandbox_id if self.use_sandbox else None,
        )

    async def send_email(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str | None = None,
        category: str = "activation",
        attachments: list[tuple[str, bytes, str]] | None = None,
    ) -> dict[str, Any]:
        """Send a transactional HTML/text email through the Mailtrap SDK.

        ``attachments`` is a list of ``(filename, content, mimetype)``. The
        official SDK takes raw bytes and encodes them for the HTTPS API.
        """
        if self._client is None:
            if settings.dev:
                logger.info(
                    "[DEV MAILTRAP MOCK] Sending email to: %s | Subject: %s",
                    to_email,
                    subject,
                )
                return {"success": True, "message_ids": []}
            raise RuntimeError("MAILTRAP_API_KEY must be configured to send email.")

        attachment_models = None
        if attachments:
            attachment_models = [
                mt.Attachment(content=content, filename=filename, mimetype=mime)
                for filename, content, mime in attachments
            ]
        mail = mt.Mail(
            sender=mt.Address(email=self.sender_email, name=self.sender_name),
            to=[mt.Address(email=to_email)],
            subject=subject,
            text=text_body or "",
            html=html_body,
            category=category,
            attachments=attachment_models,
        )
        # The SDK client is synchronous; keep the event loop free while it sends.
        body = await asyncio.to_thread(self._client.send, mail)
        if not body.get("success", False):
            raise RuntimeError(f"Mailtrap rejected the message: {body}")
        return body


mailtrap_client = MailtrapClient()

POSTMARK_API_URL = "https://api.postmarkapp.com/email"
POSTMARK_TEMPLATE_API_URL = "https://api.postmarkapp.com/email/withTemplate"


class PostmarkClient:
    def __init__(self) -> None:
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Postmark-Server-Token": settings.postmark_server_token,
        }
        self.sender = f"{settings.postmark_sender_name} <{settings.postmark_sender_email}>"

    async def send_email(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str | None = None,
        tag: str = "activation",
    ) -> dict[str, Any]:
        """Send a transactional HTML/Text email via Postmark."""
        if settings.postmark_server_token == "POSTMARK_API_TEST" and settings.dev:
            logger.info(
                f"[DEV POSTMARK MOCK] Sending email to: {to_email} | Subject: {subject}"
            )
            return {"ErrorCode": 0, "Message": "Mock email sent in DEV mode", "To": to_email}

        payload = {
            "From": self.sender,
            "To": to_email,
            "Subject": subject,
            "HtmlBody": html_body,
            "TextBody": text_body or "",
            "MessageStream": settings.postmark_message_stream,
            "Tag": tag,
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                POSTMARK_API_URL, headers=self.headers, json=payload
            )
            response.raise_for_status()
            return response.json()

    async def send_template_email(
        self,
        to_email: str,
        template_alias: str,
        template_model: dict[str, Any],
        tag: str = "activation",
    ) -> dict[str, Any]:
        """Send a templated email using Postmark Server Templates."""
        if settings.postmark_server_token == "POSTMARK_API_TEST" and settings.dev:
            logger.info(
                f"[DEV POSTMARK MOCK] Sending template '{template_alias}' to: {to_email}"
            )
            return {"ErrorCode": 0, "Message": "Mock template email sent in DEV mode", "To": to_email}

        payload = {
            "From": self.sender,
            "To": to_email,
            "TemplateAlias": template_alias,
            "TemplateModel": template_model,
            "MessageStream": settings.postmark_message_stream,
            "Tag": tag,
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                POSTMARK_TEMPLATE_API_URL, headers=self.headers, json=payload
            )
            response.raise_for_status()
            return response.json()


postmark_client = PostmarkClient()
