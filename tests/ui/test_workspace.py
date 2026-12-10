"""New claims typed in the form, case storage, the datasets the interface may process."""

import datetime as dt
import unittest

from vericlaim.ui.pipeline import run_claim
from vericlaim.ui.workspace import ROOT, Workspace, case_key, safe_file_name

from .helpers import TempWorkspace

FORM = {"policy_id": "POL-SYN-AUTO-001", "incident_date": dt.date(2026, 11, 20), "incident_type": "collision",
        "description": "Choc latéral en stationnement, portière avant gauche enfoncée.", "amount_eur": 1850}


class WorkspaceTests(unittest.TestCase):
    def test_final_split_is_never_offered(self) -> None:
        datasets = Workspace().datasets()
        self.assertIn("officiel", datasets)
        self.assertNotIn("final", datasets)
        self.assertTrue(all("final" not in str(ds.folder) for ds in datasets.values()))

    def test_safe_file_name(self) -> None:
        self.assertEqual(safe_file_name("../../Photo Aile Gauche.JPG", 1), "01-photo-aile-gauche.jpg")
        self.assertEqual(safe_file_name("devis", 2), "02-devis")
        self.assertEqual(safe_file_name("..", 3), "03-piece")

    def test_new_claim_is_processed_like_any_other(self) -> None:
        with TempWorkspace() as ws:
            # A drawing and an estimate the official claims never used (from the validation split).
            attachments = ROOT / "data" / "test-sets" / "validation" / "attachments"
            files = [("photo.svg", (attachments / "clm-val-001-photo.svg").read_bytes()),
                     ("devis.txt", (attachments / "clm-val-001-devis.txt").read_bytes())]
            form = dict(FORM, incident_date=dt.date(2026, 10, 27), amount_eur=2050)
            first = ws.submit_claim(form, files)
            self.assertEqual(first, "CLM-UI-0001")
            case = run_claim(ws, ws.datasets()["nouveaux"], first, reference_date=dt.date(2026, 12, 9))
            self.assertEqual((case["decision"]["coverage_decision"], case["decision"]["route"]),
                             ("covered", "automatic"))
            self.assertEqual(case["decision"]["eligible_amount_eur"], 1750)  # 2050 - 300 deductible

            # The same photo bytes as CLM-SYN-001: reuse against the official history.
            sample = ws.data_root / "sample-claim"
            photo = (sample / "damage-left-side.svg").read_bytes()
            estimate = (sample / "repair-estimate.txt").read_bytes()
            second = ws.submit_claim(FORM, [("photo.svg", photo), ("devis.txt", estimate)])
            self.assertEqual(second, "CLM-UI-0002")
            reused = run_claim(ws, ws.datasets()["nouveaux"], second, reference_date=dt.date(2026, 12, 9))
            self.assertEqual(reused["decision"]["route"], "fraud_review")
            self.assertIn("CLM-SYN-001", " ".join(c["reason"] for c in reused["conflicts"]))

    def test_claim_without_attachments_goes_to_human_review(self) -> None:
        with TempWorkspace() as ws:
            claim_id = ws.submit_claim(FORM, [])
            case = run_claim(ws, ws.datasets()["nouveaux"], claim_id, reference_date=dt.date(2026, 12, 9))
            self.assertEqual(case["decision"]["route"], "human_review")
            self.assertIn("C-03", case["decision"]["clause_ids"])

    def test_unreadable_upload_gives_no_decision_and_says_why(self) -> None:
        with TempWorkspace() as ws:
            claim_id = ws.submit_claim(FORM, [("photo.jpg", b"\x00\xffnot an image")])
            case = run_claim(ws, ws.datasets()["nouveaux"], claim_id, reference_date=dt.date(2026, 12, 9))
            self.assertIsNone(case["decision"])
            self.assertIn("unsupported file type", case["store"]["error_message"])

    def test_cases_are_saved_and_listed(self) -> None:
        with TempWorkspace() as ws:
            case = run_claim(ws, ws.datasets()["officiel"], "CLM-SYN-002")
            ws.save_case(case)
            self.assertEqual(ws.load_case(case_key("officiel", "CLM-SYN-002"))["claim_id"], "CLM-SYN-002")
            self.assertEqual([c["key"] for c in ws.cases()], ["officiel__CLM-SYN-002"])
            self.assertIsNone(ws.load_case("../../etc"))


if __name__ == "__main__":
    unittest.main()
