"""Payroll workflow. Routes stay thin; this module decides what is allowed."""

from __future__ import annotations

import asyncio
import base64
import logging
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from src.core.config import settings
from src.core.email import mailtrap_client
from src.core.storage import (
    asset_already_exists,
    download_authenticated_pdf,
    source_public_id,
    upload_authenticated_pdf,
)
from src.models.user import User
from src.payslips.constants import (
    APPROVAL_APPROVED,
    APPROVAL_REJECTED,
    APPROVAL_SUBMITTED,
    AUDIT_APPROVE,
    AUDIT_ARCHIVE,
    AUDIT_CANCEL,
    AUDIT_DELETE,
    AUDIT_DOWNLOAD,
    AUDIT_EMAIL,
    AUDIT_PUBLISH,
    AUDIT_REJECT,
    AUDIT_REPLACE,
    AUDIT_SUBMIT,
    AUDIT_VIEW,
    BATCH_APPROVED,
    BATCH_ARCHIVED,
    BATCH_CANCELLED,
    BATCH_PENDING_APPROVAL,
    BATCH_PROCESSING_COMPLETED,
    BATCH_PROCESSING_FAILED,
    BATCH_PUBLISHED,
    BATCH_REJECTED,
    BATCH_SUPERSEDED,
    BATCH_UPLOADED,
    EDITABLE_BATCH_STATUSES,
    GROUP_ASSIGNED,
    GROUP_DISCARDED,
    GROUP_OPEN,
    NOTICE_ADMIN_OUTCOME,
    NOTICE_APPROVER_PENDING,
    NOTICE_FAILED,
    NOTICE_SENT,
    NOTICE_SKIPPED,
    NOTICE_STAFF_PUBLISHED,
    PAYSLIP_DISCARDED,
    PAYSLIP_GENERATED,
    PAYSLIP_PENDING_REPLACEMENT,
    PAYSLIP_PUBLISHED,
    PAYSLIP_STORED,
    PAYSLIP_SUPERSEDED,
    PAYSLIP_UNMATCHED,
)
from src.payslips.models import Payslip, PayslipBatch, PayslipDeliveryAttempt, PayslipNotification, utc_now
from src.payslips.notifications import (
    admin_outcome_message,
    approver_waiting_message,
    staff_published_message,
)
from src.payslips.pdf import PdfRejected, copy_pages, hash_bytes, normalise_ippis, validate_pdf
from src.payslips.processing import (
    archive_expired_batches,
    cleanup_orphaned_assets,
    purge_batch_files,
    retry_failed_uploads,
    run_processing,
    upload_one,
)
from src.payslips.repository import PayslipRepository
from src.payslips.rules import may_decide_own_batch, publish_block_reasons
from src.payslips.schemas import (
    ApprovalRead,
    BatchDetail,
    BatchPage,
    BatchRead,
    ErrorRead,
    PageGroupRead,
    PayslipPage,
    PayslipRead,
    ProgressRead,
)

logger = logging.getLogger(__name__)

_LOCKED = {BATCH_PUBLISHED, BATCH_ARCHIVED, BATCH_SUPERSEDED, BATCH_CANCELLED}
_DELETABLE = {BATCH_CANCELLED, BATCH_PROCESSING_FAILED, BATCH_REJECTED}
_PDF_TYPES = {"application/pdf", "application/octet-stream", "binary/octet-stream", ""}


def clamp_page(page: int, page_size: int) -> tuple[int, int]:
    safe_page = page if page >= 1 else 1
    safe_size = page_size if page_size >= 1 else 20
    return safe_page, min(safe_size, 100)


def actor_label(user: User) -> str:
    return f"{user.full_name()} ({user.id})"


