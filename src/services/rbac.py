"""Business logic for role and permission management."""

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from src.models.permission import Permission
from src.models.role import Role
from src.repositories.rbac import RbacRepository
from src.schemas.rbac import (
    PermissionCreate,
    PermissionUpdate,
    RoleCreate,
    RolePermissionAssignment,
    RoleUpdate,
)



class RbacService:
    def __init__(self, repository: RbacRepository) -> None:
        self.repository = repository

    async def list_permissions(self) -> list[Permission]:
        return await self.repository.list_permissions()

    async def create_permission(self, data: PermissionCreate) -> Permission:
        if await self.repository.get_permission(data.name):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Permission already exists")
        permission = Permission(name=data.name, description=data.description)
        try:
            return await self.repository.create_permission(permission)
        except IntegrityError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, "Permission already exists") from exc

    async def update_permission(self, name: str, data: PermissionUpdate) -> Permission:
        permission = await self._get_permission(name)
        return await self.repository.update_permission(permission, data.description)

    async def delete_permission(self, name: str) -> None:
        await self.repository.delete_permission(await self._get_permission(name))

    async def list_roles(self) -> list[Role]:
        return await self.repository.list_roles()

    async def create_role(self, data: RoleCreate) -> Role:
        if await self.repository.get_role(data.name):
            raise HTTPException(status.HTTP_409_CONFLICT, "Role already exists")

        #use model dump
        data = data.model_dump()
        role = Role(**data)
        # role = Role(name=data.name, description=data.description)
        try:
            return await self.repository.create_role(role)
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Could not create role"
            )

    async def update_role_by_id(self, role_id: int, data: RoleUpdate) -> Role:
        role = await self.repository.update_role_by_id(role_id, data.description)
        if role is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"Role with ID {role_id} not found",
            )
        return role

    async def delete_role(self, name: str) -> None:
        await self.repository.delete_role(await self._get_role(name))

    async def add_permission_to_role(self, role_name: str, permission_name: str) -> Role:
        role = await self._get_role(role_name)
        permission = await self._get_permission(permission_name)
        if permission not in role.permissions:
            role.permissions.append(permission)
            return await self.repository.save(role)
        return role

    async def add_permissions_to_role(self, data: RolePermissionAssignment) -> Role:
        role = await self.repository.get_role_by_id(data.role_id)
        if role is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"Role with ID {data.role_id} not found",
            )

        permission_ids = list(dict.fromkeys(data.permission_ids))
        permissions = await self.repository.get_permissions_by_ids(permission_ids)
        permissions_by_id = {permission.id: permission for permission in permissions}
        missing_ids = [
            permission_id
            for permission_id in permission_ids
            if permission_id not in permissions_by_id
        ]
        if missing_ids:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"Permissions with IDs {missing_ids} not found",
            )

        new_permissions = [
            permissions_by_id[permission_id]
            for permission_id in permission_ids
            if all(permission.id != permission_id for permission in role.permissions)
        ]
        if not new_permissions:
            return role

        role.permissions.extend(new_permissions)
        return await self.repository.save(role)

    async def remove_permission_from_role(self, role_name: str, permission_name: str) -> Role:
        role = await self._get_role(role_name)
        permission = await self._get_permission(permission_name)
        if permission in role.permissions:
            role.permissions.remove(permission)
            return await self.repository.save(role)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role does not have that permission")

    async def replace_role_permissions(self, role_name: str, permission_names: list[str]) -> Role:
        role = await self._get_role(role_name)
        permissions = [await self._get_permission(name) for name in permission_names]
        role.permissions = permissions
        return await self.repository.save(role)

    async def _get_permission(self, name: str) -> Permission:
        permission = await self.repository.get_permission(name)
        if permission is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Permission '{name}' not found")
        return permission

    async def _get_role(self, name: str) -> Role:
        role = await self.repository.get_role(name)
        if role is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Role '{name}' not found")
        return role
