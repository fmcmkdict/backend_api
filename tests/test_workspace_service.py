from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.models.permission import Permission
from src.models.role import Role
from src.models.user import User
from src.schemas.workspace import WorkspaceCreate, WorkspaceUpdate
from src.services.workspace import WorkspaceService


class WorkspaceRepositoryStub:
    def __init__(self, workspaces: list[SimpleNamespace]) -> None:
        self.workspaces = workspaces

    async def list_all(self) -> list[SimpleNamespace]:
        return self.workspaces

    async def get_by_slug(self, slug: str) -> SimpleNamespace | None:
        return next(
            (workspace for workspace in self.workspaces if workspace.slug == slug),
            None,
        )


class RbacRepositoryStub:
    pass


def make_user(*permission_names: str, is_superuser: bool = False) -> User:
    role = Role(
        name="test_role",
        permissions=[Permission(name=name) for name in permission_names],
    )
    return User(is_superuser=is_superuser, roles=[role])


def make_workspace(
    slug: str,
    *,
    is_enabled: bool = True,
    is_default: bool = False,
    access_permission: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        slug=slug,
        is_enabled=is_enabled,
        is_default=is_default,
        access_permission=access_permission,
    )


@pytest.mark.asyncio
async def test_staff_is_available_to_every_user_and_other_workspaces_need_permission() -> None:
    workspaces = [
        make_workspace("staff", is_default=True),
        make_workspace("hr", access_permission="workspace:hr"),
        make_workspace("finance", access_permission="workspace:finance"),
        make_workspace("setup", is_enabled=False, access_permission="workspace:setup"),
    ]
    service = WorkspaceService(WorkspaceRepositoryStub(workspaces), RbacRepositoryStub())

    available = await service.list_available(make_user("workspace:hr"))

    assert [workspace.slug for workspace in available] == ["staff", "hr"]


@pytest.mark.asyncio
async def test_superuser_gets_all_enabled_workspaces_but_not_disabled_ones() -> None:
    workspaces = [
        make_workspace("staff", is_default=True),
        make_workspace("reports", access_permission="workspace:reports_analytics"),
        make_workspace("setup", is_enabled=False, access_permission="workspace:setup"),
    ]
    service = WorkspaceService(WorkspaceRepositoryStub(workspaces), RbacRepositoryStub())

    available = await service.list_available(make_user(is_superuser=True))

    assert [workspace.slug for workspace in available] == ["staff", "reports"]


@pytest.mark.asyncio
async def test_non_default_workspace_requires_an_access_permission() -> None:
    service = WorkspaceService(WorkspaceRepositoryStub([]), RbacRepositoryStub())
    data = WorkspaceCreate(
        slug="audit",
        name="Audit",
        is_default=False,
        access_permission=None,
    )

    with pytest.raises(HTTPException) as error:
        await service.create(data)

    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_staff_workspace_cannot_be_disabled() -> None:
    staff = make_workspace("staff", is_default=True)
    service = WorkspaceService(
        WorkspaceRepositoryStub([staff]),
        RbacRepositoryStub(),
    )

    with pytest.raises(HTTPException) as error:
        await service.update("staff", WorkspaceUpdate(is_enabled=False))

    assert error.value.status_code == 422
