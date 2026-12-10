"""Verify fraud review for conflicts between a collision claim and its estimate."""

import json
from pathlib import Path
from unittest import TestCase

from vericlaim.decision.adjudicate import decide_claim


class FraudReviewTest(TestCase):
    def setUp(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "CLM-SYN-003.json"
        self.store = json.loads(fixture.read_text(encoding="utf-8"))
        self.facts = {item["evidence_id"]: item["attributes"] for item in self.store["evidences"]}

    def test_case_003_routes_to_fraud_review(self) -> None:
        decision = decide_claim(self.store)

        self.assertIsNotNone(decision)
        self.assertEqual(decision["claim_id"], "CLM-SYN-003")
        self.assertEqual(decision["coverage_decision"], "undetermined")
        self.assertEqual(decision["route"], "fraud_review")
        self.assertIsNone(decision["eligible_amount_eur"])
        self.assertEqual(decision["fraud_score"], 1.0)
        self.assertEqual(decision["fraud_risk"], "high")
        date_signal, amount_signal = decision["fraud_signals"]
        self.assertIn("2026-11-18", date_signal)
        self.assertIn("2026-11-25", date_signal)
        self.assertIn("9,800.00 EUR", amount_signal)
        self.assertIn("1,850.00 EUR", amount_signal)
        self.assertEqual(decision["clause_ids"], ["C-01", "C-04"])
        self.assertEqual(set(decision["citations"]), self.facts.keys())

    def test_score_changes_when_the_amount_conflict_disappears(self) -> None:
        self.facts["ev-form-declared-amount"]["amount_eur"] = 2000
        decision = decide_claim(self.store)

        self.assertIsNotNone(decision)
        self.assertEqual(decision["route"], "fraud_review")
        self.assertEqual(decision["fraud_score"], 0.5)
        self.assertEqual(decision["fraud_risk"], "high")  # one contradiction is a high risk (dataset labels)
        self.assertEqual(len(decision["fraud_signals"]), 1)
        self.assertNotIn("ev-form-declared-amount", decision["citations"])

    def test_conflicts_do_not_trigger_collision_fraud_review_for_mechanical_failure(self) -> None:
        self.facts["ev-form-incident-type"]["incident_type"] = "mechanical_failure"

        self.assertIsNone(decide_claim(self.store))

    def test_fraud_review_requires_the_retrieved_clause(self) -> None:
        self.facts["ev-clause-c-04"]["clause_id"] = "C-99"

        self.assertIsNone(decide_claim(self.store))
