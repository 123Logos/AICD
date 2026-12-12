"""Optional org identity registration, approval queues, and system admin columns (ADR-035).

增量变更（向后兼容全部存量数据）：
1. `users` 新增 `account_status`、`is_system_admin`、`must_change_password` 三列及 CHECK 约束；
2. 新建 `organization_membership_applications`（教师/学生入组审批队列，仅本组织管理员可审）；
3. 新建 `organization_registration_applications`（组织注册审批队列，仅系统管理员可审）。

downgrade 可逆：先删两张新表，再移除 `users` 新增的三列与约束。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from alembic import op

revision: str = "20261212_0029"
down_revision: str | Sequence[str] | None = "20261114_0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table_args() -> dict[str, str]:
    return {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_0900_ai_ci",
    }


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
    ]


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "account_status",
            sa.String(32),
            nullable=False,
            server_default="active",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "is_system_admin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.create_check_constraint(
        "ck_users_account_status",
        "users",
        "account_status IN ('active', 'pending_org_approval', "
        "'pending_system_approval', 'rejected')",
    )

    op.create_table(
        "organization_membership_applications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("requested_role", sa.String(20), nullable=False),
        sa.Column("submitted_organization_code", sa.String(50), nullable=False),
        sa.Column("submitted_organization_name", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reviewer_user_id", sa.String(36), nullable=True),
        sa.Column("review_note", sa.String(500), nullable=True),
        sa.Column("reviewed_at", mysql.DATETIME(fsp=6), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "requested_role IN ('student', 'teacher')",
            name="ck_org_membership_apps_role",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_org_membership_apps_status",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_org_membership_apps_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_org_membership_apps_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["users.id"],
            name="fk_org_membership_apps_reviewer",
            ondelete="SET NULL",
        ),
        **_table_args(),
    )
    op.create_index(
        "ix_org_membership_apps_org_status_created",
        "organization_membership_applications",
        ["organization_id", "status", "created_at"],
    )
    op.create_index(
        "ix_org_membership_apps_user",
        "organization_membership_applications",
        ["user_id"],
    )

    op.create_table(
        "organization_registration_applications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("applicant_user_id", sa.String(36), nullable=False),
        sa.Column("organization_name", sa.String(100), nullable=False),
        sa.Column("organization_code", sa.String(50), nullable=False),
        sa.Column("organization_kind", sa.String(20), nullable=False, server_default="school"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_organization_id", sa.String(36), nullable=True),
        sa.Column("reviewer_user_id", sa.String(36), nullable=True),
        sa.Column("review_note", sa.String(500), nullable=True),
        sa.Column("reviewed_at", mysql.DATETIME(fsp=6), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "organization_kind IN ('school', 'college', 'company')",
            name="ck_org_reg_apps_kind",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_org_reg_apps_status",
        ),
        sa.ForeignKeyConstraint(
            ["applicant_user_id"],
            ["users.id"],
            name="fk_org_reg_apps_applicant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_organization_id"],
            ["organizations.id"],
            name="fk_org_reg_apps_created_org",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["users.id"],
            name="fk_org_reg_apps_reviewer",
            ondelete="SET NULL",
        ),
        **_table_args(),
    )
    op.create_index(
        "ix_org_reg_apps_status_created",
        "organization_registration_applications",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_org_reg_apps_code_status",
        "organization_registration_applications",
        ["organization_code", "status"],
    )
    op.create_index(
        "ix_org_reg_apps_applicant",
        "organization_registration_applications",
        ["applicant_user_id"],
    )


def downgrade() -> None:
    op.drop_table("organization_registration_applications")
    op.drop_table("organization_membership_applications")
    op.drop_constraint("ck_users_account_status", "users", type_="check")
    op.drop_column("users", "must_change_password")
    op.drop_column("users", "is_system_admin")
    op.drop_column("users", "account_status")
