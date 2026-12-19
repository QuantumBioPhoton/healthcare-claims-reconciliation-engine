"""Immutable normalized submission and remittance models."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: str) -> Decimal:
    if not isinstance(value, str) or not re.fullmatch(r"[+-]?\d+(?:\.\d{1,2})?", value):
        raise ValueError(f"Invalid monetary amount: {value!r}")
    try:
        return Decimal(value).quantize(CENT)
    except InvalidOperation as exc:
        raise ValueError("Monetary amount outside supported range") from exc


@dataclass(frozen=True)
class Adjustment:
    group: str
    reason: str
    amount: Decimal


@dataclass(frozen=True)
class SubmittedLine:
    reference: str
    procedure: str
    charge: Decimal


@dataclass(frozen=True)
class Claim:
    control: str
    charge: Decimal
    lines: tuple[SubmittedLine, ...]


@dataclass(frozen=True)
class RemittedLine:
    reference: str
    procedure: str
    charge: Decimal
    payment: Decimal
    adjustments: tuple[Adjustment, ...]


@dataclass(frozen=True)
class Remittance:
    payer: str
    trace: str
    control: str
    payer_claim_id: str
    status: str
    charge: Decimal
    payment: Decimal
    patient_responsibility: Decimal
    adjustments: tuple[Adjustment, ...]
    lines: tuple[RemittedLine, ...]

    @property
    def identity(self) -> tuple[str, str, str, str]:
        return (self.payer, self.trace, self.payer_claim_id, self.control)
