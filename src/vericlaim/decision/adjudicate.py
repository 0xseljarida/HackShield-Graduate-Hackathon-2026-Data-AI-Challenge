"""Route claims using the facts and clauses in the EvidenceStore."""

from typing import Any

from .collision import covered_collision
from .fraud import FraudSignal
from .handoff import CompletedEvidence, complete_evidence_store


_NON_BREAKDOWN_COVERAGES = ("collision_damage", "third_party_liability", "theft", "glass")


def decide_claim(handoff: dict[str, Any]) -> dict[str, Any] | None:
    """Complete an evidence handoff and return a decision with valid citations."""
    completed = complete_evidence_store(handoff)
    if completed is None:
        return None

    decision = _adjudicate(completed)
    if decision is None:
        return None
    by_id = completed.by_id
    if not decision["citations"] or any(evidence_id not in by_id for evidence_id in decision["citations"]):
        return None
    cited_items = [by_id[evidence_id] for evidence_id in decision["citations"]]
    cited_clauses = set()
    for item in cited_items:
        clause_id = item.get("attributes", {}).get("clause_id")
        if item["source_type"] == "contract" and isinstance(clause_id, str):
            cited_clauses.add(clause_id)
    if cited_clauses != set(decision["clause_ids"]):
        return None

    decision["confidence"] = min(item["confidence"] for item in cited_items)
    decision["needs_human_review"] = decision["route"] != "automatic"
    return decision


def _adjudicate(completed: CompletedEvidence) -> dict[str, Any] | None:
    store = completed.store
    by_id = completed.by_id
    incident = by_id.get("ev-form-incident-type", {}).get("attributes", {})
    if incident.get("incident_type") == "mechanical_failure":
        return _mechanical_exclusion(store["claim_id"], by_id)

    if completed.estimate_review_reason is None:
        if completed.conflicts:
            return _fraud_review(store, by_id, completed.conflicts)
        covered = covered_collision(store)
        if covered is not None:
            fraud = store["fraud"]
            covered.update(
                fraud_risk="low",
                fraud_score=fraud["score"],
                fraud_signals=list(fraud["signals"]),
                explanation="The active policy covers the collision. The repair estimate is reduced by the deductible.",
            )
        return covered

    clause = by_id.get("ev-clause-c-03", {}).get("attributes", {})
    if clause.get("clause_id") != "C-03":
        return None
    if completed.estimate_status == "missing" and "ev-estimate-amount" in by_id:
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
        "explanation": f"{completed.estimate_review_reason} Clause C-03 requires human review.",
    }


def _mechanical_exclusion(claim_id: str, by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    claim_policy = by_id.get("ev-form-policy-id", {}).get("attributes", {}).get("policy_id")
    policy = by_id.get("ev-policy-coverage", {}).get("attributes", {})
    clause = by_id.get("ev-clause-c-02", {}).get("attributes", {})
    if not claim_policy or policy.get("policy_id") != claim_policy or clause.get("clause_id") != "C-02":
        return None

    coverages = policy.get("coverage")
    if not isinstance(coverages, list) or not coverages:
        return None
    # Apply the exclusion only when the policy has no breakdown or unfamiliar coverage.
    if any(coverage not in _NON_BREAKDOWN_COVERAGES for coverage in coverages):
        return None

    return {
        "claim_id": claim_id,
        "coverage_decision": "not_covered",
        "route": "automatic",
        "eligible_amount_eur": 0,
        "fraud_risk": "low",
        "fraud_score": 0.0,
        "fraud_signals": [],
        "citations": ["ev-form-incident-type", "ev-form-policy-id", "ev-policy-coverage", "ev-clause-c-02"],
        "clause_ids": ["C-02"],
        "explanation": "Clause C-02 excludes a mechanical failure without an insured collision. "
        "The policy provides no breakdown coverage.",
    }


def _fraud_review(
    store: dict[str, Any], by_id: dict[str, dict[str, Any]], signals: list[FraudSignal]
) -> dict[str, Any] | None:
    clause_ids = ["C-01", "C-04"]
    clause_evidence_ids = ["ev-clause-c-01", "ev-clause-c-04"]
    for evidence_id, clause_id in zip(clause_evidence_ids, clause_ids):
        clause = by_id.get(evidence_id, {}).get("attributes", {})
        if clause.get("clause_id") != clause_id:
            return None

    citations = ["ev-form-incident-type", *clause_evidence_ids]
    for signal in signals:
        citations.extend(signal.evidence_ids)

    fraud = store["fraud"]
    score = fraud["score"]
    return {
        "claim_id": store["claim_id"],
        "coverage_decision": "undetermined",
        "route": "fraud_review",
        "eligible_amount_eur": None,
        "fraud_risk": "high" if score == 1.0 else "medium",
        "fraud_score": score,
        "fraud_signals": list(fraud["signals"]),
        "citations": citations,
        "clause_ids": clause_ids,
        "explanation": "Material contradictions require fraud review under clause C-04.",
    }
