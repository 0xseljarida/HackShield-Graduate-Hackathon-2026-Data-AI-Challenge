from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from evidence.__main__ import main
from evidence.clauses import ClauseIndex, parse_contract, tokenize
from evidence.models import EvidenceError
from evidence.store import build_evidence_store, validate_store

from .conftest import CLAIMS, CONTRACT, DATA_ROOT, POLICIES, REPO_ROOT, official_claims, write_claims

SCHEMA = REPO_ROOT / "contracts" / "evidence-store.schema.json"
ALL = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


def build(claim_id: str) -> dict:
    return build_evidence_store(claim_id, CLAIMS, POLICIES, CONTRACT, SCHEMA, DATA_ROOT)


def ids(store: dict) -> set[str]:
    return {e["evidence_id"] for e in store["evidences"]}


def ev(store: dict, evidence_id: str) -> dict:
    return next(e for e in store["evidences"] if e["evidence_id"] == evidence_id)


# --- EF-07: clauses --------------------------------------------------------------


def index() -> ClauseIndex:
    return ClauseIndex(parse_contract(CONTRACT.read_text(encoding="utf-8")))


def test_contract_has_five_clauses_with_exact_text() -> None:
    clauses = parse_contract(CONTRACT.read_text(encoding="utf-8"))
    assert [c.clause_id for c in clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    raw = CONTRACT.read_text(encoding="utf-8")
    for c in clauses:
        assert c.text in raw


@pytest.mark.parametrize(
    "query, expected",
    [
        ("collision damage covered during policy dates", "C-01"),
        ("engine mechanical failure without collision", "C-02"),
        ("missing evidence of the damage", "C-03"),
        ("contradiction between declared date and repair estimate", "C-04"),
        ("what is the deductible", "C-05"),
    ],
)
def test_bm25_top1_per_clause(query: str, expected: str) -> None:
    assert index().search(query, k=3)[0].clause_id == expected


def test_bm25_abstains_on_unrelated_question() -> None:
    assert index().search("weather forecast pizza recipe") == []


def test_stemming_matches_covered_and_coverage() -> None:
    assert tokenize("covered")[0] == tokenize("coverage")[0]


def test_bad_contract_is_extraction_failed() -> None:
    with pytest.raises(EvidenceError):
        parse_contract("# Policy without clauses\n")


# --- EF-06: store -----------------------------------------------------------------


@pytest.mark.parametrize("claim_id", ALL)
def test_store_is_valid_against_official_schema(claim_id: str) -> None:
    store = build(claim_id)
    assert store["processing_status"] == "completed"
    assert validate_store(store, SCHEMA) == []
    assert all(re.fullmatch(r"ev-[a-z0-9-]+", i) for i in ids(store))
    assert len(ids(store)) == len(store["evidences"])


def test_full_official_schema_passes_once_decision_fields_are_added() -> None:
    from jsonschema import Draft202012Validator

    store = build("CLM-SYN-001")
    store["fraud"] = {"score": 0.0, "signals": []}
    store["consistency"] = {"status": "consistent", "issues": []}
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert list(Draft202012Validator(schema).iter_errors(store)) == []


def test_claim_001_agreement() -> None:
    store = build("CLM-SYN-001")
    assert ev(store, "ev-estimate-amount")["attributes"]["amount_eur"] == 1850
    assert ev(store, "ev-policy-deductible")["attributes"]["deductible_eur"] == 300
    assert {"ev-clause-c-01", "ev-clause-c-05"} <= ids(store)
    c01 = ev(store, "ev-clause-c-01")
    assert c01["attributes"]["clause_id"] == "C-01"
    assert c01["attributes"]["text"].startswith("Collision damage is covered")


def test_claim_002_missing_estimate() -> None:
    store = build("CLM-SYN-002")
    assert "ev-estimate-amount" not in ids(store)
    assert ev(store, "ev-estimate-status")["attributes"]["status"] == "missing"
    assert "ev-clause-c-03" in ids(store)
    assert [i["code"] for i in store["issues"]] == ["missing_document"]


def test_claim_003_exposes_facts_for_consistency_checks() -> None:
    store = build("CLM-SYN-003")
    assert ev(store, "ev-form-incident-date")["attributes"]["incident_date"] == "2026-11-25"
    assert ev(store, "ev-estimate-date")["attributes"]["estimate_date"] == "2026-11-18"
    assert ev(store, "ev-form-declared-amount")["attributes"]["amount_eur"] == 9800
    assert ev(store, "ev-estimate-amount")["attributes"]["amount_eur"] == 1850
    assert {"ev-clause-c-01", "ev-clause-c-04"} <= ids(store)


def test_claim_004_retrieves_exclusion() -> None:
    store = build("CLM-SYN-004")
    assert ev(store, "ev-form-incident-type")["attributes"]["incident_type"] == "mechanical_failure"
    coverage_hit = [
        e["attributes"]["clause_id"]
        for e in store["evidences"]
        if e["evidence_id"].startswith("ev-clause")
        and any(r["query_name"] == "coverage" for r in e["attributes"]["retrieval"])
    ]
    assert coverage_hit == ["C-02"]


def test_build_is_deterministic() -> None:
    for claim_id in ALL:
        assert json.dumps(build(claim_id), sort_keys=True) == json.dumps(build(claim_id), sort_keys=True)


def test_invalid_claim_returns_error_without_evidences(data_copy: Path) -> None:
    claims = official_claims()
    claims[0]["attachments"] = ["../../../etc/passwd"]
    path = write_claims(data_copy, claims)
    store = build_evidence_store(
        "CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json",
        data_copy / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md", SCHEMA, data_copy,
    )
    assert store["processing_status"] == "invalid_input"
    assert "evidences" not in store


def test_evidence_store_is_self_contained_without_raw_files(data_copy: Path) -> None:
    """Once built, the store carries every value the decision needs: delete the raw files."""
    path = data_copy / "synthetic-dataset" / "claims.json"
    store = build_evidence_store(
        "CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json",
        data_copy / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md", SCHEMA, data_copy,
    )
    for f in (data_copy / "sample-claim").iterdir():
        f.unlink()
    reloaded = json.loads(json.dumps(store))
    assert ev(reloaded, "ev-estimate-amount")["attributes"]["amount_eur"] == 1850
    assert "C-05" in ev(reloaded, "ev-clause-c-05")["claim"]


# --- CLI ----------------------------------------------------------------------------


def test_cli_builds_all_claims(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["build", "--out", str(tmp_path)]) == 0
    written = sorted(p.name for p in tmp_path.glob("*.json"))
    assert written == [f"{c}.json" for c in ALL]
    out = capsys.readouterr().out
    assert "CLM-SYN-002: completed" in out and "missing_document" in out
