"""add state of origin and local government to users

Revision ID: e7c2b4a19f08
Revises: b3f1a9d27c54
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e7c2b4a19f08"
down_revision: Union[str, Sequence[str], None] = "b3f1a9d27c54"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_local_govts_state_id_id", "local_govts", ["state_id", "id"]
    )
    op.add_column("users", sa.Column("state_of_origin_id", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("local_govt_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_state_of_origin_id", "users", ["state_of_origin_id"])
    op.create_index("ix_users_local_govt_id", "users", ["local_govt_id"])
    op.create_foreign_key(
        "fk_users_state_of_origin_id_states", "users", "states",
        ["state_of_origin_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_users_state_of_origin_local_govt", "users", "local_govts",
        ["state_of_origin_id", "local_govt_id"], ["state_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_users_local_govt_needs_state"), "users",
        "local_govt_id IS NULL OR state_of_origin_id IS NOT NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_local_govt_needs_state"), "users", type_="check")
    op.drop_constraint("fk_users_state_of_origin_local_govt", "users", type_="foreignkey")
    op.drop_constraint("fk_users_state_of_origin_id_states", "users", type_="foreignkey")
    op.drop_index("ix_users_local_govt_id", table_name="users")
    op.drop_index("ix_users_state_of_origin_id", table_name="users")
    op.drop_column("users", "local_govt_id")
    op.drop_column("users", "state_of_origin_id")
    op.drop_constraint("uq_local_govts_state_id_id", "local_govts", type_="unique")
