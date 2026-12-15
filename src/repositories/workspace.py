"""Database access for workspace configuration."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.workspace import Workspace


class WorkspaceRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_all(self) -> list[Workspace]:
        result = await self.db.execute(
            select(Workspace).order_by(Workspace.display_order, Workspace.slug)
        )
        return list(result.scalars().all())

    async def get_by_slug(self, slug: str) -> Workspace | None:
        result = await self.db.execute(
            select(Workspace).where(Workspace.slug == slug)
        )
        return result.scalar_one_or_none()

    async def create(self, workspace: Workspace) -> Workspace:
        self.db.add(workspace)
        await self.db.commit()
        await self.db.refresh(workspace)
        return workspace

    async def save(self, workspace: Workspace) -> Workspace:
        await self.db.commit()
        await self.db.refresh(workspace)
        return workspace

    async def delete(self, workspace: Workspace) -> None:
        await self.db.delete(workspace)
        await self.db.commit()

    async def rollback(self) -> None:
        await self.db.rollback()
