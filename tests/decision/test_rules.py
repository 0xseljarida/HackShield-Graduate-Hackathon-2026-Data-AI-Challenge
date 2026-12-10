"""Arbiter rules added after the test campaign: reused photo, policy period, insufficient visual evidence."""

import copy
import json
from pathlib import Path
from unittest import TestCase

from vericlaim.decision.adjudicate import decide_claim

FIXTURES = Path(__file__).parent / "fixtures"


def load(case: str) -> dict:
    return json.loads((FIXTURES / f"CLM-SYN-{case}.json").read_text(encoding="utf-8"))


def item(evidence_id: str, source_type: str, attributes: dict, claim: str = "Test evidence.") -> dict:
    return {
        "evidence_id": evidence_id,
        "source_type": source_type,
        "source_ref": f"test#{evidence_id}",
        "claim": claim,
        "confidence": 0.9,
        "attributes": attributes,
    }


def reuse(match: str = "exact", earlier: str = "CLM-SYN-000", kind: str = "image") -> dict:
    prefix = "ev-image-reuse" if kind == "image" else "ev-estimate-reuse"
    return item(f"{prefix}-photo", "image" if kind == "image" else "pdf", {
        "earlier_claim_id": earlier, "earlier_document": "photo.jpg", "match_type": match,
        "same_policy": True, "fraud_signal": True,
    })


def warning(code: str, suffix: str) -> dict:
    return item(f"ev-validation-{suffix}", "form", {
        "code": code, "severity": "warning", "fraud_signal": False,
    })


def by_id(store: dict) -> dict:
    return {e["evidence_id"]: e for e in store["evidences"]}


def set_attr(store: dict, evidence_id: str, **attributes) -> None:
    by_id(store)[evidence_id]["attributes"].update(attributes)


class Base(TestCase):
    def setUp(self) -> None:
        self.covered = load("001")
        # The human-review rules need the retrieved clause C-03, as in a real store.
        self.c03 = copy.deepcopy(by_id(load("002"))["ev-clause-c-03"])
        self.c04 = copy.deepcopy(by_id(load("003"))["ev-clause-c-04"])

    def with_clauses(self, store: dict, *clauses: dict) -> dict:
        store["evidences"].extend(copy.deepcopy(c) for c in clauses)
        return store

    def assert_citations_resolve(self, store: dict, decision: dict) -> None:
        self.assertTrue(set(decision["citations"]) <= set(by_id(store)))


class ReusedPhotoTest(Base):
    def test_baseline_case_001_is_still_covered(self) -> None:
        decision = decide_claim(self.covered)
        self.assertEqual((decision["coverage_decision"], decision["route"]), ("covered", "automatic"))
        self.assertEqual(decision["eligible_amount_eur"], 1550.0)

    def test_exact_reuse_routes_to_fraud_review_with_c01_c04(self) -> None:
        store = self.with_clauses(self.covered, self.c04)
        store["evidences"].append(reuse("exact", "CLM-SYN-000"))
        decision = decide_claim(store)

        self.assertEqual(decision["coverage_decision"], "undetermined")
        self.assertEqual(decision["route"], "fraud_review")
        self.assertIsNone(decision["eligible_amount_eur"])
        self.assertEqual(decision["clause_ids"], ["C-01", "C-04"])
        self.assertIn("ev-image-reuse-photo", decision["citations"])
        self.assertEqual(decision["fraud_score"], 1.0)
        self.assertEqual(decision["fraud_risk"], "high")
        self.assertTrue(any("CLM-SYN-000" in s for s in decision["fraud_signals"]))
        self.assert_citations_resolve(store, decision)

    def test_perceptual_and_near_duplicate_reuse_are_medium_risk(self) -> None:
        for match in ("perceptual", "near_duplicate"):
            with self.subTest(match=match):
                store = self.with_clauses(load("001"), self.c04)
                store["evidences"].append(reuse(match))
                decision = decide_claim(store)
                self.assertEqual(decision["route"], "fraud_review")
                self.assertEqual(decision["fraud_score"], 0.75)
                self.assertEqual(decision["fraud_risk"], "medium")

    def test_one_contradiction_is_a_high_risk(self) -> None:
        # Case 003 has two contradictions; remove one at a time to keep a single one.
        for evidence_id, attributes in (("ev-estimate-date", {"estimate_date": "2026-11-26"}),
                                        ("ev-form-declared-amount", {"amount_eur": 1850})):
            with self.subTest(kept_contradiction="amount" if evidence_id == "ev-estimate-date" else "date"):
                store = load("003")
                set_attr(store, evidence_id, **attributes)
                decision = decide_claim(store)
                self.assertEqual(decision["route"], "fraud_review")
                self.assertEqual(decision["fraud_score"], 0.5)
                self.assertEqual(decision["fraud_risk"], "high")

    def test_reuse_with_unknown_match_type_is_ignored(self) -> None:
        store = self.with_clauses(self.covered, self.c04)
        store["evidences"].append(reuse("maybe"))
        self.assertEqual(decide_claim(store)["route"], "automatic")

    def test_reused_estimate_alone_is_not_a_fraud_signal(self) -> None:
        store = self.with_clauses(self.covered, self.c04)
        store["evidences"].append(reuse(kind="estimate"))
        decision = decide_claim(store)
        self.assertEqual((decision["coverage_decision"], decision["route"]), ("covered", "automatic"))
        self.assertEqual(decision["fraud_signals"], [])

    def test_case_004_stays_excluded_with_a_reused_estimate_or_photo(self) -> None:
        for kind in ("estimate", "image"):
            with self.subTest(kind=kind):
                store = self.with_clauses(load("004"), self.c04)
                store["evidences"].append(reuse(kind=kind))
                decision = decide_claim(store)
                self.assertEqual(decision["coverage_decision"], "not_covered")
                self.assertEqual(decision["route"], "automatic")
                self.assertEqual(decision["clause_ids"], ["C-02"])

    def test_reuse_takes_priority_over_a_missing_estimate(self) -> None:
        facts = by_id(self.covered)
        store = self.with_clauses(load("002"), self.c04, facts["ev-clause-c-01"], facts["ev-form-incident-type"])
        store["evidences"].append(reuse())
        decision = decide_claim(store)
        self.assertEqual(decision["route"], "fraud_review")
        self.assertNotEqual(decision["coverage_decision"], "not_covered")

    def test_fraud_review_without_clause_c04_has_no_decision(self) -> None:
        store = copy.deepcopy(self.covered)
        store["evidences"].append(reuse())
        self.assertIsNone(decide_claim(store))


