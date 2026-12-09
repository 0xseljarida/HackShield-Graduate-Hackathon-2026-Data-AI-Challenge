"""Shared paths and fixtures for the evidence tests (unittest)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPO_ROOT / "data"
CLAIMS = DATA_ROOT / "synthetic-dataset" / "claims.json"
POLICIES = DATA_ROOT / "synthetic-dataset" / "policies.json"
CONTRACT = DATA_ROOT / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
SCHEMA = REPO_ROOT / "contracts" / "evidence-store.schema.json"
SAMPLE = DATA_ROOT / "sample-claim"
ALL_CLAIMS = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


def official_claims() -> list[dict]:
    return json.loads(CLAIMS.read_text(encoding="utf-8"))


class DataCopyTestCase(unittest.TestCase):
    """Gives each test a private copy of the data folder in `self.data_copy`."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.data_copy = self.tmp_path / "data"
        shutil.copytree(DATA_ROOT / "synthetic-dataset", self.data_copy / "synthetic-dataset")
        shutil.copytree(DATA_ROOT / "sample-claim", self.data_copy / "sample-claim")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @property
    def copy_policies(self) -> Path:
        return self.data_copy / "synthetic-dataset" / "policies.json"

    @property
    def copy_contract(self) -> Path:
        return self.data_copy / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"

    def write_claims(self, claims: list[dict]) -> Path:
        path = self.data_copy / "synthetic-dataset" / "claims.json"
        path.write_text(json.dumps(claims), encoding="utf-8")
        return path

    def claims_with(self, **changes: object) -> Path:
        """Official claims with the first claim's top-level fields changed."""
        claims = official_claims()
        claims[0].update(changes)
        return self.write_claims(claims)
