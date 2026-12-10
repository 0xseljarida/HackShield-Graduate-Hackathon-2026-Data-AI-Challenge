"""Shared entry point for analyzing a claim from the bundled dataset."""

from pathlib import Path

from .decision.adjudicate import decide_claim
from .evidence.store import build_evidence_store


def analyze_claim(claim_id: str, data_root: Path) -> tuple[dict, dict]:
    dataset = data_root / "synthetic-dataset"
    handoff = build_evidence_store(
        claim_id,
        dataset / "claims.json",
        dataset / "policies.json",
        dataset / "contracts" / "auto-policy-synthetic.md",
        Path("contracts/evidence-store.schema.json"),
        data_root,
    )
    decision = decide_claim(handoff)
    if decision is None:
        status = handoff.get("processing_status", "completed")
        decision = {
            "claim_id": claim_id,
            "processing_status": status if status != "completed" else "no_decision",
            "error_message": handoff.get("error_message", "No supported decision with valid citations."),
        }
    return handoff, decision
