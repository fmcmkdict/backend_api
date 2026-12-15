"""Payroll batch and payslip tables.

Primary keys are UUIDs so a download link cannot be guessed by counting
integer ids. They still point at ``users.id``, which stays an integer.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base
from src.payslips.constants import (
    BATCH_UPLOADED,
    GROUP_OPEN,
    NOTICE_PENDING,
    PAYSLIP_GENERATED,
)

if TYPE_CHECKING:
    from src.models.user import User


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PayslipBatch(Base):
    """One consolidated payroll PDF and the workflow around it."""

    __tablename__ = "payslip_batches"
    __table_args__ = (
        CheckConstraint(
            "payroll_month >= 1 AND payroll_month <= 12",
            name="payroll_month_range",
        ),
        CheckConstraint(
            "payroll_year >= 2000 AND payroll_year <= 2100",
            name="payroll_year_range",
        ),
        Index("ix_payslip_batches_period", "payroll_year", "payroll_month"),
        # One in-progress batch per month. Published rows use the other index
        # so a replacement can be prepared without hiding the live payslips.
        Index(
            "uq_payslip_batches_inflight_period",
            "payroll_year",
            "payroll_month",
            unique=True,
            postgresql_where=text(
                "status IN ('UPLOADED', 'PROCESSING', 'PROCESSING_FAILED', "
                "'PROCESSING_COMPLETED', 'PENDING_APPROVAL', 'APPROVED')"
            ),
        ),
        Index(
            "uq_payslip_batches_published_period",
            "payroll_year",
            "payroll_month",
            unique=True,
            postgresql_where=text("status = 'PUBLISHED'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    payroll_year: Mapped[int] = mapped_column(Integer, nullable=False)
    payroll_month: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_public_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default=BATCH_UPLOADED,
        server_default=text("'UPLOADED'"),
        index=True,
    )
    staff_matched: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    unmatched: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    duplicates: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    upload_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    pages_unassigned: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    missing_staff_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    expected_staff_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    published_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    replaces_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_batches.id", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
        nullable=False,
    )

    uploader: Mapped[User | None] = relationship(foreign_keys=[uploaded_by_id], lazy="selectin")
    publisher: Mapped[User | None] = relationship(foreign_keys=[published_by_id], lazy="selectin")
    replaces: Mapped[PayslipBatch | None] = relationship(
        remote_side="PayslipBatch.id",
        foreign_keys=[replaces_batch_id],
        lazy="noload",
    )
    payslips: Mapped[list[Payslip]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        lazy="noload",
    )
    groups: Mapped[list[PayslipPageGroup]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    errors: Mapped[list[PayslipProcessingError]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        lazy="noload",
    )
    approvals: Mapped[list[PayslipApproval]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="PayslipApproval.created_at",
    )

    def __repr__(self) -> str:
        return f"<PayslipBatch {self.payroll_year}-{self.payroll_month} {self.status}>"


class Payslip(Base):
    """One staff member's payslip inside a batch."""

    __tablename__ = "payslips"
    __table_args__ = (
        CheckConstraint(
            "status <> 'PUBLISHED' OR user_id IS NOT NULL",
            name="published_has_user",
        ),
        CheckConstraint("page_end >= page_start AND page_start >= 1", name="page_range"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_payslips_user_status", "user_id", "status"),
        Index(
            "uq_payslips_batch_ippis_active",
            "batch_id",
            "ippis_number",
            unique=True,
            postgresql_where=text(
                "status NOT IN ('DUPLICATE', 'SUPERSEDED', 'DISCARDED', 'PENDING_REPLACEMENT') "
                "AND supersedes_id IS NULL "
                "AND ippis_number IS NOT NULL"
            ),
        ),
        Index(
            "uq_payslips_batch_ippis_published",
            "batch_id",
            "ippis_number",
            unique=True,
            postgresql_where=text("status = 'PUBLISHED' AND ippis_number IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    ippis_number: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cloudinary_public_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default=PAYSLIP_GENERATED,
        server_default=text("'GENERATED'"),
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslips.id", ondelete="SET NULL"),
        nullable=True,
    )
    replacement_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
        nullable=False,
    )

    batch: Mapped[PayslipBatch] = relationship(back_populates="payslips", lazy="selectin")
    staff: Mapped[User | None] = relationship(
        back_populates="payslips",
        foreign_keys=[user_id],
        lazy="selectin",
    )
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id], lazy="noload")
    supersedes: Mapped[Payslip | None] = relationship(
        remote_side="Payslip.id",
        foreign_keys=[supersedes_id],
        lazy="noload",
    )
    notifications: Mapped[list[PayslipNotification]] = relationship(
        back_populates="payslip",
        cascade="all, delete-orphan",
        lazy="noload",
    )

    def __repr__(self) -> str:
        return f"<Payslip {self.ippis_number} {self.status}>"


