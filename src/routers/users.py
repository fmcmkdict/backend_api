"""
Users router — admin-style endpoints, guarded by permissions/roles.
"""
from typing import Annotated

from fastapi import APIRouter, Depends

from src.core.deps import (
    ActiveUser,
    CurrentUser,
    get_payslip_service,
    get_user_service,
    get_workspace_service,
    require_permission,
    require_role_and_permission,
)
from src.payslips.schemas import NotificationPreference, NotificationPreferenceRead
from src.payslips.service import PayslipService
from src.schemas.user import UserMeRead, UserRead, UserRoleAssignment
from src.schemas.workspace import WorkspaceSummary
from src.services.user import UserService
from src.services.workspace import WorkspaceService

router = APIRouter(prefix="/users", tags=["users"])

UserServiceDep = Annotated[UserService, Depends(get_user_service)]
ManageSuperuser = Annotated[
    CurrentUser,
    Depends(require_role_and_permission(["system_admin"], ["user:manage"])),
]

@router.get("/me", response_model=UserMeRead)
async def read_me(
    current_user: ActiveUser,
    workspaces: Annotated[WorkspaceService, Depends(get_workspace_service)],
) -> UserMeRead:
    """Return the currently logged-in user.

    The caller is the user in the access_token cookie. Send the request with
    credentials so the browser attaches that cookie. No Authorization header.

    Stays available when a temporary password still has to be replaced, so the
    client can read must_change_password and send the user to change it.
    """
    response = UserMeRead.model_validate(current_user)
    available_workspaces = await workspaces.list_available(current_user)
    return response.model_copy(
        update={
            "workspaces": [
                WorkspaceSummary.model_validate(workspace)
                for workspace in available_workspaces
            ]
        }
    )


@router.patch("/me/payslip-notifications", response_model=NotificationPreferenceRead)
async def update_payslip_notifications(
    body: NotificationPreference,
    current_user: CurrentUser,
    service: Annotated[PayslipService, Depends(get_payslip_service)],
) -> NotificationPreferenceRead:
    """Let a staff member choose whether to receive payslip emails."""
    enabled = await service.set_email_preference(current_user, body.payslip_email_opt_in)
    return NotificationPreferenceRead(payslip_email_opt_in=enabled)


@router.get("/users", response_model=list[UserRead])
async def list_users(
    service: UserServiceDep,
    _: Annotated[CurrentUser, Depends(require_permission("user:manage"))],
    skip: int = 0,
    limit: int = 100,
) -> list[UserRead]:
    return await service.list_users(skip=skip, limit=limit)


@router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: int,
    service: UserServiceDep,
    _: Annotated[CurrentUser, Depends(require_permission("user:manage"))],
) -> UserRead:
    return await service.get(user_id)


@router.post("/{user_id}/roles", response_model=UserRead)
async def assign_role(
    user_id: int,
    role_assignment: UserRoleAssignment,
    service: UserServiceDep,
    _: ManageSuperuser
) -> UserRead:
    """Give a user one or more roles, identified by role id."""
    return await service.assign_role(user_id, role_assignment.role_ids)


@router.patch("/{user_id}/superuser", response_model=UserRead)
async def toggle_superuser(
    user_id: int,
    service: UserServiceDep,
    _: ManageSuperuser,
) -> UserRead:
    """Toggle a user's superuser status."""
    return await service.toggle_superuser(user_id)
