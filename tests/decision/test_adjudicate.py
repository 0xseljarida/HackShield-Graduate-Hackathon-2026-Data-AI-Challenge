"""Check human review for missing evidence and the mechanical-failure exclusion."""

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


class InventedCitationTest(TestCase):
    """The arbiter output is rejected when it cites an evidence_id absent from the EvidenceStore."""

    def setUp(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "CLM-SYN-001.json"
        self.store = json.loads(fixture.read_text(encoding="utf-8"))

    def test_decision_citing_an_unknown_evidence_is_rejected(self) -> None:
        from unittest.mock import patch

        from vericlaim.decision import adjudicate

        real = adjudicate._adjudicate

        def invent(completed):
            decision = real(completed)
            decision["citations"].append("ev-invented-by-a-model")
            return decision

        self.assertIsNotNone(decide_claim(json.loads(json.dumps(self.store))))
        with patch.object(adjudicate, "_adjudicate", invent):
            self.assertIsNone(decide_claim(self.store))


class MechanicalExclusionTest(TestCase):
    def setUp(self) -> None:
        fixture = Path(__file__).parent / "fixtures" / "CLM-SYN-004.json"
        self.store = json.loads(fixture.read_text(encoding="utf-8"))
        self.evidence = {item["evidence_id"]: item for item in self.store["evidences"]}

    def test_case_004_is_automatically_excluded(self) -> None:
        decision = decide_claim(self.store)

        self.assertIsNotNone(decision)
        self.assertEqual(decision["claim_id"], "CLM-SYN-004")
        self.assertEqual(decision["coverage_decision"], "not_covered")
        self.assertEqual(decision["route"], "automatic")
        self.assertEqual(decision["eligible_amount_eur"], 0)
        self.assertEqual(decision["fraud_risk"], "low")
        self.assertEqual(decision["fraud_signals"], [])
        self.assertEqual(decision["clause_ids"], ["C-02"])
        self.assertIn("ev-clause-c-02", decision["citations"])
        self.assertTrue(set(decision["citations"]) <= self.evidence.keys())

    def test_exclusion_requires_the_retrieved_clause(self) -> None:
        self.evidence["ev-clause-c-02"]["attributes"]["clause_id"] = "C-99"

        self.assertIsNone(decide_claim(self.store))

    def test_breakdown_cover_is_outside_the_exclusion_rule(self) -> None:
        self.evidence["ev-policy-coverage"]["attributes"]["coverage"].append("mechanical_breakdown")

        self.assertIsNone(decide_claim(self.store))