class PayslipPageGroup(Base):
    """Pages that are not yet a single clean staff payslip.

    Preamble pages, duplicate IPPIS numbers, and unreadable pages land here
    so a reviewer can assign or discard them before publish.
    """

    __tablename__ = "payslip_page_groups"
    __table_args__ = (
        CheckConstraint("page_end >= page_start AND page_start >= 1", name="page_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)
    extracted_ippis: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    resolution: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=GROUP_OPEN,
        server_default=text("'OPEN'"),
        index=True,
    )
    assigned_payslip_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslips.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
        nullable=False,
    )

    batch: Mapped[PayslipBatch] = relationship(back_populates="groups", lazy="noload")
    resolved_by: Mapped[User | None] = relationship(foreign_keys=[resolved_by_id], lazy="noload")


class PayslipProcessingError(Base):
    """A recorded processing or delivery problem. Rows are kept for audit."""

    __tablename__ = "payslip_processing_errors"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payslip_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslips.id", ondelete="SET NULL"),
        nullable=True,
    )
    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )

    batch: Mapped[PayslipBatch] = relationship(back_populates="errors", lazy="noload")


class PayslipApproval(Base):
    """Append-only decision. The actor name is copied so it survives user deletion."""

    __tablename__ = "payslip_approvals"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payslip_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslips.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_label: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )

    batch: Mapped[PayslipBatch] = relationship(back_populates="approvals", lazy="noload")
    actor: Mapped[User | None] = relationship(foreign_keys=[actor_id], lazy="noload")


class PayslipNotification(Base):
    """One outbound email. The unique keys stop a second automatic send."""

    __tablename__ = "payslip_notifications"
    __table_args__ = (
        CheckConstraint(
            "payslip_id IS NOT NULL OR batch_id IS NOT NULL",
            name="has_target",
        ),
        Index(
            "uq_payslip_notifications_payslip_kind",
            "payslip_id",
            "kind",
            unique=True,
            postgresql_where=text("payslip_id IS NOT NULL"),
        ),
        Index(
            "uq_payslip_notifications_batch_kind_email",
            "batch_id",
            "kind",
            "recipient_email",
            unique=True,
            postgresql_where=text("payslip_id IS NULL"),
        ),
        Index("ix_payslip_notifications_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    payslip_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslips.id", ondelete="CASCADE"),
        nullable=True,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_batches.id", ondelete="CASCADE"),
        nullable=True,
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    recipient_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=NOTICE_PENDING,
        server_default=text("'PENDING'"),
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
        nullable=False,
    )

    payslip: Mapped[Payslip | None] = relationship(back_populates="notifications", lazy="noload")
    attempts: Mapped[list[PayslipDeliveryAttempt]] = relationship(
        back_populates="notification",
        cascade="all, delete-orphan",
        lazy="noload",
    )


class PayslipDeliveryAttempt(Base):
    """One try against the Mailtrap API."""

    __tablename__ = "payslip_delivery_attempts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    notification_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_notifications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    success: Mapped[bool] = mapped_column(nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )

    notification: Mapped[PayslipNotification] = relationship(back_populates="attempts", lazy="noload")


class PayslipAuditLog(Base):
    """Who viewed, downloaded, approved, published, or replaced a payslip."""

    __tablename__ = "payslip_audit_logs"
    __table_args__ = (Index("ix_payslip_audit_logs_created", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslip_batches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    payslip_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payslips.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )

    actor: Mapped[User | None] = relationship(foreign_keys=[actor_id], lazy="noload")
