"""Endpoints for administering roles and permissions."""
from typing import Annotated

from fastapi import APIRouter, Depends, status


from src.core.deps import (
    CurrentUser,
    get_rbac_service,
    get_user_service,
    require_permission,
    require_role_and_permission,
)
from src.schemas.user import UserRead
from src.schemas.rbac import (
    PermissionCreate,
    PermissionUpdate,
    PermissionRead,
    RolePermissionAssignment,
    RoleCreate,
    RoleRead,
    RoleUpdate,
)
from src.services.rbac import RbacService
from src.services.user import UserService

router = APIRouter(
    prefix="/rbac",
    tags=["roles and permissions"]
    )
RbacServiceDep = Annotated[RbacService, Depends(get_rbac_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
ManagePermission = Annotated[CurrentUser, Depends(require_permission("user:manage"))]
CreateRoleAccess = Annotated[
    CurrentUser,
    Depends(require_role_and_permission("system_admin", "user:manage")),
]


@router.get("/permissions", response_model=list[PermissionRead])
async def list_permissions(service: RbacServiceDep, _: CreateRoleAccess) -> list[PermissionRead]:
    return await service.list_permissions()


@router.post("/permissions", response_model=PermissionRead, status_code=status.HTTP_201_CREATED)
async def create_permission(data: PermissionCreate, service: RbacServiceDep, _: CreateRoleAccess) -> PermissionRead:
    return await service.create_permission(data)


@router.patch("/permissions/{permission_name}", response_model=PermissionRead)
async def update_permission(permission_name: str, data: PermissionUpdate, service: RbacServiceDep, _: CreateRoleAccess) -> PermissionRead:
    return await service.update_permission(permission_name, data)


@router.delete("/permissions/{permission_name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_permission(permission_name: str, service: RbacServiceDep, _: CreateRoleAccess) -> None:
    await service.delete_permission(permission_name)


@router.get("/roles", response_model=list[RoleRead])
async def list_roles(service: RbacServiceDep, _: CreateRoleAccess) -> list[RoleRead]:
    return await service.list_roles()


@router.post("/roles", response_model=RoleRead, status_code=status.HTTP_201_CREATED)
async def create_role(data: RoleCreate, service: RbacServiceDep, _: CreateRoleAccess) -> RoleRead:
    return await service.create_role(data)


@router.patch("/roles/{role_id}", response_model=RoleRead)
async def update_role(role_id: int, data: RoleUpdate, service: RbacServiceDep, _: CreateRoleAccess) -> RoleRead:
    return await service.update_role_by_id(role_id, data)


@router.delete("/roles/{role_name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(role_name: str, service: RbacServiceDep, _: CreateRoleAccess) -> None:
    await service.delete_role(role_name)


@router.post("/roles/{role_name}/permissions/{permission_name}", response_model=RoleRead)
async def add_permission(role_name: str, permission_name: str, service: RbacServiceDep, _: CreateRoleAccess) -> RoleRead:
    """Attach an existing permission to a role."""
    return await service.add_permission_to_role(role_name, permission_name)


@router.post("/role-permissions", response_model=RoleRead)
async def add_permissions_by_id(
    data: RolePermissionAssignment,
    service: RbacServiceDep,
    _: CreateRoleAccess,
) -> RoleRead:
    """Attach  permissions to a user created role  by their IDs."""
    return await service.add_permissions_to_role(data)


@router.delete("/roles/{role_name}/permissions/{permission_name}", response_model=RoleRead)
async def remove_permission(role_name: str, permission_name: str, service: RbacServiceDep, _: CreateRoleAccess) -> RoleRead:
    """Detach a permission from a role."""
    return await service.remove_permission_from_role(role_name, permission_name)


@router.put("/roles/{role_name}/permissions", response_model=RoleRead)
async def replace_permissions(role_name: str, permission_names: list[str], service: RbacServiceDep, _: CreateRoleAccess) -> RoleRead:
    """Replace the complete permission set on a role."""
    return await service.replace_role_permissions(role_name, permission_names)


@router.delete("/users/{user_id}/roles/{role_id}", response_model=UserRead)
async def revoke_user_role(
    user_id: int,
    role_id: int,
    service: UserServiceDep,
    _: CreateRoleAccess,
) -> UserRead:
    """Revoke a role from a user by their IDs."""
    return await service.revoke_role(user_id, role_id)
