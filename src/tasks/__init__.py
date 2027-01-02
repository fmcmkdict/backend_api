"""Import all Taskiq tasks so they are registered with the broker on worker startup."""

from src.payslips.tasks import (
    archive_expired_payslip_batches,
    cleanup_orphaned_payslip_assets,
    notify_payslip_admins,
    notify_payslip_approvers,
    process_payroll_batch,
    purge_payslip_batch_files,
    retry_failed_payslip_emails,
    retry_failed_payslip_uploads,
    send_payslip_notification,
    upload_payslip_to_cloudinary,
)
from src.tasks.email import send_activation_email
from src.tasks.onboarding import process_bulk_onboarding, sync_locale_mappings
from src.tasks.scheduled import purge_stale_onboarding_files

__all__ = [
    "send_activation_email",
    "process_bulk_onboarding",
    "sync_locale_mappings",
    "purge_stale_onboarding_files",
    "process_payroll_batch",
    "upload_payslip_to_cloudinary",
    "send_payslip_notification",
    "notify_payslip_approvers",
    "notify_payslip_admins",
    "purge_payslip_batch_files",
    "retry_failed_payslip_uploads",
    "retry_failed_payslip_emails",
    "cleanup_orphaned_payslip_assets",
    "archive_expired_payslip_batches",
]
