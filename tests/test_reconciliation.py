import re
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from claims.models import Adjustment, money
from claims.reconcile import assess, reconcile
from claims.x12 import parse_837, parse_835

ROOT = Path(__file__).resolve().parents[1]


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.claim_text = (ROOT / "examples/submissions.837").read_text()
        self.remit_text = (ROOT / "examples/remittance.835").read_text()
        self.claims = parse_837(self.claim_text)
        self.remits = parse_835(self.remit_text)
        self.claim, self.remit = self.claims[0], self.remits[0]

    def codes(self, issues):
        return {x.code for x in issues}

    def test_parse_service_refs(self):
        self.assertEqual(self.claim.lines[1].reference, "L100-B")
        self.assertEqual(self.remit.lines[0].adjustments[0].amount, Decimal("20.00"))

    def test_balanced_claim(self):
        self.assertEqual(assess(self.claim, self.remit), [])

    def test_batch_exceptions_and_totals(self):
        result = reconcile(self.claims, self.remits)
        self.assertEqual((result["summary"]["reconciled"], result["summary"]["review"]), (1, 3))
        self.assertEqual(result["summary"]["eligible_payment"], "105.00")
        self.assertEqual(result["summary"]["eligible_adjustments"], "45.00")
        codes = {f["code"] for row in result["claims"] for f in row["findings"]}
        self.assertTrue({"LINE_UNBALANCED", "CLAIM_UNBALANCED", "MISSING_REMITTANCE", "UNMATCHED_REMITTANCE"} <= codes)

    def test_repeat_remittance_not_double_counted(self):
        result = reconcile([self.claim], [self.remit, self.remit])
        self.assertEqual(result["summary"]["exact_remittance_duplicates"], 1)
        self.assertEqual(result["summary"]["eligible_payment"], "105.00")

    def test_identity_conflict_quarantined(self):
        result = reconcile([self.claim], [self.remit, replace(self.remit, payment=money("104"))])
        self.assertEqual(result["summary"]["identity_conflicts"], 1)
        self.assertEqual(result["summary"]["eligible_payment"], "0.00")
        self.assertEqual(result["claims"][0]["findings"][0]["code"], "REMITTANCE_ID_COLLISION")

    def test_multiple_adjudications_quarantined(self):
        result = reconcile([self.claim], [self.remit, replace(self.remit, trace="TRACE002")])
        self.assertEqual(result["summary"]["review"], 1)
        self.assertEqual(result["claims"][0]["findings"][0]["code"], "MULTIPLE_REMITTANCES")

    def test_patient_responsibility_not_double_counted(self):
        result = reconcile([self.claim], [self.remit])
        self.assertEqual(result["summary"]["eligible_patient_responsibility"], "15.00")
        self.assertIn("PATIENT_RESPONSIBILITY_MISMATCH",
                      self.codes(assess(self.claim, replace(self.remit, patient_responsibility=money("10")))))

    def test_line_identity_not_by_position(self):
        self.assertEqual(assess(self.claim, replace(self.remit, lines=tuple(reversed(self.remit.lines)))), [])

    def test_line_duplicate(self):
        self.assertIn("DUPLICATE_REMITTED_LINE", self.codes(
            assess(self.claim, replace(self.remit, lines=(self.remit.lines[0], self.remit.lines[0])))))

    def test_reversal_status_needs_review(self):
        self.assertIn("STATUS_REVIEW", self.codes(assess(self.claim, replace(self.remit, status="22"))))

    def test_claim_level_adjustment(self):
        modified = replace(self.remit, payment=money("100"),
                           adjustments=(Adjustment("CO", "45", money("5")),))
        self.assertEqual(assess(self.claim, modified), [])

    def test_invalid_segment_count(self):
        with self.assertRaises(ValueError):
            parse_837(re.sub(r"SE\*\d+\*", "SE*999*", self.claim_text))

    def test_empty_file_rejected(self):
        with self.assertRaises(ValueError):
            parse_837("")

    def test_empty_transaction_rejected(self):
        with self.assertRaises(ValueError):
            parse_835("ST*835*001~SE*2*001~")

    def test_decimal_rejects_fractional_cent(self):
        with self.assertRaises(ValueError):
            money("0.001")

    def test_missing_reference_rejected(self):
        with self.assertRaises(ValueError):
            parse_835(self.remit_text.replace("REF*6R*L100-A", "REF*ZZ*L100-A"))


if __name__ == "__main__":
    unittest.main()
