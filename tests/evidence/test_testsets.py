"""Generated VALIDATION / TEST / PERTURB splits: determinism, freeze, and evidence-side expectations.

Only the evidence outputs (validation report, estimate, image, schema) are asserted here.
The decision labels in expected-results.json belong to the decision module.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from vericlaim.evidence.store import build_evidence_store, validate_store
from vericlaim.evidence.testsets import SIZES, generate, manifest

from .helpers import CLAIMS, CONTRACT, DATA_ROOT, SCHEMA

SETS = DATA_ROOT / "test-sets"
REF = dt.date(2026, 12, 9)
DECISION_KEYS = {"claim_id", "coverage_decision", "route", "fraud_risk", "required_citations", "eligible_amount_eur"}


def load(split: str, name: str):
    return json.loads((SETS / split / name).read_text(encoding="utf-8"))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class GeneratorTests(unittest.TestCase):
    def test_generator_is_deterministic_and_matches_committed_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            counts = generate(Path(tmp), DATA_ROOT / "synthetic-dataset")
            fresh = {p.relative_to(tmp).as_posix(): p.read_bytes() for p in Path(tmp).rglob("*") if p.is_file()}
        committed = {p.relative_to(SETS).as_posix(): p.read_bytes() for p in SETS.rglob("*") if p.is_file()
                     and p.name != "README.md"}
        self.assertEqual(counts, {"validation": 20, "test": 30, "final": 40, "perturb": 21})
        self.assertEqual(sorted(fresh), sorted(committed))
        for name in fresh:
            with self.subTest(file=name):
                self.assertEqual(fresh[name], committed[name])

    def test_test_and_final_splits_are_frozen_by_their_manifest(self) -> None:
        for split in ("test", "final"):
            with self.subTest(split=split):
                recorded = (SETS / split / "MANIFEST.sha256").read_text(encoding="utf-8")
                self.assertEqual(manifest(SETS / split), recorded)
                self.assertIn("expected-results.json", recorded)

    def test_split_sizes_labels_and_ids(self) -> None:
        dev_ids = {c["claim_id"] for c in json.loads((DATA_ROOT / "synthetic-dataset" / "claims.json").read_text())}
        seen: set[str] = set()
        for split, size in {**SIZES, "perturb": 21}.items():
            with self.subTest(split=split):
                claims, labels = load(split, "claims.json"), load(split, "expected-results.json")
                self.assertEqual(len(claims), size)
                self.assertEqual([c["claim_id"] for c in claims], [lab["claim_id"] for lab in labels])
                ids = {c["claim_id"] for c in claims}
                self.assertFalse(ids & dev_ids or ids & seen)
                seen |= ids
                for lab in labels:
                    self.assertLessEqual(DECISION_KEYS, set(lab))
                    self.assertIn("evidence", lab)

    def test_generated_images_are_not_dev_copies(self) -> None:
        dev = {sha(p) for p in (DATA_ROOT / "sample-claim").glob("*")}
        for split in ("validation", "test", "final"):
            for p in (SETS / split / "attachments").glob("*"):
                with self.subTest(file=p.name):
                    self.assertNotIn(sha(p), dev)


class SplitEvidenceTests(unittest.TestCase):
    maxDiff = None

    def check_split(self, split: str, exact_warnings: bool) -> None:
        split_dir = SETS / split
        labels = {lab["claim_id"]: lab for lab in load(split, "expected-results.json")}
        image_sha: dict[str, list[str]] = {}
        reuse: dict[str, list[dict]] = {}
        # The perturbation split derives from the official claims, received before it.
        history = (CLAIMS,) if split == "perturb" else ()
        for claim_id, label in labels.items():
            exp = label["evidence"]
            with self.subTest(claim=claim_id, case=label.get("perturbation") or label.get("scenario")):
                store = build_evidence_store(claim_id, split_dir / "claims.json", split_dir / "policies.json",
                                             CONTRACT, SCHEMA, DATA_ROOT, REF, history)
                validation = store["validation"]
                self.assertEqual(store["processing_status"], exp["processing_status"])
                self.assertEqual(validation["status"], exp["validation_status"])
                warnings = [w["code"] for w in validation["warnings"]]
                if exact_warnings:
                    self.assertEqual(sorted(warnings), sorted(exp["warnings"]))
                else:
                    self.assertLessEqual(set(exp["warnings"]), set(warnings))
                self.assertLessEqual(set(exp.get("errors", [])), {e["code"] for e in validation["errors"]})
                if store["processing_status"] != "completed":
                    self.assertNotIn("evidences", store)
                    continue

                self.assertEqual(validate_store(store, SCHEMA), [])
                ev = {e["evidence_id"]: e for e in store["evidences"]}
                self.assertLessEqual(set(exp.get("issues", [])), {i["code"] for i in store["issues"]})
                if "estimate_status" in exp:
                    self.assertEqual(ev["ev-estimate-status"]["attributes"]["status"], exp["estimate_status"])
                if exp.get("estimate_amount_eur") is not None:
                    self.assertEqual(ev["ev-estimate-amount"]["attributes"]["amount_eur"], exp["estimate_amount_eur"])
                if "estimate_date" in exp:
                    self.assertEqual(ev["ev-estimate-date"]["attributes"]["estimate_date"], exp["estimate_date"])
                images = [e for i, e in ev.items() if i.startswith("ev-image-") and "-reuse-" not in i]
                reuse[claim_id] = [e for i, e in ev.items() if "-reuse-" in i]
                if "image_damage_detected" in exp:
                    self.assertEqual([e["attributes"]["damage_detected"] for e in images], exp["image_damage_detected"])
                if "image_status" in exp:
                    self.assertEqual([e["attributes"]["status"] for e in images], [exp["image_status"]])
                image_sha[claim_id] = [e["attributes"]["source_sha256"] for e in images]
                # Facts that the decision module needs for the label are present.
                self.assertIn("ev-form-incident-date", ev)
                self.assertIn("ev-policy-period", ev)

        # A reused image is byte-identical to the earlier claim's image (the decision module flags it).
        official_left = sha(DATA_ROOT / "sample-claim" / "damage-left-side.svg")
        for claim_id, label in labels.items():
            if label.get("reused_from"):
                with self.subTest(claim=claim_id, check="reused image"):
                    source = image_sha.get(label["reused_from"], [official_left])
                    self.assertTrue(set(image_sha[claim_id]) & set(source))
                    flagged = [e for e in reuse[claim_id] if e["evidence_id"].startswith("ev-image-reuse-")]
                    self.assertEqual([e["attributes"]["earlier_claim_id"] for e in flagged], [label["reused_from"]])
                    self.assertEqual(flagged[0]["attributes"]["match_type"], "exact")
        # No other claim of the split is flagged (only the later claim of a reuse).
        self.assertEqual({c for c, found in reuse.items() if found},
                         {c for c, lab in labels.items() if lab.get("reused_from")})

    def test_validation_split(self) -> None:
        self.check_split("validation", exact_warnings=True)

    def test_test_split(self) -> None:
        self.check_split("test", exact_warnings=True)

    def test_perturb_split(self) -> None:
        self.check_split("perturb", exact_warnings=True)


if __name__ == "__main__":
    unittest.main()
