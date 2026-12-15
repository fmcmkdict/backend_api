"""Endpoints for managing departments."""
from typing import Annotated

from fastapi import APIRouter, Depends, status

from src.core.deps import (
    CurrentUser,
    get_department_service,
    require_permission,
    require_role_and_permission
)


from src.schemas.dept import DepartmentCreate, DepartmentRead, DepartmentUpdate
from src.services.dept import DepartmentService

router = APIRouter(prefix="/department", tags=["departments"])
DepartmentServiceDep = Annotated[
    DepartmentService, Depends(get_department_service)
]
ManageDepartments = Annotated[
    CurrentUser, Depends(require_permission("department:manage"))
]

DeptAccessControl = Annotated[
    CurrentUser, Depends(require_role_and_permission(["system_admin","hr_admin","hr_officer"],["department:manage","department:create","department:view","department:update"]))
]




@router.post("", response_model=DepartmentRead, status_code=status.HTTP_201_CREATED)
async def create_department(
    data: DepartmentCreate,
    service: DepartmentServiceDep,
    _: DeptAccessControl,
) -> DepartmentRead:
    return await service.create(data)


@router.get("", response_model=list[DepartmentRead])
async def list_departments(
    service: DepartmentServiceDep,
    _: DeptAccessControl,
) -> list[DepartmentRead]:
    return await service.list_all()


@router.get("/{dept_id}", response_model=DepartmentRead)
async def get_department(
    dept_id: int,
    service: DepartmentServiceDep,
    _: DeptAccessControl,
) -> DepartmentRead:
    return await service.get(dept_id)


@router.put("/{dept_id}", response_model=DepartmentRead)
async def update_department(
    dept_id: int,
    data: DepartmentUpdate,
    service: DepartmentServiceDep,
    _: DeptAccessControl,
) -> DepartmentRead:
    return await service.update(dept_id, data)
