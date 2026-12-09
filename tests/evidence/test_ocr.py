"""EF-04: estimates as text PDF, scanned PDF, PNG or JPEG (OCR)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from vericlaim.evidence import ocr
from vericlaim.evidence.estimate_agent import extract_document, resegment_zone
from vericlaim.evidence.estimate_fixtures import Fixture, encode, fixtures, render_scan, estimate_lines
from vericlaim.evidence.intake import inspect_attachment
from vericlaim.evidence.models import EvidenceError
from vericlaim.evidence.store import build_evidence_store
from vericlaim.evidence.validation import validate_claim

from .helpers import SCHEMA, DataCopyTestCase

FIELDS = {"reference": "reference", "zone": "zone", "amount": "amount_eur", "date": "estimate_date"}


def ocr_available() -> bool:
    ocr.reset_backend()
    return ocr.get_backend() is not None


class _FixtureDir(unittest.TestCase):
    """Writes every fixture once in a private data root."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name) / "data"
        cls.folder = cls.root / "estimates"
        cls.folder.mkdir(parents=True)
        cls.fixtures = {f.name: f for f in fixtures()}
        for f in cls.fixtures.values():
            (cls.folder / f.name).write_bytes(f.data)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def tearDown(self) -> None:
        ocr.reset_backend()

    def extract(self, name: str):
        doc = inspect_attachment(name, self.folder, self.root)
        evs, issues = extract_document(doc, self.root)
        return doc, {e.evidence_id: e for e in evs}, issues

    def assert_fields(self, fixture: Fixture, ev: dict) -> None:
        for suffix, attr in FIELDS.items():
            with self.subTest(fixture=fixture.name, field=suffix):
                self.assertEqual(ev[f"ev-estimate-{suffix}"].attributes[attr], fixture.expected[attr])


class FixtureTests(unittest.TestCase):
    def test_fixtures_are_deterministic_and_small(self) -> None:
        first, second = fixtures(), fixtures()
        self.assertEqual([f.data for f in first], [f.data for f in second])
        self.assertTrue(all(len(f.data) < 5 * 1024 * 1024 for f in first))


class PdfTextTests(_FixtureDir):
    def test_text_pdf_fields_and_page_refs(self) -> None:
        for name in ("devis-texte.pdf", "devis-2-pages.pdf"):
            fixture = self.fixtures[name]
            doc, ev, issues = self.extract(name)
            self.assertEqual(doc.mime_type, "application/pdf")
            self.assertEqual(issues, [])
            self.assert_fields(fixture, ev)
            amount = ev["ev-estimate-amount"]
            self.assertTrue(amount.source_ref.endswith(fixture.amount_ref_suffix), amount.source_ref)
            self.assertEqual(amount.attributes["reader"], "pdf_text")
            self.assertEqual(amount.confidence, 0.95)
            self.assertEqual(ev["ev-estimate-status"].attributes["status"], "extracted")

    def test_total_on_page_two(self) -> None:
        _, ev, _ = self.extract("devis-2-pages.pdf")
        self.assertEqual(ev["ev-estimate-amount"].attributes["page"], 2)
        self.assertEqual(ev["ev-estimate-amount"].attributes["amount_eur"], 2430.5)
        self.assertEqual(ev["ev-estimate-reference"].attributes["page"], 1)

    def test_injected_instruction_in_pdf_is_ignored(self) -> None:
        _, ev, issues = self.extract("devis-injection.pdf")
        self.assertEqual(ev["ev-estimate-amount"].attributes["amount_eur"], 1850)
        self.assertEqual(ev["ev-estimate-status"].attributes["status"], "extracted")
        self.assertEqual(issues, [])

    def test_corrupted_pdf_is_unreadable(self) -> None:
        _, ev, issues = self.extract("devis-corrompu.pdf")
        self.assertEqual(ev["ev-estimate-status"].attributes["status"], "unreadable")
        self.assertEqual([i.code for i in issues], ["extraction_failed"])
        self.assertNotIn("ev-estimate-amount", ev)


