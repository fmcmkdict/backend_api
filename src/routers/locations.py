"""Endpoints for states and local governments."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from src.core.deps import (
    CurrentUser,
    get_location_service,
    require_role_and_permission,
)
from src.schemas.location import LocalGovtRead, LocationImportResult, StateRead
from src.services.location import LocationService

router = APIRouter(prefix="/locations", tags=["locations"])

LocationServiceDep = Annotated[LocationService, Depends(get_location_service)]
ManageLocations = Annotated[
    CurrentUser,
    Depends(require_role_and_permission(
        ["system_admin",  "hr"], ["user:manage"]
    )),
]

ALLOWED_EXTENSIONS = (".xlsx", ".xls", ".csv")
MAX_FILE_SIZE = 2 * 1024 * 1024  # 2 MB; all of Nigeria is about 20 KB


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


@router.post("/upload", response_model=LocationImportResult)
async def upload_locations(
    service: LocationServiceDep,
    _: ManageLocations,
    file: UploadFile = File(..., description="Columns: state_name, lga_name."),
) -> LocationImportResult:
    """Create states and their local governments from one spreadsheet.

    Safe to repeat: entries already stored are counted, not duplicated.
    """
    filename = file.filename or ""
    if not filename.lower().endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unsupported file type. Use: {', '.join(ALLOWED_EXTENSIONS)}.",
        )
    content = await file.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File exceeds 2 MB.")

    rows = await run_in_threadpool(service.parse_file, content, filename)
    return await service.import_locations(rows)
