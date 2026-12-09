"""EF-01 / EF-02: receive and validate a claim file.

Loads claims.json and policies.json, validates them with Pydantic, resolves each
attachment safely (no path outside the data root), checks its real type from
its bytes (not its extension) and records a SHA-256 per file.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .models import ClaimForm, ClaimPackage, Document, ErrorCode, EvidenceError, Policy

MAX_FILE_BYTES = 5 * 1024 * 1024

_EXPECTED_KIND_BY_SUFFIX = {
    ".svg": "image",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".txt": "estimate",
    ".pdf": "estimate",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rel_ref(path: Path, data_root: Path) -> str:
    """Path relative to the data root, POSIX style, used in every source_ref."""
    return path.resolve().relative_to(data_root.resolve()).as_posix()


def _load_json(path: Path, data_root: Path) -> Any:
    _ensure_inside(path, data_root)
    if not path.is_file():
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"file not found: {path.name}", path.name)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"malformed JSON in {path.name}: {exc}", path.name) from exc


def _ensure_inside(path: Path, data_root: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(data_root.resolve()):
        raise EvidenceError(
            ErrorCode.INVALID_INPUT,
            f"path escapes the data root: {path.as_posix()}",
            path.as_posix(),
        )
    return resolved


def sniff(data: bytes) -> tuple[str, str]:
    """Return (kind, mime_type) from the file content."""
    if data.startswith(b"%PDF-"):
        return "estimate", "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "unknown", "application/octet-stream"
    head = text.lstrip()[:512].lower()
    if head.startswith("<svg") or (head.startswith("<?xml") and "<svg" in head):
        return "image", "image/svg+xml"
    if "\x00" in text:
        return "unknown", "application/octet-stream"
    return "estimate", "text/plain"


def inspect_attachment(raw_ref: str, claims_dir: Path, data_root: Path) -> Document:
    """Resolve and check one attachment. Raises EvidenceError when it is unusable."""
    path = _ensure_inside(claims_dir / raw_ref, data_root)
    if not path.is_file():
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"attachment not found: {raw_ref}", raw_ref)
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"attachment too large ({size} bytes): {raw_ref}", raw_ref)
    if size == 0:
        raise EvidenceError(ErrorCode.LOW_QUALITY, f"attachment is empty: {raw_ref}", raw_ref)
    data = path.read_bytes()
    kind, mime = sniff(data)
    if kind == "unknown":
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"unsupported file type: {raw_ref}", raw_ref)
    expected = _EXPECTED_KIND_BY_SUFFIX.get(path.suffix.lower())
    if expected is not None and expected != kind:
        raise EvidenceError(
            ErrorCode.INVALID_INPUT,
            f"content does not match extension {path.suffix} ({mime}): {raw_ref}",
            raw_ref,
        )
    return Document(
        ref=rel_ref(path, data_root),
        kind=kind,  # type: ignore[arg-type]
        mime_type=mime,
        sha256=sha256_bytes(data),
        size_bytes=size,
    )


def _validation_message(exc: ValidationError) -> str:
    first = exc.errors()[0]
    where = ".".join(str(p) for p in first["loc"])
    return f"{where}: {first['msg']}"


def load_claim_ids(claims_path: Path, data_root: Path) -> list[str]:
    raw = _load_json(claims_path, data_root)
    if not isinstance(raw, list):
        raise EvidenceError(ErrorCode.INVALID_INPUT, "claims.json must be a list", claims_path.name)
    return [str(item.get("claim_id")) for item in raw if isinstance(item, dict)]


def receive_claim(claim_id: str, claims_path: Path, policies_path: Path, data_root: Path) -> ClaimPackage:
    """Build a validated ClaimPackage for one claim, or raise EvidenceError."""
    raw_claims = _load_json(claims_path, data_root)
    raw_policies = _load_json(policies_path, data_root)
    if not isinstance(raw_claims, list) or not isinstance(raw_policies, list):
        raise EvidenceError(ErrorCode.INVALID_INPUT, "claims.json and policies.json must be lists")

    matches = [c for c in raw_claims if isinstance(c, dict) and c.get("claim_id") == claim_id]
    if not matches:
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"unknown claim: {claim_id}")
    if len(matches) > 1:
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"duplicate claim_id: {claim_id}")
    try:
        claim = ClaimForm.model_validate(matches[0])
    except ValidationError as exc:
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"{claim_id} form: {_validation_message(exc)}") from exc

    policy_matches = [p for p in raw_policies if isinstance(p, dict) and p.get("policy_id") == claim.policy_id]
    if not policy_matches:
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"unknown policy: {claim.policy_id}")
    try:
        policy = Policy.model_validate(policy_matches[0])
    except ValidationError as exc:
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"{claim.policy_id}: {_validation_message(exc)}") from exc

    claims_dir = claims_path.resolve().parent
    documents = [inspect_attachment(ref, claims_dir, data_root) for ref in claim.attachments]

    return ClaimPackage(
        claim=claim,
        policy=policy,
        claims_ref=rel_ref(claims_path, data_root),
        policies_ref=rel_ref(policies_path, data_root),
        documents=documents,
    )
