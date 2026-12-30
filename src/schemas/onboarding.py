"""Pydantic schemas for bulk user onboarding and batch tracking."""

from datetime import date, datetime
from enum import StrEnum
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class BulkUserRow(BaseModel):
    sur_name: str = Field(min_length=2, max_length=100)
    first_name: str = Field(min_length=2, max_length=100)
    other_name: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    username: str = Field(min_length=2, max_length=50)
    ippis_number: str = Field(min_length=3, max_length=100)
    sex: str | None = Field(default=None, max_length=10)
    file_number: str | None = Field(default=None, max_length=100)
    designation: str | None = Field(default=None, max_length=100)
    educational_qualification: str | None = Field(default=None, max_length=100)
    salary_structure: str | None = Field(default=None, max_length=100)
    department_name: str | None = Field(default=None, max_length=100)
    unit_name: str | None = Field(default=None, max_length=100)
    state_of_origin: str | None = Field(default=None, max_length=100)
    local_govt: str | None = Field(default=None, max_length=100)
    date_of_birth: datetime | date | None = None
    date_of_first_appointment: datetime | date | None = None
    date_of_confirmation: datetime | date | None = None
    date_of_last_promotion: datetime | date | None = None
    pfa: str | None = Field(default=None, max_length=150)
    pfa_pin: str | None = Field(default=None, max_length=50)

    @field_validator("ippis_number")
    @classmethod
    def validate_ippis(cls, v: str) -> str:
        cleaned = str(v).strip()
        if not cleaned:
            raise ValueError("IPPIS number cannot be empty or whitespace.")
        return cleaned

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = str(v).strip().lower()
        if len(cleaned) < 2:
            raise ValueError("Username must be at least 2 characters.")
        return cleaned


class OnboardingErrorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    row_number: int
    row_identifier: str | None = None
    field_name: str | None = None
    error_message: str
    created_at: datetime


class OnboardingBatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    uploaded_by_id: int | None = None
    original_filename: str
    status: str
    total_records: int
    success_count: int
    failure_count: int
    cloudinary_file_url: str | None = None
    error_report_url: str | None = None
    credentials_report_url: str | None = None
    is_purged: bool
    created_at: datetime
    completed_at: datetime | None = None


class OnboardingBatchDetail(OnboardingBatchRead):
    errors: list[OnboardingErrorRead] = []


class BulkUploadResponse(BaseModel):
    batch_id: int
    status: str
    filename: str
    message: str


class ActivationStatus(StrEnum):
    PASSWORD_CHANGE_REQUIRED = "PASSWORD_CHANGE_REQUIRED"
    PASSWORD_EXPIRED = "PASSWORD_EXPIRED"
    SETUP_COMPLETE = "SETUP_COMPLETE"
    PENDING = "PENDING"
    ACTIVATED = "ACTIVATED"
    EXPIRED = "EXPIRED"
    NOT_REQUIRED = "NOT_REQUIRED"
    UNKNOWN = "UNKNOWN"


class ActivationRead(BaseModel):
    user_id: int
    username: str
    email: str | None
    batch_id: int | None
    is_active: bool
    activation_method: str
    must_change_password: bool
    temporary_password_expires_at: datetime | None
    temporary_password_claimed_at: datetime | None
    activation_status: ActivationStatus
    activation_issued_at: datetime | None
    activation_sent_at: datetime | None
    activation_expires_at: datetime | None
    activated_at: datetime | None
    has_valid_token: bool


class ActivationPage(BaseModel):
    total: int
    items: list[ActivationRead]


class ActivationSummary(BaseModel):
    total_accounts: int
    email_activation_required: int
    password_change_required: int
    password_expired: int
    setup_complete: int
    activated: int
    pending: int
    expired: int
    not_required: int
    unknown: int
    valid_outstanding_tokens: int
    activation_rate: float | None


class ActivationResend(BaseModel):
    message: str
    user_id: int
    issued_at: datetime
    expires_at: datetime


class RecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=5, max_length=500, description="Case reference or reason. Exclude credentials.")
    identity_verified: bool = Field(strict=True)
    legacy_reviewed: bool = Field(False, strict=True, description="Confirm first-time setup review for UNKNOWN accounts.")


class ChangeActivationEmail(RecoveryRequest):
    email: EmailStr = Field(max_length=255)


class TemporaryPasswordIssued(BaseModel):
    user_id: int
    temporary_password: str
    expires_at: datetime
    must_change_password: bool
