"""RappiCard monthly statement PDF — attached to the "¡Llegó el extracto de
tu RappiCard!" email (password-protected: ``RAPPICARD_STATEMENT_PDF_PASSWORD``).

The email body only has the minimum and the due date; the PDF has the rest:

- page 1: "Periodo facturado Desde 09 oct 2026 / Hasta 10 nov 2026" (the
  "Hasta" day is the cut-off), "Pago mínimo $757.430,83",
  "Pago total $915.066,17" (the whole balance, unbilled installments
  included), "Cupo total: $3.300.000,00". The boxes interleave when
  extracted as text, so only labels that sit on one line with their value
  are read; the due date ("Fecha de pago") is the one date alone on a line.
- page 2+: one line per movement —
  "Fisica 2026-10-27 TIENDA D1 LA FLORIDA $74.650,00 $74.650,00 1 de 1 $0,00 0,0000% 0,00%"
  = card, date, description, purchase amount, capital billed this period,
  installment "n de N", capital still to bill. Payments are negative with
  "N/A N/A N/A". A long description wraps around its row: the row line has
  no description and the two halves sit on the lines before and after.

Amounts are Colombian ("1.234,56"); months are Spanish abbreviations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from io import BytesIO

_MONTHS = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12,
}
_AMOUNT = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
_DATE = r"(\d{1,2})\s+([a-z]{3})[a-z]*\.?\s+(\d{4})"

_FROM_RE = re.compile(rf"Desde\s+{_DATE}", re.IGNORECASE)
_TO_RE = re.compile(rf"Hasta\s+{_DATE}", re.IGNORECASE)
_MINIMUM_RE = re.compile(rf"Pago\s+m.nimo[ \t]+\$[ \t]*({_AMOUNT})", re.IGNORECASE)
_LIMIT_RE = re.compile(rf"Cupo\s+total:?[ \t]*\$[ \t]*({_AMOUNT})", re.IGNORECASE)
_DUE_RE = re.compile(rf"^[ \t]*{_DATE}[ \t]*$", re.IGNORECASE | re.MULTILINE)
_TOTAL_RE = re.compile(rf"Pago\s+total[ \t]+\$[ \t]*({_AMOUNT})", re.IGNORECASE)
_ROW_RE = re.compile(
    rf"^(?P<card>Virtual|F.sica|-)\s+(?P<date>\d{{4}}-\d{{2}}-\d{{2}})\s+(?P<desc>.*?)\s*"
    rf"\$(?P<amount>{_AMOUNT})\s+"
    rf"(?:\$(?P<billed>{_AMOUNT})\s+(?P<n>\d+)\s+de\s+(?P<of>\d+)\s+\$(?P<pending>{_AMOUNT})"
    r"|N/A\s+N/A\s+N/A)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class StatementLine:
    index: int
    on: date
    description: str
    amount: Decimal  # negative = payment
    billed: Decimal | None = None  # capital billed in this statement
    installment: int | None = None
    installments: int | None = None
    pending: Decimal | None = None  # capital left for later statements
    # False for lines that only carry an installment of something older (a
    # deferred balance): never inserted as a purchase.
    purchase: bool = True
    # Monthly interest rate in percent ("2,16% M.V." → 2.16); only the
    # December 2026 layout prints it.
    monthly_rate: Decimal | None = None

    @property
    def next_installment(self) -> Decimal:
        """What this purchase will bill in the next statement."""
        if not self.pending or not self.installments or not self.installment:
            return Decimal("0")
        left = self.installments - self.installment
        if left <= 0:
            return Decimal("0")
        return (self.pending / left).quantize(Decimal("0.01"))


@dataclass
class CardStatement:
    period_start: date | None
    period_end: date  # the cut-off day
    minimum_payment: Decimal | None
    total_payment: Decimal | None
    due_date: date | None = None
    credit_limit: Decimal | None = None
    lines: list[StatementLine] = field(default_factory=list)

    @property
    def next_installments(self) -> Decimal:
        return sum((line.next_installment for line in self.lines), Decimal("0"))

    @property
    def purchases(self) -> list[StatementLine]:
        """Bought in this period (older purchases only show their installment)."""
        return [
            line
            for line in self.lines
            if line.amount > 0
            and line.purchase
            and (self.period_start is None or line.on >= self.period_start)
            and line.on <= self.period_end
        ]


def extract_statement(pdf_bytes: bytes, password: str | None = None) -> CardStatement | None:
    """Read the PDF. Raises if it can't be opened (wrong or missing password)."""
    import pdfplumber

    with pdfplumber.open(BytesIO(pdf_bytes), password=password or None) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    return parse_statement_text(text)


def parse_statement_text(text: str) -> CardStatement | None:
    """None when the text isn't a statement (no billing period)."""
    period_end = _date(_TO_RE.search(text))
    if period_end is None:
        return _parse_v2(text)
    statement = CardStatement(
        period_start=_date(_FROM_RE.search(text)),
        period_end=period_end,
        minimum_payment=_amount(_MINIMUM_RE.search(text)),
        total_payment=_amount(_TOTAL_RE.search(text)),
        due_date=_date(_DUE_RE.search(text)),
        credit_limit=_amount(_LIMIT_RE.search(text)),
    )
    lines = [line.strip() for line in text.splitlines()]
    for i, line in enumerate(lines):
        row = _ROW_RE.match(line)
        if row is None:
            continue
        description = row.group("desc").strip()
        if not description:
            # Wrapped: the halves are the lines right before and after.
            around = [lines[j] for j in (i - 1, i + 1) if 0 <= j < len(lines)]
            description = " ".join(part for part in around if part and not _ROW_RE.match(part))
        try:
            on = date.fromisoformat(row.group("date"))
        except ValueError:
            continue
        statement.lines.append(
            StatementLine(
                index=len(statement.lines),
                on=on,
                description=description,
                amount=_co(row.group("amount")),
                billed=_co(row.group("billed")) if row.group("billed") else None,
                installment=int(row.group("n")) if row.group("n") else None,
                installments=int(row.group("of")) if row.group("of") else None,
                pending=_co(row.group("pending")) if row.group("pending") else None,
            )
        )
    return statement


