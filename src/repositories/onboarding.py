"""Database access for onboarding batches and errors."""

from datetime import datetime, timezone
from sqlalchemy import desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.models.onboarding import OnboardingBatch, OnboardingError


class OnboardingRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_batch(self, batch: OnboardingBatch) -> OnboardingBatch:
        self.db.add(batch)
        await self.db.commit()
        await self.db.refresh(batch)
        return batch

    async def get_batch_by_id(self, batch_id: int) -> OnboardingBatch | None:
        stmt = (
            select(OnboardingBatch)
            .where(OnboardingBatch.id == batch_id)
            .options(selectinload(OnboardingBatch.errors))
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_batches(self, skip: int = 0, limit: int = 50) -> list[OnboardingBatch]:
        stmt = (
            select(OnboardingBatch)
            .order_by(desc(OnboardingBatch.created_at))
            .offset(skip)
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def update_batch_status(
        self,
        batch_id: int,
        status: str,
        total_records: int | None = None,
        success_count: int | None = None,
        failure_count: int | None = None,
        error_report_public_id: str | None = None,
        error_report_url: str | None = None,
        credentials_report_public_id: str | None = None,
        credentials_report_url: str | None = None,
        completed: bool = False,
    ) -> OnboardingBatch | None:
        values: dict = {"status": status}
        if total_records is not None:
            values["total_records"] = total_records
        if success_count is not None:
            values["success_count"] = success_count
        if failure_count is not None:
            values["failure_count"] = failure_count
        if error_report_public_id is not None:
            values["error_report_public_id"] = error_report_public_id
        if error_report_url is not None:
            values["error_report_url"] = error_report_url
        if credentials_report_public_id is not None:
            values["credentials_report_public_id"] = credentials_report_public_id
        if credentials_report_url is not None:
            values["credentials_report_url"] = credentials_report_url
        if completed:
            values["completed_at"] = datetime.now(timezone.utc)

        stmt = (
            update(OnboardingBatch)
            .where(OnboardingBatch.id == batch_id)
            .values(**values)
            .returning(OnboardingBatch)
        )
        result = await self.db.execute(stmt)
        await self.db.commit()
        return result.scalar_one_or_none()

    async def add_errors(self, errors: list[OnboardingError]) -> None:
        if not errors:
            return
        self.db.add_all(errors)
        await self.db.commit()

    async def get_stale_batches_to_purge(self, cutoff: datetime) -> list[OnboardingBatch]:
        stmt = select(OnboardingBatch).where(
            OnboardingBatch.created_at < cutoff,
            OnboardingBatch.is_purged.is_(False),
            OnboardingBatch.status.in_(["COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED"]),
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def mark_batch_purged(self, batch_id: int) -> None:
        stmt = (
            update(OnboardingBatch)
            .where(OnboardingBatch.id == batch_id)
            .values(
                is_purged=True,
                cloudinary_file_url=None,
                error_report_url=None,
                credentials_report_url=None,
            )
        )
        await self.db.execute(stmt)
        await self.db.commit()
