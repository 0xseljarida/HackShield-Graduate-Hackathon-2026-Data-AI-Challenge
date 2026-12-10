"""Where the interface reads claims and keeps its own state (local files only).

- Claims come from the project's data folders (official cases, regression splits)
  or from the inbox, where the "Nouveau dossier" form writes the new claims.
- Processed cases, the audit log and the regression results are JSON files under
  `results/ui/` (gitignored). There is no database and no external service.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]

# Files the form accepts, by role. The pipeline checks the real content again.
PHOTO_TYPES = ("jpg", "jpeg", "png", "svg")
ESTIMATE_TYPES = ("txt", "pdf", "jpg", "jpeg", "png")
INCIDENT_TYPES = {
    "collision": "Collision",
    "mechanical_failure": "Panne mécanique",
    "theft": "Vol",
    "glass": "Bris de glace",
}


@dataclass(frozen=True)
class Dataset:
    key: str
    label: str
    folder: Path
    history: tuple[Path, ...] = ()
    policies: Path | None = None
    reference_date: dt.date | None = dt.date(2026, 12, 9)
    expected: bool = True

    @property
    def claims_path(self) -> Path:
        return self.folder / "claims.json"

    @property
    def policies_path(self) -> Path:
        return self.policies or self.folder / "policies.json"


class Workspace:
    """Paths of one interface instance. Tests pass temporary folders."""

    def __init__(self, root: Path = ROOT, data_root: Path | None = None, state_dir: Path | None = None) -> None:
        self.root = root
        self.data_root = data_root or root / "data"
        self.state_dir = state_dir or root / "results" / "ui"
        self.official = self.data_root / "synthetic-dataset"
        self.contract = self.official / "contracts" / "auto-policy-synthetic.md"
        self.schema = root / "contracts" / "evidence-store.schema.json"
        self.inbox = self.data_root / "ui-inbox"

    # Datasets -----------------------------------------------------------------

    def datasets(self) -> dict[str, Dataset]:
        """Claims the interface may process. The frozen final split is not one of them:
        it was run once for the report and must not be run again from the interface."""
        official_claims = self.official / "claims.json"
        sets = {
            "officiel": Dataset("officiel", "Dossiers officiels (CLM-SYN)", self.official),
            "validation": Dataset("validation", "Régression : validation (CLM-VAL)",
                                  self.data_root / "test-sets" / "validation"),
            "test": Dataset("test", "Régression : test (CLM-TST)", self.data_root / "test-sets" / "test"),
            "perturb": Dataset("perturb", "Robustesse : perturbations (CLM-PRT)",
                               self.data_root / "test-sets" / "perturb", history=(official_claims,)),
            "nouveaux": Dataset("nouveaux", "Nouveaux dossiers (saisis ici)", self.inbox,
                                history=(official_claims,), policies=self.official / "policies.json",
                                reference_date=None, expected=False),
        }
        return {key: ds for key, ds in sets.items() if ds.claims_path.is_file() or key == "nouveaux"}

    def claim_ids(self, dataset: Dataset) -> list[str]:
        if not dataset.claims_path.is_file():
            return []
        raw = json.loads(dataset.claims_path.read_text(encoding="utf-8"))
        return [str(c.get("claim_id")) for c in raw if isinstance(c, dict)]

    def policies(self) -> list[dict[str, Any]]:
        return json.loads((self.official / "policies.json").read_text(encoding="utf-8"))

    def expected(self, dataset: Dataset) -> dict[str, dict[str, Any]]:
        path = dataset.folder / "expected-results.json"
        if not dataset.expected or not path.is_file():
            return {}
        return {label["claim_id"]: label for label in json.loads(path.read_text(encoding="utf-8"))}

    # New claims (inbox) -------------------------------------------------------

    def next_claim_id(self) -> str:
        ids = self.claim_ids(self.datasets()["nouveaux"])
        numbers = [int(m.group(1)) for i in ids if (m := re.fullmatch(r"CLM-UI-(\d+)", i))]
        return f"CLM-UI-{max(numbers, default=0) + 1:04d}"

    def submit_claim(self, form: dict[str, Any], files: list[tuple[str, bytes]]) -> str:
        """Write a new claim and its attachments to the inbox and return its ID.

        `form`: policy_id, incident_date (date), incident_type, description, amount_eur,
        reported_by. `files`: (original file name, content). Nothing is validated here:
        the pipeline validates the claim like any other and reports what is wrong.
        """
        self.inbox.mkdir(parents=True, exist_ok=True)
        claim_id = self.next_claim_id()
        folder = self.inbox / "attachments" / claim_id
        folder.mkdir(parents=True, exist_ok=True)
        refs = []
        for index, (name, data) in enumerate(files, start=1):
            safe = safe_file_name(name, index)
            (folder / safe).write_bytes(data)
            refs.append(f"attachments/{claim_id}/{safe}")
        claim = {
            "claim_id": claim_id,
            "policy_id": form["policy_id"],
            "incident": {
                "date": form["incident_date"].isoformat() if isinstance(form["incident_date"], dt.date)
                else str(form["incident_date"]),
                "type": form["incident_type"],
                "description": form["description"],
            },
            "estimated_amount_eur": form["amount_eur"],
            "attachments": refs,
            "reported_by": form.get("reported_by") or "policyholder",
        }
        claims_path = self.inbox / "claims.json"
        claims = json.loads(claims_path.read_text(encoding="utf-8")) if claims_path.is_file() else []
        claims.append(claim)
        claims_path.write_text(json.dumps(claims, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return claim_id

    # Processed cases ----------------------------------------------------------

    @property
    def cases_dir(self) -> Path:
        return self.state_dir / "cases"

    def save_case(self, outcome: dict[str, Any]) -> None:
        self.cases_dir.mkdir(parents=True, exist_ok=True)
        path = self.cases_dir / f"{outcome['key']}.json"
        path.write_text(json.dumps(outcome, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")

    def load_case(self, key: str) -> dict[str, Any] | None:
        path = self.cases_dir / f"{key}.json"
        if not re.fullmatch(r"[a-z]+__[A-Z0-9-]+", key) or not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def cases(self) -> list[dict[str, Any]]:
        """Every processed case, most recent first."""
        if not self.cases_dir.is_dir():
            return []
        cases = [json.loads(p.read_text(encoding="utf-8")) for p in self.cases_dir.glob("*.json")]
        return sorted(cases, key=lambda c: c.get("processed_at", ""), reverse=True)


def case_key(dataset_key: str, claim_id: str) -> str:
    return f"{dataset_key}__{claim_id}"


def safe_file_name(name: str, index: int) -> str:
    """A plain file name: letters, digits and dashes, original extension kept (lowercase)."""
    path = Path(name)
    stem = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")[:40] or "piece"
    suffix = re.sub(r"[^a-z0-9]", "", path.suffix.lower())[:5]
    return f"{index:02d}-{stem}" + (f".{suffix}" if suffix else "")