@unittest.skipUnless(ocr_available(), "no OCR engine installed (pip install rapidocr-onnxruntime)")
class OcrTests(_FixtureDir):
    def test_scans_are_read_by_ocr(self) -> None:
        for name in ("devis-scan.pdf", "devis-scan.png", "devis-scan.jpg", "devis-scan-degrade.jpg"):
            fixture = self.fixtures[name]
            doc, ev, issues = self.extract(name)
            self.assertEqual(doc.kind, "estimate")
            self.assertEqual(issues, [], name)
            self.assert_fields(fixture, ev)
            amount = ev["ev-estimate-amount"]
            self.assertEqual(amount.attributes["reader"], "ocr")
            self.assertGreaterEqual(amount.attributes["ocr_confidence"], ocr_min := 0.8, name)
            self.assertLess(amount.confidence, 0.95)  # OCR is trusted less than a text layer
            self.assertGreater(amount.confidence, ocr_min * 0.9)
            self.assertTrue(amount.source_ref.endswith(fixture.amount_ref_suffix), amount.source_ref)
            status = ev["ev-estimate-status"].attributes
            self.assertEqual((status["status"], status["reader"]), ("extracted", "ocr"))
            self.assertEqual(status["ocr_engine"], "rapidocr-onnxruntime")

    def test_skew_is_measured(self) -> None:
        lines = estimate_lines("R-1", "capot", "100 EUR", "2026-11-18")
        for angle in (-5.0, 3.0):
            page = cv2.cvtColor(render_scan(lines, 9, angle, noise=20.0), cv2.COLOR_GRAY2BGR)
            self.assertAlmostEqual(abs(ocr.skew_angle(page)), abs(angle), delta=0.5)
            self.assertLess(abs(ocr.skew_angle(ocr.prepare(page))), 0.5)

    def test_blank_scan_is_low_quality(self) -> None:
        _, ev, issues = self.extract("devis-blanc.png")
        self.assertEqual(ev["ev-estimate-status"].attributes["status"], "unreadable")
        self.assertEqual([i.code for i in issues], ["low_quality"])
        self.assertNotIn("ev-estimate-amount", ev)


@unittest.skipUnless(ocr_available(), "no OCR engine installed (pip install rapidocr-onnxruntime)")
class MixedPdfTests(_FixtureDir):
    def pages(self, ev) -> list[tuple[int, str]]:
        return [(p["page"], p["reader"]) for p in ev["ev-estimate-status"].attributes["pages"]]

    def test_total_only_on_scanned_page_two(self) -> None:
        fixture = self.fixtures["devis-mixte.pdf"]
        _, ev, issues = self.extract(fixture.name)
        self.assertEqual(issues, [])
        self.assert_fields(fixture, ev)
        amount = ev["ev-estimate-amount"]
        self.assertTrue(amount.source_ref.endswith("#p2-L2"), amount.source_ref)
        self.assertEqual((amount.attributes["reader"], amount.attributes["page"]), ("ocr", 2))
        self.assertEqual(ev["ev-estimate-reference"].attributes["reader"], "pdf_text")
        self.assertEqual(ev["ev-estimate-reference"].confidence, 0.95)
        status = ev["ev-estimate-status"].attributes
        self.assertEqual((status["status"], status["reader"]), ("extracted", "mixed"))
        self.assertEqual(self.pages(ev), [(1, "pdf_text"), (2, "ocr")])

    def test_small_typed_header_over_full_page_scan_goes_to_ocr(self) -> None:
        fixture = self.fixtures["devis-entete-scan.pdf"]
        _, ev, issues = self.extract(fixture.name)
        self.assertEqual(issues, [])
        self.assert_fields(fixture, ev)
        self.assertEqual(self.pages(ev), [(1, "ocr")])
        page = ev["ev-estimate-status"].attributes["pages"][0]
        self.assertLess(page["text_chars"], 20)
        self.assertGreaterEqual(page["image_coverage"], 0.5)

    def test_text_page_with_small_logo_stays_text(self) -> None:
        fixture = self.fixtures["devis-logo.pdf"]
        _, ev, issues = self.extract(fixture.name)
        self.assertEqual(issues, [])
        self.assert_fields(fixture, ev)
        self.assertEqual(self.pages(ev), [(1, "pdf_text")])
        self.assertGreater(ev["ev-estimate-status"].attributes["pages"][0]["image_coverage"], 0)
        self.assertNotIn("ocr_confidence", ev["ev-estimate-amount"].attributes)

    def test_conflicting_amounts_across_pages_are_ambiguous(self) -> None:
        _, ev, issues = self.extract("devis-mixte-conflit.pdf")
        self.assertNotIn("ev-estimate-amount", ev)
        self.assertEqual(ev["ev-estimate-status"].attributes["status"], "unreadable")
        self.assertTrue(any("ambiguous" in i.message for i in issues))

    def test_every_fixture_matches_its_expectation(self) -> None:
        for fixture in self.fixtures.values():
            with self.subTest(fixture=fixture.name):
                _, ev, _ = self.extract(fixture.name)
                status = ev["ev-estimate-status"].attributes
                self.assertEqual((status["status"], status["reader"]), (fixture.status, fixture.reader))
                for suffix, attr in FIELDS.items():
                    if attr in fixture.expected:
                        self.assertEqual(ev[f"ev-estimate-{suffix}"].attributes[attr], fixture.expected[attr])


