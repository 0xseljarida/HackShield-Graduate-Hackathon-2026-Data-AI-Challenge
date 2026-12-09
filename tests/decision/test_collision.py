"""Check the covered-collision outcome for the first official claim."""

import json
from pathlib import Path
from unittest import TestCase

from vericlaim.decision.collision import covered_collision


class CoveredCollisionTest(TestCase):
    def test_case_001(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "CLM-SYN-001.json"
        store = json.loads(fixture.read_text(encoding="utf-8"))
        evidence = {item["evidence_id"]: item for item in store["evidences"]}
        deductible_fact = evidence["ev-policy-deductible"]["attributes"]
        self.assertEqual(deductible_fact["deductible_eur"], 300)

        for deductible, eligible in ((300, 1550), (500, 1350)):
            with self.subTest(deductible=deductible):
                deductible_fact["deductible_eur"] = deductible
                decision = covered_collision(store)

                self.assertIsNotNone(decision)
                self.assertEqual(decision["claim_id"], "CLM-SYN-001")
                self.assertEqual(decision["coverage_decision"], "covered")
                self.assertEqual(decision["route"], "automatic")
                self.assertEqual(decision["eligible_amount_eur"], eligible)
                self.assertEqual(decision["clause_ids"], ["C-01", "C-05"])
                self.assertTrue(set(decision["citations"]) <= evidence.keys())
                self.assertIn("ev-clause-c-01", decision["citations"])
                self.assertIn("ev-clause-c-05", decision["citations"])
