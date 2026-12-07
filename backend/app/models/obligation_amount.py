import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ObligationAmount(Base):
    """The real amount of one due date, typed by the user: this month's
    electricity bill, a hand-typed debt's installment. Bills that vary are
    never guessed — each month they show "falta escribir el monto" until a
    row here says how much (see cash_position_sources)."""

    __tablename__ = "obligation_amounts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    planned_payment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("planned_payments.id", ondelete="CASCADE"),
        nullable=True,
    )
    debt_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("debts.id", ondelete="CASCADE"),
        nullable=True,
    )
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "(planned_payment_id IS NULL) <> (debt_id IS NULL)",
            name="ck_obligation_amounts_one_parent",
        ),
        UniqueConstraint("planned_payment_id", "due_date", name="uq_obligation_amounts_planned"),
        UniqueConstraint("debt_id", "due_date", name="uq_obligation_amounts_debt"),
    )
