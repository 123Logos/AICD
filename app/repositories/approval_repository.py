"""组织身份申请与组织注册申请的映射与仓储（ADR-035）。

两类审批在物理表与业务语义上严格隔离：
1. `OrganizationMembershipApplication`：教师/学生注册时组织码存在但组织名称不匹配，
   由组织码唯一确定的组织的 `school_admin` 审批；
2. `OrganizationRegistrationApplication`：新组织注册申请，由系统管理员（`system_admin`）审批。

写方法默认只 `flush()`，提交点由服务层掌握，确保申请状态、账号状态、组织/成员关系与审计同事务。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import DateTime, String, select
from sqlalchemy.orm import Mapped, Session, aliased, mapped_column

from app.core.datetime_display import utc_now
from app.repositories.organization_repository import normalize_code
from app.repositories.user_repository import Base, User


class ApplicationStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class OrganizationMembershipApplication(Base):
    __tablename__ = "organization_membership_applications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(36), nullable=False)
    requested_role: Mapped[str] = mapped_column(String(20), nullable=False)
    submitted_organization_code: Mapped[str] = mapped_column(String(50), nullable=False)
    submitted_organization_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ApplicationStatus.PENDING
    )
    reviewer_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class OrganizationRegistrationApplication(Base):
    __tablename__ = "organization_registration_applications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    applicant_user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    organization_name: Mapped[str] = mapped_column(String(100), nullable=False)
    organization_code: Mapped[str] = mapped_column(String(50), nullable=False)
    organization_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="school")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ApplicationStatus.PENDING
    )
    created_organization_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewer_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ApprovalRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------- 组织成员身份申请（校级审批） -------------------------

    def create_membership_application(
        self,
        *,
        user_id: str,
        organization_id: str,
        requested_role: str,
        submitted_organization_code: str,
        submitted_organization_name: str,
    ) -> OrganizationMembershipApplication:
        now = utc_now()
        application = OrganizationMembershipApplication(
            id=str(uuid4()),
            user_id=user_id,
            organization_id=organization_id,
            requested_role=requested_role,
            submitted_organization_code=normalize_code(submitted_organization_code),
            submitted_organization_name=submitted_organization_name.strip(),
            status=ApplicationStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        self._session.add(application)
        self._session.flush()
        return application

    def get_membership_application(
        self, application_id: str
    ) -> OrganizationMembershipApplication | None:
        return self._session.get(OrganizationMembershipApplication, application_id)

    def get_latest_membership_application_for_user(
        self, user_id: str
    ) -> OrganizationMembershipApplication | None:
        return self._session.scalar(
            select(OrganizationMembershipApplication)
            .where(OrganizationMembershipApplication.user_id == user_id)
            .order_by(OrganizationMembershipApplication.created_at.desc())
        )

    def list_membership_applications(
        self,
        *,
        organization_id: str,
        status: str | None = None,
    ) -> list[tuple[OrganizationMembershipApplication, User, str | None]]:
        reviewer = aliased(User)
        statement = (
            select(OrganizationMembershipApplication, User, reviewer.username)
            .join(User, User.id == OrganizationMembershipApplication.user_id)
            .outerjoin(reviewer, reviewer.id == OrganizationMembershipApplication.reviewer_user_id)
            .where(OrganizationMembershipApplication.organization_id == organization_id)
            .order_by(OrganizationMembershipApplication.created_at.desc())
        )
        if status is not None:
            statement = statement.where(OrganizationMembershipApplication.status == status)
        rows = self._session.execute(statement).all()
        return [(app_row, applicant, reviewer_name) for app_row, applicant, reviewer_name in rows]

    def mark_membership_application_reviewed(
        self,
        application: OrganizationMembershipApplication,
        *,
        status: str,
        reviewer_user_id: str,
        review_note: str | None = None,
    ) -> OrganizationMembershipApplication:
        now = utc_now()
        application.status = status
        application.reviewer_user_id = reviewer_user_id
        application.review_note = (
            review_note.strip() if review_note and review_note.strip() else None
        )
        application.reviewed_at = now
        application.updated_at = now
        self._session.flush()
        return application

    # ------------------------- 组织注册申请（系统级审批） -------------------------

    def create_organization_registration(
        self,
        *,
        applicant_user_id: str,
        organization_name: str,
        organization_code: str,
        organization_kind: str = "school",
    ) -> OrganizationRegistrationApplication:
        now = utc_now()
        application = OrganizationRegistrationApplication(
            id=str(uuid4()),
            applicant_user_id=applicant_user_id,
            organization_name=organization_name.strip(),
            organization_code=normalize_code(organization_code),
            organization_kind=organization_kind,
            status=ApplicationStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        self._session.add(application)
        self._session.flush()
        return application

    def get_organization_registration(
        self, application_id: str
    ) -> OrganizationRegistrationApplication | None:
        return self._session.get(OrganizationRegistrationApplication, application_id)

    def get_pending_organization_registration_by_code(
        self, organization_code: str
    ) -> OrganizationRegistrationApplication | None:
        return self._session.scalar(
            select(OrganizationRegistrationApplication).where(
                OrganizationRegistrationApplication.organization_code
                == normalize_code(organization_code),
                OrganizationRegistrationApplication.status == ApplicationStatus.PENDING,
            )
        )

    def get_latest_organization_registration_for_user(
        self, user_id: str
    ) -> OrganizationRegistrationApplication | None:
        return self._session.scalar(
            select(OrganizationRegistrationApplication)
            .where(OrganizationRegistrationApplication.applicant_user_id == user_id)
            .order_by(OrganizationRegistrationApplication.created_at.desc())
        )

    def list_organization_registrations(
        self, *, status: str | None = None
    ) -> list[tuple[OrganizationRegistrationApplication, User, str | None]]:
        reviewer = aliased(User)
        statement = (
            select(OrganizationRegistrationApplication, User, reviewer.username)
            .join(User, User.id == OrganizationRegistrationApplication.applicant_user_id)
            .outerjoin(
                reviewer, reviewer.id == OrganizationRegistrationApplication.reviewer_user_id
            )
            .order_by(OrganizationRegistrationApplication.created_at.desc())
        )
        if status is not None:
            statement = statement.where(OrganizationRegistrationApplication.status == status)
        rows = self._session.execute(statement).all()
        return [(app_row, applicant, reviewer_name) for app_row, applicant, reviewer_name in rows]

    def mark_organization_registration_reviewed(
        self,
        application: OrganizationRegistrationApplication,
        *,
        status: str,
        reviewer_user_id: str,
        review_note: str | None = None,
        created_organization_id: str | None = None,
    ) -> OrganizationRegistrationApplication:
        now = utc_now()
        application.status = status
        application.reviewer_user_id = reviewer_user_id
        application.review_note = (
            review_note.strip() if review_note and review_note.strip() else None
        )
        application.created_organization_id = created_organization_id
        application.reviewed_at = now
        application.updated_at = now
        self._session.flush()
        return application

    def commit(self) -> None:
        self._session.commit()
