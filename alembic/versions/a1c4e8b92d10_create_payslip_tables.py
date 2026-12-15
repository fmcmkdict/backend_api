"""create payslip tables

Revision ID: a1c4e8b92d10
Revises: fb7f5c707b40
Create Date: 2026-11-26 17:20:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a1c4e8b92d10"
down_revision: Union[str, Sequence[str], None] = "fb7f5c707b40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PAYSLIP_PERMISSIONS = (
    ("payslip:upload", "Upload a consolidated payroll PDF"),
    ("payslip:view_all", "View every payroll batch and payslip"),
    ("payslip:view_own", "View own published payslips"),
    ("payslip:process", "Start or retry payroll PDF processing"),
    ("payslip:review", "Resolve unidentified pages and submit a batch for approval"),
    ("payslip:approve", "Approve a payroll batch or a single-payslip replacement"),
    ("payslip:approve_own", "Approve or publish a batch the same user uploaded"),
    ("payslip:reject", "Reject a payroll batch"),
    ("payslip:publish", "Publish an approved payroll batch to staff"),
    ("payslip:download", "Download any payslip through the admin API"),
    ("payslip:email", "Resend a payslip notification email"),
    ("payslip:archive", "Archive a payroll period and remove stored files"),
    ("payslip:delete", "Delete a cancelled or failed payroll batch"),
    ("payslip:replace", "Replace one published payslip with a corrected PDF"),
    ("payslip:manage", "All payslip administrative actions"),
)


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "payslip_email_opt_in",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )

    op.create_table(
        "payslip_batches",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("payroll_year", sa.Integer(), nullable=False),
        sa.Column("payroll_month", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("source_public_id", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=40), server_default=sa.text("'UPLOADED'"), nullable=False),
        sa.Column("staff_matched", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("unmatched", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("duplicates", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("upload_failed", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("pages_unassigned", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("missing_staff_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("expected_staff_count", sa.Integer(), nullable=True),
        sa.Column("uploaded_by_id", sa.Integer(), nullable=True),
        sa.Column("published_by_id", sa.Integer(), nullable=True),
        sa.Column("replaces_batch_id", sa.Uuid(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processing_finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "payroll_month >= 1 AND payroll_month <= 12",
            name="ck_payslip_batches_payroll_month_range",
        ),
        sa.CheckConstraint(
            "payroll_year >= 2000 AND payroll_year <= 2100",
            name="ck_payslip_batches_payroll_year_range",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_id"],
            ["users.id"],
            name="fk_payslip_batches_uploaded_by_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["published_by_id"],
            ["users.id"],
            name="fk_payslip_batches_published_by_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["replaces_batch_id"],
            ["payslip_batches.id"],
            name="fk_payslip_batches_replaces_batch_id_payslip_batches",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslip_batches"),
    )
    op.create_index("ix_payslip_batches_uploaded_by_id", "payslip_batches", ["uploaded_by_id"])
    op.create_index("ix_payslip_batches_status", "payslip_batches", ["status"])
    op.create_index("ix_payslip_batches_period", "payslip_batches", ["payroll_year", "payroll_month"])
    op.create_index(
        "uq_payslip_batches_inflight_period",
        "payslip_batches",
        ["payroll_year", "payroll_month"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('UPLOADED', 'PROCESSING', 'PROCESSING_FAILED', "
            "'PROCESSING_COMPLETED', 'PENDING_APPROVAL', 'APPROVED')"
        ),
    )
    op.create_index(
        "uq_payslip_batches_published_period",
        "payslip_batches",
        ["payroll_year", "payroll_month"],
        unique=True,
        postgresql_where=sa.text("status = 'PUBLISHED'"),
    )

    op.create_table(
        "payslips",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("ippis_number", sa.String(length=100), nullable=True),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("cloudinary_public_id", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=40), server_default=sa.text("'GENERATED'"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("replacement_reason", sa.Text(), nullable=True),
        sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status <> 'PUBLISHED' OR user_id IS NOT NULL",
            name="ck_payslips_published_has_user",
        ),
        sa.CheckConstraint(
            "page_end >= page_start AND page_start >= 1",
            name="ck_payslips_page_range",
        ),
        sa.CheckConstraint("version >= 1", name="ck_payslips_version_positive"),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["payslip_batches.id"],
            name="fk_payslips_batch_id_payslip_batches",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_payslips_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name="fk_payslips_created_by_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["payslips.id"],
            name="fk_payslips_supersedes_id_payslips",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslips"),
        sa.UniqueConstraint("cloudinary_public_id", name="uq_payslips_cloudinary_public_id"),
    )
    op.create_index("ix_payslips_batch_id", "payslips", ["batch_id"])
    op.create_index("ix_payslips_status", "payslips", ["status"])
    op.create_index("ix_payslips_ippis_number", "payslips", ["ippis_number"])
    op.create_index("ix_payslips_user_status", "payslips", ["user_id", "status"])
    op.create_index(
        "uq_payslips_batch_ippis_active",
        "payslips",
        ["batch_id", "ippis_number"],
        unique=True,
        postgresql_where=sa.text(
            "status NOT IN ('DUPLICATE', 'SUPERSEDED', 'DISCARDED', 'PENDING_REPLACEMENT') "
            "AND supersedes_id IS NULL AND ippis_number IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_payslips_batch_ippis_published",
        "payslips",
        ["batch_id", "ippis_number"],
        unique=True,
        postgresql_where=sa.text("status = 'PUBLISHED' AND ippis_number IS NOT NULL"),
    )

    op.create_table(
        "payslip_page_groups",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("extracted_ippis", sa.String(length=100), nullable=True),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("resolution", sa.String(length=20), server_default=sa.text("'OPEN'"), nullable=False),
        sa.Column("assigned_payslip_id", sa.Uuid(), nullable=True),
        sa.Column("resolved_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "page_end >= page_start AND page_start >= 1",
            name="ck_payslip_page_groups_page_range",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["payslip_batches.id"],
            name="fk_payslip_page_groups_batch_id_payslip_batches",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_payslip_id"],
            ["payslips.id"],
            name="fk_payslip_page_groups_assigned_payslip_id_payslips",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by_id"],
            ["users.id"],
            name="fk_payslip_page_groups_resolved_by_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslip_page_groups"),
    )
    op.create_index("ix_payslip_page_groups_batch_id", "payslip_page_groups", ["batch_id"])
    op.create_index("ix_payslip_page_groups_resolution", "payslip_page_groups", ["resolution"])

    op.create_table(
        "payslip_processing_errors",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("payslip_id", sa.Uuid(), nullable=True),
        sa.Column("stage", sa.String(length=40), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["payslip_batches.id"],
            name="fk_payslip_processing_errors_batch_id_payslip_batches",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["payslip_id"],
            ["payslips.id"],
            name="fk_payslip_processing_errors_payslip_id_payslips",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslip_processing_errors"),
    )
    op.create_index("ix_payslip_processing_errors_batch_id", "payslip_processing_errors", ["batch_id"])

    op.create_table(
        "payslip_approvals",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("payslip_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_label", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["payslip_batches.id"],
            name="fk_payslip_approvals_batch_id_payslip_batches",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["payslip_id"],
            ["payslips.id"],
            name="fk_payslip_approvals_payslip_id_payslips",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name="fk_payslip_approvals_actor_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslip_approvals"),
    )
    op.create_index("ix_payslip_approvals_batch_id", "payslip_approvals", ["batch_id"])

    op.create_table(
        "payslip_notifications",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("payslip_id", sa.Uuid(), nullable=True),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("recipient_user_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "payslip_id IS NOT NULL OR batch_id IS NOT NULL",
            name="ck_payslip_notifications_has_target",
        ),
        sa.ForeignKeyConstraint(
            ["payslip_id"],
            ["payslips.id"],
            name="fk_payslip_notifications_payslip_id_payslips",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["payslip_batches.id"],
            name="fk_payslip_notifications_batch_id_payslip_batches",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_user_id"],
            ["users.id"],
            name="fk_payslip_notifications_recipient_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslip_notifications"),
    )
    op.create_index("ix_payslip_notifications_status", "payslip_notifications", ["status"])
    op.create_index(
        "uq_payslip_notifications_payslip_kind",
        "payslip_notifications",
        ["payslip_id", "kind"],
        unique=True,
        postgresql_where=sa.text("payslip_id IS NOT NULL"),
    )
    op.create_index(
        "uq_payslip_notifications_batch_kind_email",
        "payslip_notifications",
        ["batch_id", "kind", "recipient_email"],
        unique=True,
        postgresql_where=sa.text("payslip_id IS NULL"),
    )

    op.create_table(
        "payslip_delivery_attempts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("notification_id", sa.Uuid(), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("provider_message_id", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["payslip_notifications.id"],
            name="fk_payslip_delivery_attempts_notification_id_payslip_no_da1f",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslip_delivery_attempts"),
    )
    op.create_index(
        "ix_payslip_delivery_attempts_notification_id",
        "payslip_delivery_attempts",
        ["notification_id"],
    )

    op.create_table(
        "payslip_audit_logs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("payslip_id", sa.Uuid(), nullable=True),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name="fk_payslip_audit_logs_actor_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["payslip_batches.id"],
            name="fk_payslip_audit_logs_batch_id_payslip_batches",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["payslip_id"],
            ["payslips.id"],
            name="fk_payslip_audit_logs_payslip_id_payslips",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payslip_audit_logs"),
    )
    op.create_index("ix_payslip_audit_logs_created", "payslip_audit_logs", ["created_at"])
    op.create_index("ix_payslip_audit_logs_batch_id", "payslip_audit_logs", ["batch_id"])
    op.create_index("ix_payslip_audit_logs_payslip_id", "payslip_audit_logs", ["payslip_id"])

    for name, description in PAYSLIP_PERMISSIONS:
        op.execute(
            sa.text(
                "INSERT INTO permissions (name, description) "
                "SELECT :name, :description "
                "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE name = :name)"
            ).bindparams(name=name, description=description)
        )

    op.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) "
            "SELECT r.id, p.id FROM roles r "
            "JOIN permissions p ON p.name = 'payslip:manage' "
            "WHERE r.name = 'system_admin' "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM role_permissions rp "
            "  WHERE rp.role_id = r.id AND rp.permission_id = p.id"
            ")"
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE name LIKE 'payslip:%')"
        )
    )
    op.execute(sa.text("DELETE FROM permissions WHERE name LIKE 'payslip:%'"))
    op.drop_table("payslip_audit_logs")
    op.drop_table("payslip_delivery_attempts")
    op.drop_table("payslip_notifications")
    op.drop_table("payslip_approvals")
    op.drop_table("payslip_processing_errors")
    op.drop_table("payslip_page_groups")
    op.drop_table("payslips")
    op.drop_table("payslip_batches")
    op.drop_column("users", "payslip_email_opt_in")
