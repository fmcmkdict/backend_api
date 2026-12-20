"""Request and response models for the payslip API."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BatchRead(BaseModel):
    id: uuid.UUID
    payroll_year: int
    payroll_month: int
    description: str | None = None
    original_filename: str
    file_size: int
    page_count: int
    sha256: str
    status: str
    staff_matched: int
    unmatched: int
    duplicates: int
    upload_failed: int
    pages_unassigned: int
    missing_staff_count: int
    expected_staff_count: int | None = None
    uploaded_by_id: int | None = None
    published_by_id: int | None = None
    replaces_batch_id: uuid.UUID | None = None
    submitted_at: datetime | None = None
    published_at: datetime | None = None
    locked_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PageGroupRead(BaseModel):
    id: uuid.UUID
    page_start: int
    page_end: int
    extracted_ippis: str | None = None
    reason: str
    resolution: str

    model_config = ConfigDict(from_attributes=True)


class ApprovalRead(BaseModel):
    id: uuid.UUID
    action: str
    actor_id: int | None = None
    actor_label: str
    reason: str | None = None
    payslip_id: uuid.UUID | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ErrorRead(BaseModel):
    id: uuid.UUID
    stage: str
    message: str
    payslip_id: uuid.UUID | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PayslipRead(BaseModel):
    id: uuid.UUID
    batch_id: uuid.UUID
    user_id: int | None = None
    ippis_number: str | None = None
    page_start: int
    page_end: int
    sha256: str | None = None
    file_size: int | None = None
    status: str
    version: int
    payroll_year: int | None = None
    payroll_month: int | None = None
    published_at: datetime | None = None
    available: bool = False
    email_status: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BatchDetail(BatchRead):
    groups: list[PageGroupRead] = []
    approvals: list[ApprovalRead] = []
    errors: list[ErrorRead] = []
    payslips: list[PayslipRead] = []
    payslip_total: int = 0


class BatchPage(BaseModel):
    items: list[BatchRead]
    total: int
    page: int
    page_size: int


class PayslipPage(BaseModel):
    items: list[PayslipRead]
    total: int
    page: int
    page_size: int


class PayslipList(BaseModel):
    """An unpaginated set of payslips, used by the staff-facing endpoint."""

    items: list[PayslipRead]
    total: int


class ProgressRead(BaseModel):
    batch_id: uuid.UUID
    status: str
    page_count: int
    staff_matched: int
    unmatched: int
    duplicates: int
    upload_failed: int
    pages_unassigned: int
    missing_staff_count: int
    expected_staff_count: int | None = None
    stored: int = 0
    published: int = 0


class AssignGroupRequest(BaseModel):
    ippis_number: str = Field(min_length=5, max_length=20)


class ReasonRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class NotificationPreference(BaseModel):
    payslip_email_opt_in: bool


class NotificationPreferenceRead(BaseModel):
    payslip_email_opt_in: bool