class PolicyPeriodTest(Base):
    def test_incident_after_the_policy_end_is_not_covered(self) -> None:
        store = self.covered
        set_attr(store, "ev-policy-period", effective_to="2026-06-30")
        store["evidences"].append(warning("incident_after_policy_end", "incident-after-policy-end"))
        decision = decide_claim(store)

        self.assertEqual(decision["coverage_decision"], "not_covered")
        self.assertEqual(decision["route"], "automatic")
        self.assertEqual(decision["eligible_amount_eur"], 0)
        self.assertEqual(decision["clause_ids"], ["C-01"])
        self.assertIn("ev-validation-incident-after-policy-end", decision["citations"])
        self.assertIn("ev-policy-period", decision["citations"])
        self.assert_citations_resolve(store, decision)

    def test_incident_before_the_policy_start_is_not_covered_without_a_warning(self) -> None:
        store = self.covered
        set_attr(store, "ev-policy-period", effective_from="2026-12-01")
        decision = decide_claim(store)
        self.assertEqual(decision["coverage_decision"], "not_covered")
        self.assertIn("before the policy start", decision["explanation"])

    def test_period_of_another_policy_is_not_used(self) -> None:
        store = self.covered
        set_attr(store, "ev-policy-period", policy_id="POL-OTHER", effective_to="2026-06-30")
        self.assertIsNone(decide_claim(store))

    def test_out_of_period_has_priority_over_fraud(self) -> None:
        store = self.with_clauses(self.covered, self.c04)
        set_attr(store, "ev-policy-period", effective_to="2026-06-30")
        store["evidences"].append(reuse())
        self.assertEqual(decide_claim(store)["coverage_decision"], "not_covered")


class InsufficientVisualEvidenceTest(Base):
    PHOTO = "ev-image-damage-left-side"

    def test_photo_without_visible_damage_goes_to_human_review(self) -> None:
        store = self.with_clauses(self.covered, self.c03)
        set_attr(store, self.PHOTO, damage_detected=False)
        decision = decide_claim(store)

        self.assertEqual(decision["coverage_decision"], "undetermined")
        self.assertEqual(decision["route"], "human_review")
        self.assertEqual(decision["clause_ids"], ["C-03"])
        self.assertEqual(decision["fraud_risk"], "unknown")
        self.assertIn(self.PHOTO, decision["citations"])
        self.assert_citations_resolve(store, decision)

    def test_rejected_or_unsupported_photo_goes_to_human_review(self) -> None:
        for status in ("rejected", "unsupported"):
            with self.subTest(status=status):
                store = self.with_clauses(load("001"), self.c03)
                set_attr(store, self.PHOTO, status=status, damage_detected=None)
                self.assertEqual(decide_claim(store)["route"], "human_review")

    def test_missing_photo_cites_the_validation_warning(self) -> None:
        store = self.with_clauses(self.covered, self.c03)
        store["evidences"] = [e for e in store["evidences"] if e["evidence_id"] != self.PHOTO]
        store["evidences"].append(warning("missing_document", "missing-photo"))
        decision = decide_claim(store)
        self.assertEqual(decision["route"], "human_review")
        self.assertIn("ev-validation-missing-photo", decision["citations"])

    def test_one_damaged_photo_among_others_is_enough(self) -> None:
        store = self.with_clauses(self.covered, self.c03)
        extra = copy.deepcopy(by_id(store)[self.PHOTO])
        extra["evidence_id"] = "ev-image-second"
        extra["attributes"].update(damage_detected=False)
        store["evidences"].append(extra)
        self.assertEqual(decide_claim(store)["route"], "automatic")

    def test_incident_in_the_future_goes_to_human_review(self) -> None:
        store = self.with_clauses(self.covered, self.c03)
        store["evidences"].append(warning("incident_in_future", "incident-in-future"))
        decision = decide_claim(store)
        self.assertEqual(decision["route"], "human_review")
        self.assertIn("ev-validation-incident-in-future", decision["citations"])

    def test_insufficient_evidence_without_clause_c03_has_no_decision(self) -> None:
        store = self.covered
        set_attr(store, self.PHOTO, damage_detected=False)
        self.assertIsNone(decide_claim(store))

    def test_fraud_has_priority_over_insufficient_evidence(self) -> None:
        store = self.with_clauses(self.covered, self.c03, self.c04)
        set_attr(store, self.PHOTO, damage_detected=False)
        store["evidences"].append(reuse())
        self.assertEqual(decide_claim(store)["route"], "fraud_review")
