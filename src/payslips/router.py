"""HTTP API for payroll batches and staff payslips."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import Response

from src.core.deps import CurrentUser, get_payslip_service
from src.models.user import User
from src.payslips.access import require_payslip
from src.payslips.rate_limit import enforce_rate_limit
from src.payslips.schemas import (
    AssignGroupRequest,
    BatchDetail,
    BatchPage,
    BatchRead,
    NotificationPreference,
    NotificationPreferenceRead,
    PayslipPage,
    PayslipRead,
    ProgressRead,
    ReasonRequest,
)
from src.payslips.service import PayslipService
from src.core.config import settings

router = APIRouter(prefix="/payslips", tags=["payslips"])

PayslipSvc = Annotated[PayslipService, Depends(get_payslip_service)]
UploadAccess = Annotated[User, Depends(require_payslip("payslip:upload"))]
ViewAllAccess = Annotated[User, Depends(require_payslip("payslip:view_all"))]
ProcessAccess = Annotated[User, Depends(require_payslip("payslip:process"))]
ReviewAccess = Annotated[User, Depends(require_payslip("payslip:review"))]
ApproveAccess = Annotated[User, Depends(require_payslip("payslip:approve"))]
RejectAccess = Annotated[User, Depends(require_payslip("payslip:reject"))]
PublishAccess = Annotated[User, Depends(require_payslip("payslip:publish"))]
ManageAccess = Annotated[User, Depends(require_payslip("payslip:manage"))]
DownloadAccess = Annotated[User, Depends(require_payslip("payslip:download"))]
EmailAccess = Annotated[User, Depends(require_payslip("payslip:email"))]
ReplaceAccess = Annotated[User, Depends(require_payslip("payslip:replace"))]
ArchiveAccess = Annotated[User, Depends(require_payslip("payslip:archive"))]
DeleteAccess = Annotated[User, Depends(require_payslip("payslip:delete"))]


def _ip(request: Request) -> str | None:
    if request.client is None:
        return None
    return request.client.host


def _optional_uuid(value: str | None) -> uuid.UUID | None:
    if value is None or not value.strip():
        return None
    return uuid.UUID(value)


@router.post("/batches", response_model=BatchRead, status_code=status.HTTP_202_ACCEPTED)
async def create_batch(
    request: Request,
    service: PayslipSvc,
    actor: UploadAccess,
    file: UploadFile = File(...),
    payroll_year: int = Form(...),
    payroll_month: int = Form(...),
    description: str | None = Form(None),
    replaces_batch_id: str | None = Form(None),
) -> BatchRead:
    """Store a consolidated PDF and queue splitting. The request does not split it."""
    try:
        replacement = _optional_uuid(replaces_batch_id)
    except ValueError as exc:
        from fastapi import HTTPException

        raise HTTPException(status.HTTP_400_BAD_REQUEST, "replaces_batch_id must be a UUID.") from exc
    batch = await service.create_batch(
        actor,
        file,
        payroll_year=payroll_year,
        payroll_month=payroll_month,
        description=description,
        replaces_batch_id=replacement,
        ip=_ip(request),
    )
    return BatchRead.model_validate(batch)


@router.get("/batches", response_model=BatchPage)
async def list_batches(
    service: PayslipSvc,
    _: ViewAllAccess,
    year: int | None = None,
    month: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = 1,
    page_size: int = 20,
) -> BatchPage:
    return await service.list_batches(
        year=year,
        month=month,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@router.get("/batches/{batch_id}", response_model=BatchDetail)
async def get_batch(
    batch_id: uuid.UUID,
    service: PayslipSvc,
    _: ViewAllAccess,
    payslip_page: int = 1,
    payslip_page_size: int = 50,
) -> BatchDetail:
    return await service.get_batch(
        batch_id,
        payslip_page=payslip_page,
        payslip_page_size=payslip_page_size,
    )


@router.get("/batches/{batch_id}/progress", response_model=ProgressRead)
async def batch_progress(
    batch_id: uuid.UUID,
    service: PayslipSvc,
    _: ViewAllAccess,
) -> ProgressRead:
    return await service.progress(batch_id)


@router.post("/batches/{batch_id}/process", response_model=BatchRead, status_code=status.HTTP_202_ACCEPTED)
async def process_batch(
    batch_id: uuid.UUID,
    service: PayslipSvc,
    _: ProcessAccess,
) -> BatchRead:
    batch = await service.request_processing(batch_id)
    return BatchRead.model_validate(batch)


@router.post("/batches/{batch_id}/groups/{group_id}/assign", response_model=PayslipRead)
async def assign_group(
    batch_id: uuid.UUID,
    group_id: uuid.UUID,
    body: AssignGroupRequest,
    service: PayslipSvc,
    actor: ReviewAccess,
) -> PayslipRead:
    payslip = await service.assign_group(actor, batch_id, group_id, body.ippis_number)
    return service._payslip_read(payslip, None)


@router.post("/batches/{batch_id}/groups/{group_id}/discard", status_code=status.HTTP_204_NO_CONTENT)
async def discard_group(
    batch_id: uuid.UUID,
    group_id: uuid.UUID,
    service: PayslipSvc,
    actor: ReviewAccess,
) -> None:
    await service.discard_group(actor, batch_id, group_id)


@router.post(
    "/batches/{batch_id}/payslips/{payslip_id}/discard",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def discard_unmatched(
    batch_id: uuid.UUID,
    payslip_id: uuid.UUID,
    service: PayslipSvc,
    _: ReviewAccess,
) -> None:
    await service.discard_payslip(batch_id, payslip_id)


@router.post("/batches/{batch_id}/rematch")
async def rematch_batch(
    batch_id: uuid.UUID,
    service: PayslipSvc,
    _: ReviewAccess,
) -> dict[str, int]:
    linked = await service.rematch(batch_id)
    return {"linked": linked}


@router.post("/batches/{batch_id}/submit", response_model=BatchRead)
async def submit_batch(
    batch_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: ReviewAccess,
) -> BatchRead:
    batch = await service.submit(actor, batch_id, _ip(request))
    return BatchRead.model_validate(batch)


@router.post("/batches/{batch_id}/approve", response_model=BatchRead)
async def approve_batch(
    batch_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: ApproveAccess,
) -> BatchRead:
    batch = await service.approve(actor, batch_id, _ip(request))
    return BatchRead.model_validate(batch)


@router.post("/batches/{batch_id}/reject", response_model=BatchRead)
async def reject_batch(
    batch_id: uuid.UUID,
    body: ReasonRequest,
    request: Request,
    service: PayslipSvc,
    actor: RejectAccess,
) -> BatchRead:
    batch = await service.reject(actor, batch_id, body.reason, _ip(request))
    return BatchRead.model_validate(batch)


@router.post("/batches/{batch_id}/publish", response_model=BatchRead)
async def publish_batch(
    batch_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: PublishAccess,
) -> BatchRead:
    batch = await service.publish(actor, batch_id, _ip(request))
    return BatchRead.model_validate(batch)


@router.post("/batches/{batch_id}/cancel", response_model=BatchRead)
async def cancel_batch(
    batch_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: ManageAccess,
) -> BatchRead:
    batch = await service.cancel(actor, batch_id, _ip(request))
    return BatchRead.model_validate(batch)


@router.post("/batches/{batch_id}/archive", response_model=BatchRead)
async def archive_batch(
    batch_id: uuid.UUID,
    body: ReasonRequest,
    request: Request,
    service: PayslipSvc,
    actor: ArchiveAccess,
) -> BatchRead:
    batch = await service.archive(actor, batch_id, body.reason, _ip(request))
    return BatchRead.model_validate(batch)


@router.delete("/batches/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_batch(
    batch_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: DeleteAccess,
) -> None:
    await service.delete_batch(actor, batch_id, _ip(request))


@router.get("/me", response_model=PayslipPage)
async def list_my_payslips(
    service: PayslipSvc,
    actor: CurrentUser,
    year: int | None = None,
    month: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PayslipPage:
    return await service.list_mine(
        actor, year=year, month=month, page=page, page_size=page_size
    )


@router.patch("/me/notifications", response_model=NotificationPreferenceRead)
async def update_my_notification_preference(
    body: NotificationPreference,
    service: PayslipSvc,
    actor: CurrentUser,
) -> NotificationPreferenceRead:
    enabled = await service.set_email_preference(actor, body.payslip_email_opt_in)
    return NotificationPreferenceRead(payslip_email_opt_in=enabled)


@router.get("/me/{payslip_id}", response_model=PayslipRead)
async def get_my_payslip(
    payslip_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: CurrentUser,
) -> PayslipRead:
    return await service.get_for_actor(actor, payslip_id, admin=False, ip=_ip(request))


@router.get("/me/{payslip_id}/download")
async def download_my_payslip(
    payslip_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: CurrentUser,
) -> Response:
    await enforce_rate_limit(
        "download",
        actor.id,
        settings.payslip_download_rate_limit,
        3600,
    )
    data, filename = await service.download(actor, payslip_id, admin=False, ip=_ip(request))
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("", response_model=PayslipPage)
async def list_payslips(
    service: PayslipSvc,
    _: ViewAllAccess,
    year: int | None = None,
    month: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = 1,
    page_size: int = 20,
) -> PayslipPage:
    return await service.list_admin(
        year=year,
        month=month,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@router.get("/{payslip_id}", response_model=PayslipRead)
async def get_payslip(
    payslip_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: ViewAllAccess,
) -> PayslipRead:
    return await service.get_for_actor(actor, payslip_id, admin=True, ip=_ip(request))


@router.get("/{payslip_id}/download")
async def download_payslip(
    payslip_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: DownloadAccess,
) -> Response:
    await enforce_rate_limit(
        "download",
        actor.id,
        settings.payslip_download_rate_limit,
        3600,
    )
    data, filename = await service.download(actor, payslip_id, admin=True, ip=_ip(request))
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{payslip_id}/resend-email", status_code=status.HTTP_202_ACCEPTED)
async def resend_payslip_email(
    payslip_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: EmailAccess,
) -> dict[str, str]:
    await enforce_rate_limit(
        "resend",
        actor.id,
        settings.payslip_resend_rate_limit,
        3600,
    )
    await service.resend(actor, payslip_id, _ip(request))
    return {"status": "queued"}


@router.post("/{payslip_id}/replace", response_model=PayslipRead, status_code=status.HTTP_202_ACCEPTED)
async def replace_payslip(
    payslip_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: ReplaceAccess,
    file: UploadFile = File(...),
    reason: str = Form(..., min_length=5, max_length=2000),
) -> PayslipRead:
    payslip = await service.replace_payslip(actor, payslip_id, file, reason, _ip(request))
    return service._payslip_read(payslip, None)


@router.post("/{payslip_id}/approve-replacement", response_model=PayslipRead)
async def approve_replacement(
    payslip_id: uuid.UUID,
    request: Request,
    service: PayslipSvc,
    actor: ApproveAccess,
) -> PayslipRead:
    payslip = await service.approve_replacement(actor, payslip_id, _ip(request))
    return service._payslip_read(payslip, None)


@router.post("/{payslip_id}/reject-replacement", status_code=status.HTTP_204_NO_CONTENT)
async def reject_replacement(
    payslip_id: uuid.UUID,
    body: ReasonRequest,
    request: Request,
    service: PayslipSvc,
    actor: RejectAccess,
) -> None:
    await service.reject_replacement(actor, payslip_id, body.reason, _ip(request))
