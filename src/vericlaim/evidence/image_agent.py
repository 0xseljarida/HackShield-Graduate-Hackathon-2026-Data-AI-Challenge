"""EF-05: damage evidence from the claim images.

The synthetic SVGs describe their damage in words (<title>, <desc>, <text>).
Reading that text would be cheating and an SVG can carry code, so each SVG is:

1. parsed with defusedxml (DTD and entities refused) and sanitized with a
   whitelist: only drawing elements and presentation attributes are kept;
   text, scripts, foreignObject, event handlers and external references go;
2. rasterized with resvg (pure pip wheel, no native Cairo needed);
3. analysed with OpenCV: the vehicle body is located, then strongly
   saturated red areas (the damage marking) are segmented in HSV.

The result is a geometric observation (view, region, bbox, area, severity)
with a heuristic confidence.

Raster photos (PNG/JPEG, e.g. VehiDE) go to the YOLO11n damage detector
trained on VehiDE (`vision_model.py`): each detection gives a damage class,
a box and a confidence. Without the optional model they are recorded as
unsupported, with an explicit issue, for human review.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring as safe_fromstring

from .models import ClaimPackage, Document, ErrorCode, Evidence, Issue
from .provenance import provenance

SVG_NS = "http://www.w3.org/2000/svg"
MAX_ELEMENTS = 2000
MAX_CANVAS = 8192
RENDER_WIDTH = 800
METHOD = "svg-sanitize+resvg+opencv-hsv"

ALLOWED_TAGS = {
    "svg", "g", "defs", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "linearGradient", "radialGradient", "stop", "clipPath",
}
ALLOWED_ATTRS = {
    "xmlns", "width", "height", "viewBox", "preserveAspectRatio", "id", "x", "y", "x1", "y1", "x2", "y2",
    "cx", "cy", "r", "rx", "ry", "d", "points", "transform", "fill", "fill-opacity", "fill-rule",
    "stroke", "stroke-width", "stroke-opacity", "stroke-dasharray", "stroke-linecap", "stroke-linejoin",
    "opacity", "offset", "stop-color", "stop-opacity", "gradientUnits", "gradientTransform", "clip-path",
    "clipPathUnits",
}


class ImageRejected(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Sanitized:
    svg: str
    width: float
    height: float
    removed_elements: int
    removed_attributes: int


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _safe_value(value: str) -> bool:
    """Only local references such as url(#grad) are allowed."""
    for ref in re.findall(r"url\(\s*([^)]*)\)", value):
        if not ref.strip().strip("'\"").startswith("#"):
            return False
    return "javascript:" not in value.lower()


def _dimension(root: ET.Element) -> tuple[float, float]:
    vb = root.get("viewBox")
    try:
        if vb:
            _, _, w, h = (float(v) for v in re.split(r"[\s,]+", vb.strip()))
        else:
            w = float(re.sub(r"px$", "", root.get("width", "")))
            h = float(re.sub(r"px$", "", root.get("height", "")))
    except ValueError as exc:
        raise ImageRejected(ErrorCode.LOW_QUALITY, f"SVG has no usable size: {exc}") from exc
    if not (0 < w <= MAX_CANVAS and 0 < h <= MAX_CANVAS):
        raise ImageRejected(ErrorCode.LOW_QUALITY, f"SVG canvas out of bounds: {w}x{h}")
    return w, h


def sanitize_svg(data: bytes) -> Sanitized:
    try:
        root = safe_fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as exc:
        raise ImageRejected(ErrorCode.INVALID_INPUT, f"forbidden XML construct: {type(exc).__name__}") from exc
    except ET.ParseError as exc:
        raise ImageRejected(ErrorCode.LOW_QUALITY, f"malformed SVG: {exc}") from exc
    if _local(root.tag) != "svg":
        raise ImageRejected(ErrorCode.INVALID_INPUT, "root element is not <svg>")
    total = sum(1 for _ in root.iter())
    if total > MAX_ELEMENTS:
        raise ImageRejected(ErrorCode.LOW_QUALITY, f"SVG has too many elements ({total})")
    width, height = _dimension(root)

    removed_el = removed_attr = 0

    def clean(node: ET.Element) -> None:
        nonlocal removed_el, removed_attr
        for child in list(node):
            if _local(child.tag) not in ALLOWED_TAGS:
                removed_el += 1 + sum(1 for _ in child.iter()) - 1
                node.remove(child)
                continue
            clean(child)
        node.text = None
        for child in node:
            child.tail = None
        for name in list(node.attrib):
            local = _local(name)
            if local not in ALLOWED_ATTRS or not _safe_value(node.attrib[name]):
                del node.attrib[name]
                removed_attr += 1

    clean(root)
    root.set("width", str(width))
    root.set("height", str(height))
    ET.register_namespace("", SVG_NS)
    return Sanitized(ET.tostring(root, encoding="unicode"), width, height, removed_el, removed_attr)


def rasterize(sanitized: Sanitized) -> np.ndarray:
    import resvg_py

    scale = RENDER_WIDTH / sanitized.width
    try:
        png = resvg_py.svg_to_bytes(
            svg_string=sanitized.svg,
            width=RENDER_WIDTH,
            height=max(1, round(sanitized.height * scale)),
            skip_system_fonts=True,
            background="#ffffff",
        )
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:  # resvg raises ValueError, or a Rust panic (BaseException)
        raise ImageRejected(ErrorCode.LOW_QUALITY, f"SVG could not be rendered: {exc}") from exc
    image = cv2.imdecode(np.frombuffer(bytes(png), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ImageRejected(ErrorCode.LOW_QUALITY, "rendered image could not be decoded")
    return image


@dataclass(frozen=True)
class Analysis:
    damage_detected: bool
    severity: str
    view: str
    region: str | None
    bbox: list[float] | None  # x0, y0, x1, y1 in SVG user units
    damage_area_ratio: float
    vehicle_bbox: list[float] | None
    mask: np.ndarray


def _largest_bbox(mask: np.ndarray, min_area: int) -> tuple[int, int, int, int] | None:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= min_area]
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return x0, y0, x1, y1


def analyze_image(image: np.ndarray, width: float, height: float) -> Analysis:
    h_px, w_px = image.shape[:2]
    sx, sy = width / w_px, height / h_px
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]

    # Damage marking: saturated red (hue wraps around 0 in OpenCV's 0-179 range).
    red = (((hue <= 8) | (hue >= 170)) & (sat >= 110) & (val >= 90)).astype(np.uint8) * 255
    kernel = np.ones((5, 5), np.uint8)
    red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, kernel)
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, kernel)

    # Vehicle body: dark outlines and wheels (low value), the background is light.
    dark = (val < 110).astype(np.uint8) * 255
    dark = cv2.dilate(dark, kernel)
    vehicle = _largest_bbox(dark, min_area=200)

    min_damage = int(0.0015 * w_px * h_px)
    damage = _largest_bbox(red, min_area=min_damage)
    red_area = int(np.count_nonzero(red))

    vehicle_area = (vehicle[2] - vehicle[0]) * (vehicle[3] - vehicle[1]) if vehicle else w_px * h_px
    ratio = round(red_area / max(1, vehicle_area), 4) if damage else 0.0

    view = "unknown"
    if vehicle:
        aspect = (vehicle[2] - vehicle[0]) / max(1, vehicle[3] - vehicle[1])
        view = "side" if aspect >= 2.6 else "front_or_rear"

    region = None
    if damage and vehicle:
        cx = (damage[0] + damage[2]) / 2
        cy = (damage[1] + damage[3]) / 2
        rx = (cx - vehicle[0]) / max(1, vehicle[2] - vehicle[0])
        ry = (cy - vehicle[1]) / max(1, vehicle[3] - vehicle[1])
        horiz = "gauche" if rx < 1 / 3 else ("centre" if rx < 2 / 3 else "droite")
        vert = "haut" if ry < 1 / 3 else ("milieu" if ry < 2 / 3 else "bas")
        region = f"{horiz}-{vert}"

    if not damage:
        severity = "none"
    elif ratio < 0.03:
        severity = "minor"
    elif ratio < 0.15:
        severity = "moderate"
    else:
        severity = "severe"

    def to_units(box: tuple[int, int, int, int] | None) -> list[float] | None:
        if box is None:
            return None
        return [round(box[0] * sx, 1), round(box[1] * sy, 1), round(box[2] * sx, 1), round(box[3] * sy, 1)]

    return Analysis(
        damage_detected=damage is not None,
        severity=severity,
        view=view,
        region=region,
        bbox=to_units(damage),
        damage_area_ratio=ratio,
        vehicle_bbox=to_units(vehicle),
        mask=red,
    )


