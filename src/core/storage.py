"""Cloudinary storage integration for raw assets (spreadsheets, payslips, reports)."""

import asyncio
import re
import time
from typing import Any
import cloudinary
import cloudinary.api
import cloudinary.uploader
import cloudinary.utils
import httpx

from src.core.config import settings

# Initialize Cloudinary configuration once
cloudinary.config(
    cloud_name=settings.cloudinary_cloud_name,
    api_key=settings.cloudinary_api_key,
    api_secret=settings.cloudinary_api_secret,
    secure=True,
)


async def upload_raw_file(
    file_content: bytes,
    filename: str,
    folder: str = "alis/onboarding/batches",
) -> dict[str, Any]:
    """Upload raw file bytes (CSV, Excel) to Cloudinary asynchronously."""

    def _sync_upload() -> dict[str, Any]:
        return cloudinary.uploader.upload(
            file_content,
            resource_type="raw",
            folder=folder,
            use_filename=True,
            unique_filename=True,
            filename_override=filename,
        )

    return await asyncio.to_thread(_sync_upload)


async def delete_cloudinary_asset(
    public_id: str,
    resource_type: str = "raw",
    *,
    delivery_type: str = "upload",
) -> bool:
    """Delete an asset from Cloudinary by its public_id.

    ``delivery_type`` is ``upload`` for public files and ``authenticated``
    for payslips. Destroying with the wrong type leaves the file in place.
    """

    def _sync_destroy() -> dict[str, Any]:
        return cloudinary.uploader.destroy(
            public_id,
            resource_type=resource_type,
            type=delivery_type,
        )

    result = await asyncio.to_thread(_sync_destroy)
    return result.get("result") == "ok"


async def fetch_file_content(file_url: str) -> bytes:
    """Download file content from a secure URL using httpx."""
    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.get(file_url)
        response.raise_for_status()
        return response.content


def source_public_id(batch_id: str) -> str:
    """Stable Cloudinary name for a consolidated payroll PDF."""
    return f"alis/payslips/sources/{batch_id}"


def payslip_public_id(year: int, month: int, ippis_number: str, batch_id: str) -> str:
    """Stable Cloudinary name for one staff payslip.

    The same id is reused on retry. ``overwrite`` stays false, so a second
    upload cannot silently replace a file that was already stored.
    """
    safe_ippis = re.sub(r"[^A-Za-z0-9_-]", "", ippis_number) or "unknown"
    return f"alis/payslips/{year}/{month:02d}/{safe_ippis}/{batch_id}"


def asset_already_exists(error: Exception) -> bool:
    message = str(error).lower()
    return "already exists" in message or "existing resource" in message


async def upload_authenticated_pdf(
    file_content: bytes,
    public_id: str,
    filename: str,
) -> dict[str, Any]:
    """Store a PDF as an authenticated raw file. It is not publicly readable."""

    def _sync_upload() -> dict[str, Any]:
        return cloudinary.uploader.upload(
            file_content,
            resource_type="raw",
            type="authenticated",
            public_id=public_id,
            overwrite=False,
            unique_filename=False,
            use_filename=False,
            filename_override=filename,
        )

    return await asyncio.to_thread(_sync_upload)


def signed_authenticated_url(public_id: str, seconds: int) -> str:
    """Short-lived URL. Callers fetch it on the server and do not return it."""
    expires_at = int(time.time()) + max(seconds, 1)
    return cloudinary.utils.private_download_url(
        public_id,
        "pdf",
        resource_type="raw",
        type="authenticated",
        expires_at=expires_at,
        attachment=True,
    )


async def download_authenticated_pdf(public_id: str, seconds: int) -> bytes:
    url = signed_authenticated_url(public_id, seconds)
    return await fetch_file_content(url)


async def list_authenticated_raw(prefix: str) -> list[dict[str, Any]]:
    """List authenticated raw assets under a folder prefix."""

    def _sync_list() -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            options: dict[str, Any] = {
                "resource_type": "raw",
                "type": "authenticated",
                "prefix": prefix,
                "max_results": 100,
            }
            if cursor:
                options["next_cursor"] = cursor
            page = cloudinary.api.resources(**options)
            found.extend(page.get("resources", []))
            cursor = page.get("next_cursor")
            if not cursor:
                return found

    return await asyncio.to_thread(_sync_list)
