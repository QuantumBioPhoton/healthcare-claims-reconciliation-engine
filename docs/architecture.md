# Architecture decisions and control boundaries

## ADR-001: Normalize independently before matching

**Context:** EDI transaction ordering is not a reliable relational key. Multiple services can use identical procedure codes.

**Decision:** Convert submissions and remittances to separate immutable models. Match claim control numbers and explicit service references; require uniqueness. Reject or route ambiguous records instead of guessing.

**Trade-off:** Partners that omit stable service references require an approved matching strategy. This prototype does not attempt probabilistic matching.

## ADR-002: Reconciliation is not adjudication

**Context:** Claim payment correctness and claim financial consistency are separate concepts.

**Decision:** Check the financial equations on the declared input scope: submitted lines sum to submitted claim charge; remitted line charge equals line payment plus line adjustments; claim charge equals claim payment plus line and claim adjustments. Patient responsibility must equal the sum of PR adjustments. Claim-level adjustments reduce the payment represented at claim level relative to the line-payment sum.

**Trade-off:** A balanced claim is not necessarily a correctly adjudicated claim. The output is reconciliation evidence and a worklist, not authorization to pay or bill a patient.

## Identity and lifecycle

The in-memory ledger uses payer, trace, payer-claim ID and claim control as a composite delivery identity. Identical duplicates are ignored within a run. Conflicting identity payloads quarantine the related claim. More than one distinct remittance for a claim is routed to review, including corrections and reversals. Data from separate runs is not persisted; a production ledger would retain immutable remittance identity and correction relationships.

## Data model

```mermaid
erDiagram
    CLAIM ||--|{ SUBMITTED_LINE : contains
    REMITTANCE ||--o{ REMITTED_LINE : contains
    REMITTANCE ||--o{ CLAIM_ADJUSTMENT : lists
    REMITTED_LINE ||--o{ LINE_ADJUSTMENT : lists
    CLAIM {
        string control
        decimal charge
    }
    SUBMITTED_LINE {
        string reference
        string procedure
        decimal charge
    }
    REMITTANCE {
        string payer
        string trace
        string payer_claim_id
        string control
        decimal payment
    }
    REMITTED_LINE {
        string reference
        string procedure
        decimal charge
        decimal payment
    }
```

## Supported transaction fragments

- ST/SE framing and transaction control/count checks
- 837: CLM01/02, LX, SV1 procedure and charge, REF*6R
- 835: TRN02/03, CLP identifiers/status/charge/payment/patient responsibility, SVC procedure/charge/payment, CAS adjustment triples, REF*6R
- The fragment parser ignores unrelated segments within a transaction; this is suitable only for the provided synthetic scope. Full interchange and implementation-guide validation must precede normalization in production.

## Production controls to add

A production system should persist immutable batch IDs, securely stored source evidence, parsed line-level lineage, partner identifiers, correction and reversal relationships, reproducible run versions, audit history, and explicit posting approvals. Separate reconciliation of provider-level adjustments and payment instruments from claim-level accounting. Treat access to original transaction content as restricted.
