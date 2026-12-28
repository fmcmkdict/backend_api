"""Database access for permissions and roles."""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.permission import Permission
from src.models.role import Role

# Roles the application depends on and that must never be removed.
# "staff" is the default role assigned to every new user at registration.
PROTECTED_ROLES = frozenset({"staff", "system_admin"})


class RbacRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_permissions(self) -> list[Permission]:
        result = await self.db.execute(select(Permission).order_by(Permission.name))
        return list(result.scalars().all())

    async def get_permission(self, name: str) -> Permission | None:
        result = await self.db.execute(select(Permission).where(Permission.name == name))
        return result.scalar_one_or_none()

    async def create_permission(self, permission: Permission) -> Permission:
        self.db.add(permission)
        await self.db.commit()
        await self.db.refresh(permission)
        return permission

    async def update_permission(self, permission: Permission, description: str | None) -> Permission:
        permission.description = description
        await self.db.commit()
        await self.db.refresh(permission)
        return permission

    async def delete_permission(self, permission: Permission) -> None:
        await self.db.delete(permission)
        await self.db.commit()

    async def list_roles(self) -> list[Role]:
        result = await self.db.execute(select(Role).order_by(Role.name))
        return list(result.scalars().all())

    async def get_role(self, name: str) -> Role | None:
        result = await self.db.execute(select(Role).where(Role.name == name))
        return result.scalar_one_or_none()

    async def get_role_by_id(self, role_id: int) -> Role | None:
        result = await self.db.execute(select(Role).where(Role.id == role_id))
        return result.scalar_one_or_none()

    async def get_permissions_by_ids(self, permission_ids: list[int]) -> list[Permission]:
        result = await self.db.execute(
            select(Permission).where(Permission.id.in_(permission_ids))
        )
        return list(result.scalars().all())

    async def create_role(self, role: Role) -> Role:
        self.db.add(role)
        await self.db.commit()
        await self.db.refresh(role)
        return role

    async def update_role_by_id(self, role_id: int, description: str | None) -> Role | None:
        role = await self.get_role_by_id(role_id)
        if role is None:
            return None
        role.description = description
        await self.db.commit()
        await self.db.refresh(role)
        return role

    async def delete_role(self, role: Role) -> None:
        if role.name in PROTECTED_ROLES:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"The '{role.name}' role is reserved and cannot be deleted.",
            )
        await self.db.delete(role)
        await self.db.commit()

    async def save(self, role: Role) -> Role:
        await self.db.commit()
        await self.db.refresh(role)
        return role
