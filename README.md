# Healthcare Claims Reconciliation Engine

A deterministic reference implementation that compares submitted professional claims with electronic remittance information, validates line-level and claim-level financial consistency, and produces a structured exception worklist.

## Business problem

A remittance can be received successfully while the underlying amounts or service references fail to reconcile with what was submitted. A downstream posting process needs evidence that a financial result is internally consistent before it is eligible for review or posting. File transmission success is not evidence that the monetary outcome is correct.

The engine is intentionally conservative: uncertain, unmatched, duplicate-conflicting or unbalanced items are routed for review rather than silently included in eligible totals.

```mermaid
flowchart LR
    A[Synthetic 837P transaction fragments] --> N[Normalize claims and lines]
    B[Synthetic 835 transaction fragments] --> M[Normalize remittances and adjustments]
    N --> J[Identity resolution]
    M --> J
    J --> F[Line matching and financial checks]
    F -->|Consistent| T[Reconciled totals]
    F -->|Needs review| E[Exception worklist]
```

## Run it

Python 3.11+; no external dependencies, credentials or claim data required.

```bash
python -m unittest discover -s tests -v
python -m claims --claims examples/submissions.837 --remits examples/remittance.835
python -m claims --claims examples/submissions.837 --remits examples/remittance.835 --output report.json --exceptions exceptions.csv
```

Append `--strict` to return exit status 1 if the batch contains review items. Input errors return exit status 2. Otherwise the process returns 0 and writes the report. Separate files can be passed to either input option; pass duplicate remittance files to see deduplication.

## Reference scenario

| Claim | Situation | Result |
|---|---|---|
| C100 | Two service lines; financial equations balance | Reconciled |
| C200 | $80.00 billed, $50.00 paid, $25.00 in adjustments | Review — $5.00 imbalance |
| C300 | Submitted with no matching remittance | Review |
| C900 | Remitted with no matching submission | Review |

Eligible totals for the synthetic example:

| Metric | Amount |
|---|---:|
| Charge | $150.00 |
| Payment | $105.00 |
| Total adjustments | $45.00 |
| Patient responsibility (subset of adjustments) | $15.00 |

Amounts are represented with exact two-decimal `Decimal` arithmetic. Patient responsibility is shown separately for analysis, not added to adjustment totals a second time.

See the [example report](examples/reconciliation-report.json) and [exception worklist](examples/exceptions.csv).

## Processing rules

1. Parse the documented transaction-fragment subset into immutable claim and remittance models.
2. Group submissions by claim control number; duplicate submission identifiers require review.
3. Deduplicate identical remittances by payer, trace, payer-claim control and submission control. Conflicting records under the same identity require review.
4. Match service lines by explicit `REF*6R` service reference, never by row position or procedure code alone.
5. Reconcile submitted and remitted charges; validate line payments, adjustment amounts, claim totals, and patient-responsibility totals.
6. Route non-primary-final statuses, negative amounts, multiple adjudications, conflicts, and missing information for manual review.
7. Produce eligible totals and machine-readable findings; do not actually post money or modify claim status.

## Repository map

- `claims/models.py` — normalized models and exact amount handling
- `claims/x12.py` — transaction-fragment parser
- `claims/reconcile.py` — identity matching and reconciliation
- `claims/__main__.py` — batch interface and JSON/CSV reporting
- `examples/` — fictional transactions and captured reports
- `tests/` — parser and reconciliation tests
- `docs/architecture.md` — matching, controls, and limitations

## Scope and data handling

This project uses illustrative 837P/835-shaped ST/SE fragments with fixed delimiters, not complete or production-valid EDI interchange files. It is not an implementation-guide validator, claim adjudicator, denial-management system, HIPAA compliance certification, or payment-posting system. It does not handle actual benefits, payer-specific rules, multiple payer coordination, partial adjudications, reversal posting, provider-level adjustments, or complete X12 envelopes. It intentionally rejects PLB segments rather than silently including provider-level adjustments in claim totals.

Only fictional examples are included. Do not use real patient or member information with this reference implementation. A production deployment requires approved transaction validation, access controls, audit logging, secure transmission, retention controls and partner-specific handling.
