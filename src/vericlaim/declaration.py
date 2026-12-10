"""Read labeled fields from a completed declaration for confirmation by the user."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .evidence.estimate_agent import normalize_amount, normalize_date, read_text
from .evidence.intake import inspect_attachment

LABELS = {
    "incident_date": r"date (?:du sinistre|de l.accident)|incident date",
    "description": r"description(?: du sinistre)?|circonstances",
    "policy_id": r"(?:référence|numéro|n[°º]) (?:de )?(?:la )?police|policy id",
    "amount": r"montant (?:déclaré|estimé)|claimed amount",
}


def import_declaration(suffix, data):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        file = root / ("declaration" + suffix)
        file.write_bytes(data)
        document = inspect_attachment(file.name, root, root)
        extracted = read_text(document, root)
    lines = [line.text for line in extracted.lines or []]
    text = "\n".join(lines)[:20000]
    fields = {}
    for name, label in LABELS.items():
        match = re.search(r"^\s*(?:" + label + r")\s*[:：]\s*([^\n]+)", text, re.I | re.M)
        if not match:
            continue
        value = match.group(1).strip()
        if name == "incident_date":
            value = normalize_date(value)
        elif name == "amount":
            value = normalize_amount(re.sub(r"\s*(?:EUR|€)\s*$", "", value, flags=re.I))
        if value:
            fields[name] = str(value)
    return {"fields": fields, "text": text, "reader": extracted.reader}
