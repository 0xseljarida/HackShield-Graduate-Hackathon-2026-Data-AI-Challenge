"""Coverage rule for a consistent collision with a repair estimate."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any


def covered_collision(store: dict[str, Any]) -> dict[str, Any] | None:
    """Return a covered decision from completed evidence, if this rule applies."""
    if store.get("processing_status", "completed") != "completed":
        return None
    if store["consistency"]["status"] != "consistent":
        return None

    items = store["evidences"]
    by_id = {item["evidence_id"]: item for item in items}
    if len(by_id) != len(items):
        return None

    clause_evidence_ids = ["ev-clause-c-01", "ev-clause-c-05"]
    citations = [
        "ev-form-incident-type",
        "ev-form-incident-date",
        "ev-form-policy-id",
        "ev-policy-period",
        "ev-policy-coverage",
        "ev-policy-deductible",
        "ev-estimate-amount",
        *clause_evidence_ids,
    ]
    if any(evidence_id not in by_id for evidence_id in citations):
        return None

    facts = {evidence_id: by_id[evidence_id].get("attributes", {}) for evidence_id in citations}
    period = facts["ev-policy-period"]
    coverage = facts["ev-policy-coverage"]
    policy_deductible = facts["ev-policy-deductible"]
    clause_ids = [facts[key].get("clause_id") for key in clause_evidence_ids]

    if facts["ev-form-incident-type"].get("incident_type") != "collision":
        return None
    coverages = coverage.get("coverage")
    if (
        not isinstance(coverages, list)
        or "collision_damage" not in coverages
        or clause_ids != ["C-01", "C-05"]
    ):
        return None

    policy_id = facts["ev-form-policy-id"].get("policy_id")
    if not policy_id or any(fact.get("policy_id") != policy_id for fact in (period, coverage, policy_deductible)):
        return None

    try:
        incident = date.fromisoformat(facts["ev-form-incident-date"]["incident_date"])
        starts = date.fromisoformat(period["effective_from"])
        ends = date.fromisoformat(period["effective_to"])
        estimate = Decimal(str(facts["ev-estimate-amount"]["amount_eur"]))
        deductible = Decimal(str(policy_deductible["deductible_eur"]))
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None

    if not starts <= incident <= ends:
        return None
    if not all(amount.is_finite() and amount >= 0 for amount in (estimate, deductible)):
        return None

    return {
        "claim_id": store["claim_id"],
        "coverage_decision": "covered",
        "route": "automatic",
        "eligible_amount_eur": float(max(Decimal(0), estimate - deductible)),
        "citations": citations,
        "clause_ids": clause_ids,
    }
