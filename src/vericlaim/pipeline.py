"""Shared entry point for analyzing a claim from the bundled dataset."""

from pathlib import Path

from .decision.adjudicate import decide_claim
from .evidence.store import build_evidence_store


def analyze_claim(claim_id: str, data_root: Path) -> tuple[dict, dict]:
    dataset = data_root / "synthetic-dataset"
    return analyze_dataset(claim_id, dataset, dataset / "contracts" / "auto-policy-synthetic.md", data_root)


def analyze_dataset(claim_id: str, dataset: Path, contract: Path, data_root: Path, history=()) -> tuple[dict, dict]:
    handoff = build_evidence_store(
        claim_id,
        dataset / "claims.json",
        dataset / "policies.json",
        contract,
        Path("contracts/evidence-store.schema.json"),
        data_root,
        history=history,
    )
    decision = decide_claim(handoff)
    if decision is None:
        status = handoff.get("processing_status", "completed")
        decision = {
            "claim_id": claim_id,
            "processing_status": status if status != "completed" else "no_decision",
            "error_message": handoff.get("error_message", "No supported decision with valid citations."),
            # No automatic decision: the claim stays observable and goes to a claims handler.
            "needs_human_review": True,
        }
    return handoff, decision
