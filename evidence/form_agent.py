"""EF-03: facts from the claim form and from the policy.

The form is clean JSON already validated by Pydantic, so this is a direct
mapping (no model, confidence 1.0). Each fact keeps a JSON pointer-like
source_ref and the SHA-256 of the file it came from.
"""

from __future__ import annotations

from pathlib import Path

from .intake import sha256_bytes
from .models import ClaimPackage, Evidence
from .provenance import json_number, provenance


def _sha(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def extract_form(package: ClaimPackage, data_root: Path) -> list[Evidence]:
    claim = package.claim
    cid = claim.claim_id
    ref = f"{package.claims_ref}#{cid}"
    sha = _sha(data_root / package.claims_ref)
    method = "json-field"

    def form(eid: str, pointer: str, text: str, **attrs: object) -> Evidence:
        return Evidence(
            evidence_id=eid,
            source_type="form",
            source_ref=f"{ref}/{pointer}",
            claim=text,
            confidence=1.0,
            attributes={**attrs, **provenance(method, sha)},
        )

    amount = json_number(claim.estimated_amount_eur)
    return [
        form(
            "ev-form-incident-date",
            "incident/date",
            f"La date du sinistre declaree est le {claim.incident.date.isoformat()}.",
            incident_date=claim.incident.date.isoformat(),
        ),
        form(
            "ev-form-incident-type",
            "incident/type",
            f"Le type d'incident declare est '{claim.incident.type}'.",
            incident_type=claim.incident.type,
        ),
        form(
            "ev-form-description",
            "incident/description",
            "Le formulaire contient une description de l'incident.",
            description=claim.incident.description,
        ),
        form(
            "ev-form-declared-amount",
            "estimated_amount_eur",
            f"Le montant declare par l'assure est de {amount} EUR.",
            amount_eur=amount,
        ),
        form(
            "ev-form-policy-id",
            "policy_id",
            f"Le dossier est rattache a la police {claim.policy_id}.",
            policy_id=claim.policy_id,
        ),
        form(
            "ev-form-attachments",
            "attachments",
            f"Le dossier contient {len(package.documents)} piece(s) jointe(s).",
            documents=[
                {"ref": d.ref, "kind": d.kind, "mime_type": d.mime_type, "sha256": d.sha256}
                for d in package.documents
            ],
        ),
    ]


def extract_policy(package: ClaimPackage, data_root: Path) -> list[Evidence]:
    policy = package.policy
    ref = f"{package.policies_ref}#{policy.policy_id}"
    sha = _sha(data_root / package.policies_ref)
    method = "json-field"
    deductible = json_number(policy.deductible_eur)

    def contract(eid: str, pointer: str, text: str, **attrs: object) -> Evidence:
        return Evidence(
            evidence_id=eid,
            source_type="contract",
            source_ref=f"{ref}/{pointer}",
            claim=text,
            confidence=1.0,
            attributes={"policy_id": policy.policy_id, **attrs, **provenance(method, sha)},
        )

    return [
        contract(
            "ev-policy-period",
            "effective_from",
            f"La police est valable du {policy.effective_from.isoformat()} au {policy.effective_to.isoformat()}.",
            effective_from=policy.effective_from.isoformat(),
            effective_to=policy.effective_to.isoformat(),
        ),
        contract(
            "ev-policy-coverage",
            "coverage",
            f"Garanties de la police : {', '.join(policy.coverage)}.",
            coverage=list(policy.coverage),
            product=policy.product,
        ),
        contract(
            "ev-policy-deductible",
            "deductible_eur",
            f"La franchise de la police est de {deductible} EUR.",
            deductible_eur=deductible,
        ),
    ]
