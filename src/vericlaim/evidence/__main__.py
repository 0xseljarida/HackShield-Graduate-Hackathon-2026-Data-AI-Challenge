"""CLI: build the evidence stores of the synthetic claims.

    python -m vericlaim.evidence build               # all claims -> results/evidence/
    python -m vericlaim.evidence build CLM-SYN-001   # one claim

Default paths are relative to the current directory (run it from the repository root).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from .intake import load_claim_ids
from .models import EvidenceError
from .store import build_evidence_store



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vericlaim.evidence")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="write <claim_id>.json evidence stores")
    build.add_argument("claim_ids", nargs="*", help="claims to build (default: all)")
    build.add_argument("--data-root", type=Path, default=Path("data"))
    build.add_argument("--claims", type=Path, default=None)
    build.add_argument("--policies", type=Path, default=None)
    build.add_argument("--contract", type=Path, default=None)
    build.add_argument("--schema", type=Path, default=Path("contracts") / "evidence-store.schema.json")
    build.add_argument("--reference-date", type=dt.date.fromisoformat, default=None,
                       help="date used to flag incidents in the future (default: today), YYYY-MM-DD")
    build.add_argument("--out", type=Path, default=Path("results") / "evidence")
    args = parser.parse_args(argv)

    data_root: Path = args.data_root
    dataset = data_root / "synthetic-dataset"
    claims = args.claims or dataset / "claims.json"
    policies = args.policies or dataset / "policies.json"
    contract = args.contract or dataset / "contracts" / "auto-policy-synthetic.md"

    try:
        claim_ids = args.claim_ids or load_claim_ids(claims, data_root)
    except EvidenceError as err:
        print(f"{err.code.value}: {err.message}", file=sys.stderr)
        return 2

    args.out.mkdir(parents=True, exist_ok=True)
    for claim_id in claim_ids:
        store = build_evidence_store(claim_id, claims, policies, contract, args.schema, data_root, args.reference_date)
        out = args.out / f"{claim_id}.json"
        out.write_text(json.dumps(store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        n = len(store.get("evidences", []))
        found = [i["code"] for i in store.get("issues", [])]
        found += [w["code"] for w in store["validation"]["warnings"] if w["code"] not in found]
        found += [e["code"] for e in store["validation"]["errors"]]
        issues = ", ".join(found) or "-"
        print(f"{claim_id}: {store['processing_status']:<17} {n:>2} evidences  issues: {issues}  -> {out.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