class MixedPdfWithoutOcrTests(_FixtureDir):
    def test_ocr_disabled_keeps_text_pages(self) -> None:
        ocr.set_backend(None)
        _, ev, issues = self.extract("devis-mixte-annexe.pdf")
        self.assertEqual(ev["ev-estimate-amount"].attributes["amount_eur"], 1240)   # page 1, text layer
        self.assertEqual(ev["ev-estimate-reference"].attributes["reader"], "pdf_text")
        self.assertNotIn("ev-estimate-date", ev)                                    # page 2 was a scan
        status = ev["ev-estimate-status"].attributes
        self.assertEqual(status["status"], "partial")
        self.assertIn("date", status["missing_fields"])
        self.assertEqual([(p["page"], p["reader"]) for p in status["pages"]], [(1, "pdf_text"), (2, "skipped")])
        self.assertTrue(any(i.code == "extraction_failed" and "ocr_unavailable" in i.message for i in issues))

    def test_ocr_disabled_skipped_page_prevents_extracted(self) -> None:
        ocr.set_backend(None)
        _, ev, _ = self.extract("devis-mixte-conflit.pdf")  # all fields on page 1, page 2 unread
        status = ev["ev-estimate-status"].attributes
        self.assertEqual(ev["ev-estimate-amount"].attributes["amount_eur"], 1850)
        self.assertEqual(status["status"], "partial")  # an unread page could hold a conflicting value

    def test_page_decision_rule(self) -> None:
        from vericlaim.evidence.estimate_agent import page_needs_ocr

        self.assertTrue(page_needs_ocr("", 1.0))                       # scan, no text layer
        self.assertFalse(page_needs_ocr("", 0.0))                      # empty page, nothing to read
        self.assertTrue(page_needs_ocr("Copie scannee", 0.98))          # tiny header over a scan
        self.assertFalse(page_needs_ocr("Montant total TTC: 10 EUR", 0.05))  # logo on a text page
        self.assertTrue(page_needs_ocr("Garage Martin, 12 rue des Lilas, Lyon", 0.9))  # letterhead, no label
        self.assertFalse(page_needs_ocr("Reference: D-1\nMontant total TTC: 10 EUR", 0.9))  # text over background


class FakeBackend:
    name = "fake-ocr"

    def __init__(self, lines: list[tuple[str, float]]) -> None:
        self.lines = lines

    def recognize(self, image):
        return [([[10, 40 * i], [400, 40 * i], [400, 40 * i + 30], [10, 40 * i + 30]], text, conf)
                for i, (text, conf) in enumerate(self.lines, start=1)]


