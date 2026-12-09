"""Run the frozen synthetic evaluation and save the per-claim decisions and metrics."""

import argparse
from collections import Counter
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import statistics
import subprocess
from time import perf_counter_ns

from vericlaim.decision.adjudicate import decide_claim
from vericlaim.evidence.intake import load_claim_ids
from vericlaim.evidence.store import build_evidence_store


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FINAL = DATA / "test-sets" / "final"
REFERENCE_DATE = date(2026, 12, 9)
MANIFEST_DIGEST = "6650623c191649c9ce64f7d47b51df112727cd5a4b847f283a1e2093aaa9f949"


def verify_manifest() -> None:
    manifest = (FINAL / "MANIFEST.sha256").read_bytes()
    if sha256(manifest).hexdigest() != MANIFEST_DIGEST:
        raise ValueError("The final dataset manifest differs from the frozen version.")
    for line in manifest.decode().splitlines():
        digest, name = line.split(maxsplit=1)
        if sha256((FINAL / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"The frozen file has changed: {name}")


def evaluate() -> dict:
    claims = FINAL / "claims.json"
    policies = FINAL / "policies.json"
    contract = DATA / "synthetic-dataset/contracts/auto-policy-synthetic.md"
    schema = ROOT / "contracts/evidence-store.schema.json"
    predictions = {}
    for claim_id in load_claim_ids(claims, DATA):
        start = perf_counter_ns()
        store = build_evidence_store(claim_id, claims, policies, contract, schema, DATA, REFERENCE_DATE)
        decision = decide_claim(store)
        predictions[claim_id] = (store, decision, (perf_counter_ns() - start) / 1_000_000)

    # Read the labels only once every prediction is available.
    labels = json.loads((FINAL / "expected-results.json").read_text(encoding="utf-8"))
    if len(labels) != len(predictions) or {label["claim_id"] for label in labels} != predictions.keys():
        raise ValueError("Claims and labels in the frozen dataset do not match.")

    cases = []
    totals = Counter()
    routes = Counter()
    confusion = {}
    for label in labels:
        claim_id = label["claim_id"]
        store, decision, latency = predictions[claim_id]
        output = decision or {}
        evidence = {item["evidence_id"]: item for item in store.get("evidences", [])}
        citations = output.get("citations", [])
        valid_ids = [evidence_id for evidence_id in citations if evidence_id in evidence]
        cited_clauses = {
            evidence[evidence_id].get("attributes", {}).get("clause_id")
            for evidence_id in valid_ids
            if evidence[evidence_id]["source_type"] == "contract"
        } - {None}
        valid_citations = bool(citations) and len(citations) == len(valid_ids)
        route = output.get("route")
        expected_route = label["route"]
        checks = {
            "coverage": output.get("coverage_decision") == label["coverage_decision"],
            "route": route == expected_route,
            "citations": valid_citations and cited_clauses == set(output.get("clause_ids", [])),
            "required_clauses": set(label["required_citations"]) <= cited_clauses,
        }
        for field in ("fraud_risk", "eligible_amount_eur"):
            if field in label:
                checks[field] = output.get(field) == label[field]
        totals.update(key for key, passed in checks.items() if passed)
        totals.update(["fully_correct"] if all(checks.values()) else [])
        totals["decisions_emitted"] += decision is not None
        totals["cited_evidence_ids"] += len(citations)
        totals["valid_evidence_ids"] += len(valid_ids)
        totals["fraud_true_positives"] += route == expected_route == "fraud_review"
        totals["fraud_false_positives"] += route == "fraud_review" and expected_route != "fraud_review"
        totals["fraud_false_negatives"] += route != "fraud_review" and expected_route == "fraud_review"
        routes[route or "no_decision"] += 1
        confusion.setdefault(expected_route or "no_decision", Counter())[route or "no_decision"] += 1
        cases.append({
            "claim_id": claim_id,
            "expected": {key: label[key] for key in ("coverage_decision", "route", "fraud_risk", "eligible_amount_eur", "required_citations") if key in label},
            "decision": decision,
            "processing_status": store.get("processing_status"),
            "checks": checks,
            "latency_ms": round(latency, 3),
        })

    count = len(cases)
    latencies = sorted(case["latency_ms"] for case in cases)
    tp = totals["fraud_true_positives"]
    fp = totals["fraud_false_positives"]
    fn = totals["fraud_false_negatives"]
    return {
        "evaluated_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "data/test-sets/final",
        "manifest_sha256": MANIFEST_DIGEST,
        "reference_date": REFERENCE_DATE.isoformat(),
        "environment": {"platform": platform.platform(), "python": platform.python_version()},
        "claim_count": count,
        "counts": dict(totals),
        "coverage_accuracy": totals["coverage"] / count,
        "route_accuracy": totals["route"] / count,
        "fully_correct_rate": totals["fully_correct"] / count,
        "review_rate": (routes["human_review"] + routes["fraud_review"]) / count,
        "route_counts": dict(routes),
        "route_confusion_expected_by_actual": confusion,
        "fraud_review": {
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        },
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 3),
            "p50": round(statistics.median(latencies), 3),
            "p95": latencies[math.ceil(0.95 * count) - 1],
        },
        "external_api_cost_eur": 0,
        "cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results/final-evaluation.json")
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"Output already exists: {args.out}. Use a separate path for a reproduction run.")
    verify_manifest()
    result = evaluate()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, ensure_ascii=False)
        file.write("\n")
    print(f"Fully correct: {result['counts'].get('fully_correct', 0)}/{result['claim_count']}")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
