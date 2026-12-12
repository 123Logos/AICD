"""系统管理员服务：组织注册申请审批与初始系统管理员幂等引导（ADR-035）。

本层不接触 HTTP：权限校验在路由层通过 `require_permission(SYSTEM_ORG_APPROVE)` 执行，
服务层负责原子事务与数据一致性（组织生效 + 申请人成为该组织 `school_admin` + 账号激活 + 审计）。
"""

from __future__ import annotations

import json
import logging

from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.permissions import UserRole
from app.core.security import hash_password
from app.repositories.approval_repository import (
    ApplicationStatus,
    ApprovalRepository,
    OrganizationRegistrationApplication,
)
from app.repositories.audit_log_repository import AuditAction, AuditLogRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import AccountStatus, User, UserRepository
from app.services.auth_service import CurrentUserContext

logger = logging.getLogger(__name__)


class SystemAdminError(Exception):
    """系统管理域错误基类。"""


class OrgRegistrationNotFoundError(SystemAdminError):
    """组织注册申请不存在。"""


class OrgRegistrationAlreadyReviewedError(SystemAdminError):
    """组织注册申请已审批过，不可重复操作。"""


class OrgRegistrationCodeConflictError(SystemAdminError):
    """组织码已被其他组织占用，无法通过本次组织注册申请。"""


def ensure_initial_system_admin(users: UserRepository, settings: Settings) -> bool:
    """幂等初始化系统管理员账号（ADR-035）。

    规则：
    - 账号已存在：什么都不做，绝不重置密码或覆盖已有字段；
    - 账号不存在且当前环境解析不到初始密码（例如生产未配置 `INITIAL_SYSTEM_ADMIN_PASSWORD`）：
      跳过并打告警（绝不回落硬编码默认口令，也绝不输出密码）；
    - 账号不存在且拿到了初始密码：以现有 bcrypt 哈希创建 `is_system_admin=True`、
      `must_change_password=True` 的活跃账号。
    """
    username = settings.initial_system_admin_username.strip().lower()
    if not username:
        return False
    if users.get_by_username(username) is not None:
        return False

    raw_password = settings.resolved_initial_system_admin_password()
    if not raw_password:
        logger.warning(
            "未配置 INITIAL_SYSTEM_ADMIN_PASSWORD（environment=%s），跳过初始系统管理员创建。",
            settings.environment,
        )
        return False

    try:
        users.create_user(
            username=username,
            password_hash=hash_password(raw_password),
            account_status=AccountStatus.ACTIVE,
            is_system_admin=True,
            must_change_password=True,
            commit=True,
        )
    except IntegrityError:
        # 多进程并发启动时另一实例已先创建：视为已存在，保持幂等。
        return False

    logger.info("已初始化系统管理员账号：%s（首次登录后须修改初始密码）。", username)
    return True


class SystemAdminService:
    def __init__(
        self,
        approvals: ApprovalRepository,
        organizations: OrganizationRepository,
        users: UserRepository,
        audit: AuditLogRepository,
    ) -> None:
        self._approvals = approvals
        self._organizations = organizations
        self._users = users
        self._audit = audit

    def list_organization_registrations(
        self, *, status: str | None = None
    ) -> list[tuple[OrganizationRegistrationApplication, User, str | None]]:
        return self._approvals.list_organization_registrations(status=status)

    def approve_organization_registration(
        self,
        context: CurrentUserContext,
        *,
        application_id: str,
        review_note: str | None = None,
        ip: str | None = None,
    ) -> OrganizationRegistrationApplication:
        application = self._approvals.get_organization_registration(application_id)
        if application is None:
            raise OrgRegistrationNotFoundError(application_id)
        if application.status != ApplicationStatus.PENDING:
            raise OrgRegistrationAlreadyReviewedError(application_id)
        if self._organizations.get_by_code(application.organization_code) is not None:
            raise OrgRegistrationCodeConflictError(application.organization_code)
        applicant = self._users.get_by_id(application.applicant_user_id)
        if applicant is None:
            raise OrgRegistrationNotFoundError(application_id)

        organization = self._organizations.create(
            code=application.organization_code,
            name=application.organization_name,
            kind=application.organization_kind,
        )
        self._organizations.add_member(
            organization_id=organization.id,
            user_id=applicant.id,
            role=UserRole.SCHOOL_ADMIN,
        )
        self._users.set_account_status(applicant, AccountStatus.ACTIVE)
        self._approvals.mark_organization_registration_reviewed(
            application,
            status=ApplicationStatus.APPROVED,
            reviewer_user_id=context.user.id,
            review_note=review_note,
            created_organization_id=organization.id,
        )
        self._audit.record(
            action=AuditAction.ORGANIZATION_CREATE,
            actor_user_id=context.user.id,
            organization_id=organization.id,
            target_type="organization",
            target_id=organization.id,
            detail=json.dumps(
                {
                    "code": organization.code,
                    "kind": organization.kind,
                    "source": "org_registration_approved",
                },
                ensure_ascii=False,
            ),
            ip=ip,
        )
        self._audit.record(
            action=AuditAction.ORG_REGISTRATION_APPROVE,
            actor_user_id=context.user.id,
            organization_id=organization.id,
            target_type="org_registration",
            target_id=application.id,
            detail=json.dumps(
                {
                    "applicant_user_id": applicant.id,
                    "organization_code": organization.code,
                },
                ensure_ascii=False,
            ),
            ip=ip,
        )
        self._audit.record(
            action=AuditAction.MEMBER_JOIN,
            actor_user_id=context.user.id,
            organization_id=organization.id,
            target_type="user",
            target_id=applicant.id,
            detail=json.dumps(
                {"role": UserRole.SCHOOL_ADMIN, "source": "org_registration_approved"},
                ensure_ascii=False,
            ),
            ip=ip,
        )
        self._approvals.commit()
        return application

    def reject_organization_registration(
        self,
        context: CurrentUserContext,
        *,
        application_id: str,
        review_note: str | None = None,
        ip: str | None = None,
    ) -> OrganizationRegistrationApplication:
        application = self._approvals.get_organization_registration(application_id)
        if application is None:
            raise OrgRegistrationNotFoundError(application_id)
        if application.status != ApplicationStatus.PENDING:
            raise OrgRegistrationAlreadyReviewedError(application_id)
        applicant = self._users.get_by_id(application.applicant_user_id)
        if applicant is None:
            raise OrgRegistrationNotFoundError(application_id)

        self._users.set_account_status(applicant, AccountStatus.REJECTED)
        self._approvals.mark_organization_registration_reviewed(
            application,
            status=ApplicationStatus.REJECTED,
            reviewer_user_id=context.user.id,
            review_note=review_note,
        )
        self._audit.record(
            action=AuditAction.ORG_REGISTRATION_REJECT,
            actor_user_id=context.user.id,
            organization_id=None,
            target_type="org_registration",
            target_id=application.id,
            detail=json.dumps(
                {
                    "applicant_user_id": applicant.id,
                    "organization_code": application.organization_code,
                },
                ensure_ascii=False,
            ),
            ip=ip,
        )
        self._approvals.commit()
        return application
