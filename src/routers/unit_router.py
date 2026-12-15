"""Endpoints for managing units."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from src.core.deps import (
    CurrentUser,
    get_unit_service,
    require_role_and_permission,
)
from src.schemas.unit import (
    UnitCreate,
    UnitRead,
    UnitReadWithDepartment,
    UnitUpdate,
)
from src.services.unit import UnitService

router = APIRouter(prefix="/units", tags=["units"])

UnitServiceDep = Annotated[UnitService, Depends(get_unit_service)]

UNIT_ROLES = ["system_admin", "hr_admin", "hr_officer"]

UnitAccessControl = Annotated[
    CurrentUser,
    Depends(require_role_and_permission(UNIT_ROLES, ["department:manage", "department:view","department:create","department:update"])),
]
# CreateUnits = Annotated[
#     CurrentUser,
#     Depends(require_role_and_permission(UNIT_ROLES, ["unit:manage", "unit:create"])),
# ]
# UpdateUnits = Annotated[
#     CurrentUser,
#     Depends(require_role_and_permission(UNIT_ROLES, ["unit:manage", "unit:update"])),
# ]
# DeleteUnits = Annotated[
#     CurrentUser,
#     Depends(require_role_and_permission(UNIT_ROLES, ["unit:manage", "unit:delete"])),
# ]


@router.post("", response_model=UnitRead, status_code=status.HTTP_201_CREATED)
async def create_unit(
    data: UnitCreate,
    service: UnitServiceDep,
    _: UnitAccessControl,
) -> UnitRead:
    return await service.create(data)


@router.get("", response_model=list[UnitRead])
async def list_units(
    service: UnitServiceDep,
    _: UnitAccessControl,
    department_id: int | None = Query(None, description="Only units in this department."),
) -> list[UnitRead]:
    """List all units, optionally only those in one department."""
    return await service.list_all(department_id=department_id)


@router.get("/department/{department_id}", response_model=list[UnitRead])
async def list_units_in_department(
    department_id: int,
    service: UnitServiceDep,
    _: UnitAccessControl,
) -> list[UnitRead]:
    """All units in a department; 404 if the department does not exist."""
    return await service.list_by_department(department_id)


@router.get("/{unit_id}", response_model=UnitReadWithDepartment)
async def get_unit(
    unit_id: int,
    service: UnitServiceDep,
    _: UnitAccessControl,
) -> UnitReadWithDepartment:
    return await service.get_with_department(unit_id)


@router.put("/{unit_id}", response_model=UnitRead)
async def update_unit(
    unit_id: int,
    data: UnitUpdate,
    service: UnitServiceDep,
    _: UnitAccessControl,
) -> UnitRead:
    return await service.update(unit_id, data)


# @router.delete("/{unit_id}", status_code=status.HTTP_204_NO_CONTENT)
# async def delete_unit(
#     unit_id: int,
#     service: UnitServiceDep,
#     _: UnitAccessControl,
# ) -> None:
#     await service.delete(unit_id)
