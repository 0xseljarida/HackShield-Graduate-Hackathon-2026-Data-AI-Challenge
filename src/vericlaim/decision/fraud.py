"""Detect material contradictions in the evidence for a collision."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any


# The prototype flags a difference above 20% of the documented estimate.
AMOUNT_TOLERANCE = Decimal("0.20")


# Weight of a reused photo in the fraud score: a byte-identical copy is a strong signal,
# a perceptual or near-duplicate match a little less.
REUSE_WEIGHTS = {"exact": 1.0, "perceptual": 0.75, "near_duplicate": 0.75}


@dataclass(frozen=True)
class FraudSignal:
    reason: str
    evidence_ids: tuple[str, ...]
    weight: float = 0.5


def collision_conflicts(by_id: dict[str, dict[str, Any]]) -> list[FraudSignal]:
    facts = {evidence_id: item.get("attributes", {}) for evidence_id, item in by_id.items()}
    if facts.get("ev-form-incident-type", {}).get("incident_type") != "collision":
        return []

    signals = []
    incident = _read_date(facts.get("ev-form-incident-date", {}).get("incident_date"))
    estimate_date = _read_date(facts.get("ev-estimate-date", {}).get("estimate_date"))
    if incident is not None and estimate_date is not None and estimate_date < incident:
        signals.append(FraudSignal(
            f"The repair estimate ({estimate_date}) predates the declared incident ({incident}).",
            ("ev-estimate-date", "ev-form-incident-date"),
        ))

    declared = _read_amount(facts.get("ev-form-declared-amount", {}).get("amount_eur"))
    estimate = _read_amount(facts.get("ev-estimate-amount", {}).get("amount_eur"))
    if (
        declared is not None
        and estimate is not None
        and abs(declared - estimate) > estimate * AMOUNT_TOLERANCE
    ):
        signals.append(FraudSignal(
            f"The declared amount ({declared:,.2f} EUR) differs from the repair estimate ({estimate:,.2f} EUR).",
            ("ev-form-declared-amount", "ev-estimate-amount"),
        ))

    return signals


def image_reuse_signals(by_id: dict[str, dict[str, Any]]) -> list[FraudSignal]:
    """One signal per photo that matches a photo of an earlier claim (ev-image-reuse-*).

    A reused repair estimate (ev-estimate-reuse-*) alone is not a signal: the same
    garage template can legitimately appear in two claims.
    """
    signals = []
    for evidence_id, item in sorted(by_id.items()):
        if not evidence_id.startswith("ev-image-reuse-") or item.get("source_type") != "image":
            continue
        facts = item.get("attributes", {})
        match = facts.get("match_type")
        earlier = facts.get("earlier_claim_id")
        if match not in REUSE_WEIGHTS or not isinstance(earlier, str) or not earlier:
            continue
        signals.append(FraudSignal(
            f"A claim photo matches a photo of earlier claim {earlier} ({match} match).",
            (evidence_id,),
            REUSE_WEIGHTS[match],
        ))
    return signals


def _read_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _read_amount(value: object) -> Decimal | None:
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    if amount.is_finite() and amount > 0:
        return amount
    return None
