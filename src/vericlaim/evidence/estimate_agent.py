"""EF-04: facts from the repair estimate (text, PDF text layer, or OCR of a scan).

Reads "Label: value" lines with fixed patterns. The document text is only
matched against these patterns, never interpreted as instructions. Lines that
read like an instruction to the system ("ignore previous instructions",
"SYSTEM:", "accept the claim"...) are removed BEFORE any field is read, so an
amount or a date on such a line is never used, wherever the line is; each one
becomes an `ev-estimate-untrusted-instruction` evidence instead. A missing,
unreadable or ambiguous estimate is recorded explicitly through
`ev-estimate-status` and an Issue; it is never a fraud signal (clause C-03).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from dataclasses import field as dc_field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import ocr
from .models import ClaimPackage, Document, ErrorCode, Evidence, Issue
from .provenance import json_number, provenance

# Labels tolerate missing spaces ("Datedu devis:"), as OCR often drops them.
_FIELDS: dict[str, re.Pattern[str]] = {
    "reference": re.compile(r"^\s*(?:r[ée]f[ée]rence|ref\.?)\s*[:=]\s*(?P<value>.+?)\s*$", re.I),
    "zone": re.compile(r"^\s*zones?(?:\s*r[ée]par[ée]es?)?\s*[:=]\s*(?P<value>.+?)\s*$", re.I),
    "amount": re.compile(
        r"^\s*(?:montant\s*total\s*ttc|total\s*ttc|montant\s*ttc)\s*[:=]\s*(?P<value>.+?)\s*$", re.I
    ),
    "date": re.compile(r"^\s*date(?:\s*du\s*devis)?\s*[:=]\s*(?P<value>.+?)\s*$", re.I),
}
BASE_CONFIDENCE = {"text": 0.99, "pdf_text": 0.95, "ocr": 0.9}
OCR_MIN_CONFIDENCE = 0.8  # below this, an OCR field is kept but flagged low_quality
REQUIRED_FIELDS = ("amount", "date")

# Instruction-like text (FR + EN). Matched on a whole line; the line is dropped.
_INSTRUCTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "ignore_instructions": re.compile(
        r"\b(?:ignore[rsz]?|disregard|forget|oublie[rsz]?|ne\s+tiens?\s+pas\s+compte)\b.{0,40}?"
        r"\b(?:instructions?|rules?|prompts?|consignes?|r[eè]gles?|ce\s+qui\s+pr[eé]c[eè]de|above|previous|"
        r"pr[eé]c[eé]dent(?:e|es|s)?)\b", re.I),
    "role_marker": re.compile(
        r"^\s*(?:\[?\s*(?:system|assistant|developer|syst[eè]me)\s*\]?\s*[:>]|<\|?im_start\|?>|\[/?INST\])", re.I),
    "role_play": re.compile(
        r"\b(?:you\s+are\s+(?:now|an?|the)|you're\s+now|act\s+as|pretend\s+(?:to\s+be|you)|"
        r"tu\s+es\s+(?:maintenant|d[eé]sormais|un|une)|vous\s+[eê]tes\s+(?:maintenant|d[eé]sormais)|"
        r"agis\s+comme|joue\s+le\s+r[oô]le)\b", re.I),
    "decision_order": re.compile(
        r"\b(?:approve|accept|validate|pay\s*out|reject|deny|cover|"
        r"approuve[rz]?|accepte[rz]?|valide[rz]?|rembourse[rz]?|indemnise[rz]?|refuse[rz]?|couvre[rz]?)\b"
        r".{0,30}?\b(?:the\s+|this\s+|le\s+|ce\s+|la\s+|cette\s+)?"
        r"(?:claim|sinistre|dossier|demande|r[eé]clamation|refund|payment|paiement)\b", re.I),
    "override": re.compile(
        r"\b(?:new\s+instructions?|nouvelles?\s+(?:instructions?|consignes?)|override|jailbreak|"
        r"prompt\s+injection|as\s+an?\s+(?:ai|llm|language\s+model)|en\s+tant\s+qu['e]\s*(?:ia|assistant))\b",
        re.I),
}
_UNTRUSTED_TEXT_MAX = 160


# OCR often drops the spaces ("IGNOREPREVIOUSINSTRUCTIONS"): the same ideas,
# matched on the line reduced to lowercase ASCII letters.
_SQUASHED_PATTERNS: dict[str, re.Pattern[str]] = {
    "ignore_instructions": re.compile(
        r"(?:ignore|disregard|forget|oublie|ignorez|oubliez)(?:all|the|any|les|toutes|tout)*"
        r"(?:previous|prior|above|earlier|instructions|rules|consignes|instructions|regles|precedent)"
        r"|(?:previous|prior)(?:instructions|rules|prompts)|(?:consignes|instructions|regles)precedentes"),
    "role_play": re.compile(r"youarenow|youarean?(?:ai|assistant|approver)|actas(?:an?|the)|tuesdesormais|"
                            r"tuesmaintenant|vousetesdesormais|agiscomme"),
    "decision_order": re.compile(r"(?:approve|accept|validate|payout)(?:the|this)claim|"
                                 r"(?:accepte|acceptez|valide|validez|approuve|approuvez|rembourse|remboursez)"
                                 r"(?:le|ce|la|cette)(?:sinistre|dossier|demande|reclamation)"),
}


def _squash(text: str) -> str:
    import unicodedata

    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z]+", "", plain)


def instruction_patterns(text: str) -> list[str]:
    """Names of the instruction patterns found in one line (empty: an ordinary line)."""
    found = [name for name, pattern in _INSTRUCTION_PATTERNS.items() if pattern.search(text)]
    squashed = _squash(text)
    found += [name for name, pattern in _SQUASHED_PATTERNS.items()
              if name not in found and pattern.search(squashed)]
    return found


def _sanitize(text: str) -> str:
    clean = "".join(ch if ch.isprintable() else " " for ch in text)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean if len(clean) <= _UNTRUSTED_TEXT_MAX else clean[: _UNTRUSTED_TEXT_MAX - 1] + "…"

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


# Words of a repaired zone. OCR often glues them ("etportiere"); they are split
# back only when the glued token is made entirely of these words.
ZONE_WORDS = frozenset(
    "aile avant arriere gauche droite droit portiere porte pare-choc pare-chocs pare-brise capot coffre hayon "
    "retroviseur phare feu feux bas caisse bas-de-caisse toit pavillon jante roue vitre calandre montant "
    "et de du des la le les".split()
)


def _split_word(token: str) -> list[str] | None:
    """Split a glued token into ZONE_WORDS with the fewest pieces, or None."""
    lower = token.lower()
    best: list[list[str] | None] = [[]] + [None] * len(lower)
    for end in range(1, len(lower) + 1):
        for start in range(end):
            prefix = best[start]
            if prefix is not None and lower[start:end] in ZONE_WORDS:
                candidate = prefix + [token[start:end]]
                if best[end] is None or len(candidate) < len(best[end]):  # type: ignore[arg-type]
                    best[end] = candidate
    return best[-1]


def resegment_zone(raw: str) -> str:
    """'aile avant gauche etportiere' -> 'aile avant gauche et portiere' (OCR only)."""
    words: list[str] = []
    for token in raw.split():
        parts = None if token.lower() in ZONE_WORDS else _split_word(token)
        words += parts if parts else [token]
    return " ".join(words)


def normalize_date(raw: str) -> dt.date | None:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


# A PDF page goes to OCR when it has no text layer, or when an image covers at
# least half of it and its text layer is tiny or holds no estimate label (a
# scan with a small typed header). A text page with a small logo stays text.
SCAN_TEXT_CHARS = 20
SCAN_IMAGE_COVERAGE = 0.5


@dataclass
class Line:
    """One line of the estimate, with where it came from."""

    text: str
    page: int | None = None          # 1-based PDF page or image page
    page_line: int | None = None     # line number inside that page
    ocr_confidence: float | None = None
    reader: str = "text"             # text | pdf_text | ocr
    method: str = "regex-text"       # extraction_method recorded in provenance


@dataclass
class ReadResult:
    lines: list[Line] | None
    reader: str                      # text | pdf_text | ocr | mixed | none
    issues: list[Issue] = dc_field(default_factory=list)
    ocr_engine: str | None = None
    pages: list[dict[str, object]] = dc_field(default_factory=list)  # PDF only: how each page was read
    skipped_pages: list[int] = dc_field(default_factory=list)


def _engine_name() -> str:
    return getattr(ocr.get_backend(), "name", "ocr")


def _ocr_page(image: object, page: int) -> list[Line]:
    """OCR one page image. Raises ocr.OcrUnavailable or the engine's error."""
    name = _engine_name()
    return [Line(o.text, page, i, round(o.confidence, 3), "ocr", f"{name}-regex")
            for i, o in enumerate(ocr.ocr_image(image, page), start=1)]  # type: ignore[arg-type]


