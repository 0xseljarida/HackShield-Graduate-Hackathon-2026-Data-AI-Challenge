"""Regression: evidence + decision on every claim already examined during development.

The official claims and the validation, test and perturb splits have all been looked at
while writing the arbiter rules, so they are regression cases now, not a measure of
performance. The untouched split for the final figures is `data/test-sets/final/`: it is
never read by this file (see `data/test-sets/README.md`).
"""

import datetime as dt
import json
import unittest
from pathlib import Path

from vericlaim.decision.adjudicate import decide_claim
from vericlaim.evidence.store import build_evidence_store

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OFFICIAL = DATA / "synthetic-dataset"
CONTRACT = OFFICIAL / "contracts" / "auto-policy-synthetic.md"
SCHEMA = ROOT / "contracts" / "evidence-store.schema.json"
REFERENCE_DATE = dt.date(2026, 12, 9)


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


class RegressionTests(unittest.TestCase):
    maxDiff = None

    def check(self, folder: Path, expected_file: Path, history: tuple[Path, ...] = ()) -> None:
        policies = folder / "policies.json"
        for label in load(expected_file):
            claim_id = label["claim_id"]
            with self.subTest(claim_id=claim_id):
                store = build_evidence_store(claim_id, folder / "claims.json", policies, CONTRACT, SCHEMA, DATA,
                                             REFERENCE_DATE, history)
                decision = decide_claim(store)
                if label["route"] is None:  # technical error: no decision
                    self.assertIsNone(decision)
                    continue
                self.assertIsNotNone(decision, store.get("error_message"))
                self.assertEqual(decision["coverage_decision"], label["coverage_decision"])
                self.assertEqual(decision["route"], label["route"])
                self.assertLessEqual(set(label["required_citations"]), set(decision["clause_ids"]))
                if "eligible_amount_eur" in label:
                    self.assertEqual(decision["eligible_amount_eur"], label["eligible_amount_eur"])
                if label.get("fraud_risk") and label["route"] != "fraud_review":
                    self.assertEqual(decision["fraud_risk"], label["fraud_risk"])
                cited = {e["evidence_id"] for e in store["evidences"]}
                self.assertLessEqual(set(decision["citations"]), cited)

    def test_official_claims(self) -> None:
        self.check(OFFICIAL, OFFICIAL / "expected-results.json")

    def test_validation_split(self) -> None:
        split = DATA / "test-sets" / "validation"
        self.check(split, split / "expected-results.json")

    def test_test_split(self) -> None:
        split = DATA / "test-sets" / "test"
        self.check(split, split / "expected-results.json")

    def test_perturb_split(self) -> None:
        split = DATA / "test-sets" / "perturb"
        self.check(split, split / "expected-results.json", history=(OFFICIAL / "claims.json",))


if __name__ == "__main__":
    unittest.main()
