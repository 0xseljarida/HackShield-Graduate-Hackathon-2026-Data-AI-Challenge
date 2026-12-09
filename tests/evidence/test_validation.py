from __future__ import annotations

import datetime as dt
import shutil
import unittest

from vericlaim.evidence.store import build_evidence_store
from vericlaim.evidence.validation import ValidationReport, validate_claim

from .helpers import ALL_CLAIMS, CLAIMS, CONTRACT, DATA_ROOT, POLICIES, SCHEMA, DataCopyTestCase, official_claims

REF = dt.date(2026, 12, 9)


def codes(findings) -> list[str]:
    return [f.code for f in findings]


class OfficialClaimValidationTests(unittest.TestCase):
    def validate(self, claim_id: str):
        return validate_claim(claim_id, CLAIMS, POLICIES, DATA_ROOT, REF)

    def test_official_claims_are_valid(self) -> None:
        for claim_id in ALL_CLAIMS:
            with self.subTest(claim_id=claim_id):
                report, package = self.validate(claim_id)
                self.assertEqual(report.status, "valid")
                self.assertEqual(report.errors, [])
                self.assertIsNotNone(package)
                self.assertTrue(report.checks["incident_within_policy_period"])
                self.assertFalse(report.checks["incident_in_future"])

    def test_claim_001_has_no_warning(self) -> None:
        report, _ = self.validate("CLM-SYN-001")
        self.assertEqual(report.warnings, [])
        self.assertEqual(report.checks["documents"], {"repair_estimate": 1, "image": 1})

    def test_claim_002_missing_estimate_is_a_warning_not_an_error(self) -> None:
        report, package = self.validate("CLM-SYN-002")
        self.assertIsNotNone(package)
        self.assertEqual(codes(report.warnings), ["missing_document"])
        self.assertEqual(report.warnings[0].document, "repair_estimate")
        self.assertIn("not fraud", report.warnings[0].message)

    def test_claim_004_mechanical_failure_needs_no_photo(self) -> None:
        report, _ = self.validate("CLM-SYN-004")
        self.assertEqual(report.warnings, [])

    def test_report_round_trips_through_json(self) -> None:
        report, _ = self.validate("CLM-SYN-002")
        again = ValidationReport.model_validate_json(report.model_dump_json())
        self.assertEqual(again, report)


class ValidationErrorTests(DataCopyTestCase):
    def validate(self, claims_path, ref: dt.date = REF):
        return validate_claim("CLM-SYN-001", claims_path, self.copy_policies, self.data_copy, ref)

    def test_every_attachment_problem_is_reported(self) -> None:
        (self.data_copy / "sample-claim" / "empty.txt").write_bytes(b"")
        path = self.claims_with(attachments=["../../outside.txt", "../sample-claim/absent.svg", "../sample-claim/empty.txt"])
        report, package = self.validate(path)
        self.assertIsNone(package)
        self.assertEqual(len(report.errors), 3)
        self.assertEqual([e.document for e in report.errors],
                         ["../../outside.txt", "../sample-claim/absent.svg", "../sample-claim/empty.txt"])
        self.assertEqual(report.status, "invalid_input")  # invalid_input wins over low_quality

    def test_only_empty_file_gives_low_quality(self) -> None:
        (self.data_copy / "sample-claim" / "empty.txt").write_bytes(b"")
        report, _ = self.validate(self.claims_with(attachments=["../sample-claim/empty.txt"]))
        self.assertEqual(report.status, "low_quality")
        self.assertEqual(codes(report.errors), ["empty_file"])

    def test_missing_fields_are_all_named(self) -> None:
        claims = official_claims()
        del claims[0]["estimated_amount_eur"]
        del claims[0]["incident"]["description"]
        report, _ = self.validate(self.write_claims(claims))
        self.assertEqual(report.status, "invalid_input")
        self.assertEqual(sorted(e.field for e in report.errors), ["estimated_amount_eur", "incident.description"])
        self.assertEqual(set(codes(report.errors)), {"missing_field"})

    def test_invalid_policy_field_is_reported(self) -> None:
        import json

        policies = json.loads(self.copy_policies.read_text(encoding="utf-8"))
        policies[0]["deductible_eur"] = -1
        self.copy_policies.write_text(json.dumps(policies), encoding="utf-8")
        report, _ = self.validate(self.write_claims(official_claims()))
        self.assertEqual(codes(report.errors), ["invalid_field"])
        self.assertEqual(report.errors[0].field, "policy[POL-SYN-AUTO-001].deductible_eur")

    def test_malformed_claims_file(self) -> None:
        path = self.data_copy / "synthetic-dataset" / "claims.json"
        path.write_text("{oops", encoding="utf-8")
        report, _ = self.validate(path)
        self.assertEqual(codes(report.errors), ["unreadable_file"])

    def test_claims_file_must_be_a_list(self) -> None:
        path = self.data_copy / "synthetic-dataset" / "claims.json"
        path.write_text('{"claim_id": "CLM-SYN-001"}', encoding="utf-8")
        report, _ = self.validate(path)
        self.assertEqual(codes(report.errors), ["invalid_structure"])