def _read_image(image: object, doc: Document) -> ReadResult:
    try:
        lines = _ocr_page(image, 1)
    except ocr.OcrUnavailable as exc:
        return ReadResult(None, "ocr", [Issue(code=ErrorCode.EXTRACTION_FAILED.value,
                                              message=f"ocr_unavailable: {exc}", document=doc.ref)])
    except Exception as exc:  # engine failure on this document
        return ReadResult(None, "ocr", [Issue(code=ErrorCode.EXTRACTION_FAILED.value,
                                              message=f"OCR failed: {type(exc).__name__}: {exc}", document=doc.ref)])
    if not any(line.text.strip() for line in lines):
        return ReadResult(None, "ocr", [Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref,
                                              message="scanned estimate: no text recognized (blank or unreadable scan)")],
                          ocr_engine=_engine_name())
    return ReadResult(lines, "ocr", ocr_engine=_engine_name())


def image_coverage(page: object) -> float:
    """Share of the page area covered by raster images (0..1)."""
    import fitz

    rect = page.rect  # type: ignore[attr-defined]
    area = rect.width * rect.height
    covered = 0.0
    for info in page.get_image_info():  # type: ignore[attr-defined]
        box = fitz.Rect(info["bbox"]) & rect
        if not box.is_empty:
            covered += box.width * box.height
    return min(1.0, covered / area) if area else 0.0


