"""Route claims using the facts and clauses in the EvidenceStore."""

from typing import Any

from .collision import covered_collision


def decide_claim(store: dict[str, Any]) -> dict[str, Any] | None:
    """Decide from a completed EvidenceStore when an implemented rule applies."""
    if store.get("processing_status", "completed") != "completed":
        return None

    items = store["evidences"]
    by_id = {item["evidence_id"]: item for item in items}
    if len(by_id) != len(items):
        return None

    estimate_status = by_id.get("ev-estimate-status", {}).get("attributes", {})
    if estimate_status.get("status") != "missing":
        return covered_collision(store)

    clause = by_id.get("ev-clause-c-03", {}).get("attributes", {})
    if clause.get("clause_id") != "C-03" or "ev-estimate-amount" in by_id:
        return None

    fraud = store["fraud"]
    return {
        "claim_id": store["claim_id"],
        "coverage_decision": "undetermined",
        "route": "human_review",
        "eligible_amount_eur": None,
        "fraud_risk": "unknown",
        "fraud_score": fraud["score"],
        "fraud_signals": list(fraud["signals"]),
        "citations": ["ev-estimate-status", "ev-clause-c-03"],
        "clause_ids": ["C-03"],
        "explanation": "The repair estimate is missing. Clause C-03 requires human review.",
    }
