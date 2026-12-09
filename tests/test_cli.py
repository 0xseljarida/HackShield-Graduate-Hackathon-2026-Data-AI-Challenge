"""Smoke test for the command-line entry point."""

from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase

from vericlaim.cli import main


class CliTests(TestCase):
    def test_no_arguments_shows_usage(self) -> None:
        output = StringIO()

        with redirect_stdout(output):
            main([])

        self.assertIn("usage: vericlaim", output.getvalue())