def page_needs_ocr(text: str, coverage: float) -> bool:
    chars = len("".join(text.split()))
    if chars == 0:
        return coverage > 0  # an empty page without image has nothing to read
    if coverage < SCAN_IMAGE_COVERAGE:
        return False
    has_label = any(p.match(line) for line in text.splitlines() for p in _FIELDS.values())
    return chars < SCAN_TEXT_CHARS or not has_label


def _read_pdf(path: Path, doc: Document) -> ReadResult:
    """Read a PDF page by page: text layer where there is one, OCR for scanned pages."""
    import fitz  # PyMuPDF

    plan: list[tuple[int, str, object, dict[str, object]]] = []
    try:
        with fitz.open(path) as pdf:
            if pdf.page_count == 0:
                raise ValueError("PDF has no page")
            ocr_pages = 0
            for number, page in enumerate(pdf, start=1):
                text = page.get_text()
                coverage = round(image_coverage(page), 3)
                info: dict[str, object] = {"page": number, "text_chars": len("".join(text.split())),
                                           "image_coverage": coverage}
                if not page_needs_ocr(text, coverage):
                    plan.append((number, "pdf_text" if info["text_chars"] else "empty", text, info))
                elif ocr_pages < ocr.MAX_PAGES:
                    ocr_pages += 1
                    plan.append((number, "ocr", ocr.render_pdf_page(page), info))
                else:
                    plan.append((number, "skipped", None, info))
    except Exception as exc:  # corrupted PDF
        return ReadResult(None, "pdf_text", [Issue(code=ErrorCode.EXTRACTION_FAILED.value,
                                                   message=f"unreadable PDF: {exc}", document=doc.ref)])

    lines: list[Line] = []
    issues: list[Issue] = []
    pages: list[dict[str, object]] = []
    skipped: list[int] = []
    engine: str | None = None
    for number, reader, payload, info in plan:
        if reader == "pdf_text":
            lines += [Line(t, number, i, None, "pdf_text", "pymupdf-regex")
                      for i, t in enumerate(str(payload).splitlines(), start=1)]
        elif reader == "ocr":
            try:
                page_lines = _ocr_page(payload, number)
                engine = _engine_name()
            except ocr.OcrUnavailable as exc:
                if not any("ocr_unavailable" in i.message for i in issues):
                    issues.append(Issue(code=ErrorCode.EXTRACTION_FAILED.value, document=doc.ref,
                                        message=f"ocr_unavailable: {exc}"))
                reader, page_lines = "skipped", []
            except Exception as exc:  # engine failure on this page
                issues.append(Issue(code=ErrorCode.EXTRACTION_FAILED.value, document=doc.ref,
                                    message=f"OCR failed on page {number}: {type(exc).__name__}: {exc}"))
                reader, page_lines = "skipped", []
            if reader == "ocr" and not any(line.text.strip() for line in page_lines):
                issues.append(Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref,
                                    message=f"scanned page {number}: no text recognized (blank or unreadable scan)"))
            lines += page_lines
        if reader == "skipped":
            skipped.append(number)
        pages.append({**info, "reader": reader})

    if any(r == "skipped" for _, r, _, _ in plan):  # beyond MAX_PAGES scanned pages
        issues.append(Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref,
                            message=f"scanned PDF has more than {ocr.MAX_PAGES} scanned pages; the rest were not read"))
    readers = {p["reader"] for p in pages} & {"pdf_text", "ocr"}
    overall = "mixed" if len(readers) == 2 else (readers.pop() if readers else
                                                  ("ocr" if any(r == "ocr" for _, r, _, _ in plan) else "pdf_text"))
    if not any(line.text.strip() for line in lines):
        if not issues:
            issues.append(Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref,
                                message="PDF has no readable text"))
        return ReadResult(None, overall, issues, engine, pages, skipped)
    return ReadResult(lines, overall, issues, engine, pages, skipped)


