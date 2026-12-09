"""EF-04: facts from the repair estimate (text or PDF).

Reads "Label: value" lines with fixed patterns. The document text is only
matched against these patterns, never interpreted as instructions. A missing,
unreadable or ambiguous estimate is recorded explicitly through
`ev-estimate-status` and an Issue; it is never a fraud signal (clause C-03).
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import ClaimPackage, Document, ErrorCode, Evidence, Issue
from .provenance import json_number, provenance

_FIELDS: dict[str, re.Pattern[str]] = {
    "reference": re.compile(r"^\s*(?:r[ée]f[ée]rence|ref\.?)\s*[:=]\s*(?P<value>.+?)\s*$", re.I),
    "zone": re.compile(r"^\s*zones?(?:\s+r[ée]par[ée]es?)?\s*[:=]\s*(?P<value>.+?)\s*$", re.I),
    "amount": re.compile(
        r"^\s*(?:montant\s+total\s+ttc|total\s+ttc|montant\s+ttc)\s*[:=]\s*(?P<value>.+?)\s*$", re.I
    ),
    "date": re.compile(r"^\s*date(?:\s+du\s+devis)?\s*[:=]\s*(?P<value>.+?)\s*$", re.I),
}
REQUIRED_FIELDS = ("amount", "date")

_AMOUNT_RE = re.compile(r"^(?P<num>[0-9][0-9 .,  ]*)\s*(?:eur|euros?|€)?$", re.I)


def normalize_amount(raw: str) -> Decimal | None:
    """'1 850 EUR', '1850.00 EUR', '1.850,00 EUR', '1,850.00 €' -> Decimal('1850')."""
    match = _AMOUNT_RE.match(raw.strip())
    if not match:
        return None
    num = re.sub(r"[   ]", "", match.group("num"))
    if "," in num and "." in num:
        decimal_sep = "," if num.rfind(",") > num.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        num = num.replace(thousands, "").replace(decimal_sep, ".")
    elif "," in num:
        num = num.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", num) else num.replace(",", ".")
    elif "." in num and re.fullmatch(r"\d{1,3}(\.\d{3})+", num):
        num = num.replace(".", "")
    try:
        value = Decimal(num)
    except InvalidOperation:
        return None
    if value <= 0:
        return None
    return value.to_integral_value() if value == value.to_integral_value() else value


def normalize_date(raw: str) -> dt.date | None:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def read_text(doc: Document, data_root: Path) -> tuple[str | None, str, Issue | None]:
    """Return (text, method, issue)."""
    path = data_root / doc.ref
    if doc.mime_type == "text/plain":
        return path.read_text(encoding="utf-8"), "regex-text", None
    if doc.mime_type == "application/pdf":
        try:
            import fitz  # PyMuPDF
        except ImportError:  # pragma: no cover - dependency is pinned
            return None, "pdf", Issue(code=ErrorCode.EXTRACTION_FAILED.value, message="PyMuPDF missing", document=doc.ref)
        try:
            with fitz.open(path) as pdf:
                text = "\n".join(page.get_text() for page in pdf)
        except Exception as exc:  # corrupted PDF
            return None, "pymupdf", Issue(
                code=ErrorCode.EXTRACTION_FAILED.value, message=f"unreadable PDF: {exc}", document=doc.ref
            )
        if not text.strip():
            return None, "pymupdf", Issue(
                code=ErrorCode.LOW_QUALITY.value,
                message="PDF has no text layer (scanned); OCR is not enabled",
                document=doc.ref,
            )
        return text, "pymupdf-regex", None
    return None, "unsupported", Issue(
        code=ErrorCode.EXTRACTION_FAILED.value, message=f"unsupported estimate type {doc.mime_type}", document=doc.ref
    )


def _find(text: str) -> dict[str, list[tuple[int, str]]]:
    found: dict[str, list[tuple[int, str]]] = {name: [] for name in _FIELDS}
    for lineno, line in enumerate(text.splitlines(), start=1):
        for name, pattern in _FIELDS.items():
            m = pattern.match(line)
            if m:
                found[name].append((lineno, m.group("value")))
    return found


def _status(package: ClaimPackage, prefix: str, ref: str, source_type: str, status: str, text: str, **attrs: object) -> Evidence:
    return Evidence(
        evidence_id=f"{prefix}-status",
        source_type=source_type,  # type: ignore[arg-type]
        source_ref=ref,
        claim=text,
        confidence=1.0,
        attributes={"status": status, **attrs, **provenance("document-check")},
    )


def extract_estimates(package: ClaimPackage, data_root: Path) -> tuple[list[Evidence], list[Issue]]:
    estimates = [d for d in package.documents if d.kind == "estimate"]
    if not estimates:
        ev = _status(
            package,
            "ev-estimate",
            f"{package.claims_ref}#{package.claim.claim_id}/attachments",
            "form",
            "missing",
            "Aucun devis de reparation n'est joint au dossier.",
            document="repair_estimate",
        )
        issue = Issue(
            code="missing_document",
            message="repair estimate is missing; human review required (C-03), not a fraud signal",
            evidence_id=ev.evidence_id,
        )
        return [ev], [issue]

    evidences: list[Evidence] = []
    issues: list[Issue] = []
    for index, doc in enumerate(estimates, start=1):
        prefix = "ev-estimate" if index == 1 else f"ev-estimate-{index}"
        evs, iss = _extract_one(package, doc, prefix, data_root)
        evidences += evs
        issues += iss
    return evidences, issues


def _extract_one(package: ClaimPackage, doc: Document, prefix: str, data_root: Path) -> tuple[list[Evidence], list[Issue]]:
    text, method, issue = read_text(doc, data_root)
    confidence = 0.99 if method == "regex-text" else 0.95
    if text is None:
        assert issue is not None
        status = _status(package, prefix, doc.ref, "pdf", "unreadable",
                         "Le devis joint est illisible.", reason=issue.message, mime_type=doc.mime_type)
        issue.evidence_id = status.evidence_id
        return [status], [issue]

    found = _find(text)
    evidences: list[Evidence] = []
    issues: list[Issue] = []
    missing: list[str] = []

    def add(field: str, eid_suffix: str, claim: str, lineno: int, **attrs: object) -> None:
        evidences.append(
            Evidence(
                evidence_id=f"{prefix}-{eid_suffix}",
                source_type="pdf",
                source_ref=f"{doc.ref}#L{lineno}",
                claim=claim,
                confidence=confidence,
                attributes={**attrs, "line": lineno, "mime_type": doc.mime_type,
                            **provenance(method, doc.sha256)},
            )
        )

    for field in ("reference", "zone", "amount", "date"):
        hits = found[field]
        if not hits:
            missing.append(field)
            continue
        if field == "amount":
            values = {normalize_amount(v) for _, v in hits}
            if None in values or len(values) != 1:
                issues.append(Issue(code=ErrorCode.EXTRACTION_FAILED.value, document=doc.ref,
                                    message=f"amount unreadable or ambiguous: {[v for _, v in hits]}"))
                missing.append(field)
                continue
            amount = values.pop()
            assert amount is not None
            add(field, "amount", f"Le devis de reparation indique un montant de {json_number(amount)} EUR TTC.",
                hits[0][0], amount_eur=json_number(amount), raw=hits[0][1])
        elif field == "date":
            dates = {normalize_date(v) for _, v in hits}
            if None in dates or len(dates) != 1:
                issues.append(Issue(code=ErrorCode.EXTRACTION_FAILED.value, document=doc.ref,
                                    message=f"date unreadable or ambiguous: {[v for _, v in hits]}"))
                missing.append(field)
                continue
            date = dates.pop()
            assert date is not None
            add(field, "date", f"Le devis est date du {date.isoformat()}.", hits[0][0], estimate_date=date.isoformat())
        elif field == "reference":
            add(field, "reference", f"La reference du devis est {hits[0][1]}.", hits[0][0], reference=hits[0][1])
        else:
            raw = hits[0][1]
            zones = [z.strip() for z in re.split(r"\s+et\s+|,|;", raw) if z.strip()]
            add(field, "zone", f"Le devis porte sur : {raw}.", hits[0][0], zone=raw, zones=zones)

    if any(f in missing for f in REQUIRED_FIELDS):
        state = "unreadable" if "amount" in missing else "partial"
    else:
        state = "extracted" if not missing else "partial"
    for field in missing:
        if not any(field in i.message for i in issues):
            issues.append(Issue(code=ErrorCode.EXTRACTION_FAILED.value, document=doc.ref,
                                message=f"estimate field not found: {field}"))
    status = _status(package, prefix, doc.ref, "pdf", state,
                     {"extracted": "Le devis a ete lu entierement.",
                      "partial": "Le devis a ete lu partiellement.",
                      "unreadable": "Le montant du devis n'a pas pu etre lu."}[state],
                     missing_fields=missing, mime_type=doc.mime_type, source_sha256=doc.sha256)
    for i in issues:
        i.evidence_id = status.evidence_id
    return [*evidences, status], issues
