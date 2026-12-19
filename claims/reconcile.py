"""Deterministic claim/line matching, duplicate detection and financial controls."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal

from .models import Adjustment, Claim, Remittance, ZERO


@dataclass(frozen=True)
class Finding:
    code: str
    detail: str
    line: str | None = None


def total_adjustments(values: tuple[Adjustment, ...]) -> Decimal:
    return sum((a.amount for a in values), ZERO)


def assess(claim: Claim, rem: Remittance) -> list[Finding]:
    issues = []
    def add(code: str, detail: str, line: str | None = None):
        issues.append(Finding(code, detail, line))

    if claim.charge < ZERO or any(line.charge < ZERO for line in claim.lines):
        add("NEGATIVE_SUBMISSION", "Submission contains a negative billed amount")
    if rem.status != "1":
        add("STATUS_REVIEW", f"Status {rem.status} is outside the primary-final workflow")
    if any(v < ZERO for v in (rem.charge, rem.payment, rem.patient_responsibility)):
        add("NEGATIVE_REMITTANCE", "Negative amounts require correction/reversal workflow")
    if claim.charge != sum((x.charge for x in claim.lines), ZERO):
        add("SUBMISSION_UNBALANCED", "Submitted claim amount differs from submitted line total")
    if claim.charge != rem.charge:
        add("CLAIM_CHARGE_MISMATCH", "Submitted and remitted claim charges differ")
    src_counts = Counter(x.reference for x in claim.lines)
    rem_counts = Counter(x.reference for x in rem.lines)
    for ref, count in src_counts.items():
        if count != 1:
            add("DUPLICATE_SUBMITTED_LINE", "Service reference is not unique", ref)
    for ref, count in rem_counts.items():
        if count != 1:
            add("DUPLICATE_REMITTED_LINE", "Service reference is not unique", ref)
    src = {x.reference: x for x in claim.lines if src_counts[x.reference] == 1}
    dst = {x.reference: x for x in rem.lines if rem_counts[x.reference] == 1}
    for ref in sorted(src.keys() - dst.keys()):
        add("MISSING_REMITTED_LINE", "Submitted line has no unique matching remitted line", ref)
    for ref in sorted(dst.keys() - src.keys()):
        add("UNMATCHED_REMITTED_LINE", "Remitted line has no unique matching submitted line", ref)
    for ref in sorted(src.keys() & dst.keys()):
        submitted, paid = src[ref], dst[ref]
        if submitted.procedure != paid.procedure:
            add("PROCEDURE_MISMATCH", "Service procedure differs", ref)
        if submitted.charge != paid.charge:
            add("LINE_CHARGE_MISMATCH", "Submitted and remitted line charges differ", ref)
    for paid in rem.lines:
        if paid.charge < ZERO or paid.payment < ZERO or any(a.amount < ZERO for a in paid.adjustments):
            add("NEGATIVE_LINE_AMOUNT", "Negative line amounts require review", paid.reference)
        if paid.charge != paid.payment + total_adjustments(paid.adjustments):
            add("LINE_UNBALANCED", "Line charge does not equal payment plus adjustments", paid.reference)
    if any(a.amount < ZERO for a in rem.adjustments):
        add("NEGATIVE_CLAIM_ADJUSTMENT", "Negative claim adjustments require review")
    if rem.lines:
        if rem.charge != sum((line.charge for line in rem.lines), ZERO):
            add("REMITTED_CHARGE_TOTAL_MISMATCH", "Claim charge differs from remitted line charges")
        if rem.payment != sum((line.payment for line in rem.lines), ZERO) - total_adjustments(rem.adjustments):
            add("PAYMENT_TOTAL_MISMATCH", "Claim payment differs from line payments less claim-level adjustments")
    else:
        add("NO_REMITTED_LINES", "Line-level matching cannot be completed")
    all_adjustments = rem.adjustments + tuple(a for line in rem.lines for a in line.adjustments)
    if rem.charge != rem.payment + total_adjustments(all_adjustments):
        add("CLAIM_UNBALANCED", "Claim charge does not equal payment plus total adjustments")
    patient = sum((a.amount for a in all_adjustments if a.group == "PR"), ZERO)
    if patient != rem.patient_responsibility:
        add("PATIENT_RESPONSIBILITY_MISMATCH", "Reported patient responsibility differs from PR adjustment total")
    return issues


def reconcile(submissions: list[Claim], remittances: list[Remittance]) -> dict:
    source = defaultdict(list)
    by_id = defaultdict(list)
    for claim in submissions:
        source[claim.control].append(claim)
    for rem in remittances:
        by_id[rem.identity].append(rem)

    unique = defaultdict(list)
    duplicates = 0
    conflicts = []
    for identity, records in sorted(by_id.items()):
        first = records[0]
        if any(x != first for x in records):
            conflicts.append(identity)
            continue
        duplicates += len(records) - 1
        unique[first.control].append(first)

    results = []
    totals = {"eligible_charge": ZERO, "eligible_payment": ZERO, "eligible_adjustments": ZERO,
              "eligible_patient_responsibility": ZERO}
    conflict_controls = {x[3] for x in conflicts}
    for control in sorted(source.keys() | unique.keys() | conflict_controls):
        claims = source.get(control, [])
        rems = unique.get(control, [])
        issues = []
        if len(claims) > 1:
            issues.append(Finding("DUPLICATE_SUBMISSION", "Submission identity is not unique"))
        elif not claims:
            issues.append(Finding("UNMATCHED_REMITTANCE", "No submitted claim for this control"))
        if control in conflict_controls:
            issues.append(Finding("REMITTANCE_ID_COLLISION", "Different content uses one remittance identity"))
        if not rems and control not in conflict_controls:
            issues.append(Finding("MISSING_REMITTANCE", "No matching remittance"))
        elif len(rems) > 1:
            issues.append(Finding("MULTIPLE_REMITTANCES", "Multiple adjudications require lifecycle review"))
        claim = claims[0] if len(claims) == 1 else None
        rem = rems[0] if len(rems) == 1 else None
        if claim and rem:
            issues.extend(assess(claim, rem))
        eligible = not issues and claim is not None and rem is not None
        if eligible:
            totals["eligible_charge"] += rem.charge
            totals["eligible_payment"] += rem.payment
            totals["eligible_adjustments"] += total_adjustments(rem.adjustments) + sum(
                (total_adjustments(line.adjustments) for line in rem.lines), ZERO)
            totals["eligible_patient_responsibility"] += rem.patient_responsibility
        results.append({
            "claim_control": control,
            "status": "RECONCILED" if eligible else "REVIEW",
            "submitted_charge": str(claim.charge) if claim else None,
            "remitted_payment": str(rem.payment) if rem else None,
            "remittance_identities": [list(x.identity) for x in rems],
            "findings": [x.__dict__ for x in issues],
        })
    return {
        "summary": {"submission_records": len(submissions), "remittance_records": len(remittances),
                    "exact_remittance_duplicates": duplicates,
                    "identity_conflicts": len(conflicts),
                    "reconciled": sum(x["status"] == "RECONCILED" for x in results),
                    "review": sum(x["status"] == "REVIEW" for x in results),
                    **{k: str(v) for k, v in totals.items()}},
        "claims": results,
    }
