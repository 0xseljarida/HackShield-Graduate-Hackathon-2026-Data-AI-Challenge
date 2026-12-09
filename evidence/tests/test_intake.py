from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from evidence.intake import receive_claim, sniff
from evidence.models import ErrorCode, EvidenceError

from .conftest import CLAIMS, DATA_ROOT, POLICIES, official_claims, write_claims


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_official_claims_are_received(claim_id: str) -> None:
    package = receive_claim(claim_id, CLAIMS, POLICIES, DATA_ROOT)
    assert package.claim.claim_id == claim_id
    assert package.policy.policy_id == package.claim.policy_id
    for doc in package.documents:
        assert len(doc.sha256) == 64
        assert doc.ref.startswith("sample-claim/")


def test_claim_001_fields() -> None:
    package = receive_claim("CLM-SYN-001", CLAIMS, POLICIES, DATA_ROOT)
    assert str(package.claim.incident.date) == "2026-11-17"
    assert package.claim.estimated_amount_eur == Decimal("1850")
    assert package.policy.deductible_eur == Decimal("300")
    kinds = {d.ref: (d.kind, d.mime_type) for d in package.documents}
    assert kinds["sample-claim/repair-estimate.txt"] == ("estimate", "text/plain")
    assert kinds["sample-claim/damage-left-side.svg"] == ("image", "image/svg+xml")


def test_unknown_claim_is_invalid_input() -> None:
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-NOPE", CLAIMS, POLICIES, DATA_ROOT)
    assert err.value.code is ErrorCode.INVALID_INPUT


def test_missing_attachment_names_the_file(data_copy: Path) -> None:
    claims = official_claims()
    claims[0]["attachments"] = ["../sample-claim/absent.txt"]
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert err.value.code is ErrorCode.INVALID_INPUT
    assert "absent.txt" in err.value.message


def test_path_traversal_is_rejected(data_copy: Path) -> None:
    (data_copy.parent / "secret.txt").write_text("Montant total TTC: 1 EUR", encoding="utf-8")
    claims = official_claims()
    claims[0]["attachments"] = ["../../secret.txt"]
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert err.value.code is ErrorCode.INVALID_INPUT
    assert "escapes" in err.value.message


def test_unknown_policy_is_invalid_input(data_copy: Path) -> None:
    claims = official_claims()
    claims[0]["policy_id"] = "POL-UNKNOWN"
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert "unknown policy" in err.value.message


@pytest.mark.parametrize(
    "field, value",
    [
        ("estimated_amount_eur", -10),
        ("estimated_amount_eur", 0),
        ("estimated_amount_eur", "abc"),
        ("estimated_amount_eur", True),
    ],
)
def test_bad_amount_is_invalid_input(data_copy: Path, field: str, value: object) -> None:
    claims = official_claims()
    claims[0][field] = value
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert err.value.code is ErrorCode.INVALID_INPUT


def test_bad_date_is_invalid_input(data_copy: Path) -> None:
    claims = official_claims()
    claims[0]["incident"]["date"] = "17/11/2026"
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert "incident.date" in err.value.message


def test_malformed_json_is_invalid_input(data_copy: Path) -> None:
    path = data_copy / "synthetic-dataset" / "claims.json"
    path.write_text("[{ not json", encoding="utf-8")
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert "malformed JSON" in err.value.message


def test_duplicate_claim_id_is_invalid_input(data_copy: Path) -> None:
    claims = official_claims()
    claims.append(dict(claims[0]))
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert "duplicate" in err.value.message


def test_fake_extension_is_detected(data_copy: Path) -> None:
    fake = data_copy / "sample-claim" / "fake.svg"
    fake.write_text("Montant total TTC: 1850 EUR", encoding="utf-8")
    claims = official_claims()
    claims[0]["attachments"] = ["../sample-claim/fake.svg"]
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert "does not match extension" in err.value.message


def test_empty_file_is_low_quality(data_copy: Path) -> None:
    (data_copy / "sample-claim" / "empty.txt").write_bytes(b"")
    claims = official_claims()
    claims[0]["attachments"] = ["../sample-claim/empty.txt"]
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert err.value.code is ErrorCode.LOW_QUALITY


def test_binary_file_is_unsupported(data_copy: Path) -> None:
    (data_copy / "sample-claim" / "blob.bin").write_bytes(b"\x00\x01\x02\xff\xfe")
    claims = official_claims()
    claims[0]["attachments"] = ["../sample-claim/blob.bin"]
    path = write_claims(data_copy, claims)
    with pytest.raises(EvidenceError) as err:
        receive_claim("CLM-SYN-001", path, data_copy / "synthetic-dataset" / "policies.json", data_copy)
    assert "unsupported" in err.value.message


def test_sniff_pdf_and_png() -> None:
    assert sniff(b"%PDF-1.7 ...") == ("estimate", "application/pdf")
    assert sniff(b"\x89PNG\r\n\x1a\n....") == ("image", "image/png")
    assert sniff(b"<?xml version='1.0'?><svg></svg>") == ("image", "image/svg+xml")
