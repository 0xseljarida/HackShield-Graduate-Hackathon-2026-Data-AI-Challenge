"""Claim validation (EF-01 / EF-02): one structured report per claim.

`validate_claim` checks everything it can and collects every finding instead
of stopping at the first one:

- errors block the claim (`invalid_input` or `low_quality`): malformed or
  missing JSON, unknown or duplicate claim, missing or invalid form fields,
  unknown or invalid policy, unsafe, missing, oversized, empty, unsupported
  or mislabelled attachments;
- warnings are recorded for the decision module but never block extraction:
  missing repair estimate or photo, duplicate attachments, incident date in
  the future, incident before the policy start or after its end, unknown
  incident type, very short description.

A warning is never a fraud signal by itself (clause C-03). The coverage
decision belongs to the decision module; this report only exposes facts.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .intake import _load_json, inspect_attachment, rel_ref
from .models import ClaimForm, ClaimPackage, Document, ErrorCode, EvidenceError, Policy

Severity = Literal["error", "warning", "info"]

KNOWN_INCIDENT_TYPES = {
    "collision", "theft", "glass", "mechanical_failure", "vandalism", "fire", "natural_event",
}
MIN_DESCRIPTION_CHARS = 10


class Finding(BaseModel):
    code: str
    severity: Severity
    message: str
    field: str | None = None
    document: str | None = None
    error_state: str | None = None  # official error state for errors


class ValidationReport(BaseModel):
    """Result of validating one claim. Importable by the decision module."""

    claim_id: str
    status: Literal["valid", "invalid_input", "low_quality"]
    errors: list[Finding] = Field(default_factory=list)
    warnings: list[Finding] = Field(default_factory=list)
    checks: dict[str, Any] = Field(default_factory=dict)
    reference_date: str

    @property
    def is_valid(self) -> bool:
        return self.status == "valid"


def _pydantic_findings(exc: ValidationError, prefix: str) -> list[Finding]:
    findings = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err["loc"])
        missing = err["type"] == "missing"
        findings.append(
            Finding(
                code="missing_field" if missing else "invalid_field",
                severity="error",
                field=f"{prefix}.{where}" if prefix else where,
                message=f"{where}: {err['msg']}",
                error_state=ErrorCode.INVALID_INPUT.value,
            )
        )
    return findings


def _error(code: str, message: str, state: ErrorCode = ErrorCode.INVALID_INPUT, **kw: Any) -> Finding:
    return Finding(code=code, severity="error", message=message, error_state=state.value, **kw)


def _warning(code: str, message: str, **kw: Any) -> Finding:
    return Finding(code=code, severity="warning", message=message, **kw)


def _status(errors: list[Finding]) -> Literal["valid", "invalid_input", "low_quality"]:
    if not errors:
        return "valid"
    if any(e.error_state == ErrorCode.INVALID_INPUT.value for e in errors):
        return "invalid_input"
    return "low_quality"


def validate_claim(
    claim_id: str,
    claims_path: Path,
    policies_path: Path,
    data_root: Path,
    reference_date: dt.date | None = None,
) -> tuple[ValidationReport, ClaimPackage | None]:
    """Validate one claim. Returns the report, and the package when it is valid."""
    today = reference_date or dt.date.today()
    errors: list[Finding] = []
    warnings: list[Finding] = []
    checks: dict[str, Any] = {}

    def report(package: ClaimPackage | None = None) -> tuple[ValidationReport, ClaimPackage | None]:
        rep = ValidationReport(
            claim_id=claim_id,
            status=_status(errors),
            errors=errors,
            warnings=warnings,
            checks=checks,
            reference_date=today.isoformat(),
        )
        return rep, (package if rep.is_valid else None)

    # 1. Files ------------------------------------------------------------------
    try:
        raw_claims = _load_json(claims_path, data_root)
        raw_policies = _load_json(policies_path, data_root)
    except EvidenceError as err:
        errors.append(_error("unreadable_file", err.message, err.code, document=err.document))
        return report()
    if not isinstance(raw_claims, list) or not isinstance(raw_policies, list):
        errors.append(_error("invalid_structure", "claims.json and policies.json must be lists"))
        return report()

    # 2. Claim form --------------------------------------------------------------
    matches = [c for c in raw_claims if isinstance(c, dict) and c.get("claim_id") == claim_id]
    if not matches:
        errors.append(_error("unknown_claim", f"unknown claim: {claim_id}", field="claim_id"))
        return report()
    if len(matches) > 1:
        errors.append(_error("duplicate_claim", f"duplicate claim_id: {claim_id}", field="claim_id"))
        return report()
    raw = matches[0]
    try:
        claim = ClaimForm.model_validate(raw)
    except ValidationError as exc:
        errors.extend(_pydantic_findings(exc, ""))
        return report()

    # 3. Policy ------------------------------------------------------------------
    policy_matches = [p for p in raw_policies if isinstance(p, dict) and p.get("policy_id") == claim.policy_id]
    if not policy_matches:
        errors.append(_error("unknown_policy", f"unknown policy: {claim.policy_id}", field="policy_id"))
        return report()
    try:
        policy = Policy.model_validate(policy_matches[0])
    except ValidationError as exc:
        errors.extend(_pydantic_findings(exc, f"policy[{claim.policy_id}]"))
        return report()

    # 4. Attachments: check every one, collect every problem --------------------
    claims_dir = claims_path.resolve().parent
    documents: list[Document] = []
    counts = Counter(claim.attachments)
    for ref, n in counts.items():
        if n > 1:
            warnings.append(_warning("duplicate_attachment", f"attachment listed {n} times: {ref}", document=ref))
    for ref in counts:  # de-duplicated, order kept
        try:
            documents.append(inspect_attachment(ref, claims_dir, data_root))
        except EvidenceError as err:
            code = {
                ErrorCode.LOW_QUALITY: "empty_file",
            }.get(err.code, "invalid_attachment")
            errors.append(_error(code, err.message, err.code, document=ref, field="attachments"))
    by_hash = Counter(d.sha256 for d in documents)
    for sha, n in by_hash.items():
        if n > 1:
            names = [d.ref for d in documents if d.sha256 == sha]
            warnings.append(_warning("duplicate_content", f"same file content under several names: {names}"))

    # 5. Expected documents (warnings: human review, never fraud) ---------------
    kinds = Counter(d.kind for d in documents)
    checks["documents"] = {"repair_estimate": kinds.get("estimate", 0), "image": kinds.get("image", 0)}
    if not errors:
        if not kinds.get("estimate"):
            warnings.append(_warning("missing_document", "no repair estimate attached (C-03: human review, not fraud)",
                                     field="attachments", document="repair_estimate"))
        if not kinds.get("image") and claim.incident.type != "mechanical_failure":
            warnings.append(_warning("missing_document", "no damage photo attached (C-03: human review, not fraud)",
                                     field="attachments", document="damage_photo"))

    # 6. Plausibility of the declaration (facts for the decision, not errors) ---
    incident = claim.incident.date
    within = policy.effective_from <= incident <= policy.effective_to
    checks["incident_within_policy_period"] = within
    checks["incident_in_future"] = incident > today
    if incident > today:
        warnings.append(_warning("incident_in_future",
                                 f"incident date {incident} is after the reference date {today}", field="incident.date"))
    if incident < policy.effective_from:
        warnings.append(_warning("incident_before_policy_start",
                                 f"incident {incident} is before the policy start {policy.effective_from}",
                                 field="incident.date"))
    elif incident > policy.effective_to:
        warnings.append(_warning("incident_after_policy_end",
                                 f"incident {incident} is after the policy end {policy.effective_to}",
                                 field="incident.date"))
    if claim.incident.type not in KNOWN_INCIDENT_TYPES:
        warnings.append(_warning("unknown_incident_type", f"incident type not in the known list: {claim.incident.type}",
                                 field="incident.type"))
    if len(claim.incident.description.strip()) < MIN_DESCRIPTION_CHARS:
        warnings.append(_warning("description_too_short", "incident description is very short",
                                 field="incident.description"))

    package = ClaimPackage(
        claim=claim,
        policy=policy,
        claims_ref=rel_ref(claims_path, data_root),
        policies_ref=rel_ref(policies_path, data_root),
        documents=documents,
    )
    return report(package)
