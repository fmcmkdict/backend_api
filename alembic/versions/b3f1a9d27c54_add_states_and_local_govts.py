"""add states and local_govts

Revision ID: b3f1a9d27c54
Revises: 71bafe2c5031
Create Date: 2026-12-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b3f1a9d27c54"
down_revision: Union[str, Sequence[str], None] = "71bafe2c5031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "states",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_states"),
        sa.UniqueConstraint("name", name="uq_states_name"),
    )
    op.create_table(
        "local_govts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("state_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["state_id"], ["states.id"],
            name="fk_local_govts_state_id_states", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_local_govts"),
        sa.UniqueConstraint("state_id", "name", name="uq_local_govts_state_id_name"),
    )


def downgrade() -> None:
    op.drop_table("local_govts")
    op.drop_table("states")
