"""card_statement_lines.monthly_rate: the purchase's monthly interest rate (% M.V.)

Revision ID: c3e5a7b9d1f2
Revises: e7b9d1f3a5c8
Create Date: 2026-12-20 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3e5a7b9d1f2'
down_revision: Union[str, Sequence[str], None] = 'e7b9d1f3a5c8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('card_statement_lines', sa.Column('monthly_rate', sa.Numeric(7, 4), nullable=True))


def downgrade() -> None:
    op.drop_column('card_statement_lines', 'monthly_rate')
