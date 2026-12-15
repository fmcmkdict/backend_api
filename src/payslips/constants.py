"""Statuses, permissions, and other fixed values for the payslip module.

Permissions are stored in the ``permissions`` table (see the Alembic seed).
Routes accept the specific permission or ``payslip:manage``, which is the
administrator superset. Staff self-service does not need a permission: the
API uses the authenticated user id.
"""

from __future__ import annotations

# Batch lifecycle. SUPERSEDED is a published batch replaced by a newer one.
BATCH_UPLOADED = "UPLOADED"
BATCH_PROCESSING = "PROCESSING"
BATCH_PROCESSING_FAILED = "PROCESSING_FAILED"
BATCH_PROCESSING_COMPLETED = "PROCESSING_COMPLETED"
BATCH_PENDING_APPROVAL = "PENDING_APPROVAL"
BATCH_APPROVED = "APPROVED"
BATCH_REJECTED = "REJECTED"
BATCH_PUBLISHED = "PUBLISHED"
BATCH_CANCELLED = "CANCELLED"
BATCH_ARCHIVED = "ARCHIVED"
BATCH_SUPERSEDED = "SUPERSEDED"

# A second upload for the same month is rejected while one of these exists.
IN_FLIGHT_BATCH_STATUSES = (
    BATCH_UPLOADED,
    BATCH_PROCESSING,
    BATCH_PROCESSING_FAILED,
    BATCH_PROCESSING_COMPLETED,
    BATCH_PENDING_APPROVAL,
    BATCH_APPROVED,
)

REPROCESSABLE_BATCH_STATUSES = (
    BATCH_UPLOADED,
    BATCH_PROCESSING,
    BATCH_PROCESSING_FAILED,
)

EDITABLE_BATCH_STATUSES = (
    BATCH_PROCESSING_COMPLETED,
    BATCH_REJECTED,
)

# Individual document lifecycle.
PAYSLIP_GENERATED = "GENERATED"
PAYSLIP_STORED = "STORED"
PAYSLIP_UNMATCHED = "UNMATCHED"
PAYSLIP_DUPLICATE = "DUPLICATE"
PAYSLIP_UPLOAD_FAILED = "UPLOAD_FAILED"
PAYSLIP_PENDING_REPLACEMENT = "PENDING_REPLACEMENT"
PAYSLIP_PUBLISHED = "PUBLISHED"
PAYSLIP_SUPERSEDED = "SUPERSEDED"
PAYSLIP_DISCARDED = "DISCARDED"

# These block submit and publish until a reviewer fixes or discards them.
BLOCKING_PAYSLIP_STATUSES = (
    PAYSLIP_GENERATED,
    PAYSLIP_UNMATCHED,
    PAYSLIP_DUPLICATE,
    PAYSLIP_UPLOAD_FAILED,
)

GROUP_OPEN = "OPEN"
GROUP_ASSIGNED = "ASSIGNED"
GROUP_DISCARDED = "DISCARDED"

GROUP_PREAMBLE = "PREAMBLE"
GROUP_DUPLICATE = "DUPLICATE"
GROUP_UNREADABLE = "UNREADABLE"

APPROVAL_SUBMITTED = "SUBMITTED"
APPROVAL_APPROVED = "APPROVED"
APPROVAL_REJECTED = "REJECTED"

NOTICE_STAFF_PUBLISHED = "STAFF_PUBLISHED"
NOTICE_APPROVER_PENDING = "APPROVER_PENDING"
NOTICE_ADMIN_OUTCOME = "ADMIN_PROCESSING"

NOTICE_PENDING = "PENDING"
NOTICE_SENT = "SENT"
NOTICE_FAILED = "FAILED"
NOTICE_SKIPPED = "SKIPPED"

AUDIT_VIEW = "VIEW"
AUDIT_DOWNLOAD = "DOWNLOAD"
AUDIT_APPROVE = "APPROVE"
AUDIT_REJECT = "REJECT"
AUDIT_PUBLISH = "PUBLISH"
AUDIT_REPLACE = "REPLACE"
AUDIT_EMAIL = "EMAIL"
AUDIT_ARCHIVE = "ARCHIVE"
AUDIT_SUBMIT = "SUBMIT"
AUDIT_CANCEL = "CANCEL"
AUDIT_DELETE = "DELETE"

STAGE_VALIDATE = "VALIDATE"
STAGE_SPLIT = "SPLIT"
STAGE_MATCH = "MATCH"
STAGE_UPLOAD = "UPLOAD"
STAGE_EMAIL = "EMAIL"
STAGE_MISSING_STAFF = "MISSING_STAFF"

PAYSLIP_PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("payslip:upload", "Upload a consolidated payroll PDF"),
    ("payslip:view_all", "View every payroll batch and payslip"),
    ("payslip:view_own", "View own published payslips (staff self-service is also allowed without this)"),
    ("payslip:process", "Start or retry payroll PDF processing"),
    ("payslip:review", "Resolve unidentified pages and submit a batch for approval"),
    ("payslip:approve", "Approve a payroll batch or a single-payslip replacement"),
    ("payslip:approve_own", "Approve or publish a batch the same user uploaded"),
    ("payslip:reject", "Reject a payroll batch"),
    ("payslip:publish", "Publish an approved payroll batch to staff"),
    ("payslip:download", "Download any payslip through the admin API"),
    ("payslip:email", "Resend a payslip notification email"),
    ("payslip:archive", "Archive a payroll period and remove stored files"),
    ("payslip:delete", "Delete a cancelled or failed payroll batch"),
    ("payslip:replace", "Replace one published payslip with a corrected PDF"),
    ("payslip:manage", "All payslip administrative actions"),
)

MONTH_NAMES = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
