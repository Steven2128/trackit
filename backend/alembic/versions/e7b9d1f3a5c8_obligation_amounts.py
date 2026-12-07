"""obligation_amounts: the real amount of a due date, typed by the user

Revision ID: e7b9d1f3a5c8
Revises: b8d0f2a4c6e9
Create Date: 2026-12-07 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'e7b9d1f3a5c8'
down_revision: Union[str, Sequence[str], None] = 'b8d0f2a4c6e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'obligation_amounts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'user_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('users.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column(
            'planned_payment_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('planned_payments.id', ondelete='CASCADE'),
            nullable=True,
        ),
        sa.Column(
            'debt_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('debts.id', ondelete='CASCADE'),
            nullable=True,
        ),
        sa.Column('due_date', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(14, 2), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            '(planned_payment_id IS NULL) <> (debt_id IS NULL)',
            name='ck_obligation_amounts_one_parent',
        ),
        sa.UniqueConstraint('planned_payment_id', 'due_date', name='uq_obligation_amounts_planned'),
        sa.UniqueConstraint('debt_id', 'due_date', name='uq_obligation_amounts_debt'),
    )
    op.create_index('ix_obligation_amounts_user_id', 'obligation_amounts', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_obligation_amounts_user_id', table_name='obligation_amounts')
    op.drop_table('obligation_amounts')
