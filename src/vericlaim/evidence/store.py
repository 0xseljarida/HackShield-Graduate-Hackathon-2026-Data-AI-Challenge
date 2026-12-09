"""EF-06: assemble and validate the evidence part of the EvidenceStore.

The evidence module fills `claim_id`, `domain` and `evidences`. The decision
module adds `fraud` and `consistency`, so validation here uses the official
schema with those two keys removed from `required` (everything else is the
official schema, loaded from contracts/evidence-store.schema.json).
"""

from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from . import EXTRACTOR_VERSION
from .clauses import extract_clauses
from .estimate_agent import extract_estimates
from .form_agent import extract_form, extract_policy
from .image_agent import extract_images
from .models import EvidenceError
from .reuse import reuse_evidences
from .validation import validate_claim
from .validation_evidence import validation_evidences

DECISION_OWNED_KEYS = ("fraud", "consistency")


def partial_schema(schema_path: Path) -> dict[str, Any]:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    partial = copy.deepcopy(schema)
    partial["required"] = [k for k in schema["required"] if k not in DECISION_OWNED_KEYS]
    return partial


def validate_store(store: dict[str, Any], schema_path: Path) -> list[str]:
    """Return a list of problems (empty when the store is valid)."""
    validator = Draft202012Validator(partial_schema(schema_path))
    problems = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in validator.iter_errors(store)]
    ids = [e.get("evidence_id") for e in store.get("evidences", [])]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        problems.append(f"duplicate evidence_id: {dupes}")
    return problems


def build_evidence_store(
    claim_id: str,
    claims_path: Path,
    policies_path: Path,
    contract_path: Path,
    schema_path: Path,
    data_root: Path,
    reference_date: dt.date | None = None,
    history: tuple[Path, ...] = (),
) -> dict[str, Any]:
    """Return the evidence store for one claim, or an error result without evidences.

    The `validation` key always holds the ValidationReport (errors, warnings, checks).
    `history`: claims.json files received before this one (reuse detection); the
    claims listed before `claim_id` in `claims_path` always count as earlier.
    """
    report, package = validate_claim(claim_id, claims_path, policies_path, data_root, reference_date)
    validation = report.model_dump(mode="json")
    if package is None:
        first = report.errors[0]
        return {
            "claim_id": claim_id,
            "domain": "auto",
            "processing_status": report.status,
            "error_code": report.status,
            "error_message": first.message,
            "validation": validation,
            "extractor_version": EXTRACTOR_VERSION,
        }
    try:
        evidences = extract_form(package, data_root) + extract_policy(package, data_root)
        evidences += validation_evidences(report, package)
        estimate_evs, issues = extract_estimates(package, data_root)
        evidences += estimate_evs
        image_evs, image_issues = extract_images(package, data_root)
        evidences += image_evs
        issues += image_issues
        evidences += extract_clauses(package, contract_path, data_root)
        evidences += reuse_evidences(package, claims_path, data_root, history,
                                     taken={e.evidence_id for e in evidences})
    except EvidenceError as err:
        return {
            "claim_id": claim_id,
            "domain": "auto",
            "processing_status": err.code.value,
            "error_code": err.code.value,
            "error_message": err.message,
            "validation": validation,
            "extractor_version": EXTRACTOR_VERSION,
        }

    store: dict[str, Any] = {
        "claim_id": claim_id,
        "domain": "auto",
        "evidences": [e.model_dump(mode="json") for e in evidences],
        "processing_status": "completed",
        "issues": [i.model_dump(mode="json") for i in issues],
        "validation": validation,
        "documents": [d.model_dump(mode="json") for d in package.documents],
        "extractor_version": EXTRACTOR_VERSION,
    }
    problems = validate_store(store, schema_path)
    if problems:
        # A schema error here is a bug in the extractors, never a claim problem.
        raise RuntimeError(f"{claim_id}: evidence store does not match the schema: {problems}")
    return store
