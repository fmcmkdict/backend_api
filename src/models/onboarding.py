"""Models for tracking bulk user onboarding batches and row-level errors."""

from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base

if TYPE_CHECKING:
    from src.models.user import User


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class OnboardingBatch(Base):
    __tablename__ = "onboarding_batches"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    cloudinary_public_id: Mapped[str] = mapped_column(String(255), nullable=False)
    cloudinary_file_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_report_public_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_report_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    credentials_report_public_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    credentials_report_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    status: Mapped[str] = mapped_column(
        String(50), default="PENDING", nullable=False, index=True
    )  # PENDING, PROCESSING, COMPLETED, COMPLETED_WITH_ERRORS, FAILED

    total_records: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failure_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_purged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    uploader: Mapped["User | None"] = relationship("User", lazy="selectin")
    errors: Mapped[list["OnboardingError"]] = relationship(
        "OnboardingError",
        back_populates="batch",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<OnboardingBatch id={self.id} status={self.status} success={self.success_count} failed={self.failure_count}>"


class OnboardingError(Base):
    __tablename__ = "onboarding_errors"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("onboarding_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    row_identifier: Mapped[str | None] = mapped_column(String(100), nullable=True)
    field_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    batch: Mapped["OnboardingBatch"] = relationship("OnboardingBatch", back_populates="errors")

    def __repr__(self) -> str:
        return f"<OnboardingError row={self.row_number} field={self.field_name}>"
