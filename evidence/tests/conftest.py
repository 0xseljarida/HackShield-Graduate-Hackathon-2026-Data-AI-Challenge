from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPO_ROOT / "data"
CLAIMS = DATA_ROOT / "synthetic-dataset" / "claims.json"
POLICIES = DATA_ROOT / "synthetic-dataset" / "policies.json"
CONTRACT = DATA_ROOT / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"


@pytest.fixture
def data_copy(tmp_path: Path) -> Path:
    """A private copy of the data folder that a test may modify."""
    root = tmp_path / "data"
    shutil.copytree(DATA_ROOT / "synthetic-dataset", root / "synthetic-dataset")
    shutil.copytree(DATA_ROOT / "sample-claim", root / "sample-claim")
    return root


def write_claims(root: Path, claims: list[dict]) -> Path:
    path = root / "synthetic-dataset" / "claims.json"
    path.write_text(json.dumps(claims), encoding="utf-8")
    return path


def official_claims() -> list[dict]:
    return json.loads(CLAIMS.read_text(encoding="utf-8"))
