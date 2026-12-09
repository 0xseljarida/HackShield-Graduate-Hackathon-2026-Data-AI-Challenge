from __future__ import annotations

import json
import re
import unittest
from contextlib import redirect_stdout
from io import StringIO

from jsonschema import Draft202012Validator

from vericlaim.evidence.__main__ import main
from vericlaim.evidence.clauses import ClauseIndex, parse_contract, tokenize
from vericlaim.evidence.models import EvidenceError
from vericlaim.evidence.store import build_evidence_store, validate_store

from .helpers import ALL_CLAIMS, CLAIMS, CONTRACT, DATA_ROOT, POLICIES, SCHEMA, DataCopyTestCase, official_claims


def build(claim_id: str) -> dict:
    return build_evidence_store(claim_id, CLAIMS, POLICIES, CONTRACT, SCHEMA, DATA_ROOT)


def ids(store: dict) -> set[str]:
    return {e["evidence_id"] for e in store["evidences"]}


def ev(store: dict, evidence_id: str) -> dict:
    return next(e for e in store["evidences"] if e["evidence_id"] == evidence_id)


def index() -> ClauseIndex:
    return ClauseIndex(parse_contract(CONTRACT.read_text(encoding="utf-8")))


class ClauseTests(unittest.TestCase):
    """EF-07: contract clauses and BM25 retrieval."""

    def test_contract_has_five_clauses_with_exact_text(self) -> None:
        raw = CONTRACT.read_text(encoding="utf-8")
        clauses = parse_contract(raw)
        self.assertEqual([c.clause_id for c in clauses], ["C-01", "C-02", "C-03", "C-04", "C-05"])
        for c in clauses:
            self.assertIn(c.text, raw)

    def test_bm25_top1_per_clause(self) -> None:
        cases = [
            ("collision damage covered during policy dates", "C-01"),
            ("engine mechanical failure without collision", "C-02"),
            ("missing evidence of the damage", "C-03"),
            ("contradiction between declared date and repair estimate", "C-04"),
            ("what is the deductible", "C-05"),
        ]
        idx = index()
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(idx.search(query, k=3)[0].clause_id, expected)

    def test_bm25_abstains_on_unrelated_question(self) -> None:
        self.assertEqual(index().search("weather forecast pizza recipe"), [])

    def test_stemming_matches_covered_and_coverage(self) -> None:
        self.assertEqual(tokenize("covered")[0], tokenize("coverage")[0])

    def test_bad_contract_is_extraction_failed(self) -> None:
        with self.assertRaises(EvidenceError):
            parse_contract("# Policy without clauses\n")


