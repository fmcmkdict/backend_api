"""Pydantic schemas for bulk user onboarding and batch tracking."""

from datetime import date, datetime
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
