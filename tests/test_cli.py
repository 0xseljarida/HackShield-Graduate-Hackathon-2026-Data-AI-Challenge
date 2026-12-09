"""Smoke test for the command-line entry point."""

import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vericlaim.cli import main


class CliTests(TestCase):
    def test_no_arguments_shows_usage(self) -> None:
        output = StringIO()

        with redirect_stdout(output):
            main([])

        self.assertIn("usage: vericlaim", output.getvalue())

    def test_run_writes_evidence_and_decisions(self) -> None:
        with TemporaryDirectory() as output, redirect_stdout(StringIO()):
            status = main(["run", "--out", output])
            self.assertEqual(status, 0)
            results = Path(output)
            expected = json.loads(
                Path("data/synthetic-dataset/expected-results.json").read_text(encoding="utf-8")
            )
            for case in expected:
                claim_id = case["claim_id"]
                with self.subTest(claim_id=claim_id):
                    decision = json.loads(
                        (results / "decisions" / f"{claim_id}.json").read_text(encoding="utf-8")
                    )
                    handoff = json.loads(
                        (results / "evidence" / f"{claim_id}.json").read_text(encoding="utf-8")
                    )
                    self.assertEqual(decision["coverage_decision"], case["coverage_decision"])
                    self.assertEqual(decision["route"], case["route"])
                    self.assertEqual(decision["clause_ids"], case["required_citations"])
                    self.assertLessEqual(
                        set(decision["citations"]),
                        {item["evidence_id"] for item in handoff["evidences"]},
                    )
