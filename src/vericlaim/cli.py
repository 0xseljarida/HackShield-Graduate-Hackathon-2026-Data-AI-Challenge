"""Command-line entry point for the combined VeriClaim pipeline."""

import json
import re
import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
from pathlib import Path


def main(argv: Sequence[str] | None = None) -> int:
    parser = ArgumentParser(
        prog="vericlaim",
        description="Traceable automobile insurance claim processing.",
    )
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run", help="extract evidence and decide claims")
    run.add_argument("claim_ids", nargs="*", help="claim IDs to process (default: all)")
    run.add_argument("--data-root", type=Path, default=Path("data"))
    run.add_argument("--out", type=Path, default=Path("results/run"))
    ui = commands.add_parser("ui", help="open the claims back-office in the browser (Streamlit)")
    ui.add_argument("--port", type=int, default=8501)
    ui.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args)
    if args.command == "ui":
        return _ui(args)
    parser.print_help()
    return 0


def _run(args: Namespace) -> int:
    from .decision.adjudicate import decide_claim
    from .evidence.intake import load_claim_ids
    from .evidence.models import EvidenceError
    from .evidence.store import build_evidence_store

    dataset = args.data_root / "synthetic-dataset"
    claims_path = dataset / "claims.json"
    try:
        known_ids = load_claim_ids(claims_path, args.data_root)
    except EvidenceError as error:
        print(f"{error.code.value}: {error.message}", file=sys.stderr)
        return 2

    claim_ids = args.claim_ids or known_ids
    for claim_id in claim_ids:
        if claim_id not in known_ids or not re.fullmatch(r"[A-Za-z0-9_-]+", claim_id):
            print(f"Invalid or unknown claim ID: {claim_id}", file=sys.stderr)
            return 2

    evidence_dir = args.out / "evidence"
    decision_dir = args.out / "decisions"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    decision_dir.mkdir(parents=True, exist_ok=True)
    exit_code = 0

    for claim_id in claim_ids:
        handoff = build_evidence_store(
            claim_id,
            claims_path,
            dataset / "policies.json",
            dataset / "contracts" / "auto-policy-synthetic.md",
            Path("contracts/evidence-store.schema.json"),
            args.data_root,
        )
        decision = decide_claim(handoff)
        if decision is None:
            status = handoff.get("processing_status", "completed")
            decision = {
                "claim_id": claim_id,
                "processing_status": status if status != "completed" else "no_decision",
                "error_message": handoff.get("error_message", "No supported decision with valid citations."),
            }
            exit_code = 2

        for directory, payload in ((evidence_dir, handoff), (decision_dir, decision)):
            (directory / f"{claim_id}.json").write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if "route" in decision:
            print(f"{claim_id}: {decision['coverage_decision']} ({decision['route']})")
        else:
            print(f"{claim_id}: {decision['error_message']}", file=sys.stderr)

    return exit_code


def _ui(args: Namespace) -> int:
    """Start the Streamlit back-office (needs requirements-ui.txt)."""
    import subprocess

    try:
        import streamlit  # noqa: F401
    except ImportError:
        print("Streamlit is not installed: python -m pip install -r requirements-ui.txt", file=sys.stderr)
        return 2
    root = Path(__file__).resolve().parents[2]
    app = Path(__file__).resolve().parent / "ui" / "app.py"
    command = [sys.executable, "-m", "streamlit", "run", str(app), "--server.port", str(args.port),
               "--server.headless", "true", "--browser.gatherUsageStats", "false"]
    url = f"http://localhost:{args.port}"
    print(f"VeriClaim back-office: {url} (Ctrl+C to stop)")
    if not args.no_browser:
        import threading
        import webbrowser

        threading.Timer(3.0, webbrowser.open, args=(url,)).start()
    return subprocess.call(command, cwd=root)


if __name__ == "__main__":
    raise SystemExit(main())
