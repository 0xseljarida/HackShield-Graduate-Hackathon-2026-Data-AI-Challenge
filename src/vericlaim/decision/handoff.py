"""Complete and validate the evidence supplied by the extraction module."""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from .fraud import FraudSignal, collision_conflicts, image_reuse_signals


_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "contracts" / "evidence-store.schema.json"
_ESTIMATE_REVIEW_REASONS = {
    "missing": "The repair estimate is missing.",
    "partial": "The repair estimate is incomplete.",
    "unreadable": "The repair estimate is unreadable.",
}


@dataclass(frozen=True)
class CompletedEvidence:
    store: dict[str, Any]
    by_id: dict[str, dict[str, Any]]
    conflicts: list[FraudSignal]
    estimate_status: str | None
    estimate_review_reason: str | None


@lru_cache(maxsize=1)
def _schema_validator() -> Draft202012Validator:
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def complete_evidence_store(handoff: dict[str, Any]) -> CompletedEvidence | None:
    """Build a validated store without mutating the supplied JSON data."""
    if not isinstance(handoff, dict) or handoff.get("processing_status", "completed") != "completed":
        return None

    store = dict(handoff)
    store.setdefault("fraud", {"score": 0.0, "signals": []})
    store.setdefault("consistency", {"status": "consistent", "issues": []})
    validator = _schema_validator()
    if not validator.is_valid(store):
        return None

    items = store["evidences"]
    by_id = {item["evidence_id"]: item for item in items}
    if len(by_id) != len(items):
        return None

    status = by_id.get("ev-estimate-status", {}).get("attributes", {}).get("status")
    estimate_status = status if isinstance(status, str) else None
    review_reason = _ESTIMATE_REVIEW_REASONS.get(estimate_status) if estimate_status else None
    # An unusable estimate needs review. Its values cannot establish a contradiction.
    # A reused photo does not depend on the estimate, so it is checked in every case.
    conflicts = ([] if review_reason else collision_conflicts(by_id)) + image_reuse_signals(by_id)
    reasons = [signal.reason for signal in conflicts]

    prior_fraud = store["fraud"]
    score = max(prior_fraud["score"], min(1.0, sum(signal.weight for signal in conflicts)))
    store["fraud"] = {
        **prior_fraud,
        "score": score,
        "signals": list(dict.fromkeys([*prior_fraud["signals"], *reasons])),
    }

    prior_consistency = store["consistency"]
    consistency_status = prior_consistency["status"]
    if conflicts:
        consistency_status = "inconsistent"
    elif review_reason and consistency_status == "consistent":
        consistency_status = "ambiguous"
    issues = reasons + ([review_reason] if review_reason else [])
    store["consistency"] = {
        **prior_consistency,
        "status": consistency_status,
        "issues": list(dict.fromkeys([*prior_consistency["issues"], *issues])),
    }
    if not validator.is_valid(store):
        return None

    return CompletedEvidence(store, by_id, conflicts, estimate_status, review_reason)
