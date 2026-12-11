"""Receive native browser forms and store each local claim as an atomic directory."""

import json
import os
import re
from datetime import datetime, timezone
from email import policy as email_policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .evidence.intake import MAX_FILE_BYTES, sniff
from .evidence.models import ClaimForm, Policy

ROOT = Path(os.environ.get("VERICLAIM_INBOX", "data/local-claims"))
CONTRACT = Path("data/synthetic-dataset/contracts/auto-policy-synthetic.md")
MAX_BODY = MAX_FILE_BYTES * 6 + 65536
ID = re.compile(r"VC-[0-9]{20}-[A-F0-9]{8}")
TYPES = {"application/pdf": ".pdf", "text/plain": ".txt", "image/png": ".png", "image/jpeg": ".jpg"}


def parse_form(content_type: str, body: bytes):
    if not body or not content_type.startswith("multipart/form-data;") or "\r" in content_type or "\n" in content_type:
        raise ValueError("Format de formulaire invalide.")
    message = BytesParser(policy=email_policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + body
    )
    fields, files = {}, []
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        data = part.get_payload(decode=True)
        if not name or data is None:
            raise ValueError("Champ de formulaire invalide.")
        if part.get_filename() is not None:
            if not part.get_filename() and not data:
                continue
            if name not in ("estimate", "photos", "declaration") or not 0 < len(data) <= MAX_FILE_BYTES:
                raise ValueError("Chaque pièce doit contenir entre 1 octet et 5 Mio.")
            _, mime = sniff(data)
            if mime not in TYPES or (name == "photos" and not mime.startswith("image/")):
                raise ValueError("Format de pièce non pris en charge.")
            files.append((name, TYPES[mime], data))
        else:
            if name in fields or len(data) > 8000:
                raise ValueError("Champ répété ou trop long.")
            fields[name] = data.decode("utf-8").strip()
    if sum(k == "declaration" for k, _, _ in files) > 1:
        raise ValueError("Joignez une seule déclaration.")
    if sum(k == "estimate" for k, _, _ in files) > 1 or sum(k == "photos" for k, _, _ in files) > 4:
        raise ValueError("Joignez au maximum un devis et quatre photos.")
    return fields, files


def submit(fields, files, root: Path):
    required = {"incident_date", "incident_type", "description", "amount", "policy_id",
                "start", "end", "deductible", "coverage"}
    if not required <= fields.keys() or any(not fields[k] for k in required):
        raise ValueError("Complétez la déclaration et les informations de police.")
    if fields["incident_type"] not in ("collision", "mechanical_failure") or fields["coverage"] not in (
        "collision_damage", "third_party_liability"
    ):
        raise ValueError("Type de sinistre ou garantie invalide.")
    if fields["incident_type"] == "collision" and not any(kind == "photos" for kind, _, _ in files):
        raise ValueError("Joignez au moins une photo des dommages pour déclarer une collision.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    claim_id = f"VC-{stamp}-{uuid4().hex[:8].upper()}"
    prefixes = {"estimate": "repair-estimate", "photos": "damage", "declaration": "declaration"}
    names = [f"{prefixes[kind]}-{i}{suffix}"
             for i, (kind, suffix, _) in enumerate(files, 1)]
    try:
        form = ClaimForm(claim_id=claim_id, policy_id=fields["policy_id"], reported_by="policyholder",
                         incident={"type": fields["incident_type"], "description": fields["description"],
                                   "date": fields["incident_date"]},
                         estimated_amount_eur=fields["amount"],
                         attachments=[name for name in names if not name.startswith("declaration-")])
        policy = Policy(policy_id=form.policy_id, product="auto", effective_from=fields["start"],
                        effective_to=fields["end"], deductible_eur=fields["deductible"],
                        coverage=[fields["coverage"]])
    except ValueError as error:
        raise ValueError("Vérifiez les dates, le montant déclaré et la franchise.") from error
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as stage:
        folder = Path(stage) / claim_id
        folder.mkdir(mode=0o700)
        for name, (_, _, data) in zip(names, files):
            (folder / name).write_bytes(data)
        for name, record in (("claims", form), ("policies", policy)):
            (folder / (name + ".json")).write_text(json.dumps([record.model_dump(mode="json")]), encoding="utf-8")
        (folder / "files.json").write_text(json.dumps(names), encoding="utf-8")
        (folder / CONTRACT.name).write_bytes(CONTRACT.read_bytes())
        folder.rename(root / claim_id)
    return form.model_dump(mode="json")


def submitted_claims(root):
    records = []
    for path in sorted(root.glob("VC-*/claims.json"), reverse=True):
        record = json.loads(path.read_text(encoding="utf-8"))[0]
        folder = path.parent
        record["files"] = json.loads((folder / "files.json").read_text(encoding="utf-8"))
        summary = folder / "summary.json"
        if summary.is_file():
            record["summary"] = json.loads(summary.read_text(encoding="utf-8"))
        records.append(record)
    return records
