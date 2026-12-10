"""Evaluation screen data: the frozen final results and the regression sets.

The final split (`data/test-sets/final/`) was run once, after the code freeze, by
`scripts/evaluate_final.py`. The interface only reads `results/final-evaluation.json`
and never processes that split again.

The regression sets (official, validation, test, perturb) were examined while the
arbiter rules were written: they check that nothing broke, they do not measure
performance.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .pipeline import run_claim
from .views import DECISION_LABELS, ROUTE_LABELS, SEVERITY_LABELS, ms, percentile

CHECK_LABELS = {"coverage": "couverture", "fraud_risk": "niveau de risque", "eligible_amount_eur": "montant",
                "citations": "citations", "route": "route", "required_clauses": "clauses"}
from .workspace import Workspace

REGRESSION_SETS = ("officiel", "validation", "test", "perturb")


def load_final(ws: Workspace) -> dict[str, Any] | None:
    path = ws.root / "results" / "final-evaluation.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def final_case_rows(final: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for case in final.get("cases", []):
        decision = case.get("decision") or {}
        failed = [k for k, ok in case.get("checks", {}).items() if not ok]
        expected = case["expected"]
        rows.append({"Dossier": case["claim_id"],
                     "Route attendue": ROUTE_LABELS.get(expected.get("route"), expected.get("route")),
                     "Route obtenue": ROUTE_LABELS.get(decision.get("route"), decision.get("route")),
                     "Décision attendue": DECISION_LABELS.get(expected.get("coverage_decision")),
                     "Décision obtenue": DECISION_LABELS.get(decision.get("coverage_decision")),
                     "Risque attendu": SEVERITY_LABELS.get(expected.get("fraud_risk"), expected.get("fraud_risk")),
                     "Risque obtenu": SEVERITY_LABELS.get(decision.get("fraud_risk"), decision.get("fraud_risk")),
                     "Contrôles en échec": ", ".join(CHECK_LABELS.get(k, k) for k in failed) or "—",
                     "Latence": ms(case.get("latency_ms"))})
    return rows


def regression_path(ws: Workspace) -> Path:
    return ws.state_dir / "regression.json"


def run_regression(ws: Workspace, progress: Any = None) -> dict[str, Any]:
    """Run the regression sets through the pipeline and compare with their labels (nothing saved as cases)."""
    datasets = ws.datasets()
    total = sum(len(ws.claim_ids(datasets[k])) for k in REGRESSION_SETS if k in datasets)
    done = 0
    result: dict[str, Any] = {"sets": {}, "errors": []}
    for key in REGRESSION_SETS:
        if key not in datasets:
            continue
        ds = datasets[key]
        labels = ws.expected(ds)
        rows, latencies = [], []
        for claim_id in ws.claim_ids(ds):
            case = run_claim(ws, ds, claim_id)
            done += 1
            if progress:
                progress(done / max(total, 1), f"{claim_id} ({done}/{total})")
            label = labels.get(claim_id, {})
            decision = case.get("decision") or {}
            ok = (decision.get("coverage_decision"), decision.get("route")) == (
                label.get("coverage_decision"), label.get("route"))
            latencies.append(case["total_ms"])
            rows.append({"claim_id": claim_id, "expected_route": label.get("route"),
                         "route": decision.get("route"), "expected_decision": label.get("coverage_decision"),
                         "decision": decision.get("coverage_decision"), "correct": ok,
                         "citations_valid": case["citation_check"]["valid"], "latency_ms": case["total_ms"]})
            if not ok:
                result["errors"].append({"set": key, **rows[-1]})
        n = len(rows)
        result["sets"][key] = {
            "label": ds.label, "claims": n, "correct": sum(r["correct"] for r in rows),
            "review_rate": sum(r["route"] != "automatic" for r in rows) / n if n else None,
            "citations_valid": sum(r["citations_valid"] for r in rows if r["route"]),
            "decisions": sum(r["route"] is not None for r in rows),
            "latency_mean_ms": round(sum(latencies) / n, 1) if n else None,
            "latency_p95_ms": percentile(latencies, 0.95), "rows": rows,
        }
    ws.state_dir.mkdir(parents=True, exist_ok=True)
    regression_path(ws).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def load_regression(ws: Workspace) -> dict[str, Any] | None:
    path = regression_path(ws)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
