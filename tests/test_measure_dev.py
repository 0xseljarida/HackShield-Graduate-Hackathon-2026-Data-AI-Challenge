"""The citation-support check of scripts/measure_dev.py catches a decision its citations do not support."""

import copy
import importlib.util
import unittest
from pathlib import Path

from tests.ui.helpers import case

SPEC = importlib.util.spec_from_file_location("measure_dev", Path(__file__).parents[1] / "scripts" / "measure_dev.py")
measure_dev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(measure_dev)


class CitationSupportTests(unittest.TestCase):
    def test_official_decisions_are_supported(self) -> None:
        for claim_id in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"):
            item = case(claim_id)
            with self.subTest(claim_id=claim_id):
                self.assertEqual(measure_dev.supported(item["decision"], item["store"]), (True, ""))

    def test_wrong_amount_is_not_supported(self) -> None:
        item = case("CLM-SYN-001")
        decision = dict(item["decision"], eligible_amount_eur=1850)
        self.assertFalse(measure_dev.supported(decision, item["store"])[0])

    def test_missing_deductible_citation_is_not_supported(self) -> None:
        item = case("CLM-SYN-001")
        decision = copy.deepcopy(item["decision"])
        decision["citations"].remove("ev-policy-deductible")
        self.assertFalse(measure_dev.supported(decision, item["store"])[0])

    def test_fraud_review_without_its_evidence_is_not_supported(self) -> None:
        item = case("CLM-SYN-003")
        decision = dict(item["decision"], citations=["ev-form-incident-type", "ev-clause-c-01", "ev-clause-c-04"])
        self.assertFalse(measure_dev.supported(decision, item["store"])[0])
