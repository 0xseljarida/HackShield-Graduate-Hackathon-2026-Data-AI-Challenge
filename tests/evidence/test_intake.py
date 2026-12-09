from __future__ import annotations

import unittest
from decimal import Decimal

from vericlaim.evidence.intake import receive_claim, sniff
from vericlaim.evidence.models import ErrorCode, EvidenceError

from .helpers import ALL_CLAIMS, CLAIMS, DATA_ROOT, POLICIES, DataCopyTestCase, official_claims


class OfficialClaimsTests(unittest.TestCase):
    def test_official_claims_are_received(self) -> None:
        for claim_id in ALL_CLAIMS:
            with self.subTest(claim_id=claim_id):
                package = receive_claim(claim_id, CLAIMS, POLICIES, DATA_ROOT)
                self.assertEqual(package.claim.claim_id, claim_id)
                self.assertEqual(package.policy.policy_id, package.claim.policy_id)
                for doc in package.documents:
                    self.assertEqual(len(doc.sha256), 64)
                    self.assertTrue(doc.ref.startswith("sample-claim/"))

    def test_claim_001_fields(self) -> None:
        package = receive_claim("CLM-SYN-001", CLAIMS, POLICIES, DATA_ROOT)
        self.assertEqual(str(package.claim.incident.date), "2026-11-17")
        self.assertEqual(package.claim.estimated_amount_eur, Decimal("1850"))
        self.assertEqual(package.policy.deductible_eur, Decimal("300"))
        kinds = {d.ref: (d.kind, d.mime_type) for d in package.documents}
        self.assertEqual(kinds["sample-claim/repair-estimate.txt"], ("estimate", "text/plain"))
        self.assertEqual(kinds["sample-claim/damage-left-side.svg"], ("image", "image/svg+xml"))

    def test_unknown_claim_is_invalid_input(self) -> None:
        with self.assertRaises(EvidenceError) as err:
            receive_claim("CLM-NOPE", CLAIMS, POLICIES, DATA_ROOT)
        self.assertIs(err.exception.code, ErrorCode.INVALID_INPUT)

    def test_sniff_pdf_png_svg(self) -> None:
        self.assertEqual(sniff(b"%PDF-1.7 ..."), ("estimate", "application/pdf"))
        self.assertEqual(sniff(b"\x89PNG\r\n\x1a\n...."), ("image", "image/png"))
        self.assertEqual(sniff(b"<?xml version='1.0'?><svg></svg>"), ("image", "image/svg+xml"))


class InvalidInputTests(DataCopyTestCase):
    def receive(self, claims_path):
        return receive_claim("CLM-SYN-001", claims_path, self.copy_policies, self.data_copy)

    def assert_error(self, claims_path, code: ErrorCode, fragment: str | None = None) -> None:
        with self.assertRaises(EvidenceError) as err:
            self.receive(claims_path)
        self.assertIs(err.exception.code, code)
        if fragment:
            self.assertIn(fragment, err.exception.message)

    def test_missing_attachment_names_the_file(self) -> None:
        path = self.claims_with(attachments=["../sample-claim/absent.txt"])
        self.assert_error(path, ErrorCode.INVALID_INPUT, "absent.txt")

    def test_path_traversal_is_rejected(self) -> None:
        (self.tmp_path / "secret.txt").write_text("Montant total TTC: 1 EUR", encoding="utf-8")
        path = self.claims_with(attachments=["../../secret.txt"])
        self.assert_error(path, ErrorCode.INVALID_INPUT, "escapes")

    def test_unknown_policy_is_invalid_input(self) -> None:
        self.assert_error(self.claims_with(policy_id="POL-UNKNOWN"), ErrorCode.INVALID_INPUT, "unknown policy")

    def test_bad_amount_is_invalid_input(self) -> None:
        for value in (-10, 0, "abc", True):
            with self.subTest(value=value):
                self.assert_error(self.claims_with(estimated_amount_eur=value), ErrorCode.INVALID_INPUT)

    def test_bad_date_is_invalid_input(self) -> None:
        claims = official_claims()
        claims[0]["incident"]["date"] = "17/11/2026"
        self.assert_error(self.write_claims(claims), ErrorCode.INVALID_INPUT, "incident.date")

    def test_malformed_json_is_invalid_input(self) -> None:
        path = self.data_copy / "synthetic-dataset" / "claims.json"
        path.write_text("[{ not json", encoding="utf-8")
        self.assert_error(path, ErrorCode.INVALID_INPUT, "malformed JSON")

    def test_duplicate_claim_id_is_invalid_input(self) -> None:
        claims = official_claims()
        claims.append(dict(claims[0]))
        self.assert_error(self.write_claims(claims), ErrorCode.INVALID_INPUT, "duplicate")

    def test_fake_extension_is_detected(self) -> None:
        (self.data_copy / "sample-claim" / "fake.svg").write_text("Montant total TTC: 1850 EUR", encoding="utf-8")
        path = self.claims_with(attachments=["../sample-claim/fake.svg"])
        self.assert_error(path, ErrorCode.INVALID_INPUT, "does not match extension")

    def test_empty_file_is_low_quality(self) -> None:
        (self.data_copy / "sample-claim" / "empty.txt").write_bytes(b"")
        self.assert_error(self.claims_with(attachments=["../sample-claim/empty.txt"]), ErrorCode.LOW_QUALITY)

    def test_binary_file_is_unsupported(self) -> None:
        (self.data_copy / "sample-claim" / "blob.bin").write_bytes(b"\x00\x01\x02\xff\xfe")
        path = self.claims_with(attachments=["../sample-claim/blob.bin"])
        self.assert_error(path, ErrorCode.INVALID_INPUT, "unsupported")


if __name__ == "__main__":
    unittest.main()
