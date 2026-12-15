"""
Department repository — all database access for departments lives here.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.dept import Department


class DepartmentRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, dept_id: int) -> Department | None:
        return await self.db.get(Department, dept_id)


    async def list_all(self) -> list[Department]:
        result = await self.db.execute(
            select(Department).order_by(Department.created_at.desc())
        )
        return list(result.scalars().all())

    async def create(self, dept: Department) -> Department:
        self.db.add(dept)
        await self.db.commit()
        await self.db.refresh(dept)
        return dept

    async def update(self, dept: Department) -> Department:
        # `dept` is already tracked by the session; committing flushes changes.
        await self.db.commit()
        await self.db.refresh(dept)
        return dept