# --- Layout since the December 2026 statement --------------------------------
# Page 1 header (boxes interleaved):
#   "Periodo de Tu cupo Estado: Activo" / "facturación"
#   "Paga antes del 11 nov 2026 Utilizado Total"
#   "20 dic 2026 10 dic 2026 $2.857.026,17 $3.300.000"
#   "Pago alternativo* Pago mínimo Pago deuda total"
#   "$477.374,90 $1.591.249,67 $2.857.026,17"
# The three dates are period start, due date and cut-off: whatever order they
# come out in, the earliest is the start and the latest the due date.
# Movements have no card column and every purchase carries its installments;
# the description wraps onto the next line (before the "E.A." rate):
#   "2026-11-27 FUND POLITECN $2.355.000,00 $1.177.500,00 1 de 2 $1.177.500,00 2,16% M.V. $8.478,00"
#   "GRANCOLO 29,23% E.A."
# Payments and refunds sit in their own "Abonos"/"Devoluciones" tables with a
# single positive amount: "2026-11-23 PAGO BOTON DAVIPLATA $757.430,83".

_V2_HEADER_END = re.compile(r"Opciones de pago|Transacciones", re.IGNORECASE)
_V2_DATE = re.compile(_DATE, re.IGNORECASE)
_V2_OPTIONS_RE = re.compile(
    rf"Pago\s+m.nimo\s+Pago\s+deuda\s+total\s*\n\s*\$({_AMOUNT})\s+\$({_AMOUNT})\s+\$({_AMOUNT})",
    re.IGNORECASE,
)
_V2_LIMIT_RE = re.compile(
    rf"\d{{4}}\s+\${_AMOUNT}\s+\$(\d{{1,3}}(?:\.\d{{3}})*(?:,\d{{2}})?)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_V2_ROW_RE = re.compile(
    rf"^(?P<date>\d{{4}}-\d{{2}}-\d{{2}})\s+(?P<desc>.*?)\s*\$(?P<amount>{_AMOUNT})\s+"
    rf"\$(?P<billed>{_AMOUNT})\s+(?P<n>\d+)\s+de\s+(?P<of>\d+)\s+\$(?P<pending>{_AMOUNT})"
    r"(?:\s+(?P<rate>\d{1,3}(?:,\d+)?)%\s*M\.V\.)?"
)
_V2_CREDIT_RE = re.compile(rf"^(?P<date>\d{{4}}-\d{{2}}-\d{{2}})\s+(?P<desc>.+?)\s+\$(?P<amount>{_AMOUNT})$")
_V2_WRAP_TAIL = re.compile(r"\s*-?\d+,\d+%\s*E\.A\.\s*$", re.IGNORECASE)


def _parse_v2(text: str) -> CardStatement | None:
    header_end = _V2_HEADER_END.search(text)
    header = text[: header_end.start()] if header_end else text
    dates = sorted(d for d in (_date(m) for m in _V2_DATE.finditer(header)) if d is not None)
    if len(dates) != 3:
        return None
    period_start, period_end, due_date = dates
    options = _V2_OPTIONS_RE.search(text)
    limit = _V2_LIMIT_RE.search(header)
    statement = CardStatement(
        period_start=period_start,
        period_end=period_end,
        minimum_payment=_co(options.group(2)) if options else None,
        total_payment=_co(options.group(3)) if options else None,
        due_date=due_date,
        credit_limit=_co(limit.group(1)) if limit else None,
    )
    lines = [line.strip() for line in text.splitlines()]
    for i, line in enumerate(lines):
        row = _V2_ROW_RE.match(line)
        credit = None if row else _V2_CREDIT_RE.match(line)
        match = row or credit
        if match is None:
            continue
        try:
            on = date.fromisoformat(match.group("date"))
        except ValueError:
            continue
        description = match.group("desc").strip()
        if row is not None and i + 1 < len(lines):
            tail = _V2_WRAP_TAIL.sub("", lines[i + 1]).strip()
            if tail and not _V2_ROW_RE.match(lines[i + 1]) and not _V2_CREDIT_RE.match(lines[i + 1]):
                description = f"{description} {tail}".strip()
        amount = _co(match.group("amount"))
        statement.lines.append(
            StatementLine(
                index=len(statement.lines),
                on=on,
                description=description,
                amount=amount if row else -abs(amount),
                billed=_co(row.group("billed")) if row else None,
                installment=int(row.group("n")) if row else None,
                installments=int(row.group("of")) if row else None,
                pending=_co(row.group("pending")) if row else None,
                monthly_rate=_co(row.group("rate")) if row and row.group("rate") else None,
            )
        )
    return statement


def _co(raw: str) -> Decimal:
    return Decimal(raw.replace(".", "").replace(",", "."))


def _amount(match: re.Match | None) -> Decimal | None:
    return _co(match.group(1)) if match else None


def _date(match: re.Match | None) -> date | None:
    if match is None:
        return None
    month = _MONTHS.get(match.group(2).lower())
    if month is None:
        return None
    try:
        return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        return None
