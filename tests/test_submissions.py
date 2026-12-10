"""Local intake regressions using fresh claims outside the official dataset."""

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from vericlaim.declaration import import_declaration
from vericlaim.pipeline import analyze_dataset
from vericlaim.submissions import CONTRACT, submit, submitted_claims


class LocalIntakeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.fields = dict(incident_date="2026-11-17", incident_type="collision",
                           description="Impact sur le côté du véhicule.", amount="1850",
                           policy_id="POL-LOCAL", start="2026-01-01", end="2026-12-31",
                           deductible="300", coverage="collision_damage")

    def test_declaration_prefills_labeled_fields(self):
        original = "Date du sinistre: 17/11/2026\nMontant déclaré: 1 850 EUR\nPolicy ID: TEST"
        result = import_declaration(".txt", original.encode())
        self.assertEqual(result["fields"], dict(incident_date="2026-11-17", amount="1850", policy_id="TEST"))

    def test_missing_estimate_routes_new_claim_to_review(self):
        record = submit(self.fields, [("declaration", ".txt", b"Declaration")], self.root)
        folder = self.root / record["claim_id"]
        self.assertEqual(submitted_claims(self.root)[0]["files"], ["declaration-1.txt"])
        evidence, decision = analyze_dataset(record["claim_id"], folder, folder / CONTRACT.name, self.root)
        self.assertEqual(decision["route"], "human_review")
        self.assertEqual(decision["clause_ids"], ["C-03"])
        self.assertTrue(evidence["evidences"])

    def test_reject_invalid_policy_before_publishing_claim(self):
        self.fields["end"] = "2025-01-01"
        with self.assertRaises(ValueError):
            submit(self.fields, [], self.root)
        self.assertEqual(list(self.root.iterdir()), [])
