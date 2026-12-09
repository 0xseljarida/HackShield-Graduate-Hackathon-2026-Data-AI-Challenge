"""CLI: build the evidence stores of the synthetic claims.

    python -m vericlaim.evidence build               # all claims -> results/evidence/
    python -m vericlaim.evidence build CLM-SYN-001   # one claim
    python -m vericlaim.evidence build --split perturb   # data/test-sets/perturb -> results/evidence/perturb/
    python -m vericlaim.evidence generate-sets        # regenerate data/test-sets/ (deterministic)
    python -m vericlaim.evidence bench-estimates      # PDF/OCR field exact match and latency
    python -m vericlaim.evidence vision prepare|baseline|train|evaluate   # VehiDE damage detector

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
    build.add_argument("--split", choices=["validation", "test", "perturb"], default=None,
                       help="build a generated split from data/test-sets/<split>/")
    build.add_argument("--out", type=Path, default=None, help="default: results/evidence[/<split>]")
    bench = sub.add_parser("bench-estimates", help="measure PDF/OCR extraction on generated estimates")
    bench.add_argument("--runs", type=int, default=3)
    bench.add_argument("--out", type=Path, default=Path("results") / "evidence" / "estimate-bench.json")
    reuse = sub.add_parser("bench-reuse", help="measure duplicate-photo matching on VehiDE test photos")
    reuse.add_argument("--images", type=Path, default=Path("data") / "vehide" / "yolo" / "images" / "test")
    reuse.add_argument("--out", type=Path, default=Path("results") / "evidence" / "reuse-bench.json")
    gen = sub.add_parser("generate-sets", help="write the validation, test and perturb splits")
    gen.add_argument("--data-root", type=Path, default=Path("data"))
    gen.add_argument("--out", type=Path, default=None, help="default: <data-root>/test-sets")
    vision = sub.add_parser("vision", help="VehiDE damage detector: prepare, train, evaluate (needs requirements-vision.txt)")
    vision.add_argument("step", choices=["prepare", "baseline", "train", "evaluate"])
    vision.add_argument("--vehide", type=Path, default=Path("data") / "vehide")
    vision.add_argument("--epochs", type=int, default=40)
    vision.add_argument("--weights", type=Path, default=Path("models") / "yolo11n-vehide.pt")
    vision.add_argument("--out", type=Path, default=Path("results") / "vision")
    args = parser.parse_args(argv)

    if args.command == "vision":
        from . import vehide

        root: Path = args.vehide
        if args.step == "prepare":
            print(json.dumps(vehide.build_yolo(root), indent=1))
            print(f"resized copy: {vehide.build_resized(root)}")
        elif args.step == "baseline":
            report = vehide.evaluate_red_zone_baseline(root / "yolo640")
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / "baseline-red-zone.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(report, indent=1))
        elif args.step == "train":
            best = vehide.train((root / "yolo640" / "data.yaml").resolve(), (root / "runs").resolve(), args.epochs)
            args.weights.parent.mkdir(parents=True, exist_ok=True)
            import shutil

            shutil.copy2(best, args.weights)
            print(f"weights: {args.weights}")
        else:  # evaluate: run once on the held-out test split
            report = vehide.evaluate_test(args.weights, root, args.out)
            print(json.dumps({k: report[k] for k in ("overall", "image_level", "latency_gpu", "latency_cpu")}, indent=1))
            print(json.dumps(vehide.save_examples(args.weights, root, args.out / "examples"), indent=1))
        return 0

    if args.command == "bench-reuse":
        from .reuse import bench_reuse

        if not args.images.is_dir():
            print(f"no images in {args.images}: run `vision prepare` first", file=sys.stderr)
            return 2
        report = bench_reuse(args.images)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if not isinstance(v, list)}, indent=2))
        return 0
    if args.command == "bench-estimates":
        from .estimate_fixtures import benchmark

        report = benchmark(args.runs)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(report["summary"], indent=2))
        print(f"wrote {args.out}")
        return 0
    data_root: Path = args.data_root
    if args.command == "generate-sets":
        from .testsets import generate

        counts = generate(args.out or data_root / "test-sets", data_root / "synthetic-dataset")
        print(", ".join(f"{k}: {v} claims" for k, v in counts.items()))
        return 0

    dataset = data_root / "synthetic-dataset"
    if args.split:
        split_dir = data_root / "test-sets" / args.split
        args.claims = args.claims or split_dir / "claims.json"
        args.policies = args.policies or split_dir / "policies.json"
    args.out = args.out or (Path("results") / "evidence" / args.split if args.split else Path("results") / "evidence")
    claims = args.claims or dataset / "claims.json"
    policies = args.policies or dataset / "policies.json"
    contract = args.contract or dataset / "contracts" / "auto-policy-synthetic.md"

    # The perturbation split derives from the official claims, received before it.
    history = (dataset / "claims.json",) if args.split == "perturb" else ()
    try:
        claim_ids = args.claim_ids or load_claim_ids(claims, data_root)
    except EvidenceError as err:
        print(f"{err.code.value}: {err.message}", file=sys.stderr)
        return 2

    args.out.mkdir(parents=True, exist_ok=True)
    for claim_id in claim_ids:
        store = build_evidence_store(claim_id, claims, policies, contract, args.schema, data_root, args.reference_date,
                                     history)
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
