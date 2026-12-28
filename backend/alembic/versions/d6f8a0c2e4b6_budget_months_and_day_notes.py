"""budget_months (per-month limits) + day_notes (spending diary)

Revision ID: d6f8a0c2e4b6
Revises: c3e5a7b9d1f2
Create Date: 2026-12-28 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d6f8a0c2e4b6"
down_revision: Union[str, Sequence[str], None] = "c3e5a7b9d1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _common() -> list:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    ]


def upgrade() -> None:
    op.create_table(
        "budget_months",
        *_common(),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("month", sa.String(length=7), nullable=False),
        sa.Column("monthly_limit", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.UniqueConstraint("user_id", "category", "month", name="uq_budget_months_user_cat_month"),
    )
    op.create_index(op.f("ix_budget_months_user_id"), "budget_months", ["user_id"])
    op.create_table(
        "day_notes",
        *_common(),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.UniqueConstraint("user_id", "day", name="uq_day_notes_user_day"),
    )
    op.create_index(op.f("ix_day_notes_user_id"), "day_notes", ["user_id"])


def downgrade() -> None:
    op.drop_table("day_notes")
    op.drop_table("budget_months")
