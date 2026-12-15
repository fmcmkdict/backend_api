"""Add users.created_by_id to record who created an account.

Revision ID: d4e1b7a90c33
Revises: c8d8a41f0e2b
Create Date: 2026-11-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "d4e1b7a90c33"
down_revision: Union[str, Sequence[str], None] = "c8d8a41f0e2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("created_by_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_created_by_id", "users", ["created_by_id"])
    op.create_foreign_key(
        "fk_users_created_by_id_users",
        "users",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_users_created_by_id_users", "users", type_="foreignkey")
    op.drop_index("ix_users_created_by_id", table_name="users")
    op.drop_column("users", "created_by_id")