class PayslipService:
    def __init__(self, repo: PayslipRepository) -> None:
        self.repo = repo

    async def create_batch(
        self,
        actor: User,
        upload: UploadFile,
        *,
        payroll_year: int,
        payroll_month: int,
        description: str | None,
        replaces_batch_id: uuid.UUID | None,
        ip: str | None,
    ) -> PayslipBatch:
        self._check_period(payroll_year, payroll_month)
        data, filename = await self._read_pdf(upload)
        try:
            page_count = await asyncio.to_thread(
                validate_pdf, data, max_pages=settings.payslip_max_pages
            )
        except PdfRejected as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, exc.message) from exc

        if await self.repo.find_inflight(payroll_year, payroll_month) is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A payroll batch for this month is already in progress.",
            )
        published = await self.repo.find_published(payroll_year, payroll_month)
        if replaces_batch_id is None:
            if published is not None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "This payroll month is already published. Replace that batch explicitly.",
                )
        else:
            target = await self.repo.get_batch(replaces_batch_id)
            if target is None or target.status != BATCH_PUBLISHED:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    "You can only replace a published payroll batch.",
                )
            if target.payroll_year != payroll_year or target.payroll_month != payroll_month:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    "The replacement must use the same payroll month and year.",
                )
            if published is None or published.id != target.id:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "That batch is not the published batch for this month.",
                )

        batch_id = uuid.uuid4()
        public_id = source_public_id(str(batch_id))
        try:
            await upload_authenticated_pdf(data, public_id, filename)
        except Exception as exc:
            if not asset_already_exists(exc):
                logger.exception("Consolidated PDF upload failed")
                raise HTTPException(
                    status.HTTP_502_BAD_GATEWAY,
                    "The payroll file could not be stored. Try again.",
                ) from exc

        batch = PayslipBatch(
            id=batch_id,
            payroll_year=payroll_year,
            payroll_month=payroll_month,
            description=(description or "").strip() or None,
            original_filename=filename,
            file_size=len(data),
            page_count=page_count,
            sha256=hash_bytes(data),
            source_public_id=public_id,
            status=BATCH_UPLOADED,
            uploaded_by_id=actor.id,
        )
        self.repo.add(batch)
        await self.repo.add_audit(
            actor_id=actor.id,
            action="UPLOAD",
            batch_id=batch.id,
            ip=ip,
            detail=filename,
        )
        await self.repo.commit()
        await self._enqueue_process(batch.id)
        return batch

    async def list_batches(
        self,
        *,
        year: int | None,
        month: int | None,
        status_filter: str | None,
        page: int,
        page_size: int,
    ) -> BatchPage:
        page, page_size = clamp_page(page, page_size)
        rows, total = await self.repo.list_batches(
            year=year,
            month=month,
            status=status_filter,
            page=page,
            page_size=page_size,
        )
        return BatchPage(
            items=[BatchRead.model_validate(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def get_batch(
        self,
        batch_id: uuid.UUID,
        *,
        payslip_page: int = 1,
        payslip_page_size: int = 50,
    ) -> BatchDetail:
        batch = await self._require_batch(batch_id)
        payslip_page, payslip_page_size = clamp_page(payslip_page, payslip_page_size)
        payslips, total = await self.repo.list_batch_payslips(batch.id, payslip_page, payslip_page_size)
        emails = await self.repo.email_status_for([row.id for row in payslips])
        detail = BatchDetail.model_validate(batch)
        detail.groups = [PageGroupRead.model_validate(group) for group in batch.groups]
        detail.approvals = [ApprovalRead.model_validate(row) for row in batch.approvals]
        detail.errors = [ErrorRead.model_validate(row) for row in await self.repo.list_errors(batch.id)]
        detail.payslips = [self._payslip_read(row, emails.get(row.id)) for row in payslips]
        detail.payslip_total = total
        return detail

    async def progress(self, batch_id: uuid.UUID) -> ProgressRead:
        batch = await self._require_batch(batch_id)
        counts = await self.repo.status_counts(batch.id)
        return ProgressRead(
            batch_id=batch.id,
            status=batch.status,
            page_count=batch.page_count,
            staff_matched=batch.staff_matched,
            unmatched=batch.unmatched,
            duplicates=batch.duplicates,
            upload_failed=batch.upload_failed,
            pages_unassigned=batch.pages_unassigned,
            missing_staff_count=batch.missing_staff_count,
            expected_staff_count=batch.expected_staff_count,
            stored=counts.get(PAYSLIP_STORED, 0),
            published=counts.get(PAYSLIP_PUBLISHED, 0),
        )

    async def request_processing(self, batch_id: uuid.UUID) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status not in {BATCH_UPLOADED, BATCH_PROCESSING_FAILED}:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Processing can only be started for an uploaded or failed batch.",
            )
        await self._enqueue_process(batch.id)
        return batch

    async def execute_processing(self, batch_id: uuid.UUID) -> None:
        try:
            upload_ids = await run_processing(self.repo, batch_id)
        except Exception:
            await self.repo.rollback()
            await self._notify_admins(batch_id, succeeded=False)
            raise
        batch = await self.repo.get_batch(batch_id)
        if batch is None:
            return
        for payslip_id in upload_ids:
            await self._enqueue_upload(payslip_id)
        if batch.status == BATCH_PROCESSING_COMPLETED:
            await self._notify_admins(batch_id, succeeded=True)
        elif batch.status == BATCH_PROCESSING_FAILED:
            await self._notify_admins(batch_id, succeeded=False)

    async def assign_group(
        self,
        actor: User,
        batch_id: uuid.UUID,
        group_id: uuid.UUID,
        ippis_number: str,
    ) -> Payslip:
        batch = await self._editable_batch(batch_id)
        group = await self.repo.get_group(batch.id, group_id)
        if group is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Page group not found.")
        if group.resolution != GROUP_OPEN:
            raise HTTPException(status.HTTP_409_CONFLICT, "This page group is already resolved.")
        number = normalise_ippis(ippis_number)
        if number is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a valid IPPIS number.")
        staff = await self.repo.get_user_by_ippis(number)
        if staff is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "No staff record uses that IPPIS number. Discard the pages or correct the number.",
            )
        if await self.repo.active_payslip_for_ippis(batch.id, number) is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This batch already has a payslip for that IPPIS number.",
            )
        if not batch.source_public_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "The consolidated PDF is no longer stored.")
        source = await download_authenticated_pdf(
            batch.source_public_id,
            settings.payslip_signed_url_seconds,
        )
        indexes = list(range(group.page_start - 1, group.page_end))
        rendered = await asyncio.to_thread(copy_pages, source, indexes)
        payslip = Payslip(
            batch_id=batch.id,
            user_id=staff.id,
            created_by_id=actor.id,
            ippis_number=number,
            page_start=group.page_start,
            page_end=group.page_end,
            sha256=hash_bytes(rendered),
            file_size=len(rendered),
            status=PAYSLIP_GENERATED,
        )
        self.repo.add(payslip)
        await self.repo.flush()
        group.resolution = GROUP_ASSIGNED
        group.assigned_payslip_id = payslip.id
        group.resolved_by_id = actor.id
        group.extracted_ippis = number
        await self.repo.refresh_counters(batch)
        await self.repo.commit()
        await self._enqueue_upload(payslip.id)
        stored = await self.repo.get_payslip(payslip.id)
        return stored or payslip

    async def discard_group(self, actor: User, batch_id: uuid.UUID, group_id: uuid.UUID) -> None:
        batch = await self._editable_batch(batch_id)
        group = await self.repo.get_group(batch.id, group_id)
        if group is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Page group not found.")
        if group.resolution != GROUP_OPEN:
            raise HTTPException(status.HTTP_409_CONFLICT, "This page group is already resolved.")
        group.resolution = GROUP_DISCARDED
        group.resolved_by_id = actor.id
        await self.repo.refresh_counters(batch)
        await self.repo.commit()

    async def discard_payslip(self, batch_id: uuid.UUID, payslip_id: uuid.UUID) -> None:
        batch = await self._editable_batch(batch_id)
        payslip = await self._batch_payslip(batch.id, payslip_id)
        if payslip.status != PAYSLIP_UNMATCHED:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Only an unmatched payslip can be discarded.",
            )
        payslip.status = PAYSLIP_DISCARDED
        await self.repo.refresh_counters(batch)
        await self.repo.commit()

    async def rematch(self, batch_id: uuid.UUID) -> int:
        batch = await self._editable_batch(batch_id)
        rows = await self.repo.payslips_with_status(batch.id, PAYSLIP_UNMATCHED)
        linked = 0
        for payslip in rows:
            if not payslip.ippis_number:
                continue
            staff = await self.repo.get_user_by_ippis(payslip.ippis_number)
            if staff is None:
                continue
            payslip.user_id = staff.id
            payslip.status = PAYSLIP_GENERATED
            linked += 1
        await self.repo.refresh_counters(batch)
        await self.repo.commit()
        for payslip in rows:
            if payslip.status == PAYSLIP_GENERATED and payslip.cloudinary_public_id is None:
                await self._enqueue_upload(payslip.id)
        return linked

    async def submit(self, actor: User, batch_id: uuid.UUID, ip: str | None) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status not in {BATCH_PROCESSING_COMPLETED, BATCH_REJECTED}:
            raise HTTPException(status.HTTP_409_CONFLICT, "This batch is not ready to submit.")
        reasons = await self._blockers(batch)
        if reasons:
            raise HTTPException(status.HTTP_409_CONFLICT, " ".join(reasons))
        batch.status = BATCH_PENDING_APPROVAL
        batch.submitted_at = utc_now()
        await self.repo.add_approval(
            batch_id=batch.id,
            action=APPROVAL_SUBMITTED,
            actor_id=actor.id,
            actor_label=actor_label(actor),
        )
        await self.repo.add_audit(actor_id=actor.id, action=AUDIT_SUBMIT, batch_id=batch.id, ip=ip)
        await self.repo.commit()
        await self._enqueue_approvers(batch.id)
        return batch

    async def approve(self, actor: User, batch_id: uuid.UUID, ip: str | None) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status != BATCH_PENDING_APPROVAL:
            raise HTTPException(status.HTTP_409_CONFLICT, "This batch is not waiting for approval.")
        self._require_separate_duties(actor, batch)
        batch.status = BATCH_APPROVED
        await self.repo.add_approval(
            batch_id=batch.id,
            action=APPROVAL_APPROVED,
            actor_id=actor.id,
            actor_label=actor_label(actor),
        )
        await self.repo.add_audit(actor_id=actor.id, action=AUDIT_APPROVE, batch_id=batch.id, ip=ip)
        await self.repo.commit()
        return batch

    async def reject(self, actor: User, batch_id: uuid.UUID, reason: str, ip: str | None) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status != BATCH_PENDING_APPROVAL:
            raise HTTPException(status.HTTP_409_CONFLICT, "This batch is not waiting for approval.")
        self._require_separate_duties(actor, batch)
        batch.status = BATCH_REJECTED
        await self.repo.add_approval(
            batch_id=batch.id,
            action=APPROVAL_REJECTED,
            actor_id=actor.id,
            actor_label=actor_label(actor),
            reason=reason.strip(),
        )
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_REJECT,
            batch_id=batch.id,
            ip=ip,
            detail=reason.strip(),
        )
        await self.repo.commit()
        return batch

    async def publish(self, actor: User, batch_id: uuid.UUID, ip: str | None) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status != BATCH_APPROVED:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only an approved batch can be published.")
        self._require_separate_duties(actor, batch)
        reasons = await self._blockers(batch)
        if reasons:
            raise HTTPException(status.HTTP_409_CONFLICT, " ".join(reasons))
        if batch.replaces_batch_id is not None:
            previous = await self.repo.get_batch(batch.replaces_batch_id)
            if previous is not None and previous.status == BATCH_PUBLISHED:
                previous.status = BATCH_SUPERSEDED
                previous.locked_at = utc_now()
                for old in await self.repo.payslips_with_status(previous.id, PAYSLIP_PUBLISHED):
                    old.status = PAYSLIP_SUPERSEDED
                await self.repo.flush()
        now = utc_now()
        for payslip in await self.repo.payslips_with_status(batch.id, PAYSLIP_STORED):
            payslip.status = PAYSLIP_PUBLISHED
        batch.status = BATCH_PUBLISHED
        batch.published_at = now
        batch.published_by_id = actor.id
        batch.locked_at = now
        await self.repo.add_audit(actor_id=actor.id, action=AUDIT_PUBLISH, batch_id=batch.id, ip=ip)
        await self.repo.commit()
        for payslip in await self.repo.payslips_with_status(batch.id, PAYSLIP_PUBLISHED):
            await self._enqueue_staff_mail(payslip.id)
        return batch

    async def cancel(self, actor: User, batch_id: uuid.UUID, ip: str | None) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status in _LOCKED:
            raise HTTPException(status.HTTP_409_CONFLICT, "This batch can no longer be cancelled.")
        batch.status = BATCH_CANCELLED
        await self.repo.add_audit(actor_id=actor.id, action=AUDIT_CANCEL, batch_id=batch.id, ip=ip)
        await self.repo.commit()
        return batch

    async def delete_batch(self, actor: User, batch_id: uuid.UUID, ip: str | None) -> None:
        batch = await self._require_batch(batch_id)
        if batch.status not in _DELETABLE:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Only a cancelled, rejected, or failed batch can be deleted.",
            )
        if batch.source_public_id:
            from src.core.storage import delete_cloudinary_asset

            await delete_cloudinary_asset(
                batch.source_public_id,
                resource_type="raw",
                delivery_type="authenticated",
            )
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_DELETE,
            ip=ip,
            detail=f"Deleted batch {batch.id} for {batch.payroll_year}-{batch.payroll_month:02d}",
        )
        await self.repo.commit()
        await self.repo.delete(batch)
        await self.repo.commit()

    async def archive(self, actor: User, batch_id: uuid.UUID, reason: str, ip: str | None) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status != BATCH_PUBLISHED:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only a published batch can be archived.")
        batch.status = BATCH_ARCHIVED
        batch.locked_at = utc_now()
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_ARCHIVE,
            batch_id=batch.id,
            ip=ip,
            detail=reason.strip(),
        )
        await self.repo.commit()
        await self._enqueue_purge(batch.id)
        return batch

    async def list_mine(
        self,
        actor: User,
        *,
        year: int | None,
        month: int | None,
        page: int,
        page_size: int,
    ) -> PayslipPage:
        page, page_size = clamp_page(page, page_size)
        rows, total = await self.repo.list_my_payslips(
            actor.id, year=year, month=month, page=page, page_size=page_size
        )
        emails = await self.repo.email_status_for([row.id for row in rows])
        return PayslipPage(
            items=[self._payslip_read(row, emails.get(row.id)) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def get_for_actor(self, actor: User, payslip_id: uuid.UUID, *, admin: bool, ip: str | None) -> PayslipRead:
        payslip = await self._visible_payslip(actor, payslip_id, admin=admin)
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_VIEW,
            batch_id=payslip.batch_id,
            payslip_id=payslip.id,
            ip=ip,
        )
        await self.repo.commit()
        emails = await self.repo.email_status_for([payslip.id])
        return self._payslip_read(payslip, emails.get(payslip.id))

    async def download(
        self,
        actor: User,
        payslip_id: uuid.UUID,
        *,
        admin: bool,
        ip: str | None,
    ) -> tuple[bytes, str]:
        payslip = await self._visible_payslip(actor, payslip_id, admin=admin)
        if payslip.purged_at or not payslip.cloudinary_public_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "This payslip is no longer available.")
        data = await download_authenticated_pdf(
            payslip.cloudinary_public_id,
            settings.payslip_signed_url_seconds,
        )
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_DOWNLOAD,
            batch_id=payslip.batch_id,
            payslip_id=payslip.id,
            ip=ip,
        )
        await self.repo.commit()
        name = f"payslip-{payslip.ippis_number or payslip.id}.pdf"
        return data, name

    async def list_admin(
        self,
        *,
        year: int | None,
        month: int | None,
        status_filter: str | None,
        page: int,
        page_size: int,
    ) -> PayslipPage:
        page, page_size = clamp_page(page, page_size)
        rows, total = await self.repo.list_admin_payslips(
            year=year,
            month=month,
            status=status_filter,
            page=page,
            page_size=page_size,
        )
        emails = await self.repo.email_status_for([row.id for row in rows])
        return PayslipPage(
            items=[self._payslip_read(row, emails.get(row.id)) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def resend(self, actor: User, payslip_id: uuid.UUID, ip: str | None) -> None:
        payslip = await self.repo.get_payslip(payslip_id)
        if payslip is None or payslip.status != PAYSLIP_PUBLISHED:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Payslip not found.")
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_EMAIL,
            batch_id=payslip.batch_id,
            payslip_id=payslip.id,
            ip=ip,
            detail="resend",
        )
        await self.repo.commit()
        await self._enqueue_staff_mail(payslip.id, force=True)

    async def replace_payslip(
        self,
        actor: User,
        payslip_id: uuid.UUID,
        upload: UploadFile,
        reason: str,
        ip: str | None,
    ) -> Payslip:
        original = await self.repo.get_payslip(payslip_id)
        if original is None or original.status != PAYSLIP_PUBLISHED or original.purged_at:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Payslip not found.")
        if original.batch.status != BATCH_PUBLISHED:
            raise HTTPException(status.HTTP_409_CONFLICT, "This payroll period is locked.")
        data, _filename = await self._read_pdf(upload, max_bytes=10 * 1024 * 1024)
        try:
            pages = await asyncio.to_thread(validate_pdf, data, max_pages=settings.payslip_max_pages)
        except PdfRejected as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, exc.message) from exc
        replacement = Payslip(
            batch_id=original.batch_id,
            user_id=original.user_id,
            created_by_id=actor.id,
            ippis_number=original.ippis_number,
            page_start=1,
            page_end=pages,
            sha256=hash_bytes(data),
            file_size=len(data),
            status=PAYSLIP_PENDING_REPLACEMENT,
            version=original.version + 1,
            supersedes_id=original.id,
            replacement_reason=reason.strip(),
        )
        self.repo.add(replacement)
        await self.repo.flush()
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_REPLACE,
            batch_id=original.batch_id,
            payslip_id=replacement.id,
            ip=ip,
            detail=reason.strip(),
        )
        await self.repo.commit()
        await self._enqueue_upload(replacement.id, data)
        stored = await self.repo.get_payslip(replacement.id)
        return stored or replacement

    async def approve_replacement(self, actor: User, payslip_id: uuid.UUID, ip: str | None) -> Payslip:
        payslip = await self.repo.get_payslip(payslip_id)
        if payslip is None or payslip.status != PAYSLIP_PENDING_REPLACEMENT:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Replacement payslip not found.")
        if not payslip.cloudinary_public_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "The corrected file is not stored yet.")
        if payslip.created_by_id is not None and not may_decide_own_batch(actor, payslip.created_by_id):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "You cannot approve a payslip you replaced.",
            )
        original = await self.repo.get_payslip(payslip.supersedes_id) if payslip.supersedes_id else None
        if original is not None and original.status == PAYSLIP_PUBLISHED:
            original.status = PAYSLIP_SUPERSEDED
            await self.repo.flush()
        payslip.status = PAYSLIP_PUBLISHED
        await self.repo.add_approval(
            batch_id=payslip.batch_id,
            payslip_id=payslip.id,
            action=APPROVAL_APPROVED,
            actor_id=actor.id,
            actor_label=actor_label(actor),
            reason=payslip.replacement_reason,
        )
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_APPROVE,
            batch_id=payslip.batch_id,
            payslip_id=payslip.id,
            ip=ip,
        )
        await self.repo.commit()
        await self._enqueue_staff_mail(payslip.id)
        return payslip

    async def reject_replacement(
        self,
        actor: User,
        payslip_id: uuid.UUID,
        reason: str,
        ip: str | None,
    ) -> None:
        payslip = await self.repo.get_payslip(payslip_id)
        if payslip is None or payslip.status != PAYSLIP_PENDING_REPLACEMENT:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Replacement payslip not found.")
        if payslip.created_by_id is not None and not may_decide_own_batch(actor, payslip.created_by_id):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "You cannot reject a payslip you replaced.",
            )
        if payslip.cloudinary_public_id:
            from src.core.storage import delete_cloudinary_asset

            await delete_cloudinary_asset(
                payslip.cloudinary_public_id,
                resource_type="raw",
                delivery_type="authenticated",
            )
            payslip.cloudinary_public_id = None
        payslip.status = PAYSLIP_DISCARDED
        payslip.replacement_reason = reason.strip()
        await self.repo.add_approval(
            batch_id=payslip.batch_id,
            payslip_id=payslip.id,
            action=APPROVAL_REJECTED,
            actor_id=actor.id,
            actor_label=actor_label(actor),
            reason=reason.strip(),
        )
        await self.repo.add_audit(
            actor_id=actor.id,
            action=AUDIT_REJECT,
            batch_id=payslip.batch_id,
            payslip_id=payslip.id,
            ip=ip,
            detail=reason.strip(),
        )
        await self.repo.commit()

    async def set_email_preference(self, actor: User, enabled: bool) -> bool:
        actor.payslip_email_opt_in = enabled
        await self.repo.commit()
        return enabled

    async def send_staff_notification(self, payslip_id: uuid.UUID, *, force: bool = False) -> str:
        payslip = await self.repo.get_payslip(payslip_id)
        if payslip is None or payslip.status != PAYSLIP_PUBLISHED:
            return "skipped"
        notice = await self.repo.notification_for_payslip(payslip.id, NOTICE_STAFF_PUBLISHED)
        if notice is not None and notice.status == NOTICE_SENT and not force:
            return "skipped"
        staff = payslip.staff
        staff_email = staff.email.strip() if staff and staff.email else ""
        if notice is None:
            notice = PayslipNotification(
                payslip_id=payslip.id,
                batch_id=payslip.batch_id,
                kind=NOTICE_STAFF_PUBLISHED,
                recipient_email=staff_email or "missing@invalid",
                recipient_user_id=staff.id if staff else None,
            )
            self.repo.add(notice)
            await self.repo.flush()
        if staff is None or not staff_email:
            return await self._skip_notice(notice, "Staff member has no email address.")
        if not staff.payslip_email_opt_in:
            return await self._skip_notice(notice, "Staff member opted out of payslip email.")
        notice.recipient_email = staff_email
        subject, html, text = staff_published_message(
            staff.full_name(),
            payslip.batch.payroll_year,
            payslip.batch.payroll_month,
            str(payslip.id),
        )
        attachments = None
        if (
            settings.payslip_email_attach_pdf
            and payslip.cloudinary_public_id
            and payslip.purged_at is None
        ):
            content = await download_authenticated_pdf(
                payslip.cloudinary_public_id,
                settings.payslip_signed_url_seconds,
            )
            attachments = [(f"payslip-{payslip.ippis_number or 'staff'}.pdf", content, "application/pdf")]
        try:
            body = await mailtrap_client.send_email(
                to_email=staff_email,
                subject=subject,
                html_body=html,
                text_body=text,
                category="payslip",
                attachments=attachments,
            )
        except Exception as exc:
            notice.status = NOTICE_FAILED
            notice.attempt_count += 1
            notice.last_error = str(exc)[:2000]
            self.repo.add(
                PayslipDeliveryAttempt(
                    notification_id=notice.id,
                    success=False,
                    error_message=notice.last_error,
                )
            )
            await self.repo.commit()
            raise
        message_ids = body.get("message_ids") or []
        notice.status = NOTICE_SENT
        notice.sent_at = utc_now()
        notice.attempt_count += 1
        notice.last_error = None
        self.repo.add(
            PayslipDeliveryAttempt(
                notification_id=notice.id,
                success=True,
                provider_message_id=str(message_ids[0]) if message_ids else None,
            )
        )
        await self.repo.commit()
        return "sent"

    async def notify_approvers(self, batch_id: uuid.UUID) -> None:
        batch = await self.repo.get_batch(batch_id)
        if batch is None or batch.status != BATCH_PENDING_APPROVAL:
            return
        subject, html, text = approver_waiting_message(
            batch.payroll_year, batch.payroll_month, str(batch.id)
        )
        for user in await self.repo.users_with_permission("payslip:approve"):
            if not user.email:
                continue
            existing = await self.repo.batch_notice(batch.id, NOTICE_APPROVER_PENDING, user.email)
            if existing is not None and existing.status == NOTICE_SENT:
                continue
            notice = existing or PayslipNotification(
                batch_id=batch.id,
                kind=NOTICE_APPROVER_PENDING,
                recipient_email=user.email,
                recipient_user_id=user.id,
            )
            if existing is None:
                self.repo.add(notice)
                await self.repo.flush()
            await self._send_notice(notice, user.email, subject, html, text, "payslip-approval")

    async def notify_admins(self, batch_id: uuid.UUID, *, succeeded: bool) -> None:
        await self._notify_admins(batch_id, succeeded=succeeded)

    async def retry_uploads(self) -> list[uuid.UUID]:
        return await retry_failed_uploads(self.repo)

    async def retry_emails(self) -> list[uuid.UUID]:
        rows = await self.repo.failed_staff_notifications()
        return [row.payslip_id for row in rows if row.payslip_id]

    async def cleanup_orphans(self) -> int:
        return await cleanup_orphaned_assets(self.repo)

    async def run_retention(self) -> list[uuid.UUID]:
        return await archive_expired_batches(self.repo)

    async def purge(self, batch_id: uuid.UUID) -> None:
        await purge_batch_files(self.repo, batch_id)

    async def execute_upload(self, payslip_id: uuid.UUID, file_b64: str | None = None) -> str:
        return await upload_one(self.repo, payslip_id, file_b64=file_b64)

    async def _notify_admins(self, batch_id: uuid.UUID, *, succeeded: bool) -> None:
        batch = await self.repo.get_batch(batch_id)
        if batch is None:
            return
        if succeeded:
            detail = (
                f"Processing finished for {batch.payroll_year}-{batch.payroll_month:02d}. "
                f"Matched {batch.staff_matched}, unmatched {batch.unmatched}, "
                f"missing staff {batch.missing_staff_count}."
            )
        else:
            detail = f"Processing failed for {batch.payroll_year}-{batch.payroll_month:02d}."
        subject, html, text = admin_outcome_message(
            batch.payroll_year, batch.payroll_month, succeeded, detail
        )
        marker = "outcome:success" if succeeded else "outcome:failed"
        recipients = await self.repo.users_with_permission("payslip:manage")
        if batch.uploader and batch.uploader.email:
            recipients.append(batch.uploader)
        seen: set[str] = set()
        for user in recipients:
            if not user.email or user.email in seen:
                continue
            seen.add(user.email)
            existing = await self.repo.batch_notice(batch.id, NOTICE_ADMIN_OUTCOME, user.email)
            if existing is not None and existing.status == NOTICE_SENT and existing.last_error == marker:
                continue
            notice = existing or PayslipNotification(
                batch_id=batch.id,
                kind=NOTICE_ADMIN_OUTCOME,
                recipient_email=user.email,
                recipient_user_id=user.id,
            )
            if existing is None:
                self.repo.add(notice)
                await self.repo.flush()
            await self._send_notice(notice, user.email, subject, html, text, "payslip-admin")
            if notice.status == NOTICE_SENT:
                notice.last_error = marker
                await self.repo.commit()

    async def _send_notice(
        self,
        notice: PayslipNotification,
        email: str,
        subject: str,
        html: str,
        text: str,
        category: str,
    ) -> None:
        try:
            body = await mailtrap_client.send_email(
                to_email=email,
                subject=subject,
                html_body=html,
                text_body=text,
                category=category,
            )
        except Exception as exc:
            notice.status = NOTICE_FAILED
            notice.attempt_count += 1
            notice.last_error = str(exc)[:2000]
            self.repo.add(
                PayslipDeliveryAttempt(
                    notification_id=notice.id,
                    success=False,
                    error_message=notice.last_error,
                )
            )
            await self.repo.commit()
            logger.exception("Payslip notice to %s failed", email)
            return
        message_ids = body.get("message_ids") or []
        notice.status = NOTICE_SENT
        notice.sent_at = utc_now()
        notice.attempt_count += 1
        self.repo.add(
            PayslipDeliveryAttempt(
                notification_id=notice.id,
                success=True,
                provider_message_id=str(message_ids[0]) if message_ids else None,
            )
        )
        await self.repo.commit()

    async def _skip_notice(self, notice: PayslipNotification, message: str) -> str:
        notice.status = NOTICE_SKIPPED
        notice.last_error = message
        await self.repo.commit()
        return "skipped"

    async def _blockers(self, batch: PayslipBatch) -> list[str]:
        counts = await self.repo.status_counts(batch.id)
        open_groups = await self.repo.open_group_count(batch.id)
        return publish_block_reasons(open_groups, counts)

    def _require_separate_duties(self, actor: User, batch: PayslipBatch) -> None:
        if not may_decide_own_batch(actor, batch.uploaded_by_id):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "You cannot approve or publish a batch you uploaded.",
            )

    async def _require_batch(self, batch_id: uuid.UUID) -> PayslipBatch:
        batch = await self.repo.get_batch(batch_id)
        if batch is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Payroll batch not found.")
        return batch

    async def _editable_batch(self, batch_id: uuid.UUID) -> PayslipBatch:
        batch = await self._require_batch(batch_id)
        if batch.status not in EDITABLE_BATCH_STATUSES:
            raise HTTPException(status.HTTP_409_CONFLICT, "This payroll batch can no longer be changed.")
        return batch

    async def _batch_payslip(self, batch_id: uuid.UUID, payslip_id: uuid.UUID) -> Payslip:
        payslip = await self.repo.get_payslip(payslip_id)
        if payslip is None or payslip.batch_id != batch_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Payslip not found.")
        return payslip

    async def _visible_payslip(self, actor: User, payslip_id: uuid.UUID, *, admin: bool) -> Payslip:
        payslip = await self.repo.get_payslip(payslip_id)
        if payslip is None or payslip.status != PAYSLIP_PUBLISHED:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Payslip not found.")
        if not admin and payslip.user_id != actor.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Payslip not found.")
        return payslip

    async def _read_pdf(self, upload: UploadFile, *, max_bytes: int | None = None) -> tuple[bytes, str]:
        filename = Path(upload.filename or "payroll.pdf").name
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Upload a PDF file.")
        content_type = (upload.content_type or "").split(";")[0].strip().lower()
        if content_type not in _PDF_TYPES:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Upload a PDF file.")
        limit = max_bytes or settings.payslip_max_upload_bytes
        data = await upload.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The PDF is larger than the allowed size.")
        if not data.startswith(b"%PDF"):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is not a PDF.")
        return data, filename[:255]

    def _check_period(self, year: int, month: int) -> None:
        if not 1 <= month <= 12:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Payroll month must be between 1 and 12.")
        if not 2000 <= year <= 2100:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Payroll year is outside the supported range.")

    def _payslip_read(self, payslip: Payslip, email_status: str | None) -> PayslipRead:
        batch = payslip.batch
        available = (
            payslip.status == PAYSLIP_PUBLISHED
            and payslip.cloudinary_public_id is not None
            and payslip.purged_at is None
        )
        return PayslipRead(
            id=payslip.id,
            batch_id=payslip.batch_id,
            user_id=payslip.user_id,
            ippis_number=payslip.ippis_number,
            page_start=payslip.page_start,
            page_end=payslip.page_end,
            sha256=payslip.sha256,
            file_size=payslip.file_size,
            status=payslip.status,
            version=payslip.version,
            payroll_year=batch.payroll_year,
            payroll_month=batch.payroll_month,
            published_at=batch.published_at,
            available=available,
            email_status=email_status,
            created_at=payslip.created_at,
        )

    async def _enqueue_process(self, batch_id: uuid.UUID) -> None:
        from src.payslips.tasks import process_payroll_batch

        await self._kiq(process_payroll_batch, str(batch_id))

    async def _enqueue_upload(self, payslip_id: uuid.UUID, file_bytes: bytes | None = None) -> None:
        from src.payslips.tasks import upload_payslip_to_cloudinary

        payload = base64.b64encode(file_bytes).decode("ascii") if file_bytes else None
        await self._kiq(upload_payslip_to_cloudinary, str(payslip_id), payload)

    async def _enqueue_staff_mail(self, payslip_id: uuid.UUID, *, force: bool = False) -> None:
        from src.payslips.tasks import send_payslip_notification

        await self._kiq(send_payslip_notification, str(payslip_id), force)

    async def _enqueue_approvers(self, batch_id: uuid.UUID) -> None:
        from src.payslips.tasks import notify_payslip_approvers

        await self._kiq(notify_payslip_approvers, str(batch_id))

    async def _enqueue_purge(self, batch_id: uuid.UUID) -> None:
        from src.payslips.tasks import purge_payslip_batch_files

        await self._kiq(purge_payslip_batch_files, str(batch_id))

    async def _kiq(self, task, *args) -> None:
        try:
            await task.kiq(*args)
        except Exception:
            logger.exception("Could not queue payslip task %s", getattr(task, "task_name", task))
