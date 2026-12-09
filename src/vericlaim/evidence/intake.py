"""EF-01 / EF-02: receive and validate a claim file.

Loads claims.json and policies.json, validates them with Pydantic, resolves each
attachment safely (no path outside the data root), checks its real type from
its bytes (not its extension) and records a SHA-256 per file.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .models import ClaimPackage, Document, ErrorCode, EvidenceError

MAX_FILE_BYTES = 5 * 1024 * 1024

_EXPECTED_KIND_BY_SUFFIX = {
    ".svg": "image",
    ".png": "image",   # checked on the sniffed content, before a scan is
    ".jpg": "image",   # reclassified as an estimate
    ".jpeg": "image",
    ".txt": "estimate",
    ".pdf": "estimate",
}
_ESTIMATE_NAME = re.compile(r"devis|estimate|quote|facture|invoice|scan", re.I)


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


def looks_like_document(data: bytes, name: str) -> bool:
    """Is this PNG/JPEG a scanned page rather than a vehicle photo?

    True when the file name says so (devis, estimate, scan, ...) or when the
    picture looks like a printed page: mostly white paper, little colour and a
    small share of dark ink.
    """
    if _ESTIMATE_NAME.search(Path(name).stem):
        return True
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None or not image.size:
        return False
    scale = 400 / max(image.shape[:2])
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    paper = float((gray > 200).mean())
    ink = float((gray < 160).mean())
    colour = float(hsv[..., 1].mean())
    return paper > 0.75 and 0.002 < ink < 0.25 and colour < 30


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
    if mime in {"image/png", "image/jpeg"} and looks_like_document(data, path.name):
        kind = "estimate"  # scanned estimate, read by OCR
    return Document(
        ref=rel_ref(path, data_root),
        kind=kind,  # type: ignore[arg-type]
        mime_type=mime,
        sha256=sha256_bytes(data),
        size_bytes=size,
    )


def load_claim_ids(claims_path: Path, data_root: Path) -> list[str]:
    raw = _load_json(claims_path, data_root)
    if not isinstance(raw, list):
        raise EvidenceError(ErrorCode.INVALID_INPUT, "claims.json must be a list", claims_path.name)
    return [str(item.get("claim_id")) for item in raw if isinstance(item, dict)]


def receive_claim(claim_id: str, claims_path: Path, policies_path: Path, data_root: Path) -> ClaimPackage:
    """Build a validated ClaimPackage for one claim, or raise EvidenceError on the first blocking error.

    See validation.validate_claim for the full report with every finding.
    """
    from .validation import validate_claim

    report, package = validate_claim(claim_id, claims_path, policies_path, data_root)
    if package is None:
        first = report.errors[0]
        raise EvidenceError(ErrorCode(first.error_state), first.message, first.document)
    return package
