"""Check the human-review outcome for a claim with no repair estimate."""

import json
from pathlib import Path
from unittest import TestCase

from vericlaim.decision.adjudicate import decide_claim


class MissingEstimateTest(TestCase):
    def setUp(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "CLM-SYN-002.json"
        self.store = json.loads(fixture.read_text(encoding="utf-8"))

    def test_case_002_routes_to_human_review(self) -> None:
        decision = decide_claim(self.store)

        self.assertIsNotNone(decision)
        self.assertEqual(decision["claim_id"], "CLM-SYN-002")
        self.assertEqual(decision["coverage_decision"], "undetermined")
        self.assertEqual(decision["route"], "human_review")
        self.assertIsNone(decision["eligible_amount_eur"])
        self.assertEqual(decision["fraud_risk"], "unknown")
        self.assertEqual(decision["fraud_score"], 0)
        self.assertEqual(decision["fraud_signals"], [])
        self.assertEqual(decision["clause_ids"], ["C-03"])
        self.assertEqual(decision["citations"], ["ev-estimate-status", "ev-clause-c-03"])
        evidence_ids = {item["evidence_id"] for item in self.store["evidences"]}
        self.assertTrue(set(decision["citations"]) <= evidence_ids)

    def test_human_review_requires_the_retrieved_clause(self) -> None:
        self.store["evidences"] = [
            item for item in self.store["evidences"] if item["evidence_id"] != "ev-clause-c-03"
        ]

        self.assertIsNone(decide_claim(self.store))
