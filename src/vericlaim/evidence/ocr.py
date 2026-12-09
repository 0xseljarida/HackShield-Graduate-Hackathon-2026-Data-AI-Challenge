"""OCR for scanned repair estimates (PDF without text layer, PNG, JPEG).

The OCR engine is pluggable: `get_backend()` returns the configured backend,
or None when no engine is installed. The default is RapidOCR (ONNX models
shipped in the pip wheel, works offline, no system install). Set
`VERICLAIM_OCR=none` to disable OCR; a scanned estimate then gives an
explicit `ocr_unavailable` issue instead of a crash.

OCR output is only text: it is matched against fixed patterns by the
estimate agent and never interpreted as instructions.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

import numpy as np

MAX_PAGES = 5          # OCR at most this many pages of a scanned PDF
RENDER_DPI = 200       # rasterization of scanned PDF pages
MAX_SIDE = 2400        # larger images are downscaled before OCR


@dataclass(frozen=True)
class OcrLine:
    text: str
    confidence: float
    page: int


class OcrBackend(Protocol):
    name: str

    def recognize(self, image: np.ndarray) -> list[tuple[list[list[float]], str, float]]:
        """Return (box, text, confidence) for each text region of a BGR image."""


class OcrUnavailable(RuntimeError):
    """No OCR engine is installed or OCR was disabled."""


class RapidOcrBackend:
    name = "rapidocr-onnxruntime"

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR  # imported lazily: heavy

        self._engine = RapidOCR()

    def recognize(self, image: np.ndarray) -> list[tuple[list[list[float]], str, float]]:
        result, _ = self._engine(image)
        return [(box, str(text), float(score)) for box, text, score in (result or [])]


_backend: OcrBackend | None = None
_backend_loaded = False


def get_backend() -> OcrBackend | None:
    """The configured OCR backend, created once; None if OCR is unavailable."""
    global _backend, _backend_loaded
    if _backend_loaded:
        return _backend
    _backend_loaded = True
    choice = os.environ.get("VERICLAIM_OCR", "rapidocr").strip().lower()
    if choice in {"none", "off", "0", ""}:
        _backend = None
    else:
        try:
            _backend = RapidOcrBackend()
        except Exception:  # engine not installed or models unreadable
            _backend = None
    return _backend


def set_backend(backend: OcrBackend | None) -> None:
    """Force a backend (tests, or another engine such as Tesseract)."""
    global _backend, _backend_loaded
    _backend, _backend_loaded = backend, True


def reset_backend() -> None:
    global _backend, _backend_loaded
    _backend, _backend_loaded = None, False


def decode_image(data: bytes) -> np.ndarray | None:
    import cv2

    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    return image if image is not None and image.size else None


def skew_angle(image: np.ndarray) -> float:
    """Median angle of the text lines, in degrees (0 when no line is found).

    Noise is removed first, then letters are smeared horizontally into line
    blobs; each long blob gives one angle.
    """
    import cv2

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    gray = cv2.medianBlur(gray, 5)
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    blobs = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (31, 3)))
    contours, _ = cv2.findContours(blobs, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    angles = []
    for contour in contours:
        (_, _), (w, h), angle = cv2.minAreaRect(contour)
        if max(w, h) > 100 and max(w, h) > 5 * min(w, h):
            angles.append(((angle + 45) % 90) - 45)  # OpenCV conventions differ; fold to [-45, 45)
    return float(np.median(angles)) if angles else 0.0


def prepare(image: np.ndarray) -> np.ndarray:
    """Downscale very large scans and straighten a slight rotation."""
    import cv2

    height, width = image.shape[:2]
    scale = MAX_SIDE / max(height, width)
    if scale < 1:
        image = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    angle = skew_angle(image)
    if 0.3 < abs(angle) <= 10:
        center = (image.shape[1] / 2, image.shape[0] / 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        image = cv2.warpAffine(image, matrix, (image.shape[1], image.shape[0]),
                               flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))
    return image


def group_lines(regions: list[tuple[list[list[float]], str, float]], page: int) -> list[OcrLine]:
    """Merge the text regions of one page into reading-order lines.

    Two regions are on the same line when their centres are closer than half a
    text height. The height comes from the box sides, not its y-extent, so a
    slightly tilted line does not swallow its neighbours.
    """
    boxes = []
    for box, text, score in regions:
        if not text.strip():
            continue
        (x0, y0), (_, y1), (_, y2), (x3, y3) = box[:4]
        height = max(1.0, (abs(y3 - y0) + abs(y2 - y1)) / 2)
        center = sum(p[1] for p in box[:4]) / 4
        boxes.append((center, height, min(x0, x3), text.strip(), score))
    boxes.sort(key=lambda b: (b[0], b[2]))
    rows: list[list[tuple[float, float, float, str, float]]] = []
    for box in boxes:
        if rows:
            last = rows[-1][-1]
            if abs(box[0] - last[0]) < 0.5 * min(box[1], last[1]):
                rows[-1].append(box)
                continue
        rows.append([box])
    lines = []
    for row in rows:
        row.sort(key=lambda b: b[2])
        lines.append(OcrLine(" ".join(b[3] for b in row), min(b[4] for b in row), page))
    return lines


def ocr_image(image: np.ndarray, page: int = 1) -> list[OcrLine]:
    backend = get_backend()
    if backend is None:
        raise OcrUnavailable("no OCR engine available (install rapidocr-onnxruntime)")
    return group_lines(backend.recognize(prepare(image)), page)


def render_pdf_page(page: object) -> np.ndarray:
    """PyMuPDF page -> BGR array at RENDER_DPI."""
    import cv2

    pix = page.get_pixmap(dpi=RENDER_DPI, alpha=False)  # type: ignore[attr-defined]
    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR) if pix.n == 3 else cv2.cvtColor(rgb, cv2.COLOR_GRAY2BGR)
