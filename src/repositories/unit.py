"""
Unit repository — all database access for units lives here.
"""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.models.unit import Unit


class UnitRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, unit_id: int) -> Unit | None:
        return await self.db.get(Unit, unit_id)

    async def get_by_id_with_department(self, unit_id: int) -> Unit | None:
        # Unit.department is lazy-loaded by default, which fails under async,
        # so it must be loaded eagerly whenever the caller needs it.
        result = await self.db.execute(
            select(Unit)
            .options(selectinload(Unit.department))
            .where(Unit.id == unit_id)
        )
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Unit | None:
        result = await self.db.execute(
            select(Unit).where(func.lower(Unit.name) == name.strip().lower())
        )
        return result.scalar_one_or_none()

    async def list_all(
        self,
        department_id: int | None = None,
        with_department: bool = False,
    ) -> list[Unit]:
        statement = select(Unit)
        if department_id is not None:
            statement = statement.where(Unit.department_id == department_id)
        if with_department:
            statement = statement.options(selectinload(Unit.department))

        result = await self.db.execute(statement.order_by(Unit.name))
        return list(result.scalars().all())

    async def list_by_department(self, department_id: int) -> list[Unit]:
        result = await self.db.execute(
            select(Unit)
            .where(Unit.department_id == department_id)
            .order_by(Unit.name)
        )
        return list(result.scalars().all())

    async def name_exists(self, name: str, exclude_id: int | None = None) -> bool:
        statement = select(Unit.id).where(
            func.lower(Unit.name) == name.strip().lower()
        )
        if exclude_id is not None:
            statement = statement.where(Unit.id != exclude_id)
        return await self.db.scalar(statement.limit(1)) is not None

    async def create(self, unit: Unit) -> Unit:
        self.db.add(unit)
        await self.db.commit()
        await self.db.refresh(unit)
        return unit

    async def update(self, unit: Unit) -> Unit:
        # `unit` is already tracked by the session; committing flushes changes.
        await self.db.commit()
        await self.db.refresh(unit)
        return unit

    async def delete(self, unit: Unit) -> None:
        await self.db.delete(unit)
        await self.db.commit()
