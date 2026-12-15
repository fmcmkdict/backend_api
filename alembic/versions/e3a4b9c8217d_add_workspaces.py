"""Add configurable workspaces and workspace access permissions.

Revision ID: e3a4b9c8217d
Revises: d4e1b7a90c33
Create Date: 2026-12-09
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e3a4b9c8217d"
down_revision: Union[str, Sequence[str], None] = "d4e1b7a90c33"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


WORKSPACE_PERMISSIONS = (
    ("workspace:hr", "Access the Human Resources workspace"),
    ("workspace:finance", "Access the Finance workspace"),
    ("workspace:setup", "Access the Setup workspace"),
    (
        "workspace:reports_analytics",
        "Access the Reports and Analytics workspace",
    ),
)

DEFAULT_WORKSPACES = (
    {
        "slug": "staff",
        "name": "Staff",
        "description": "Staff profile and self-service",
        "icon_key": "person",
        "display_order": 1,
        "is_enabled": True,
        "is_default": True,
        "access_permission": None,
    },
    {
        "slug": "hr",
        "name": "Human Resources",
        "description": "Staff records and HR processes",
        "icon_key": "people",
        "display_order": 2,
        "is_enabled": True,
        "is_default": False,
        "access_permission": "workspace:hr",
    },
    {
        "slug": "finance",
        "name": "Finance",
        "description": "Payroll and finance operations",
        "icon_key": "wallet",
        "display_order": 3,
        "is_enabled": True,
        "is_default": False,
        "access_permission": "workspace:finance",
    },
    {
        "slug": "setup",
        "name": "Setup",
        "description": "System and organization configuration",
        "icon_key": "settings",
        "display_order": 4,
        "is_enabled": True,
        "is_default": False,
        "access_permission": "workspace:setup",
    },
    {
        "slug": "reports_analytics",
        "name": "Reports & Analytics",
        "description": "Operational reports and analytics",
        "icon_key": "chart",
        "display_order": 5,
        "is_enabled": True,
        "is_default": False,
        "access_permission": "workspace:reports_analytics",
    },
)


def upgrade() -> None:
    op.create_table(
        "workspaces",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("icon_key", sa.String(length=64), nullable=True),
        sa.Column(
            "display_order",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "is_enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "is_default",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("access_permission", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["access_permission"],
            ["permissions.name"],
            name="fk_workspaces_access_permission_permissions",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_workspaces"),
    )
    op.create_index("ix_workspaces_slug", "workspaces", ["slug"], unique=True)
    op.create_index(
        "ix_workspaces_access_permission",
        "workspaces",
        ["access_permission"],
        unique=False,
    )

    permissions = sa.table(
        "permissions",
        sa.column("name", sa.String(length=100)),
        sa.column("description", sa.String(length=255)),
    )
    op.bulk_insert(
        permissions,
        [
            {"name": name, "description": description}
            for name, description in WORKSPACE_PERMISSIONS
        ],
    )

    workspaces = sa.table(
        "workspaces",
        sa.column("slug", sa.String(length=50)),
        sa.column("name", sa.String(length=100)),
        sa.column("description", sa.String(length=255)),
        sa.column("icon_key", sa.String(length=64)),
        sa.column("display_order", sa.Integer()),
        sa.column("is_enabled", sa.Boolean()),
        sa.column("is_default", sa.Boolean()),
        sa.column("access_permission", sa.String(length=100)),
    )
    op.bulk_insert(workspaces, list(DEFAULT_WORKSPACES))


def downgrade() -> None:
    workspace_slugs = [workspace["slug"] for workspace in DEFAULT_WORKSPACES]
    permission_names = [name for name, _ in WORKSPACE_PERMISSIONS]
    workspaces = sa.table(
        "workspaces", sa.column("slug", sa.String(length=50))
    )
    permissions = sa.table(
        "permissions", sa.column("name", sa.String(length=100))
    )
    connection = op.get_bind()
    connection.execute(
        sa.delete(workspaces).where(workspaces.c.slug.in_(workspace_slugs))
    )
    connection.execute(
        sa.delete(permissions).where(permissions.c.name.in_(permission_names))
    )
    op.drop_index("ix_workspaces_access_permission", table_name="workspaces")
    op.drop_index("ix_workspaces_slug", table_name="workspaces")
    op.drop_table("workspaces")
