"""Default payslip email notifications to opt-out.

Revision ID: c8d8a41f0e2b
Revises: a1c4e8b92d10
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c8d8a41f0e2b"
down_revision: Union[str, Sequence[str], None] = "a1c4e8b92d10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("UPDATE users SET payslip_email_opt_in = FALSE"))
    op.alter_column(
        "users",
        "payslip_email_opt_in",
        existing_type=sa.Boolean(),
        server_default=sa.false(),
    )


def downgrade() -> None:
    op.alter_column(
        "users",
        "payslip_email_opt_in",
        existing_type=sa.Boolean(),
        server_default=sa.true(),
    )
