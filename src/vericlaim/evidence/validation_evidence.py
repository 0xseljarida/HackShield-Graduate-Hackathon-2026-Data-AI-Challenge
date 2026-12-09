"""Validation anomalies as citable evidence.

Every warning of the ValidationReport (missing estimate or photo, duplicate
attachment, incident outside the policy period or in the future, unknown
incident type, very short description...) becomes an `ev-validation-*`
evidence, so the decision module and the blind arbiter can cite it like any
other fact. None of them is a fraud signal by itself (`fraud_signal: false`):
missing or odd data means human review (C-03), coverage questions are for C-01.

IDs are deterministic: `ev-validation-<code>` (dashes), with
`ev-validation-missing-estimate` / `ev-validation-missing-photo` for missing
documents, and `-2`, `-3`... when the same code appears more than once.
"""

from __future__ import annotations

from .models import ClaimPackage, Evidence
from .provenance import provenance
from .validation import Finding, ValidationReport

_CLAIMS: dict[str, str] = {
    "missing-estimate": "Aucun devis de reparation n'est joint : revue humaine (C-03), pas un signal de fraude.",
    "missing-photo": "Aucune photo du dommage n'est jointe : revue humaine (C-03), pas un signal de fraude.",
    "duplicate-attachment": "La meme piece jointe est listee plusieurs fois dans le dossier.",
    "duplicate-content": "Le dossier contient le meme fichier sous plusieurs noms.",
    "incident-in-future": "La date du sinistre declaree est posterieure a la date de traitement.",
    "incident-before-policy-start": "Le sinistre declare est anterieur au debut de la police.",
    "incident-after-policy-end": "Le sinistre declare est posterieur a la fin de la police.",
    "unknown-incident-type": "Le type d'incident declare ne fait pas partie des types connus.",
    "description-too-short": "La description de l'incident est tres courte.",
}

# Which clause the anomaly relates to, as a hint for the decision module.
_CLAUSES: dict[str, str] = {
    "missing-estimate": "C-03",
    "missing-photo": "C-03",
    "incident-before-policy-start": "C-01",
    "incident-after-policy-end": "C-01",
    "incident-in-future": "C-04",
}


def _name(finding: Finding) -> str:
    if finding.code == "missing_document":
        return "missing-photo" if finding.document == "damage_photo" else "missing-estimate"
    return finding.code.replace("_", "-")


def _source(finding: Finding, package: ClaimPackage) -> tuple[str, str]:
    """(source_type, source_ref) pointing at the field or file concerned."""
    base = f"{package.claims_ref}#{package.claim.claim_id}"
    if finding.code == "duplicate_attachment" and finding.document:
        return "form", f"{base}/attachments"
    if finding.field:
        return "form", f"{base}/{finding.field.replace('.', '/')}"
    return "form", f"{base}/attachments"


def validation_evidences(report: ValidationReport, package: ClaimPackage) -> list[Evidence]:
    evidences: list[Evidence] = []
    seen: dict[str, int] = {}
    for finding in report.warnings:
        name = _name(finding)
        seen[name] = seen.get(name, 0) + 1
        suffix = "" if seen[name] == 1 else f"-{seen[name]}"
        source_type, source_ref = _source(finding, package)
        attrs: dict[str, object] = {
            "code": finding.code,
            "severity": finding.severity,
            "message": finding.message,
            "fraud_signal": False,
        }
        if finding.field:
            attrs["field"] = finding.field
        if finding.document:
            attrs["document"] = finding.document
        if name in _CLAUSES:
            attrs["related_clause"] = _CLAUSES[name]
        evidences.append(Evidence(
            evidence_id=f"ev-validation-{name}{suffix}",
            source_type=source_type,  # type: ignore[arg-type]
            source_ref=source_ref,
            claim=_CLAIMS.get(name, finding.message),
            confidence=1.0,
            attributes={**attrs, **provenance("claim-validation")},
        ))
    return evidences
