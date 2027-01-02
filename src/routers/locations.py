"""Endpoints for states and local governments."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from src.core.deps import (
    CurrentUser,
    get_location_service,
    require_role_and_permission,
)
from src.schemas.location import LocalGovtRead, LocaleMappingQueued, StateRead
from src.services.location import LocationService
from src.tasks.onboarding import sync_locale_mappings

router = APIRouter(prefix="/locations", tags=["locations"])

LocationServiceDep = Annotated[LocationService, Depends(get_location_service)]
ManageLocations = Annotated[
    CurrentUser,
    Depends(require_role_and_permission(
        ["system_admin",  "hr"], ["user:manage"]
    )),
]

@router.get("/states", response_model=list[StateRead])
async def list_states(
    service: LocationServiceDep,
    _: CurrentUser,
) -> list[StateRead]:
    """Every state, by name."""
    return await service.list_states()


@router.get("/states/{state_id}/local-govts", response_model=list[LocalGovtRead])
async def list_local_govts(
    state_id: int,
    service: LocationServiceDep,
    _: CurrentUser,
) -> list[LocalGovtRead]:
    """One state's local governments, by name."""
    return await service.list_local_govts(state_id)


@router.post(
    "/localemappings",
    response_model=LocaleMappingQueued,
    status_code=status.HTTP_202_ACCEPTED,
)
async def import_locale_mappings(_: ManageLocations) -> LocaleMappingQueued:
    """Queue a fetch of all states and local governments.

    Safe to repeat: entries already stored are not duplicated.
    """
    task = await sync_locale_mappings.kiq()
    return LocaleMappingQueued(
        task_id=task.task_id,
        message="Fetching states and local governments in the background.",
    )
