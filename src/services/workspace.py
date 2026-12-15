"""Business logic for workspace configuration and availability."""
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from src.models.user import User
from src.models.workspace import Workspace
from src.repositories.rbac import RbacRepository
from src.repositories.workspace import WorkspaceRepository
from src.schemas.workspace import WorkspaceCreate, WorkspaceUpdate


class WorkspaceService:
    def __init__(
        self,
        workspaces: WorkspaceRepository,
        rbac: RbacRepository,
    ) -> None:
        self.workspaces = workspaces
        self.rbac = rbac

    async def list_all(self) -> list[Workspace]:
        return await self.workspaces.list_all()

    async def list_available(self, user: User) -> list[Workspace]:
        available: list[Workspace] = []
        for workspace in await self.workspaces.list_all():
            if workspace.slug == "staff":
                available.append(workspace)
                continue
            if not workspace.is_enabled:
                continue
            if (
                user.is_superuser
                or workspace.is_default
                or (
                    workspace.access_permission is not None
                    and user.has_permission(workspace.access_permission)
                )
            ):
                available.append(workspace)
        return available

    async def create(self, data: WorkspaceCreate) -> Workspace:
        if await self.workspaces.get_by_slug(data.slug):
            raise HTTPException(status.HTTP_409_CONFLICT, "Workspace already exists.")
        if data.slug == "staff":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The staff workspace is reserved and is created by the database migration.",
            )
        self._validate_access(data.is_default, data.access_permission)
        await self._validate_permission(data.access_permission)

        workspace = Workspace(**data.model_dump())
        try:
            return await self.workspaces.create(workspace)
        except IntegrityError as exc:
            await self.workspaces.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Workspace already exists."
            ) from exc

    async def update(self, slug: str, data: WorkspaceUpdate) -> Workspace:
        workspace = await self._get_workspace(slug)
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return workspace

        if slug == "staff" and (
            changes.get("is_enabled") is False
            or changes.get("is_default") is False
            or (
                "access_permission" in changes
                and changes["access_permission"] is not None
            )
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The staff workspace must remain enabled, default, and available without a permission.",
            )

        is_default = changes.get("is_default", workspace.is_default)
        access_permission = changes.get(
            "access_permission", workspace.access_permission
        )
        self._validate_access(is_default, access_permission)
        await self._validate_permission(access_permission)

        for field, value in changes.items():
            setattr(workspace, field, value)
        try:
            return await self.workspaces.save(workspace)
        except IntegrityError as exc:
            await self.workspaces.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Workspace update conflicts with existing data."
            ) from exc

    async def delete(self, slug: str) -> None:
        workspace = await self._get_workspace(slug)
        if slug == "staff":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The staff workspace cannot be deleted.",
            )
        await self.workspaces.delete(workspace)

    async def _get_workspace(self, slug: str) -> Workspace:
        workspace = await self.workspaces.get_by_slug(slug)
        if workspace is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, f"Workspace '{slug}' not found."
            )
        return workspace

    @staticmethod
    def _validate_access(is_default: bool, access_permission: str | None) -> None:
        if not is_default and access_permission is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "A non-default workspace must have an access_permission.",
            )

    async def _validate_permission(self, permission_name: str | None) -> None:
        if permission_name is not None and not await self.rbac.get_permission(
            permission_name
        ):
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"Permission '{permission_name}' not found.",
            )
