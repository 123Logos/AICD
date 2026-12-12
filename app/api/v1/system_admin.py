"""系统管理员路由（ADR-035，前缀 `/system`）。

所有端点均通过 `require_permission(SYSTEM_ORG_APPROVE)` 在后端强制校验系统管理员权限，
组织管理员（`school_admin`）、教师与学生一律 403。
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.core.error_messages import ErrorMessage
from app.core.permissions import SYSTEM_ORG_APPROVE
from app.core.responses import success_response
from app.schemas.organization import ApplicationReviewRequest, OrganizationRegistrationRead
from app.services.auth_service import CurrentUserContext
from app.services.dependencies import (
    client_ip,
    get_system_admin_service,
    require_permission,
)
from app.services.system_admin_service import (
    OrgRegistrationAlreadyReviewedError,
    OrgRegistrationCodeConflictError,
    OrgRegistrationNotFoundError,
    SystemAdminError,
    SystemAdminService,
)

router = APIRouter(prefix="/system", tags=["system-admin"])

SystemAdminServiceDep = Annotated[SystemAdminService, Depends(get_system_admin_service)]
SystemAdminDep = Annotated[CurrentUserContext, Depends(require_permission(SYSTEM_ORG_APPROVE))]


def _translate(error: SystemAdminError) -> HTTPException:
    if isinstance(error, OrgRegistrationNotFoundError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorMessage.APPLICATION_NOT_FOUND,
        )
    if isinstance(error, OrgRegistrationAlreadyReviewedError):
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=ErrorMessage.APPLICATION_ALREADY_REVIEWED,
        )
    if isinstance(error, OrgRegistrationCodeConflictError):
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=ErrorMessage.ORGANIZATION_CODE_EXISTS,
        )
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=ErrorMessage.ORGANIZATION_ACTION_FAILED,
    )


@router.get("/organization-applications")
def list_organization_registrations(
    request: Request,
    _: SystemAdminDep,
    service: SystemAdminServiceDep,
    application_status: Annotated[
        Literal["pending", "approved", "rejected"] | None,
        Query(alias="status"),
    ] = None,
) -> dict[str, Any]:
    """系统管理员查看组织注册申请列表。"""
    rows = service.list_organization_registrations(status=application_status)
    return success_response(
        request,
        {
            "items": [
                OrganizationRegistrationRead(
                    id=app_row.id,
                    applicant_user_id=applicant.id,
                    applicant_username=applicant.username,
                    applicant_email=applicant.email,
                    applicant_phone=applicant.phone,
                    organization_name=app_row.organization_name,
                    organization_code=app_row.organization_code,
                    organization_kind=app_row.organization_kind,  # type: ignore[arg-type]
                    status=app_row.status,  # type: ignore[arg-type]
                    created_organization_id=app_row.created_organization_id,
                    review_note=app_row.review_note,
                    reviewer_username=reviewer_username,
                    reviewed_at=app_row.reviewed_at,
                    created_at=app_row.created_at,
                ).model_dump(mode="json")
                for app_row, applicant, reviewer_username in rows
            ]
        },
    )


@router.post("/organization-applications/{application_id}/approve")
def approve_organization_registration(
    application_id: str,
    request: Request,
    context: SystemAdminDep,
    service: SystemAdminServiceDep,
    payload: ApplicationReviewRequest | None = None,
) -> dict[str, Any]:
    """系统管理员审批通过组织注册申请：组织正式生效，申请人成为该组织管理员。"""
    try:
        reviewed = service.approve_organization_registration(
            context,
            application_id=application_id,
            review_note=payload.review_note if payload else None,
            ip=client_ip(request),
        )
    except SystemAdminError as error:
        raise _translate(error) from error
    return success_response(
        request,
        {
            "application_id": reviewed.id,
            "status": reviewed.status,
            "organization_id": reviewed.created_organization_id,
            "applicant_user_id": reviewed.applicant_user_id,
        },
    )


@router.post("/organization-applications/{application_id}/reject")
def reject_organization_registration(
    application_id: str,
    request: Request,
    context: SystemAdminDep,
    service: SystemAdminServiceDep,
    payload: ApplicationReviewRequest | None = None,
) -> dict[str, Any]:
    """系统管理员拒绝组织注册申请：不创建组织，申请人账号标记为已拒绝。"""
    try:
        reviewed = service.reject_organization_registration(
            context,
            application_id=application_id,
            review_note=payload.review_note if payload else None,
            ip=client_ip(request),
        )
    except SystemAdminError as error:
        raise _translate(error) from error
    return success_response(
        request,
        {
            "application_id": reviewed.id,
            "status": reviewed.status,
            "applicant_user_id": reviewed.applicant_user_id,
        },
    )
