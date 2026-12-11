"""Show the source of each evidence: estimate lines and annotated images.

These views read the attachments again, for the person reviewing the claim. The
decision never uses them: the arbiter only reads the EvidenceStore.
"""

from __future__ import annotations

import html
from hashlib import sha256
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from vericlaim.evidence.estimate_agent import read_text
from vericlaim.evidence.image_agent import ImageRejected, rasterize, sanitize_svg
from vericlaim.evidence.intake import MAX_FILE_BYTES, sniff
from vericlaim.evidence.models import Document

from .views import by_id

DAMAGE_COLOR = (196, 48, 43)    # RGB, the fraud-review red of the interface
VEHICLE_COLOR = (36, 87, 245)   # accent blue


def documents(case: dict[str, Any], kind: str | None = None) -> list[Document]:
    docs = [Document(**d) for d in case["store"].get("documents", [])]
    return [d for d in docs if kind is None or d.kind == kind]


def evidences_of(case: dict[str, Any], doc: Document) -> list[dict[str, Any]]:
    """Evidence extracted from one document (its source_ref starts with the document ref)."""
    return [e for e in case["store"].get("evidences", [])
            if e["source_ref"] == doc.ref or e["source_ref"].startswith(doc.ref + "#")]


def estimate_lines(case: dict[str, Any], doc: Document, data_root: Path) -> dict[str, Any]:
    """The estimate as lines, each with the evidence read from it and the value to highlight."""
    read = read_text(doc, data_root)
    found: dict[tuple[int | None, int | None], list[dict[str, Any]]] = {}
    for item in evidences_of(case, doc):
        a = item.get("attributes", {})
        if a.get("line") is not None:
            found.setdefault((a.get("page"), a["line"]), []).append(item)
    lines = []
    for line in read.lines or []:
        hits = found.get((line.page, line.page_line), [])
        values = []
        for item in hits:
            a = item["attributes"]
            raw = a.get("raw") or a.get("reference") or a.get("zone") or a.get("ocr_raw")
            if raw is None and a.get("estimate_date"):
                raw = next((t for t in line.text.split() if any(ch.isdigit() for ch in t)), None)
            if raw:
                values.append(str(raw))
        lines.append({"page": line.page, "line": line.page_line, "text": line.text, "reader": line.reader,
                      "ocr_confidence": line.ocr_confidence,
                      "evidence_ids": [h["evidence_id"] for h in hits], "values": values})
    return {"reader": read.reader, "ocr_engine": read.ocr_engine, "lines": lines,
            "issues": [i.message for i in read.issues]}


def highlight(text: str, values: list[str]) -> str:
    """HTML of one line with the extracted values marked (text escaped)."""
    out = html.escape(text)
    for value in sorted(set(values), key=len, reverse=True):
        escaped = html.escape(value)
        if escaped and escaped in out:
            out = out.replace(escaped, f"<mark>{escaped}</mark>", 1)
    return out


def _box(image: np.ndarray, box: list[float], color: tuple[int, int, int], label: str, scale: float = 1.0) -> None:
    x0, y0, x1, y1 = (int(round(v * scale)) for v in box)
    thickness = max(2, image.shape[1] // 300)
    cv2.rectangle(image, (x0, y0), (x1, y1), color, thickness)
    if label:
        size = max(0.5, image.shape[1] / 1600)
        (w, h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, size, 1)
        top = max(0, y0 - h - 8)
        cv2.rectangle(image, (x0, top), (x0 + w + 8, top + h + 8), color, -1)
        cv2.putText(image, label, (x0 + 4, top + h + 3), cv2.FONT_HERSHEY_SIMPLEX, size, (255, 255, 255), 1,
                    cv2.LINE_AA)


def annotated_image(case: dict[str, Any], doc: Document, data_root: Path) -> tuple[np.ndarray | None, str]:
    """RGB image with the damage boxes the image agent found, and a caption."""
    items = [e for e in evidences_of(case, doc) if not e["evidence_id"].startswith("ev-image-reuse-")]
    a = items[0]["attributes"] if items else {}
    data = (data_root / doc.ref).read_bytes()
    if doc.mime_type == "image/svg+xml":
        try:
            sanitized = sanitize_svg(data)
            image = cv2.cvtColor(rasterize(sanitized), cv2.COLOR_BGR2RGB)
        except ImageRejected as exc:
            return None, f"Image refusée : {exc.message}"
        scale = image.shape[1] / sanitized.width
        if a.get("vehicle_bbox"):
            _box(image, a["vehicle_bbox"], VEHICLE_COLOR, "vehicule", scale)
        if a.get("bbox"):
            _box(image, a["bbox"], DAMAGE_COLOR, f"dommage {a.get('severity', '')}".strip(), scale)
        caption = items[0]["claim"] if items else "Aucune analyse pour cette image."
        return image, caption
    decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if decoded is None:
        return None, "La photo n'a pas pu être décodée."
    image = cv2.cvtColor(decoded, cv2.COLOR_BGR2RGB)
    for d in a.get("detections") or []:
        _box(image, d["bbox"], DAMAGE_COLOR, f"{d['label']} {d['confidence']:.2f}")
    if a.get("status") == "analyzed":
        caption = items[0]["claim"] + f" (modèle {a.get('model')}, seuil {a.get('confidence_threshold')})"
    else:
        caption = items[0]["claim"] if items else "Aucune analyse pour cette photo."
        if a.get("reason"):
            caption += f" Raison : {a['reason']}."
    return image, caption


def reuse_matches(case: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for evidence_id, item in by_id(case).items():
        if "-reuse-" not in evidence_id:
            continue
        a = item["attributes"]
        rows.append({"evidence_id": evidence_id, "Pièce": item["source_ref"],
                     "Dossier antérieur": a.get("earlier_claim_id"), "Pièce antérieure": a.get("earlier_document"),
                     "Correspondance": a.get("match_type"), "Distance pHash": a.get("hamming_distance"),
                     "Signal de fraude": "oui" if evidence_id.startswith("ev-image-reuse-") else "non (devis)"})
    return rows


def photo_preview(data_root: Path, ref: str, expected_sha: str | None) -> tuple[np.ndarray | None, str]:
    """Display a recorded photo without trusting paths or changed files in the workspace."""
    try:
        path = (data_root / ref).resolve()
        if not ref or not path.is_relative_to(data_root.resolve()) or not path.is_file():
            return None, "Photo indisponible."
        with path.open("rb") as source:
            data = source.read(MAX_FILE_BYTES + 1)
        if not data or len(data) > MAX_FILE_BYTES:
            return None, "Photo illisible."
        if expected_sha and sha256(data).hexdigest() != expected_sha:
            return None, "Le fichier a changé depuis l’analyse."
        kind, mime = sniff(data)
        if kind != "image":
            return None, "Photo illisible."
        if mime == "image/svg+xml":
            pixels = rasterize(sanitize_svg(data))
        else:
            pixels = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if pixels is not None:
            return cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB), ""
    except (OSError, ValueError, RuntimeError, ImageRejected, cv2.error):
        pass
    return None, "Photo illisible."