class StoreTests(unittest.TestCase):
    """EF-06: the evidence store of the official claims."""

    def test_store_is_valid_against_official_schema(self) -> None:
        for claim_id in ALL_CLAIMS:
            with self.subTest(claim_id=claim_id):
                store = build(claim_id)
                self.assertEqual(store["processing_status"], "completed")
                self.assertEqual(validate_store(store, SCHEMA), [])
                self.assertTrue(all(re.fullmatch(r"ev-[a-z0-9-]+", i) for i in ids(store)))
                self.assertEqual(len(ids(store)), len(store["evidences"]))

    def test_full_official_schema_passes_once_decision_fields_are_added(self) -> None:
        store = build("CLM-SYN-001")
        store["fraud"] = {"score": 0.0, "signals": []}
        store["consistency"] = {"status": "consistent", "issues": []}
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertEqual(list(Draft202012Validator(schema).iter_errors(store)), [])

    def test_claim_001_agreement(self) -> None:
        store = build("CLM-SYN-001")
        self.assertEqual(ev(store, "ev-estimate-amount")["attributes"]["amount_eur"], 1850)
        self.assertEqual(ev(store, "ev-policy-deductible")["attributes"]["deductible_eur"], 300)
        self.assertLessEqual({"ev-clause-c-01", "ev-clause-c-05"}, ids(store))
        c01 = ev(store, "ev-clause-c-01")
        self.assertEqual(c01["attributes"]["clause_id"], "C-01")
        self.assertTrue(c01["attributes"]["text"].startswith("Collision damage is covered"))

    def test_claim_002_missing_estimate(self) -> None:
        store = build("CLM-SYN-002")
        self.assertNotIn("ev-estimate-amount", ids(store))
        self.assertEqual(ev(store, "ev-estimate-status")["attributes"]["status"], "missing")
        self.assertIn("ev-clause-c-03", ids(store))
        self.assertEqual([i["code"] for i in store["issues"]], ["missing_document"])

    def test_claim_003_exposes_facts_for_consistency_checks(self) -> None:
        store = build("CLM-SYN-003")
        self.assertEqual(ev(store, "ev-form-incident-date")["attributes"]["incident_date"], "2026-11-25")
        self.assertEqual(ev(store, "ev-estimate-date")["attributes"]["estimate_date"], "2026-11-18")
        self.assertEqual(ev(store, "ev-form-declared-amount")["attributes"]["amount_eur"], 9800)
        self.assertEqual(ev(store, "ev-estimate-amount")["attributes"]["amount_eur"], 1850)
        self.assertLessEqual({"ev-clause-c-01", "ev-clause-c-04"}, ids(store))

    def test_claim_004_retrieves_exclusion(self) -> None:
        store = build("CLM-SYN-004")
        self.assertEqual(ev(store, "ev-form-incident-type")["attributes"]["incident_type"], "mechanical_failure")
        coverage_hit = [
            e["attributes"]["clause_id"]
            for e in store["evidences"]
            if e["evidence_id"].startswith("ev-clause")
            and any(r["query_name"] == "coverage" for r in e["attributes"]["retrieval"])
        ]
        self.assertEqual(coverage_hit, ["C-02"])

    def test_build_is_deterministic(self) -> None:
        for claim_id in ALL_CLAIMS:
            with self.subTest(claim_id=claim_id):
                self.assertEqual(json.dumps(build(claim_id), sort_keys=True), json.dumps(build(claim_id), sort_keys=True))


class StoreDegradedTests(DataCopyTestCase):
    def test_invalid_claim_returns_error_without_evidences(self) -> None:
        path = self.claims_with(attachments=["../../../etc/passwd"])
        store = build_evidence_store("CLM-SYN-001", path, self.copy_policies, self.copy_contract, SCHEMA, self.data_copy)
        self.assertEqual(store["processing_status"], "invalid_input")
        self.assertNotIn("evidences", store)

    def test_evidence_store_is_self_contained_without_raw_files(self) -> None:
        """Once built, the store carries every value the decision needs: delete the raw files."""
        path = self.data_copy / "synthetic-dataset" / "claims.json"
        store = build_evidence_store("CLM-SYN-001", path, self.copy_policies, self.copy_contract, SCHEMA, self.data_copy)
        for f in (self.data_copy / "sample-claim").iterdir():
            f.unlink()
        reloaded = json.loads(json.dumps(store))
        self.assertEqual(ev(reloaded, "ev-estimate-amount")["attributes"]["amount_eur"], 1850)
        self.assertIn("C-05", ev(reloaded, "ev-clause-c-05")["claim"])

    def test_cli_builds_all_claims(self) -> None:
        out_dir = self.tmp_path / "out"
        output = StringIO()
        with redirect_stdout(output):
            code = main(["build", "--data-root", str(DATA_ROOT), "--schema", str(SCHEMA), "--out", str(out_dir)])
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.name for p in out_dir.glob("*.json")), [f"{c}.json" for c in ALL_CLAIMS])
        self.assertIn("CLM-SYN-002: completed", output.getvalue())
        self.assertIn("missing_document", output.getvalue())


if __name__ == "__main__":
    unittest.main()
