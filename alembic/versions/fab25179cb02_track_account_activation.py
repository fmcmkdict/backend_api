"""Track single-use onboarding invitations and their originating batches."""
from alembic import op
import sqlalchemy as sa

revision = "fab25179cb02"
down_revision = "e3a4b9c8217d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Older accounts have no evidence of how (or whether) setup completed.
    op.add_column("users", sa.Column("activation_method", sa.String(24),
                                     nullable=False, server_default="UNKNOWN"))
    op.add_column("users", sa.Column("activated_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("onboarding_batch_id", sa.Integer(),
                                    sa.ForeignKey("onboarding_batches.id", ondelete="SET NULL")))
    op.create_index("ix_users_onboarding_batch_id", "users", ["onboarding_batch_id"])
    op.create_table(
        "account_activation_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("issued_to", sa.String(255), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_account_activation_tokens_user_id", "account_activation_tokens", ["user_id"])
    op.create_index("uq_current_activation", "account_activation_tokens", ["user_id"],
                    unique=True, postgresql_where=sa.text("revoked_at IS NULL"),
                    sqlite_where=sa.text("revoked_at IS NULL"))


def downgrade() -> None:
    op.drop_table("account_activation_tokens")
    op.drop_index("ix_users_onboarding_batch_id", table_name="users")
    op.drop_column("users", "onboarding_batch_id")
    op.drop_column("users", "activated_at")
    op.drop_column("users", "activation_method")
