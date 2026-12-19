"""Parse the documented synthetic 837P/835 transaction-segment subset.

This module intentionally does not perform general X12 envelope, implementation
guide, or trading-partner validation. Inputs use fixed example delimiters.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal

from .models import Adjustment, Claim, Remittance, RemittedLine, SubmittedLine, money


def transactions(text: str, expected: str):
    current = None
    count = 0
    control = ""
    for raw in text.split("~"):
        raw = raw.strip()
        if not raw:
            continue
        seg = raw.split("*")
        if seg[0] == "ST":
            if current is not None or len(seg) < 3 or seg[1] != expected:
                raise ValueError("Unexpected transaction start")
            control = seg[2]
            current = [seg]
        elif seg[0] == "SE":
            if current is None or len(seg) < 3 or seg[2] != control:
                raise ValueError("Mismatched transaction control")
            current.append(seg)
            if int(seg[1]) != len(current):
                raise ValueError("Segment count does not match SE")
            count += 1
            yield current
            current = None
        elif current is not None:
            current.append(seg)
        else:
            raise ValueError("Only ST/SE transaction fragments are supported")
    if current is not None:
        raise ValueError("Unclosed transaction")
    if not count:
        raise ValueError("No transaction fragments found")


def required(seg: list[str], index: int) -> str:
    if index >= len(seg) or not seg[index]:
        raise ValueError(f"{seg[0]} element {index} is required")
    return seg[index]


def adjustments(seg: list[str]) -> list[Adjustment]:
    group = required(seg, 1)
    result = []
    # CAS stores up to six triples (reason, amount, optional quantity).
    for i in range(2, len(seg), 3):
        if not seg[i] and all(x == "" for x in seg[i:]):
            break
        result.append(Adjustment(group, required(seg, i), money(required(seg, i + 1))))
    if not result:
        raise ValueError("Empty CAS segment")
    return result


@dataclass
class SubmissionBuilder:
    control: str
    charge: Decimal
    lines: list[SubmittedLine] = field(default_factory=list)
    proc: str = ""
    line_charge: Decimal | None = None
    reference: str = ""

    def flush_line(self):
        if self.line_charge is not None:
            if not self.reference:
                raise ValueError("Each service line requires REF*6R")
            self.lines.append(SubmittedLine(self.reference, self.proc, self.line_charge))
        self.proc, self.line_charge, self.reference = "", None, ""

    def finish(self):
        self.flush_line()
        if not self.lines:
            raise ValueError("Claim requires service lines")
        return Claim(self.control, self.charge, tuple(self.lines))


def parse_837(text: str) -> list[Claim]:
    result = []
    for tx in transactions(text, "837"):
        claim = None
        for seg in tx:
            tag = seg[0]
            if tag == "CLM":
                if claim:
                    result.append(claim.finish())
                claim = SubmissionBuilder(required(seg, 1), money(required(seg, 2)))
            elif tag == "LX" and claim:
                claim.flush_line()
            elif tag == "SV1":
                if not claim:
                    raise ValueError("SV1 before CLM")
                claim.flush_line()
                claim.proc = required(seg, 1)
                claim.line_charge = money(required(seg, 2))
            elif tag == "REF" and len(seg) > 1 and seg[1] == "6R":
                if not claim or claim.line_charge is None:
                    raise ValueError("Line reference outside service line")
                if claim.reference:
                    raise ValueError("Multiple service references")
                claim.reference = required(seg, 2)
        if not claim:
            raise ValueError("837 transaction contains no claims")
        result.append(claim.finish())
    return result


@dataclass
class RemittanceBuilder:
    payer: str
    trace: str
    control: str
    payer_claim_id: str
    status: str
    charge: Decimal
    payment: Decimal
    patient: Decimal
    claim_adjustments: list[Adjustment] = field(default_factory=list)
    lines: list[RemittedLine] = field(default_factory=list)
    proc: str = ""
    line_charge: Decimal | None = None
    line_payment: Decimal | None = None
    reference: str = ""
    line_adjustments: list[Adjustment] = field(default_factory=list)

    def flush_line(self):
        if self.line_charge is not None:
            if not self.reference:
                raise ValueError("Each remitted line requires REF*6R")
            self.lines.append(RemittedLine(self.reference, self.proc, self.line_charge,
                                           self.line_payment, tuple(self.line_adjustments)))
        self.proc, self.line_charge, self.line_payment, self.reference = "", None, None, ""
        self.line_adjustments = []

    def finish(self):
        self.flush_line()
        return Remittance(self.payer, self.trace, self.control,
                          self.payer_claim_id, self.status, self.charge, self.payment,
                          self.patient, tuple(self.claim_adjustments), tuple(self.lines))


def parse_835(text: str) -> list[Remittance]:
    result = []
    for tx in transactions(text, "835"):
        rem = None
        payer = trace = ""
        for seg in tx:
            tag = seg[0]
            if tag == "TRN":
                if rem:
                    raise ValueError("TRN after claim")
                trace, payer = required(seg, 2), required(seg, 3)
            elif tag == "CLP":
                if rem:
                    result.append(rem.finish())
                if not (trace and payer):
                    raise ValueError("CLP before TRN")
                rem = RemittanceBuilder(payer, trace, required(seg, 1), required(seg, 7),
                                        required(seg, 2), money(required(seg, 3)),
                                        money(required(seg, 4)), money(seg[5] or "0"))
            elif tag == "SVC":
                if not rem:
                    raise ValueError("SVC before CLP")
                rem.flush_line()
                rem.proc = required(seg, 1)
                rem.line_charge, rem.line_payment = money(required(seg, 2)), money(required(seg, 3))
            elif tag == "CAS":
                if not rem:
                    raise ValueError("CAS outside claim")
                target = rem.line_adjustments if rem.line_charge is not None else rem.claim_adjustments
                target.extend(adjustments(seg))
            elif tag == "REF" and len(seg) > 1 and seg[1] == "6R":
                if not rem or rem.line_charge is None:
                    raise ValueError("Line reference outside service line")
                if rem.reference:
                    raise ValueError("Multiple service references")
                rem.reference = required(seg, 2)
            elif tag == "PLB":
                raise ValueError("Provider-level adjustments require a separate ledger")
        if not rem:
            raise ValueError("835 transaction contains no remittances")
        result.append(rem.finish())
    return result
