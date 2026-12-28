"""Track administrator-assisted onboarding and invalidate prior sessions."""
from alembic import op
import sqlalchemy as sa

revision = "71bafe2c5031"
down_revision = "fab25179cb02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("temporary_password_expires_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("temporary_password_claimed_at", sa.DateTime(timezone=True)))
    op.create_table(
        "onboarding_recoveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("admin_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("previous_method", sa.String(24), nullable=False),
        sa.Column("legacy_reviewed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_onboarding_recoveries_user_id", "onboarding_recoveries", ["user_id"])
    op.create_index("ix_onboarding_recoveries_admin_id", "onboarding_recoveries", ["admin_id"])


def downgrade() -> None:
    op.drop_table("onboarding_recoveries")
    op.drop_column("users", "temporary_password_claimed_at")
    op.drop_column("users", "temporary_password_expires_at")
    op.drop_column("users", "session_version")
