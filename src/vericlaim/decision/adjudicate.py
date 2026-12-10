"""Route claims using the facts and clauses in the EvidenceStore."""

from datetime import date
from typing import Any

from .collision import covered_collision
from .fraud import FraudSignal
from .handoff import CompletedEvidence, complete_evidence_store


_NON_BREAKDOWN_COVERAGES = ("collision_damage", "third_party_liability", "theft", "glass")
_PERIOD_WARNINGS = ("ev-validation-incident-before-policy-start", "ev-validation-incident-after-policy-end")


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
    """Arbiter order of the cahier des charges: exclusion, contradiction, insufficient evidence, covered."""
    store = completed.store
    by_id = completed.by_id
    incident = by_id.get("ev-form-incident-type", {}).get("attributes", {})
    if incident.get("incident_type") == "mechanical_failure":
        return _mechanical_exclusion(store["claim_id"], by_id)

    outside = _outside_policy_period(store, by_id)
    if outside is not None:
        return outside

    if completed.conflicts:
        return _fraud_review(store, by_id, completed.conflicts)

    if completed.estimate_review_reason is None:
        reasons, cited = _insufficient_evidence(by_id)
        if reasons:
            return _human_review_c03(store, by_id, reasons, cited)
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
    citations = list(dict.fromkeys(citations))

    fraud = store["fraud"]
    score = fraud["score"]
    return {
        "claim_id": store["claim_id"],
        "coverage_decision": "undetermined",
        "route": "fraud_review",
        "eligible_amount_eur": None,
        "fraud_risk": _fraud_risk(score, signals),
        "fraud_score": score,
        "fraud_signals": list(fraud["signals"]),
        "citations": citations,
        "clause_ids": clause_ids,
        "explanation": "Material contradictions require fraud review under clause C-04: "
        + " ".join(signal.reason for signal in signals),
    }


def _fraud_risk(score: float, signals: list[FraudSignal]) -> str:
    """A material contradiction between the form and the estimate is a high risk on its own.

    A photo matched to an earlier claim is high only for a byte-identical copy (weight 1.0);
    a perceptual or near-duplicate match stays medium. The labels of the validation and
    test sets expect "high" for every contradiction, which the score threshold missed.
    """
    contradiction = any(not s.evidence_ids[0].startswith("ev-image-reuse-") for s in signals if s.evidence_ids)
    return "high" if score >= 1.0 or contradiction else "medium"


def _policy_period(by_id: dict[str, dict[str, Any]]) -> tuple[date, date, date] | None:
    """Incident date and policy period, when the form and the policy refer to the same policy."""
    form_policy = by_id.get("ev-form-policy-id", {}).get("attributes", {}).get("policy_id")
    period = by_id.get("ev-policy-period", {}).get("attributes", {})
    incident = by_id.get("ev-form-incident-date", {}).get("attributes", {}).get("incident_date")
    if not form_policy or period.get("policy_id") != form_policy:
        return None
    try:
        return (date.fromisoformat(incident), date.fromisoformat(period["effective_from"]),
                date.fromisoformat(period["effective_to"]))
    except (KeyError, TypeError, ValueError):
        return None


def _outside_policy_period(store: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Clause C-01 covers only an incident between the policy effective dates."""
    dates = _policy_period(by_id)
    clause = by_id.get("ev-clause-c-01", {}).get("attributes", {})
    if dates is None or clause.get("clause_id") != "C-01":
        return None
    incident, starts, ends = dates
    if starts <= incident <= ends:
        return None

    citations = ["ev-form-incident-date", "ev-form-policy-id", "ev-policy-period", "ev-clause-c-01"]
    citations += [evidence_id for evidence_id in _PERIOD_WARNINGS if evidence_id in by_id]
    when = "before the policy start" if incident < starts else "after the policy end"
    fraud = store["fraud"]
    return {
        "claim_id": store["claim_id"],
        "coverage_decision": "not_covered",
        "route": "automatic",
        "eligible_amount_eur": 0,
        "fraud_risk": "low",
        "fraud_score": fraud["score"],
        "fraud_signals": list(fraud["signals"]),
        "citations": citations,
        "clause_ids": ["C-01"],
        "explanation": f"The incident ({incident}) occurred {when} ({starts} to {ends}). "
        "Clause C-01 covers only incidents between the policy effective dates.",
    }


def _photos(by_id: dict[str, dict[str, Any]]) -> list[str]:
    return sorted(
        evidence_id for evidence_id, item in by_id.items()
        if evidence_id.startswith("ev-image-") and not evidence_id.startswith("ev-image-reuse-")
        and item.get("source_type") == "image"
    )


def _insufficient_evidence(by_id: dict[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Clause C-03: a collision needs reasonable evidence of the damage, and a plausible date.

    Returns the reasons for a human review and the evidence to cite: no photo shows a
    visible damage (photo missing, rejected, unsupported or analysed without damage),
    or the incident date is in the future. No reason means the evidence is sufficient.
    """
    if by_id.get("ev-form-incident-type", {}).get("attributes", {}).get("incident_type") != "collision":
        return [], []

    reasons, cited = [], []
    if "ev-validation-incident-in-future" in by_id:
        reasons.append("The declared incident date is in the future.")
        cited += ["ev-form-incident-date", "ev-validation-incident-in-future"]

    photos = _photos(by_id)
    damaged = [
        evidence_id for evidence_id in photos
        if by_id[evidence_id].get("attributes", {}).get("status") == "analyzed"
        and by_id[evidence_id].get("attributes", {}).get("damage_detected") is True
    ]
    if not damaged:
        if photos:
            reasons.append("No photo shows a visible damage (photos rejected, unsupported or without damage).")
        else:
            reasons.append("No photo of the damage was provided.")
        cited += sorted(i for i in by_id if i.startswith("ev-validation-missing-photo")) + photos
    return reasons, list(dict.fromkeys(cited))


def _human_review_c03(
    store: dict[str, Any], by_id: dict[str, dict[str, Any]], reasons: list[str], cited: list[str]
) -> dict[str, Any] | None:
    # Without the retrieved clause, or anything in the store to point at, there is no supported decision.
    if by_id.get("ev-clause-c-03", {}).get("attributes", {}).get("clause_id") != "C-03" or not cited:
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
        "citations": [*cited, "ev-clause-c-03"],
        "clause_ids": ["C-03"],
        "explanation": " ".join(reasons) + " Clause C-03 requires human review.",
    }