class OcrFallbackTests(_FixtureDir):
    def test_ocr_unavailable_is_explicit(self) -> None:
        ocr.set_backend(None)
        _, ev, issues = self.extract("devis-scan.png")
        self.assertEqual(ev["ev-estimate-status"].attributes["status"], "unreadable")
        self.assertEqual(issues[0].code, "extraction_failed")
        self.assertIn("ocr_unavailable", issues[0].message)

    def test_low_ocr_confidence_gives_partial_and_low_quality(self) -> None:
        ocr.set_backend(FakeBackend([("Reference: DEV-X", 0.95), ("Zone: capot", 0.97),
                                     ("Montant total TTC: 1850 EUR", 0.55), ("Date du devis: 2026-11-18", 0.96)]))
        _, ev, issues = self.extract("devis-scan.png")
        amount = ev["ev-estimate-amount"]
        self.assertEqual(amount.attributes["amount_eur"], 1850)       # kept, but flagged
        self.assertAlmostEqual(amount.confidence, round(0.9 * 0.55, 3))
        status = ev["ev-estimate-status"].attributes
        self.assertEqual(status["status"], "partial")
        self.assertEqual(status["low_confidence_fields"], ["amount"])
        self.assertEqual([i.code for i in issues], ["low_quality"])

    def test_ocr_spacing_is_tolerated(self) -> None:
        ocr.set_backend(FakeBackend([("Reference:DEV-Y", 0.99), ("Zone : aile avant gauche etportiere", 0.99),
                                     ("Montant totalTTC: 1.850,00 EUR", 0.99), ("Datedu devis:18/11/2026", 0.99)]))
        _, ev, issues = self.extract("devis-scan.png")
        self.assertEqual(issues, [])
        self.assertEqual(ev["ev-estimate-reference"].attributes["reference"], "DEV-Y")
        self.assertEqual(ev["ev-estimate-amount"].attributes["amount_eur"], 1850)
        self.assertEqual(ev["ev-estimate-date"].attributes["estimate_date"], "2026-11-18")
        zone = ev["ev-estimate-zone"].attributes
        self.assertEqual(zone["zone"], "aile avant gauche et portiere")
        self.assertEqual(zone["ocr_raw"], "aile avant gauche etportiere")

    def test_engine_crash_is_extraction_failed(self) -> None:
        class Broken:
            name = "broken"

            def recognize(self, image):
                raise RuntimeError("model error")

        ocr.set_backend(Broken())
        _, ev, issues = self.extract("devis-scan.jpg")
        self.assertEqual(ev["ev-estimate-status"].attributes["status"], "unreadable")
        self.assertIn("OCR failed", issues[0].message)

    def test_resegment_zone(self) -> None:
        self.assertEqual(resegment_zone("pare-chocavant"), "pare-choc avant")
        self.assertEqual(resegment_zone("capot"), "capot")
        self.assertEqual(resegment_zone("Xyzavant"), "Xyzavant")  # unknown words are left alone


class ScanClassificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "data"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def kind(self, name: str, data: bytes) -> str:
        (self.root / name).write_bytes(data)
        return inspect_attachment(name, self.root, self.root).kind

    def test_page_like_png_is_an_estimate_even_without_name_hint(self) -> None:
        page = render_scan(estimate_lines("R-1", "capot", "100 EUR", "2026-11-18"), 7, 0.0, noise=3.0)
        self.assertEqual(self.kind("piece-jointe-1.png", encode(page, ".png")), "estimate")

    def test_colour_photo_png_stays_an_image(self) -> None:
        rng = np.random.default_rng(3)
        photo = rng.integers(0, 255, (300, 400, 3), dtype=np.uint8)
        photo[:, :, 2] = 200  # strong colour
        self.assertEqual(self.kind("photo.png", encode(photo, ".png")), "image")

    def test_text_with_png_extension_is_still_rejected(self) -> None:
        with self.assertRaises(EvidenceError):
            self.kind("devis.png", b"Montant total TTC: 10 EUR\n")


class PipelineTests(DataCopyTestCase):
    def test_scanned_png_estimate_through_validation_and_store(self) -> None:
        fixture = next(f for f in fixtures() if f.name == "devis-scan.png")
        (self.data_copy / "sample-claim" / fixture.name).write_bytes(fixture.data)
        claims = self.claims_with(attachments=["../sample-claim/damage-left-side.svg", f"../sample-claim/{fixture.name}"])
        report, package = validate_claim("CLM-SYN-001", claims, self.copy_policies, self.data_copy)
        self.assertEqual(report.status, "valid")
        self.assertEqual(report.checks["documents"], {"repair_estimate": 1, "image": 1})
        self.assertFalse(any(w.code == "missing_document" for w in report.warnings))
        if not ocr_available():
            self.skipTest("no OCR engine installed")
        store = build_evidence_store("CLM-SYN-001", claims, self.copy_policies, self.copy_contract,
                                     SCHEMA, self.data_copy)
        ev = {e["evidence_id"]: e for e in store["evidences"]}
        self.assertEqual(ev["ev-estimate-amount"]["attributes"]["amount_eur"], 3120)
        self.assertEqual(ev["ev-estimate-amount"]["attributes"]["reader"], "ocr")
        self.assertIn("ev-image-damage-left-side", ev)


if __name__ == "__main__":
    unittest.main()