def analyze_svg(data: bytes) -> tuple[Sanitized, Analysis]:
    sanitized = sanitize_svg(data)
    image = rasterize(sanitized)
    return sanitized, analyze_image(image, sanitized.width, sanitized.height)


def _slug(ref: str) -> str:
    stem = Path(ref).stem.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", stem).strip("-")
    return slug or "image"


def extract_images(package: ClaimPackage, data_root: Path) -> tuple[list[Evidence], list[Issue]]:
    evidences: list[Evidence] = []
    issues: list[Issue] = []
    seen: set[str] = set()
    for doc in package.documents:
        if doc.kind != "image":
            continue
        eid = f"ev-image-{_slug(doc.ref)}"
        while eid in seen:
            eid += "-x"
        seen.add(eid)
        evidences.append(_extract_one(doc, eid, data_root, issues))
    return evidences, issues


def _extract_one(doc: Document, eid: str, data_root: Path, issues: list[Issue]) -> Evidence:
    base: dict[str, Any] = {"mime_type": doc.mime_type, **provenance(METHOD, doc.sha256)}
    if doc.mime_type in {"image/png", "image/jpeg"}:
        return _extract_photo(doc, eid, data_root, issues)
    if doc.mime_type != "image/svg+xml":
        issues.append(Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref, evidence_id=eid,
                            message=f"unsupported image type {doc.mime_type}; human review"))
        return Evidence(evidence_id=eid, source_type="image", source_ref=doc.ref, confidence=0.0,
                        claim="La photo n'a pas pu etre analysee automatiquement.",
                        attributes={"status": "unsupported", "damage_detected": None, **base})
    try:
        sanitized, result = analyze_svg((data_root / doc.ref).read_bytes())
    except ImageRejected as exc:
        issues.append(Issue(code=exc.code.value, document=doc.ref, evidence_id=eid, message=exc.message))
        return Evidence(evidence_id=eid, source_type="image", source_ref=doc.ref, confidence=0.0,
                        claim="L'image n'a pas pu etre analysee.",
                        attributes={"status": "rejected", "reason": exc.message, "damage_detected": None, **base})

    if result.damage_detected:
        text = f"L'image montre une zone endommagee ({result.severity}), region {result.region} du vehicule, vue {result.view}."
    else:
        text = f"L'image ne montre pas de dommage visible (vue {result.view})."
    return Evidence(
        evidence_id=eid,
        source_type="image",
        source_ref=f"{doc.ref}#bbox={','.join(map(str, result.bbox))}" if result.bbox else doc.ref,
        claim=text,
        confidence=0.85 if result.damage_detected else 0.8,
        attributes={
            "status": "analyzed",
            "damage_detected": result.damage_detected,
            "severity": result.severity,
            "view": result.view,
            "region": result.region,
            "bbox": result.bbox,
            "vehicle_bbox": result.vehicle_bbox,
            "damage_area_ratio": result.damage_area_ratio,
            "sanitization": {
                "removed_elements": sanitized.removed_elements,
                "removed_attributes": sanitized.removed_attributes,
            },
            **base,
        },
    )


