"""Database access for payroll batches and payslips."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.permission import Permission
from src.models.role import Role
from src.models.user import User
from src.payslips.constants import (
    BATCH_PUBLISHED,
    GROUP_DUPLICATE,
    GROUP_OPEN,
    IN_FLIGHT_BATCH_STATUSES,
    NOTICE_FAILED,
    NOTICE_STAFF_PUBLISHED,
    PAYSLIP_DISCARDED,
    PAYSLIP_GENERATED,
    PAYSLIP_PUBLISHED,
    PAYSLIP_STORED,
    PAYSLIP_SUPERSEDED,
    PAYSLIP_UPLOAD_FAILED,
)
from src.payslips.models import (
    Payslip,
    PayslipApproval,
    PayslipAuditLog,
    PayslipBatch,
    PayslipNotification,
    PayslipPageGroup,
    PayslipProcessingError,
)


@dataclass(frozen=True)
class StaffIdentity:
    id: int
    ippis_number: str
    email: str | None
    full_name: str
    payslip_email_opt_in: bool


class PayslipRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def add(self, row: object) -> None:
        self.db.add(row)

    async def commit(self) -> None:
        await self.db.commit()

    async def rollback(self) -> None:
        await self.db.rollback()

    async def flush(self) -> None:
        await self.db.flush()

    async def refresh(self, row: object) -> None:
        await self.db.refresh(row)

    async def delete(self, row: object) -> None:
        await self.db.delete(row)

    async def get_batch(self, batch_id: uuid.UUID) -> PayslipBatch | None:
        result = await self.db.execute(select(PayslipBatch).where(PayslipBatch.id == batch_id))
        return result.scalar_one_or_none()

    async def find_inflight(self, year: int, month: int) -> PayslipBatch | None:
        result = await self.db.execute(
            select(PayslipBatch).where(
                PayslipBatch.payroll_year == year,
                PayslipBatch.payroll_month == month,
                PayslipBatch.status.in_(IN_FLIGHT_BATCH_STATUSES),
            )
        )
        return result.scalar_one_or_none()

    async def find_published(self, year: int, month: int) -> PayslipBatch | None:
        result = await self.db.execute(
            select(PayslipBatch).where(
                PayslipBatch.payroll_year == year,
                PayslipBatch.payroll_month == month,
                PayslipBatch.status == BATCH_PUBLISHED,
            )
        )
        return result.scalar_one_or_none()

    async def list_batches(
        self,
        *,
        year: int | None,
        month: int | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[PayslipBatch], int]:
        filters = []
        if year is not None:
            filters.append(PayslipBatch.payroll_year == year)
        if month is not None:
            filters.append(PayslipBatch.payroll_month == month)
        if status is not None:
            filters.append(PayslipBatch.status == status)
        total = await self.db.scalar(select(func.count()).select_from(PayslipBatch).where(*filters))
        result = await self.db.execute(
            select(PayslipBatch)
            .where(*filters)
            .order_by(PayslipBatch.payroll_year.desc(), PayslipBatch.payroll_month.desc(), PayslipBatch.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), int(total or 0)

    async def delete_generated_children(self, batch_id: uuid.UUID) -> None:
        """Remove a previous processing attempt so a retry starts clean.

        Approval history is kept. Cloudinary objects that were already created
        are left for the cleanup job if their public id is no longer referenced.
        """
        payslip_ids = select(Payslip.id).where(Payslip.batch_id == batch_id)
        await self.db.execute(
            delete(PayslipNotification).where(
                or_(
                    PayslipNotification.batch_id == batch_id,
                    PayslipNotification.payslip_id.in_(payslip_ids),
                )
            )
        )
        await self.db.execute(delete(PayslipPageGroup).where(PayslipPageGroup.batch_id == batch_id))
        await self.db.execute(
            delete(PayslipProcessingError).where(PayslipProcessingError.batch_id == batch_id)
        )
        await self.db.execute(delete(Payslip).where(Payslip.batch_id == batch_id))

    async def map_users_by_ippis(self, numbers: list[str]) -> dict[str, int]:
        """One query for the whole file, not one query per page."""
        if not numbers:
            return {}
        result = await self.db.execute(
            select(User.id, User.ippis_number).where(User.ippis_number.in_(numbers))
        )
        return {ippis: user_id for user_id, ippis in result.all() if ippis}

    async def get_user_by_ippis(self, ippis_number: str) -> User | None:
        result = await self.db.execute(select(User).where(User.ippis_number == ippis_number))
        return result.scalar_one_or_none()

    async def list_active_staff(self) -> list[StaffIdentity]:
        result = await self.db.execute(
            select(
                User.id,
                User.ippis_number,
                User.email,
                User.sur_name,
                User.first_name,
                User.other_name,
                User.payslip_email_opt_in,
            ).where(
                User.is_active.is_(True),
                User.ippis_number.is_not(None),
                User.ippis_number != "",
            )
        )
        staff: list[StaffIdentity] = []
        for row in result.all():
            names = [row.sur_name, row.first_name]
            if row.other_name:
                names.append(row.other_name)
            staff.append(
                StaffIdentity(
                    id=row.id,
                    ippis_number=row.ippis_number,
                    email=row.email,
                    full_name=" ".join(names),
                    payslip_email_opt_in=row.payslip_email_opt_in,
                )
            )
        return staff

    async def users_with_permission(self, permission_name: str) -> list[User]:
        via_role = await self.db.execute(
            select(User)
            .join(User.roles)
            .join(Role.permissions)
            .where(
                Permission.name == permission_name,
                User.is_active.is_(True),
                User.email.is_not(None),
            )
            .distinct()
        )
        supers = await self.db.execute(
            select(User).where(
                User.is_superuser.is_(True),
                User.is_active.is_(True),
                User.email.is_not(None),
            )
        )
        found: dict[int, User] = {}
        for user in list(via_role.scalars().all()) + list(supers.scalars().all()):
            if user.email:
                found[user.id] = user
        return list(found.values())

    async def get_payslip(self, payslip_id: uuid.UUID) -> Payslip | None:
        result = await self.db.execute(select(Payslip).where(Payslip.id == payslip_id))
        return result.scalar_one_or_none()

    async def get_group(self, batch_id: uuid.UUID, group_id: uuid.UUID) -> PayslipPageGroup | None:
        result = await self.db.execute(
            select(PayslipPageGroup).where(
                PayslipPageGroup.id == group_id,
                PayslipPageGroup.batch_id == batch_id,
            )
        )
        return result.scalar_one_or_none()

    async def active_payslip_for_ippis(
        self,
        batch_id: uuid.UUID,
        ippis_number: str,
    ) -> Payslip | None:
        result = await self.db.execute(
            select(Payslip).where(
                Payslip.batch_id == batch_id,
                Payslip.ippis_number == ippis_number,
                Payslip.status.notin_((PAYSLIP_SUPERSEDED, PAYSLIP_DISCARDED, "DUPLICATE")),
            )
        )
        return result.scalar_one_or_none()

    async def list_batch_payslips(
        self,
        batch_id: uuid.UUID,
        page: int,
        page_size: int,
    ) -> tuple[list[Payslip], int]:
        filters = (Payslip.batch_id == batch_id,)
        total = await self.db.scalar(select(func.count()).select_from(Payslip).where(*filters))
        result = await self.db.execute(
            select(Payslip)
            .where(*filters)
            .order_by(Payslip.ippis_number.asc().nulls_last(), Payslip.page_start.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), int(total or 0)

    async def status_counts(self, batch_id: uuid.UUID) -> dict[str, int]:
        result = await self.db.execute(
            select(Payslip.status, func.count())
            .where(Payslip.batch_id == batch_id)
            .group_by(Payslip.status)
        )
        return {status: count for status, count in result.all()}

    async def open_group_count(self, batch_id: uuid.UUID) -> int:
        total = await self.db.scalar(
            select(func.count())
            .select_from(PayslipPageGroup)
            .where(
                PayslipPageGroup.batch_id == batch_id,
                PayslipPageGroup.resolution == GROUP_OPEN,
            )
        )
        return int(total or 0)

    async def duplicate_group_count(self, batch_id: uuid.UUID) -> int:
        total = await self.db.scalar(
            select(func.count())
            .select_from(PayslipPageGroup)
            .where(
                PayslipPageGroup.batch_id == batch_id,
                PayslipPageGroup.resolution == GROUP_OPEN,
                PayslipPageGroup.reason == GROUP_DUPLICATE,
            )
        )
        return int(total or 0)

    async def list_errors(self, batch_id: uuid.UUID, limit: int = 100) -> list[PayslipProcessingError]:
        result = await self.db.execute(
            select(PayslipProcessingError)
            .where(PayslipProcessingError.batch_id == batch_id)
            .order_by(PayslipProcessingError.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def list_my_payslips(
        self,
        user_id: int,
        *,
        year: int | None,
        month: int | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Payslip], int]:
        filters = [Payslip.user_id == user_id, Payslip.status == PAYSLIP_PUBLISHED]
        if year is not None:
            filters.append(PayslipBatch.payroll_year == year)
        if month is not None:
            filters.append(PayslipBatch.payroll_month == month)
        total = await self.db.scalar(
            select(func.count()).select_from(Payslip).join(PayslipBatch).where(*filters)
        )
        result = await self.db.execute(
            select(Payslip)
            .join(PayslipBatch)
            .where(*filters)
            .order_by(PayslipBatch.payroll_year.desc(), PayslipBatch.payroll_month.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), int(total or 0)

    async def list_admin_payslips(
        self,
        *,
        year: int | None,
        month: int | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Payslip], int]:
        filters = []
        if year is not None:
            filters.append(PayslipBatch.payroll_year == year)
        if month is not None:
            filters.append(PayslipBatch.payroll_month == month)
        if status is not None:
            filters.append(Payslip.status == status)
        total = await self.db.scalar(
            select(func.count()).select_from(Payslip).join(PayslipBatch).where(*filters)
        )
        result = await self.db.execute(
            select(Payslip)
            .join(PayslipBatch)
            .where(*filters)
            .order_by(PayslipBatch.payroll_year.desc(), PayslipBatch.payroll_month.desc(), Payslip.ippis_number.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars().all()), int(total or 0)

    async def payslips_with_status(self, batch_id: uuid.UUID, status: str) -> list[Payslip]:
        result = await self.db.execute(
            select(Payslip).where(Payslip.batch_id == batch_id, Payslip.status == status)
        )
        return list(result.scalars().all())

    async def notification_for_payslip(
        self,
        payslip_id: uuid.UUID,
        kind: str,
    ) -> PayslipNotification | None:
        result = await self.db.execute(
            select(PayslipNotification).where(
                PayslipNotification.payslip_id == payslip_id,
                PayslipNotification.kind == kind,
            )
        )
        return result.scalar_one_or_none()

    async def batch_notice(
        self,
        batch_id: uuid.UUID,
        kind: str,
        email: str,
    ) -> PayslipNotification | None:
        result = await self.db.execute(
            select(PayslipNotification).where(
                PayslipNotification.batch_id == batch_id,
                PayslipNotification.kind == kind,
                PayslipNotification.recipient_email == email,
                PayslipNotification.payslip_id.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def email_status_for(self, payslip_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not payslip_ids:
            return {}
        result = await self.db.execute(
            select(PayslipNotification.payslip_id, PayslipNotification.status).where(
                PayslipNotification.payslip_id.in_(payslip_ids),
                PayslipNotification.kind == NOTICE_STAFF_PUBLISHED,
            )
        )
        return {payslip_id: status for payslip_id, status in result.all() if payslip_id}

    async def add_approval(
        self,
        *,
        batch_id: uuid.UUID,
        action: str,
        actor_id: int | None,
        actor_label: str,
        reason: str | None = None,
        payslip_id: uuid.UUID | None = None,
    ) -> PayslipApproval:
        row = PayslipApproval(
            batch_id=batch_id,
            payslip_id=payslip_id,
            action=action,
            actor_id=actor_id,
            actor_label=actor_label,
            reason=reason,
        )
        self.db.add(row)
        return row

    async def add_audit(
        self,
        *,
        actor_id: int | None,
        action: str,
        batch_id: uuid.UUID | None = None,
        payslip_id: uuid.UUID | None = None,
        ip: str | None = None,
        detail: str | None = None,
    ) -> None:
        self.db.add(
            PayslipAuditLog(
                actor_id=actor_id,
                action=action,
                batch_id=batch_id,
                payslip_id=payslip_id,
                ip=ip,
                detail=detail,
            )
        )

    async def add_error(
        self,
        *,
        batch_id: uuid.UUID,
        stage: str,
        message: str,
        payslip_id: uuid.UUID | None = None,
    ) -> None:
        self.db.add(
            PayslipProcessingError(
                batch_id=batch_id,
                payslip_id=payslip_id,
                stage=stage,
                message=message[:4000],
            )
        )

    async def failed_or_stuck_uploads(self, stuck_before: datetime) -> list[Payslip]:
        result = await self.db.execute(
            select(Payslip).where(
                Payslip.cloudinary_public_id.is_(None),
                Payslip.user_id.is_not(None),
                or_(
                    Payslip.status == PAYSLIP_UPLOAD_FAILED,
                    and_(Payslip.status == PAYSLIP_GENERATED, Payslip.updated_at < stuck_before),
                ),
            )
        )
        return list(result.scalars().all())

    async def failed_staff_notifications(self) -> list[PayslipNotification]:
        result = await self.db.execute(
            select(PayslipNotification).where(
                PayslipNotification.status == NOTICE_FAILED,
                PayslipNotification.kind == NOTICE_STAFF_PUBLISHED,
            )
        )
        return list(result.scalars().all())

    async def known_public_ids(self) -> set[str]:
        batch_ids = await self.db.execute(
            select(PayslipBatch.source_public_id).where(PayslipBatch.source_public_id.is_not(None))
        )
        payslip_ids = await self.db.execute(
            select(Payslip.cloudinary_public_id).where(Payslip.cloudinary_public_id.is_not(None))
        )
        known = {row[0] for row in batch_ids.all() if row[0]}
        known.update(row[0] for row in payslip_ids.all() if row[0])
        return known

    async def batches_due_retention(self, cutoff: datetime) -> list[PayslipBatch]:
        result = await self.db.execute(
            select(PayslipBatch).where(
                PayslipBatch.status.in_((BATCH_PUBLISHED, "ARCHIVED")),
                PayslipBatch.published_at.is_not(None),
                PayslipBatch.published_at < cutoff,
                or_(
                    PayslipBatch.source_public_id.is_not(None),
                    PayslipBatch.id.in_(
                        select(Payslip.batch_id).where(
                            Payslip.cloudinary_public_id.is_not(None),
                            Payslip.purged_at.is_(None),
                        )
                    ),
                ),
            )
        )
        return list(result.scalars().all())

    async def stored_payslips(self, batch_id: uuid.UUID) -> list[Payslip]:
        result = await self.db.execute(
            select(Payslip).where(
                Payslip.batch_id == batch_id,
                Payslip.cloudinary_public_id.is_not(None),
                Payslip.purged_at.is_(None),
            )
        )
        return list(result.scalars().all())

    async def refresh_counters(self, batch: PayslipBatch) -> None:
        counts = await self.status_counts(batch.id)
        matched_statuses = (
            PAYSLIP_GENERATED,
            PAYSLIP_STORED,
            PAYSLIP_PUBLISHED,
            PAYSLIP_UPLOAD_FAILED,
            "PENDING_REPLACEMENT",
        )
        batch.staff_matched = sum(counts.get(status, 0) for status in matched_statuses)
        batch.unmatched = counts.get("UNMATCHED", 0)
        batch.duplicates = await self.duplicate_group_count(batch.id)
        batch.upload_failed = counts.get(PAYSLIP_UPLOAD_FAILED, 0)
        batch.pages_unassigned = await self.open_group_count(batch.id)
