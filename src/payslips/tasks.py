"""Taskiq tasks for payslip processing, storage, mail, and cleanup.

PDF work runs in the ``payslips`` queue. Uploads use ``payslip_uploads``.
Mail uses the existing ``emails`` queue. Maintenance uses ``scheduled``.
Each worker process listens to one queue via TASKIQ_QUEUE_NAME.
"""

from __future__ import annotations

import logging
import uuid

from src.core.database import asyncSessionLocal
from src.core.taskiq import broker
from src.payslips.repository import PayslipRepository

logger = logging.getLogger(__name__)


def _service(session):
    from src.payslips.service import PayslipService

    return PayslipService(PayslipRepository(session))


@broker.task(
    task_name="process_payroll_batch",
    queue_name="payslips",
    retry_on_error=True,
    retry_count=2,
)
async def process_payroll_batch(batch_id: str) -> None:
    logger.info("Processing payroll batch %s", batch_id)
    async with asyncSessionLocal() as session:
        await _service(session).execute_processing(uuid.UUID(batch_id))


@broker.task(
    task_name="upload_payslip_to_cloudinary",
    queue_name="payslip_uploads",
    retry_on_error=True,
    retry_count=5,
)
async def upload_payslip_to_cloudinary(payslip_id: str, file_b64: str | None = None) -> None:
    async with asyncSessionLocal() as session:
        await _service(session).execute_upload(uuid.UUID(payslip_id), file_b64)


@broker.task(
    task_name="send_payslip_notification",
    queue_name="emails",
    retry_on_error=True,
    retry_count=5,
)
async def send_payslip_notification(payslip_id: str, force: bool = False) -> None:
    async with asyncSessionLocal() as session:
        await _service(session).send_staff_notification(uuid.UUID(payslip_id), force=force)


@broker.task(
    task_name="notify_payslip_approvers",
    queue_name="emails",
    retry_on_error=True,
    retry_count=3,
)
async def notify_payslip_approvers(batch_id: str) -> None:
    async with asyncSessionLocal() as session:
        await _service(session).notify_approvers(uuid.UUID(batch_id))


@broker.task(
    task_name="notify_payslip_admins",
    queue_name="emails",
    retry_on_error=True,
    retry_count=3,
)
async def notify_payslip_admins(batch_id: str, succeeded: bool) -> None:
    async with asyncSessionLocal() as session:
        await _service(session).notify_admins(uuid.UUID(batch_id), succeeded=succeeded)


@broker.task(
    task_name="purge_payslip_batch_files",
    queue_name="scheduled",
    retry_on_error=True,
    retry_count=3,
)
async def purge_payslip_batch_files(batch_id: str) -> None:
    async with asyncSessionLocal() as session:
        await _service(session).purge(uuid.UUID(batch_id))


@broker.task(
    task_name="retry_failed_payslip_uploads",
    queue_name="scheduled",
    schedule=[{"cron": "*/15 * * * *"}],
)
async def retry_failed_payslip_uploads() -> None:
    async with asyncSessionLocal() as session:
        payslip_ids = await _service(session).retry_uploads()
    for payslip_id in payslip_ids:
        await upload_payslip_to_cloudinary.kiq(str(payslip_id))


@broker.task(
    task_name="retry_failed_payslip_emails",
    queue_name="scheduled",
    schedule=[{"cron": "*/15 * * * *"}],
)
async def retry_failed_payslip_emails() -> None:
    async with asyncSessionLocal() as session:
        payslip_ids = await _service(session).retry_emails()
    for payslip_id in payslip_ids:
        await send_payslip_notification.kiq(str(payslip_id), False)


@broker.task(
    task_name="cleanup_orphaned_payslip_assets",
    queue_name="scheduled",
    schedule=[{"cron": "15 2 * * *"}],
)
async def cleanup_orphaned_payslip_assets() -> None:
    async with asyncSessionLocal() as session:
        removed = await _service(session).cleanup_orphans()
    logger.info("Removed %s orphaned payslip asset(s)", removed)


@broker.task(
    task_name="archive_expired_payslip_batches",
    queue_name="scheduled",
    schedule=[{"cron": "45 3 * * *"}],
)
async def archive_expired_payslip_batches() -> None:
    async with asyncSessionLocal() as session:
        batch_ids = await _service(session).run_retention()
    for batch_id in batch_ids:
        await purge_payslip_batch_files.kiq(str(batch_id))