def _photo_severity(detections: list[Any], width: int, height: int) -> tuple[str, float]:
    """Severity from the share of the photo covered by damage boxes (an approximation)."""
    if not detections:
        return "none", 0.0
    mask = np.zeros((min(height, 1000), min(width, 1000)), np.uint8)
    sx, sy = mask.shape[1] / width, mask.shape[0] / height
    for d in detections:
        x0, y0, x1, y1 = d.bbox
        mask[int(y0 * sy):int(np.ceil(y1 * sy)), int(x0 * sx):int(np.ceil(x1 * sx))] = 1
    ratio = round(float(mask.mean()), 4)
    severe_class = any(d.cls in {"mat_bo_phan", "vo_kinh"} for d in detections)
    if ratio >= 0.25:
        return "severe", ratio
    if ratio >= 0.05 or severe_class:
        return "moderate", ratio
    return "minor", ratio


def _extract_photo(doc: Document, eid: str, data_root: Path, issues: list[Issue]) -> Evidence:
    """Real photo: YOLO11n fine-tuned on VehiDE, or an explicit issue when the model is unavailable."""
    from . import vision_model

    detector, reason = vision_model.get_detector()
    if detector is None:
        base = {"mime_type": doc.mime_type, **provenance("yolo11n-vehide", doc.sha256)}
        issues.append(Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref, evidence_id=eid,
                            message=f"vision_unavailable: {reason}; human review"))
        return Evidence(evidence_id=eid, source_type="image", source_ref=doc.ref, confidence=0.0,
                        claim="La photo n'a pas pu etre analysee automatiquement.",
                        attributes={"status": "unsupported", "damage_detected": None, "reason": reason, **base})
    image = cv2.imdecode(np.frombuffer((data_root / doc.ref).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        issues.append(Issue(code=ErrorCode.LOW_QUALITY.value, document=doc.ref, evidence_id=eid,
                            message="photo could not be decoded"))
        return Evidence(evidence_id=eid, source_type="image", source_ref=doc.ref, confidence=0.0,
                        claim="La photo n'a pas pu etre lue.",
                        attributes={"status": "rejected", "damage_detected": None, "mime_type": doc.mime_type,
                                    **provenance("yolo11n-vehide", doc.sha256)})
    height, width = image.shape[:2]
    try:
        detections = detector.detect(image)
    except Exception as exc:  # inference failure
        issues.append(Issue(code=ErrorCode.EXTRACTION_FAILED.value, document=doc.ref, evidence_id=eid,
                            message=f"vision model failed: {type(exc).__name__}: {exc}"))
        return Evidence(evidence_id=eid, source_type="image", source_ref=doc.ref, confidence=0.0,
                        claim="La photo n'a pas pu etre analysee automatiquement.",
                        attributes={"status": "unsupported", "damage_detected": None, "mime_type": doc.mime_type,
                                    **provenance("yolo11n-vehide", doc.sha256)})
    severity, ratio = _photo_severity(detections, width, height)
    counts: dict[str, int] = {}
    for d in detections:
        counts[d.label] = counts.get(d.label, 0) + 1
    if detections:
        top = detections[0]
        kinds = ", ".join(f"{n} x {label}" for label, n in counts.items())
        text = f"La photo montre des dommages detectes par le modele ({kinds}), gravite estimee {severity}."
        ref = f"{doc.ref}#bbox={','.join(map(str, top.bbox))}"
        confidence = top.confidence
    else:
        text = "Le modele ne detecte aucun dommage sur la photo."
        ref = doc.ref
        confidence = 0.5  # absence of detection is weak evidence (recall is limited)
    return Evidence(
        evidence_id=eid,
        source_type="image",
        source_ref=ref,
        claim=text,
        confidence=round(confidence, 3),
        attributes={
            "status": "analyzed",
            "damage_detected": bool(detections),
            "severity": severity,
            "damage_area_ratio": ratio,
            "bbox": list(detections[0].bbox) if detections else None,
            "damage_classes": counts,
            "detections": [{"class": d.cls, "label": d.label, "confidence": d.confidence, "bbox": list(d.bbox)}
                           for d in detections],
            "image_size": [width, height],
            "model": vision_model.MODEL_NAME,
            "model_weights_sha256": detector.weights_sha256,
            "confidence_threshold": vision_model.CONF_THRESHOLD,
            "mime_type": doc.mime_type,
            **provenance("yolo11n-vehide", doc.sha256),
        },
    )
