"""Endpoints for user onboarding and bulk spreadsheet uploads."""

from typing import Annotated
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status

from src.core.deps import (
    AsyncDbSession,
    CurrentUser,
    get_onboarding_service,
    require_role_and_permission,
)
from src.core.storage import upload_raw_file
from src.models.onboarding import OnboardingBatch
from src.repositories.activation import ActivationRepository
from src.schemas.onboarding import (
    ActivationPage,
    ActivationRead,
    ActivationResend,
    ActivationStatus,
    ActivationSummary,
    ChangeActivationEmail,
    RecoveryRequest,
    TemporaryPasswordIssued,
    BulkUploadResponse,
    OnboardingBatchDetail,
    OnboardingBatchRead,
)
from src.services.activation import change_activation_email, issue_temporary_password, resend_activation
from src.services.onboarding import OnboardingService
from src.tasks.onboarding import process_bulk_onboarding

router = APIRouter(prefix="/onboarding", tags=["onboarding"])

OnboardingServiceDep = Annotated[OnboardingService, Depends(get_onboarding_service)]
OnboardingRolePermissionAccess = Annotated[
    CurrentUser,
    Depends(require_role_and_permission(
        ["system_admin", "super_admin", "hr_admin"], ["user:manage"]
    )),
]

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


@router.get("/activation-summary")
async def activation_summary(
    db: AsyncDbSession,
    _: OnboardingRolePermissionAccess,
    batch_id: int | None = Query(None, gt=0),
) -> ActivationSummary:
    """Count accounts in each state and currently usable invitations."""
    return await ActivationRepository(db).summary(batch_id)


@router.get("/batches/{batch_id}/activation-summary")
async def batch_activation_summary(
    batch_id: int,
    db: AsyncDbSession,
    _: OnboardingRolePermissionAccess,
) -> ActivationSummary:
    return await ActivationRepository(db).summary(batch_id)


@router.get("/activations")
async def list_activations(
    db: AsyncDbSession,
    _: OnboardingRolePermissionAccess,
    status: ActivationStatus | None = None,
    has_valid_token: bool | None = None,
    batch_id: int | None = Query(None, gt=0),
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=50),
    search: str | None = Query(
        None,
        max_length=100,
        description=(
            "Case-insensitive partial match on surname, first name, other name, "
            "username, email, IPPIS number or file number. Blank returns all filtered accounts."
        ),
    ),
) -> ActivationPage:
    """List matching accounts. The total includes all matches before pagination."""
    return await ActivationRepository(db).list_accounts(
        batch_id, status, skip, limit, has_valid_token, search=search
    )


@router.get("/users/{user_id}/activation-status")
async def user_activation_status(
    user_id: int,
    db: AsyncDbSession,
    _: OnboardingRolePermissionAccess,
) -> ActivationRead:
    return await ActivationRepository(db).get_account(user_id)


@router.post("/users/{user_id}/resend-activation")
async def resend_activation_email(
    user_id: int,
    db: AsyncDbSession,
    _: OnboardingRolePermissionAccess,
) -> ActivationResend:
    """Replace the current link for an eligible, unactivated account."""
    return await resend_activation(db, user_id)


@router.post("/users/{user_id}/issue-temporary-password")
async def issue_onboarding_password(
    user_id: int,
    data: RecoveryRequest,
    db: AsyncDbSession,
    admin: OnboardingRolePermissionAccess,
    response: Response,
) -> TemporaryPasswordIssued:
    """Return a 24-hour password once for verified, private handover to the user."""
    response.headers["Cache-Control"] = "no-store"
    return await issue_temporary_password(db, user_id, admin, data)


@router.post("/users/{user_id}/change-activation-email")
async def replace_activation_email(
    user_id: int,
    data: ChangeActivationEmail,
    db: AsyncDbSession,
    admin: OnboardingRolePermissionAccess,
) -> ActivationResend:
    """Replace an inaccessible email address and queue a new setup link."""
    return await change_activation_email(db, user_id, admin, data)
