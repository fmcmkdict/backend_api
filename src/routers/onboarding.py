"""Endpoints for user onboarding and bulk spreadsheet uploads."""

from typing import Annotated
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status

from src.core.deps import (
    AsyncDbSession,
    CurrentUser,
    get_onboarding_service,
    require_permission,
    require_role_and_permission,
)
from src.core.security import create_activation_token
from src.core.storage import upload_raw_file
from src.models.onboarding import OnboardingBatch
from src.models.user import User
from src.schemas.onboarding import (
    BulkUploadResponse,
    OnboardingBatchDetail,
    OnboardingBatchRead,
)
from src.services.onboarding import OnboardingService
from src.tasks.email import send_activation_email
from src.tasks.onboarding import process_bulk_onboarding

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

OnboardingServiceDep = Annotated[OnboardingService, Depends(get_onboarding_service)]
# OnboardingAccess = Annotated[CurrentUser, Depends(require_permission("user:manage"))]
OnboardingRolePermissionAccess = Annotated[CurrentUser, Depends(require_role_and_permission(["system_admin", "super_admin","hr_admin"],["user:manage"]))]

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
MAX_FILE_SIZE = 15 * 1024 * 1024  # 15 MB


@router.get("/template")
async def download_template(
    service: OnboardingServiceDep,
    _: OnboardingRolePermissionAccess,
) -> Response:
    """Download standard CSV template for bulk user onboarding."""
    csv_bytes = service.generate_template_csv()
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="alis_onboarding_template.csv"'},
    )


@router.post(
    "/bulk-upload",
    response_model=BulkUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def bulk_upload_users(
    service: OnboardingServiceDep,
    current_user: OnboardingRolePermissionAccess,
    file: UploadFile = File(...),
) -> BulkUploadResponse:
    """Upload CSV or Excel file for background bulk onboarding.
    
    Validates file format, uploads raw asset to Cloudinary, creates batch record,
    and enqueues processing to the Taskiq 'onboarding' queue.
    """
    filename = file.filename or "upload.csv"
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file extension '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    file_content = await file.read()
    if len(file_content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {MAX_FILE_SIZE // (1024 * 1024)}MB.",
        )

    # 1. Upload raw file to Cloudinary
    try:
        cloudinary_res = await upload_raw_file(
            file_content=file_content,
            filename=filename,
            folder="alis/onboarding/batches",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to upload file to Cloudinary storage: {exc}",
        )

    # 2. Record batch in database
    batch = OnboardingBatch(
        uploaded_by_id=current_user.id,
        original_filename=filename,
        cloudinary_public_id=cloudinary_res["public_id"],
        cloudinary_file_url=cloudinary_res.get("secure_url"),
        status="PENDING",
    )
    created_batch = await service.repository.create_batch(batch)

    # 3. Enqueue background task in Taskiq 'onboarding' queue
    await process_bulk_onboarding.kiq(
        batch_id=created_batch.id,
        file_url=created_batch.cloudinary_file_url,
        created_by_id=current_user.id,
    )

    return BulkUploadResponse(
        batch_id=created_batch.id,
        status="PENDING",
        filename=filename,
        message="Bulk onboarding file uploaded successfully. Ingestion is processing in the background.",
    )


@router.get("/batches", response_model=list[OnboardingBatchRead])
async def list_onboarding_batches(
    service: OnboardingServiceDep,
    _: OnboardingRolePermissionAccess,
    skip: int = 0,
    limit: int = 50,
) -> list[OnboardingBatchRead]:
    """Retrieve past bulk onboarding upload batches and their progress."""
    return await service.repository.list_batches(skip=skip, limit=limit)


@router.get("/batches/{batch_id}", response_model=OnboardingBatchDetail)
async def get_onboarding_batch(
    batch_id: int,
    service: OnboardingServiceDep,
    _: OnboardingRolePermissionAccess,
) -> OnboardingBatchDetail:
    """Retrieve detailed status and any row-level errors for a specific onboarding batch."""
    batch = await service.repository.get_batch_by_id(batch_id)
    if not batch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Onboarding batch with ID {batch_id} not found.",
        )
    return batch


@router.post("/users/{user_id}/resend-activation")
async def resend_activation_email(
    user_id: int,
    db: AsyncDbSession,
    _: OnboardingRolePermissionAccess,
) -> dict[str, str]:
    """Resend account activation email to an onboarded user."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User with ID {user_id} not found.",
        )
    if not user.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"User with ID {user_id} has no registered email address.",
        )

    token = create_activation_token(user.id)
    full_name = f"{user.first_name} {user.sur_name}"
    await send_activation_email.kiq(
        to_email=user.email,
        full_name=full_name,
        activation_token=token,
    )
    return {"message": f"Activation email dispatched to {user.email}"}
