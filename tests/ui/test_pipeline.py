"""The staged pipeline of the interface builds the same EvidenceStore and decision as the CLI."""

import unittest
from unittest import mock

from vericlaim.decision.adjudicate import decide_claim
from vericlaim.evidence.models import ErrorCode, EvidenceError
from vericlaim.evidence.store import build_evidence_store
from vericlaim.ui import pipeline
from vericlaim.ui.pipeline import STAGES, citation_check, run_claim
from vericlaim.ui.workspace import Workspace

from .helpers import case


class StagedPipelineTests(unittest.TestCase):
    maxDiff = None

    def test_same_store_and_decision_as_the_cli(self) -> None:
        ws = Workspace()
        for key in ("officiel", "perturb"):
            ds = ws.datasets()[key]
            for claim_id in ws.claim_ids(ds):
                with self.subTest(claim_id=claim_id):
                    result = run_claim(ws, ds, claim_id)
                    store = build_evidence_store(claim_id, ds.claims_path, ds.policies_path, ws.contract, ws.schema,
                                                 ws.data_root, ds.reference_date, ds.history)
                    self.assertEqual(result["store"], store)
                    self.assertEqual(result["decision"], decide_claim(store))

    def test_official_routes(self) -> None:
        expected = {"CLM-SYN-001": ("covered", "automatic"), "CLM-SYN-002": ("undetermined", "human_review"),
                    "CLM-SYN-003": ("undetermined", "fraud_review"), "CLM-SYN-004": ("not_covered", "automatic")}
        for claim_id, (coverage, route) in expected.items():
            decision = case(claim_id)["decision"]
            self.assertEqual((decision["coverage_decision"], decision["route"]), (coverage, route))

    def test_every_stage_is_reported_with_a_duration(self) -> None:
        result = case("CLM-SYN-001")
        self.assertEqual([s["name"] for s in result["stages"]], list(STAGES))
        for stage in result["stages"]:
            self.assertIn(stage["status"], {"ok", "warning", "error", "skipped"})
            self.assertGreaterEqual(stage["duration_ms"], 0)
        self.assertTrue(result["citation_check"]["valid"])

    def test_a_failing_agent_does_not_stop_the_other_agents(self) -> None:
        ws = Workspace()
        ds = ws.datasets()["officiel"]
        failure = EvidenceError(ErrorCode.EXTRACTION_FAILED, "estimate reader crashed")
        with mock.patch.object(pipeline, "extract_estimates", side_effect=failure):
            result = run_claim(ws, ds, "CLM-SYN-001")
        status = {s["name"]: s["status"] for s in result["stages"]}
        self.assertEqual(status["estimate"], "error")
        for name in ("form", "images", "clauses", "reuse"):
            self.assertEqual(status[name], "ok", name)
        # Same rule as the CLI: no EvidenceStore, so no automatic decision.
        self.assertEqual(result["store"]["processing_status"], "extraction_failed")
        self.assertIsNone(result["decision"])
        self.assertEqual(status["decision"], "skipped")

    def test_an_unexpected_agent_bug_is_contained(self) -> None:
        ws = Workspace()
        with mock.patch.object(pipeline, "extract_images", side_effect=RuntimeError("boom")):
            result = run_claim(ws, ws.datasets()["officiel"], "CLM-SYN-001")
        self.assertEqual({s["name"]: s["status"] for s in result["stages"]}["images"], "error")
        self.assertIsNone(result["decision"])

    def test_invalid_claim_skips_extraction(self) -> None:
        ws = Workspace()
        result = run_claim(ws, ws.datasets()["perturb"], "CLM-PRT-07")
        status = {s["name"]: s["status"] for s in result["stages"]}
        self.assertEqual(status["validation"], "error")
        self.assertEqual(status["estimate"], "skipped")
        self.assertIsNone(result["decision"])

    def test_arbiter_receives_only_the_evidence_store(self) -> None:
        ws = Workspace()
        seen = []

        def spy(store: dict) -> dict | None:
            seen.append(store)
            return decide_claim(store)

        with mock.patch.object(pipeline, "decide_claim", side_effect=spy):
            run_claim(ws, ws.datasets()["officiel"], "CLM-SYN-001")
        self.assertEqual(len(seen), 1)
        self.assertEqual(set(seen[0]), {"claim_id", "domain", "evidences", "processing_status", "issues",
                                        "validation", "documents", "extractor_version"})


class CitationCheckTests(unittest.TestCase):
    def test_invented_evidence_id_is_rejected(self) -> None:
        result = case("CLM-SYN-001")
        decision = dict(result["decision"], citations=[*result["decision"]["citations"], "ev-invented-by-a-model"])
        check = citation_check(result["store"], decision)
        self.assertFalse(check["valid"])
        self.assertEqual(check["missing"], ["ev-invented-by-a-model"])

    def test_clause_without_retrieved_evidence_is_rejected(self) -> None:
        result = case("CLM-SYN-001")
        decision = dict(result["decision"], clause_ids=["C-01", "C-05", "C-02"])
        self.assertFalse(citation_check(result["store"], decision)["valid"])

    def test_no_decision_has_nothing_to_check(self) -> None:
        self.assertFalse(citation_check({"evidences": []}, None)["valid"])


if __name__ == "__main__":
    unittest.main()