class ValidationWarningTests(DataCopyTestCase):
    def validate(self, claims_path, ref: dt.date = REF):
        return validate_claim("CLM-SYN-001", claims_path, self.copy_policies, self.data_copy, ref)

    def test_duplicate_attachment_is_warned_and_deduplicated(self) -> None:
        att = official_claims()[0]["attachments"]
        report, package = self.validate(self.claims_with(attachments=att + [att[1]]))
        self.assertEqual(report.status, "valid")
        self.assertIn("duplicate_attachment", codes(report.warnings))
        self.assertEqual(len(package.documents), 2)

    def test_same_content_under_two_names(self) -> None:
        sample = self.data_copy / "sample-claim"
        shutil.copy(sample / "repair-estimate.txt", sample / "devis-copie.txt")
        att = official_claims()[0]["attachments"] + ["../sample-claim/devis-copie.txt"]
        report, _ = self.validate(self.claims_with(attachments=att))
        self.assertIn("duplicate_content", codes(report.warnings))

    def test_incident_in_the_future(self) -> None:
        report, package = self.validate(self.write_claims(official_claims()), ref=dt.date(2026, 11, 1))
        self.assertIsNotNone(package)
        self.assertIn("incident_in_future", codes(report.warnings))
        self.assertTrue(report.checks["incident_in_future"])

    def test_incident_outside_policy_period_is_a_fact_not_an_error(self) -> None:
        claims = official_claims()
        claims[0]["incident"]["date"] = "2025-06-01"
        report, package = self.validate(self.write_claims(claims))
        self.assertIsNotNone(package)
        self.assertEqual(report.status, "valid")
        self.assertIn("incident_before_policy_start", codes(report.warnings))
        self.assertFalse(report.checks["incident_within_policy_period"])

    def test_unknown_type_and_short_description(self) -> None:
        claims = official_claims()
        claims[0]["incident"]["type"] = "meteorite"
        claims[0]["incident"]["description"] = "boom"
        report, _ = self.validate(self.write_claims(claims))
        self.assertEqual(report.status, "valid")
        self.assertLessEqual({"unknown_incident_type", "description_too_short"}, set(codes(report.warnings)))

    def test_collision_without_photo_is_warned(self) -> None:
        report, _ = self.validate(self.claims_with(attachments=["../sample-claim/repair-estimate.txt"]))
        self.assertEqual([w.document for w in report.warnings], ["damage_photo"])


class StoreValidationTests(DataCopyTestCase):
    def test_store_carries_the_report(self) -> None:
        store = build_evidence_store("CLM-SYN-002", CLAIMS, POLICIES, CONTRACT, SCHEMA, DATA_ROOT, REF)
        self.assertEqual(store["validation"]["status"], "valid")
        self.assertEqual(store["validation"]["warnings"][0]["code"], "missing_document")

    def test_invalid_store_has_report_and_no_evidence(self) -> None:
        claims = official_claims()
        del claims[0]["policy_id"]
        path = self.write_claims(claims)
        store = build_evidence_store("CLM-SYN-001", path, self.copy_policies, self.copy_contract, SCHEMA, self.data_copy, REF)
        self.assertEqual(store["processing_status"], "invalid_input")
        self.assertNotIn("evidences", store)
        self.assertEqual(store["validation"]["errors"][0]["field"], "policy_id")

    def test_contract_outside_data_root_is_invalid_input(self) -> None:
        store = build_evidence_store("CLM-SYN-001", CLAIMS, POLICIES, self.copy_contract, SCHEMA, DATA_ROOT, REF)
        self.assertEqual(store["processing_status"], "invalid_input")
        self.assertIn("escapes", store["error_message"])


if __name__ == "__main__":
    unittest.main()
