"""Verify all official decisions from evidence JSON alone."""

import json
from os import environ
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from vericlaim.decision.adjudicate import decide_claim
from vericlaim.decision.handoff import complete_evidence_store


_REPO = Path(__file__).resolve().parents[2]
_SCHEMA = _REPO / "contracts" / "evidence-store.schema.json"
_FIXTURES = Path(__file__).parent / "fixtures"


class EvidenceHandoffTest(TestCase):
    def test_all_official_cases_without_raw_files(self) -> None:
        expected_file = _REPO / "data" / "synthetic-dataset" / "expected-results.json"
        expected_cases = json.loads(expected_file.read_text(encoding="utf-8"))
        directory_override = environ.get("VERICLAIM_EVIDENCE_DIR")
        evidence_dir = Path(directory_override) if directory_override else _REPO / "results" / "evidence"
        use_fixtures = directory_override is None and not evidence_dir.is_dir()
        if use_fixtures:
            evidence_dir = _FIXTURES

        for expected in expected_cases:
            case = expected["claim_id"]
            with self.subTest(case=case):
                handoff = json.loads((evidence_dir / f"{case}.json").read_text(encoding="utf-8"))
                if use_fixtures:
                    handoff.pop("fraud", None)
                    handoff.pop("consistency", None)
                self.assertNotIn("fraud", handoff)
                self.assertNotIn("consistency", handoff)

                # During adjudication, only the project schema may be opened.
                path_open = Path.open

                def open_schema(path: Path, *args, **kwargs):
                    self.assertEqual(path.resolve(), _SCHEMA)
                    return path_open(path, *args, **kwargs)

                with patch.object(Path, "open", open_schema), patch(
                    "builtins.open", side_effect=AssertionError("The decision opened a file")
                ):
                    decision = decide_claim(handoff)

                self.assertIsNotNone(decision)
                for key in ("claim_id", "coverage_decision", "route", "fraud_risk"):
                    self.assertEqual(decision[key], expected[key])
                self.assertEqual(decision["clause_ids"], expected["required_citations"])
                eligible_amounts = {"CLM-SYN-001": 1550, "CLM-SYN-004": 0}
                self.assertEqual(decision["eligible_amount_eur"], eligible_amounts.get(case))
                self.assertEqual(decision["needs_human_review"], expected["route"] != "automatic")
                evidence = {item["evidence_id"]: item for item in handoff["evidences"]}
                self.assertTrue(set(decision["citations"]) <= evidence.keys())
                cited_clauses = {
                    evidence[key].get("attributes", {}).get("clause_id")
                    for key in decision["citations"]
                } - {None}
                self.assertEqual(cited_clauses, set(expected["required_citations"]))
                self.assertNotIn("fraud", handoff)
                self.assertNotIn("consistency", handoff)

    def test_unreadable_estimate_routes_to_human_review(self) -> None:
        handoff = json.loads((_FIXTURES / "CLM-SYN-002.json").read_text(encoding="utf-8"))
        handoff.pop("fraud")
        handoff.pop("consistency")
        estimate_status = next(item for item in handoff["evidences"] if item["evidence_id"] == "ev-estimate-status")
        estimate_status["attributes"]["status"] = "unreadable"

        completed = complete_evidence_store(handoff)
        self.assertIsNotNone(completed)
        self.assertEqual(completed.store["consistency"]["status"], "ambiguous")

        decision = decide_claim(handoff)
        self.assertIsNotNone(decision)
        self.assertEqual(decision["route"], "human_review")
        self.assertEqual(decision["fraud_signals"], [])
        self.assertIn("unreadable", decision["explanation"])

    def test_invalid_handoff_and_wrong_clause_source_are_rejected(self) -> None:
        handoff = json.loads((_FIXTURES / "CLM-SYN-002.json").read_text(encoding="utf-8"))
        handoff.pop("fraud")
        handoff.pop("consistency")
        clause = next(item for item in handoff["evidences"] if item["evidence_id"] == "ev-clause-c-03")
        clause["source_type"] = "form"
        self.assertIsNone(decide_claim(handoff))

        clause["source_type"] = "contract"
        clause["confidence"] = 2
        self.assertIsNone(complete_evidence_store(handoff))

    def test_missing_required_amount_does_not_approve_a_collision(self) -> None:
        handoff = json.loads((_FIXTURES / "CLM-SYN-001.json").read_text(encoding="utf-8"))
        estimate = next(item for item in handoff["evidences"] if item["evidence_id"] == "ev-estimate-amount")
        del estimate["attributes"]

        self.assertIsNone(decide_claim(handoff))
