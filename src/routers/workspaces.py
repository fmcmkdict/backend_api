"""Workspace configuration and current-user workspace availability."""
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from src.core.deps import (
    CurrentUser,
    get_workspace_service,
    require_role_and_permission,
)
from src.schemas.workspace import WorkspaceCreate, WorkspaceRead, WorkspaceUpdate
from src.services.workspace import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

WorkspaceServiceDep = Annotated[
    WorkspaceService, Depends(get_workspace_service)
]
WorkspaceAdmin = Annotated[
    CurrentUser,
    Depends(require_role_and_permission("system_admin", "user:manage")),
]


@router.get("", response_model=list[WorkspaceRead])
async def list_workspaces(
    service: WorkspaceServiceDep,
    _: WorkspaceAdmin,
) -> list[WorkspaceRead]:
    """List workspace configuration for administrators."""
    return await service.list_all()


@router.post(
    "",
    response_model=WorkspaceRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_workspace(
    data: WorkspaceCreate,
    service: WorkspaceServiceDep,
    _: WorkspaceAdmin,
) -> WorkspaceRead:
    return await service.create(data)


@router.patch("/{slug}", response_model=WorkspaceRead)
async def update_workspace(
    slug: str,
    data: WorkspaceUpdate,
    service: WorkspaceServiceDep,
    _: WorkspaceAdmin,
) -> WorkspaceRead:
    return await service.update(slug, data)


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    slug: str,
    service: WorkspaceServiceDep,
    _: WorkspaceAdmin,
) -> Response:
    await service.delete(slug)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