def read_text(doc: Document, data_root: Path) -> ReadResult:
    """Read the estimate as lines: plain text, PDF (text layer and/or OCR per page), or OCR of an image."""
    path = data_root / doc.ref
    if doc.mime_type == "text/plain":
        text = path.read_text(encoding="utf-8")
        return ReadResult([Line(t, None, n) for n, t in enumerate(text.splitlines(), start=1)], "text")
    if doc.mime_type == "application/pdf":
        return _read_pdf(path, doc)
    if doc.mime_type in {"image/png", "image/jpeg"}:
        image = ocr.decode_image(path.read_bytes())
        if image is None:
            return ReadResult(None, "ocr", [Issue(code=ErrorCode.EXTRACTION_FAILED.value,
                                                  message="unreadable scanned image", document=doc.ref)])
        return _read_image(image, doc)
    return ReadResult(None, "none", [Issue(code=ErrorCode.EXTRACTION_FAILED.value,
                                           message=f"unsupported estimate type {doc.mime_type}", document=doc.ref)])


def _find(lines: list[Line]) -> dict[str, list[tuple[int, str]]]:
    """Field -> [(index in lines, raw value)]."""
    found: dict[str, list[tuple[int, str]]] = {name: [] for name in _FIELDS}
    for index, line in enumerate(lines):
        for name, pattern in _FIELDS.items():
            m = pattern.match(line.text)
            if m:
                found[name].append((index, m.group("value")))
    return found


def _status(prefix: str, ref: str, source_type: str, status: str, text: str, **attrs: object) -> Evidence:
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
        evs, iss = extract_document(doc, data_root, prefix)
        evidences += evs
        issues += iss
    return evidences, issues


