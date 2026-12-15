"""Background steps: split a batch, upload one payslip, purge old files.

These functions open no HTTP responses. Tasks and the service call them with
a repository that already has a database session.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import uuid
from datetime import datetime, timedelta, timezone

from src.core.config import settings
from src.core.storage import (
    asset_already_exists,
    delete_cloudinary_asset,
    download_authenticated_pdf,
    list_authenticated_raw,
    payslip_public_id,
    upload_authenticated_pdf,
)
from src.payslips.constants import (
    BATCH_CANCELLED,
    BATCH_PROCESSING,
    BATCH_PROCESSING_COMPLETED,
    BATCH_PROCESSING_FAILED,
    PAYSLIP_DISCARDED,
    PAYSLIP_GENERATED,
    PAYSLIP_PENDING_REPLACEMENT,
    PAYSLIP_STORED,
    PAYSLIP_SUPERSEDED,
    PAYSLIP_UNMATCHED,
    PAYSLIP_UPLOAD_FAILED,
    REPROCESSABLE_BATCH_STATUSES,
    STAGE_MATCH,
    STAGE_MISSING_STAFF,
    STAGE_SPLIT,
    STAGE_UPLOAD,
    STAGE_VALIDATE,
)
from src.payslips.models import utc_now
from src.payslips.pdf import (
    PdfRejected,
    classify_groups,
    compile_pattern,
    copy_pages,
    find_groups,
    hash_bytes,
)
from src.payslips.repository import PayslipRepository

logger = logging.getLogger(__name__)


async def run_processing(repo: PayslipRepository, batch_id: uuid.UUID) -> list[uuid.UUID]:
    """Split the source PDF and return payslip ids that still need uploading.

    The task is safe to run again. A batch that has already moved on is left
    alone. A crashed PROCESSING batch is rebuilt from the source file.
    """
    batch = await repo.get_batch(batch_id)
    if batch is None or batch.source_public_id is None:
        return []
    if batch.status not in REPROCESSABLE_BATCH_STATUSES:
        return []

    batch.status = BATCH_PROCESSING
    batch.processing_started_at = utc_now()
    await repo.commit()
    await repo.delete_generated_children(batch.id)
    await repo.commit()

    try:
        data = await download_authenticated_pdf(
            batch.source_public_id,
            settings.payslip_signed_url_seconds,
        )
        pattern = compile_pattern(settings.payslip_ippis_pattern)

        def _read() -> tuple[int, list]:
            return find_groups(data, pattern, max_pages=settings.payslip_max_pages)

        page_count, groups = await asyncio.to_thread(_read)
        numbers = list({group.ippis_number for group in groups if group.ippis_number})
        users = await repo.map_users_by_ippis(numbers)

        def _render():
            payslips, issues = classify_groups(groups, users)
            for draft in payslips:
                rendered = copy_pages(data, draft.indexes)
                draft.sha256 = hash_bytes(rendered)
                draft.file_size = len(rendered)
            return payslips, issues

        drafts, issues = await asyncio.to_thread(_render)
    except PdfRejected as exc:
        await _mark_failed(repo, batch_id, exc.message, STAGE_VALIDATE)
        return []
    except Exception:
        logger.exception("Payroll batch %s failed while reading the PDF", batch_id)
        await _mark_failed(repo, batch_id, "The payroll file could not be processed.", STAGE_SPLIT)
        raise

    fresh = await repo.get_batch(batch_id)
    if fresh is None or fresh.status == BATCH_CANCELLED:
        return []

    from src.payslips.models import Payslip, PayslipPageGroup

    upload_ids: list[uuid.UUID] = []
    for draft in drafts:
        row = Payslip(
            batch_id=fresh.id,
            user_id=draft.user_id,
            ippis_number=draft.ippis_number,
            page_start=draft.page_start,
            page_end=draft.page_end,
            sha256=draft.sha256,
            file_size=draft.file_size,
            status=draft.status,
        )
        repo.add(row)
        await repo.flush()
        if draft.status == PAYSLIP_GENERATED:
            upload_ids.append(row.id)
        elif draft.status == PAYSLIP_UNMATCHED:
            await repo.add_error(
                batch_id=fresh.id,
                stage=STAGE_MATCH,
                message=f"IPPIS {draft.ippis_number} does not match a staff record.",
                payslip_id=row.id,
            )

    for issue in issues:
        repo.add(
            PayslipPageGroup(
                batch_id=fresh.id,
                page_start=issue.page_start,
                page_end=issue.page_end,
                extracted_ippis=issue.extracted_ippis,
                reason=issue.reason,
            )
        )

    found = {draft.ippis_number for draft in drafts}
    found.update(issue.extracted_ippis for issue in issues if issue.extracted_ippis)
    staff = await repo.list_active_staff()
    missing = [person for person in staff if person.ippis_number not in found]
    for person in missing:
        await repo.add_error(
            batch_id=fresh.id,
            stage=STAGE_MISSING_STAFF,
            message=f"{person.full_name} ({person.ippis_number}) was not in the payroll file.",
        )

    fresh.page_count = page_count
    fresh.expected_staff_count = len(staff)
    fresh.missing_staff_count = len(missing)
    fresh.status = BATCH_PROCESSING_COMPLETED
    fresh.processing_finished_at = utc_now()
    await repo.refresh_counters(fresh)
    await repo.commit()
    return upload_ids


async def _mark_failed(repo: PayslipRepository, batch_id: uuid.UUID, message: str, stage: str) -> None:
    batch = await repo.get_batch(batch_id)
    if batch is None or batch.status == BATCH_CANCELLED:
        return
    batch.status = BATCH_PROCESSING_FAILED
    batch.processing_finished_at = utc_now()
    await repo.add_error(batch_id=batch.id, stage=stage, message=message)
    await repo.commit()


async def upload_one(
    repo: PayslipRepository,
    payslip_id: uuid.UUID,
    *,
    file_b64: str | None = None,
) -> str:
    """Upload one generated payslip. A second call does not upload again."""
    payslip = await repo.get_payslip(payslip_id)
    if payslip is None:
        return "missing"
    if payslip.cloudinary_public_id:
        return "skipped"
    if payslip.user_id is None or payslip.status in {PAYSLIP_UNMATCHED, PAYSLIP_DISCARDED, PAYSLIP_SUPERSEDED}:
        return "skipped"

    batch = payslip.batch
    try:
        if file_b64:
            rendered = base64.b64decode(file_b64)
        elif payslip.supersedes_id is not None:
            raise PdfRejected(
                "MISSING_FILE",
                "The corrected payslip file is no longer available. Upload it again.",
            )
        else:
            if not batch.source_public_id:
                raise PdfRejected("MISSING_SOURCE", "The consolidated PDF is no longer stored.")
            source = await download_authenticated_pdf(
                batch.source_public_id,
                settings.payslip_signed_url_seconds,
            )
            indexes = list(range(payslip.page_start - 1, payslip.page_end))
            rendered = await asyncio.to_thread(copy_pages, source, indexes)

        digest = hash_bytes(rendered)
        if payslip.sha256 and digest != payslip.sha256:
            raise PdfRejected(
                "HASH_MISMATCH",
                "The payslip no longer matches the file that was processed.",
            )
        public_id = payslip_public_id(
            batch.payroll_year,
            batch.payroll_month,
            payslip.ippis_number or "unknown",
            f"{batch.id}-v{payslip.version}",
        )
        filename = f"{payslip.ippis_number or 'payslip'}.pdf"
        try:
            await upload_authenticated_pdf(rendered, public_id, filename)
        except Exception as exc:
            if not asset_already_exists(exc):
                raise
            logger.info("Payslip asset %s already exists; recording it.", public_id)

        payslip.cloudinary_public_id = public_id
        payslip.file_size = len(rendered)
        payslip.sha256 = digest
        if payslip.supersedes_id is None:
            payslip.status = PAYSLIP_STORED
        else:
            payslip.status = PAYSLIP_PENDING_REPLACEMENT
        await repo.refresh_counters(batch)
        await repo.commit()
        return "stored"
    except PdfRejected as exc:
        await _record_upload_failure(repo, payslip, exc.message)
        return "failed"
    except Exception:
        logger.exception("Payslip %s failed to upload", payslip_id)
        await _record_upload_failure(repo, payslip, "The payslip could not be stored.")
        raise


async def _record_upload_failure(repo: PayslipRepository, payslip, message: str) -> None:
    payslip.status = PAYSLIP_UPLOAD_FAILED
    await repo.add_error(
        batch_id=payslip.batch_id,
        stage=STAGE_UPLOAD,
        message=message,
        payslip_id=payslip.id,
    )
    await repo.refresh_counters(payslip.batch)
    await repo.commit()


async def retry_failed_uploads(repo: PayslipRepository) -> list[uuid.UUID]:
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.payslip_upload_stuck_minutes)
    rows = await repo.failed_or_stuck_uploads(cutoff)
    ready: list[uuid.UUID] = []
    for payslip in rows:
        if payslip.supersedes_id is not None:
            continue
        if payslip.status == PAYSLIP_UPLOAD_FAILED:
            payslip.status = PAYSLIP_GENERATED
        ready.append(payslip.id)
    if ready:
        await repo.commit()
    return ready


async def purge_batch_files(repo: PayslipRepository, batch_id: uuid.UUID) -> None:
    batch = await repo.get_batch(batch_id)
    if batch is None:
        return
    if batch.source_public_id:
        await delete_cloudinary_asset(
            batch.source_public_id,
            resource_type="raw",
            delivery_type="authenticated",
        )
        batch.source_public_id = None
        batch.source_purged_at = utc_now()
    for payslip in await repo.stored_payslips(batch.id):
        if payslip.cloudinary_public_id:
            await delete_cloudinary_asset(
                payslip.cloudinary_public_id,
                resource_type="raw",
                delivery_type="authenticated",
            )
            payslip.cloudinary_public_id = None
            payslip.purged_at = utc_now()
    await repo.commit()


async def cleanup_orphaned_assets(repo: PayslipRepository) -> int:
    """Delete authenticated files under alis/payslips that no row points at."""
    known = await repo.known_public_ids()
    assets = await list_authenticated_raw("alis/payslips/")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    removed = 0
    for asset in assets:
        public_id = asset.get("public_id")
        if not public_id or public_id in known:
            continue
        created = _cloudinary_time(asset.get("created_at"))
        if created is not None and created > cutoff:
            continue
        await delete_cloudinary_asset(public_id, resource_type="raw", delivery_type="authenticated")
        removed += 1
    return removed


async def archive_expired_batches(repo: PayslipRepository) -> list[uuid.UUID]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.payslip_retention_days)
    batches = await repo.batches_due_retention(cutoff)
    ids: list[uuid.UUID] = []
    for batch in batches:
        batch.status = "ARCHIVED"
        if batch.locked_at is None:
            batch.locked_at = utc_now()
        ids.append(batch.id)
    if ids:
        await repo.commit()
    return ids


def _cloudinary_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed
