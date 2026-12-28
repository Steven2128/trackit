from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class DiaryDayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    total: Decimal
    groups: dict[str, Decimal]
    fixed: dict[str, Decimal]
    note: str | None


class GustosOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    limit: Decimal
    spent: Decimal
    left: Decimal


class DiaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    start: date
    end: date
    cap_per_day: Decimal | None
    balance: Decimal | None
    sobre: Decimal
    gustos: GustosOut | None
    days: list[DiaryDayOut]


class DayNoteIn(BaseModel):
    # Empty = remove the note.
    note: str = Field(max_length=500)