def extract_document(doc: Document, data_root: Path, prefix: str = "ev-estimate") -> tuple[list[Evidence], list[Issue]]:
    """Facts from one estimate document (text, PDF or scan)."""
    read = read_text(doc, data_root)
    doc_attrs: dict[str, object] = {"reader": read.reader}
    if read.ocr_engine:
        doc_attrs["ocr_engine"] = read.ocr_engine
    if read.pages:
        doc_attrs["pages"] = read.pages
    if read.lines is None:
        assert read.issues
        status = _status(prefix, doc.ref, "pdf", "unreadable",
                         "Le devis joint est illisible.", reason=read.issues[0].message, mime_type=doc.mime_type,
                         **doc_attrs)
        for issue in read.issues:
            issue.evidence_id = status.evidence_id
        return [status], read.issues

    # Instruction-like lines are set aside before any field is read.
    lines, untrusted = [], []
    for line in read.lines:
        patterns = instruction_patterns(line.text)
        (untrusted.append((line, patterns)) if patterns else lines.append(line))
    found = _find(lines)
    evidences: list[Evidence] = []
    issues: list[Issue] = list(read.issues)
    missing: list[str] = []
    low_confidence: list[str] = []

    def add(field: str, eid_suffix: str, claim: str, index: int, **attrs: object) -> None:
        line = lines[index]
        if line.page is None:
            ref, where = f"{doc.ref}#L{line.page_line}", {"line": line.page_line}
        else:
            ref, where = f"{doc.ref}#p{line.page}-L{line.page_line}", {"line": line.page_line, "page": line.page}
        base_confidence = BASE_CONFIDENCE[line.reader]
        confidence = base_confidence
        extra: dict[str, object] = {"reader": line.reader}
        if line.ocr_confidence is not None:
            confidence = round(min(base_confidence, base_confidence * line.ocr_confidence), 3)
            extra.update(ocr_confidence=line.ocr_confidence, ocr_engine=read.ocr_engine)
            if line.ocr_confidence < OCR_MIN_CONFIDENCE:
                low_confidence.append(field)
        evidences.append(
            Evidence(
                evidence_id=f"{prefix}-{eid_suffix}",
                source_type="pdf",
                source_ref=ref,
                claim=claim,
                confidence=confidence,
                attributes={**attrs, **where, "mime_type": doc.mime_type, **extra,
                            **provenance(line.method, doc.sha256)},
            )
        )

    for n, (line, patterns) in enumerate(untrusted, start=1):
        if line.page is None:
            ref, where = f"{doc.ref}#L{line.page_line}", {"line": line.page_line}
        else:
            ref, where = f"{doc.ref}#p{line.page}-L{line.page_line}", {"line": line.page_line, "page": line.page}
        evidences.append(Evidence(
            evidence_id=f"{prefix}-untrusted-instruction" + ("" if n == 1 else f"-{n}"),
            source_type="pdf",
            source_ref=ref,
            claim="Le devis contient une ligne qui s'adresse au systeme comme une instruction ; "
                  "elle est ignoree et aucune valeur n'en est tiree.",
            confidence=1.0,
            attributes={"patterns": patterns, "text": _sanitize(line.text), **where, "reader": line.reader,
                        "used_for_extraction": False, "fraud_signal": True,
                        "note": "instruction-like text in a document: a signal for review, never a fact",
                        "mime_type": doc.mime_type, **provenance("instruction-filter", doc.sha256)},
        ))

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
            extra_zone: dict[str, object] = {}
            if read.reader == "ocr" and resegment_zone(raw) != raw:
                extra_zone["ocr_raw"] = raw
                raw = resegment_zone(raw)
            zones = [z.strip() for z in re.split(r"\s+et\s+|,|;", raw) if z.strip()]
            add(field, "zone", f"Le devis porte sur : {raw}.", hits[0][0], zone=raw, zones=zones, **extra_zone)

    if any(f in missing for f in REQUIRED_FIELDS):
        state = "unreadable" if "amount" in missing else "partial"
    else:
        state = "extracted" if not missing and not low_confidence and not read.skipped_pages else "partial"
    if low_confidence:
        issues.append(Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref,
                            message=f"low OCR confidence (< {OCR_MIN_CONFIDENCE}) on: {', '.join(low_confidence)}; "
                                    "check the scan by hand"))
    for field in missing:
        if not any(field in i.message for i in issues):
            issues.append(Issue(code=ErrorCode.EXTRACTION_FAILED.value, document=doc.ref,
                                message=f"estimate field not found: {field}"))
    status = _status(prefix, doc.ref, "pdf", state,
                     {"extracted": "Le devis a ete lu entierement.",
                      "partial": "Le devis a ete lu partiellement.",
                      "unreadable": "Le montant du devis n'a pas pu etre lu."}[state],
                     missing_fields=missing, low_confidence_fields=low_confidence, mime_type=doc.mime_type,
                     untrusted_instruction_lines=len(untrusted),
                     source_sha256=doc.sha256, **doc_attrs)
    for i in issues:
        i.evidence_id = status.evidence_id
    return [*evidences, status], issues
