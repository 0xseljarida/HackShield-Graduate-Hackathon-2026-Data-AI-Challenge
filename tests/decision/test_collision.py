"""Check the covered-collision outcome for the first official claim."""

import json
from pathlib import Path
from unittest import TestCase

from vericlaim.decision.adjudicate import decide_claim
from vericlaim.decision.collision import covered_collision


class CoveredCollisionTest(TestCase):
    def setUp(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "CLM-SYN-001.json"
        self.store = json.loads(fixture.read_text(encoding="utf-8"))
        self.evidence = {item["evidence_id"]: item for item in self.store["evidences"]}

    def test_case_001(self) -> None:
        deductible_fact = self.evidence["ev-policy-deductible"]["attributes"]
        self.assertEqual(deductible_fact["deductible_eur"], 300)

        for deductible, eligible in ((300, 1550), (500, 1350)):
            with self.subTest(deductible=deductible):
                deductible_fact["deductible_eur"] = deductible
                decision = decide_claim(self.store)

                self.assertIsNotNone(decision)
                self.assertEqual(decision["claim_id"], "CLM-SYN-001")
                self.assertEqual(decision["coverage_decision"], "covered")
                self.assertEqual(decision["route"], "automatic")
                self.assertEqual(decision["eligible_amount_eur"], eligible)
                self.assertEqual(decision["clause_ids"], ["C-01", "C-05"])
                self.assertTrue(set(decision["citations"]) <= self.evidence.keys())
                self.assertIn("ev-clause-c-01", decision["citations"])
                self.assertIn("ev-clause-c-05", decision["citations"])

    def test_policy_period_includes_both_boundaries(self) -> None:
        period = self.evidence["ev-policy-period"]["attributes"]
        for start, end, covered in (
            ("2026-11-17", "2026-12-31", True),
            ("2026-01-01", "2026-11-17", True),
            ("2026-11-18", "2026-12-31", False),
            ("2026-01-01", "2026-11-16", False),
        ):
            with self.subTest(start=start, end=end):
                period.update(effective_from=start, effective_to=end)
                self.assertEqual(covered_collision(self.store) is not None, covered)

    def test_policy_without_collision_coverage_does_not_approve(self) -> None:
        coverage = self.evidence["ev-policy-coverage"]["attributes"]
        coverage["coverage"] = ["third_party_liability"]
        self.assertIsNone(covered_collision(self.store))
