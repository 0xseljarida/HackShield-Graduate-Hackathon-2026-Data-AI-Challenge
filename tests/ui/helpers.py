"""Shared fixtures for the interface tests: processed official cases, a temporary workspace."""

import json
import shutil
import tempfile
from functools import lru_cache
from pathlib import Path

from vericlaim.ui.pipeline import run_claim
from vericlaim.ui.workspace import ROOT, Workspace



@lru_cache(maxsize=None)
def official_case(claim_id: str) -> str:
    """JSON of the processed official case (cached; callers json.loads it to get a fresh copy)."""
    ws = Workspace()
    return json.dumps(run_claim(ws, ws.datasets()["officiel"], claim_id))


def case(claim_id: str) -> dict:
    return json.loads(official_case(claim_id))


class TempWorkspace:
    """A data root with the official dataset and the sample claim, and an empty state folder."""

    def __enter__(self) -> Workspace:
        self._dir = tempfile.TemporaryDirectory()
        base = Path(self._dir.name)
        data = base / "data"
        for name in ("synthetic-dataset", "sample-claim"):
            shutil.copytree(ROOT / "data" / name, data / name)
        return Workspace(ROOT, data_root=data, state_dir=base / "state")

    def __exit__(self, *exc: object) -> None:
        self._dir.cleanup()
