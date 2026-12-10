"""Per-agent outcome rates and citation support on the development sets.

Runs the official, validation, TEST and perturbation sets through the staged
pipeline of the interface (the same agents and arbiter as `vericlaim run`).
The frozen final set is never read here: its results stay those of
results/final-evaluation.json.

For each agent: how often it finished cleanly, finished with a reservation
(a readable issue, for example a missing estimate), failed, or was skipped
because the claim was rejected earlier.

For each decision, "citation support" re-checks the conclusion from the cited
evidence alone, without the arbiter's code:
- covered: the cited period contains the cited incident date, the cited
  coverage includes collision damage, and eligible amount = cited estimate
  minus cited deductible; C-01 and C-05 are cited;
- not covered (C-02): the cited incident type is a mechanical failure and the
  cited coverage has no breakdown cover;
- not covered (C-01): the cited incident date is outside the cited period;
- fraud review (C-04): each signal can be recomputed from the cited evidence
  (estimate dated before the incident, amount gap above 20 %, or a cited
  ev-image-reuse-* match);
- human review (C-03): a cited evidence states the reason (missing or
  unreadable estimate, missing or undamaged photo, incident date in the future).

Usage: python scripts/measure_dev.py [--out results/dev-metrics.json]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vericlaim.ui.pipeline import STAGES, run_claim  # noqa: E402
from vericlaim.ui.workspace import Workspace  # noqa: E402

SETS = ("officiel", "validation", "test", "perturb")
REFERENCE_DATE = dt.date(2026, 12, 9)


def _attrs(by_id: dict[str, dict[str, Any]], evidence_id: str) -> dict[str, Any]:
    return by_id.get(evidence_id, {}).get("attributes", {})


def _date(value: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        return None


def supported(decision: dict[str, Any], store: dict[str, Any]) -> tuple[bool, str]:
    """Whether the cited evidence alone supports the conclusion, and why not."""
    cited = set(decision.get("citations", []))
    by_id = {e["evidence_id"]: e for e in store.get("evidences", []) if e["evidence_id"] in cited}
    if len(by_id) != len(cited):
        return False, "citation absente de l'EvidenceStore"
    clauses = {_attrs(by_id, i).get("clause_id") for i in by_id if i.startswith("ev-clause-")}
    route, coverage = decision.get("route"), decision.get("coverage_decision")
    incident = _date(_attrs(by_id, "ev-form-incident-date").get("incident_date"))
    period = _attrs(by_id, "ev-policy-period")
    start, end = _date(period.get("effective_from")), _date(period.get("effective_to"))

    if coverage == "covered":
        estimate = _attrs(by_id, "ev-estimate-amount").get("amount_eur")
        deductible = _attrs(by_id, "ev-policy-deductible").get("deductible_eur")
        cover = _attrs(by_id, "ev-policy-coverage").get("coverage", [])
        if not {"C-01", "C-05"} <= clauses:
            return False, "clauses C-01/C-05 non citées"
        if None in (incident, start, end) or not start <= incident <= end:
            return False, "période ou date non citée"
        if "collision_damage" not in cover:
            return False, "garantie collision non citée"
        if estimate is None or deductible is None:
            return False, "devis ou franchise non cité"
        expected = max(float(estimate) - float(deductible), 0.0)
        if abs(float(decision.get("eligible_amount_eur") or 0) - expected) > 0.01:
            return False, "montant éligible non recalculable"
        return True, ""

    if coverage == "not_covered" and "C-02" in clauses:
        kind = _attrs(by_id, "ev-form-incident-type").get("incident_type")
        cover = _attrs(by_id, "ev-policy-coverage").get("coverage", [])
        if kind == "mechanical_failure" and "breakdown" not in " ".join(cover):
            return True, ""
        return False, "exclusion C-02 non étayée"

    if coverage == "not_covered" and "C-01" in clauses:
        if None not in (incident, start, end) and not start <= incident <= end:
            return True, ""
        return False, "hors période non étayé"

    if route == "fraud_review":
        if "C-04" not in clauses:
            return False, "clause C-04 non citée"
        ok = []
        est_date = _date(_attrs(by_id, "ev-estimate-date").get("estimate_date"))
        if incident and est_date and est_date < incident:
            ok.append("date")
        declared = _attrs(by_id, "ev-form-declared-amount").get("amount_eur")
        estimate = _attrs(by_id, "ev-estimate-amount").get("amount_eur")
        if declared and estimate and abs(float(declared) - float(estimate)) > 0.2 * float(estimate):
            ok.append("montant")
        ok += [i for i in by_id if i.startswith("ev-image-reuse-")]
        if len(ok) >= len(decision.get("fraud_signals", [])) and ok:
            return True, ""
        return False, "signal non recalculable depuis les preuves citées"

    if route == "human_review":
        if "C-03" not in clauses:
            return False, "clause C-03 non citée"
        status = _attrs(by_id, "ev-estimate-status").get("status")
        if status in {"missing", "unreadable", "incomplete"}:
            return True, ""
        if any(i.startswith("ev-validation-missing-photo") or i == "ev-validation-incident-in-future" for i in by_id):
            return True, ""
        photos = [a for i, a in ((i, _attrs(by_id, i)) for i in by_id)
                  if i.startswith("ev-image-") and not i.startswith("ev-image-reuse-")]
        if photos and not any(a.get("damage_detected") is True for a in photos):
            return True, ""
        return False, "motif de revue non cité"

    return False, "décision non reconnue"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "dev-metrics.json")
    args = parser.parse_args()

    ws = Workspace(ROOT)
    datasets = ws.datasets()
    stages: dict[str, Counter] = defaultdict(Counter)
    rows, per_set = [], {}
    for key in SETS:
        ds = datasets[key]
        n = decided = support = 0
        for claim_id in ws.claim_ids(ds):
            case = run_claim(ws, ds, claim_id, reference_date=REFERENCE_DATE)
            n += 1
            for stage in case["stages"]:
                stages[stage["name"]][stage["status"]] += 1
            decision = case.get("decision")
            row = {"set": key, "claim_id": claim_id, "route": (decision or {}).get("route")}
            if decision:
                decided += 1
                ok, why = supported(decision, case["store"])
                support += ok
                row.update(supported=ok, reason=why or None)
            else:
                row.update(processing_status=case["store"].get("processing_status"))
            rows.append(row)
        per_set[key] = {"claims": n, "decisions": decided, "supported": support}

    stage_rates = {}
    for name, counts in stages.items():
        total = sum(counts.values())
        stage_rates[name] = {"label": STAGES.get(name, name), "runs": total, **dict(counts),
                             "error_rate": round(counts.get("error", 0) / total, 4) if total else None}
    decided = sum(s["decisions"] for s in per_set.values())
    result = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "sets": list(SETS), "final_set_used": False, "reference_date": REFERENCE_DATE.isoformat(),
        "per_set": per_set,
        "citation_support_rate": round(sum(s["supported"] for s in per_set.values()) / decided, 4) if decided else None,
        "stages": stage_rates,
        "unsupported": [r for r in rows if r.get("supported") is False],
        "rows": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("per_set", "citation_support_rate")}, ensure_ascii=False))
    for name, r in stage_rates.items():
        print(f"{name:12} {r}")
    for r in result["unsupported"]:
        print("UNSUPPORTED", r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
