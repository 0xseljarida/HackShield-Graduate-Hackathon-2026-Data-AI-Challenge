"""Damage detector for real vehicle photos (PNG/JPEG).

YOLO11n fine-tuned on VehiDE (7 damage classes), run with Ultralytics
(AGPL-3.0, optional: requirements-vision.txt). Weights are looked up in
`VERICLAIM_VISION_WEIGHTS`, then `models/yolo11n-vehide.pt` at the
repository root. When Ultralytics or the weights are missing, `get_detector()`
returns None with a reason and the image agent records an explicit issue
instead of crashing.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .vehide import CLASS_LABELS, CLASSES

DEFAULT_WEIGHTS = Path(__file__).resolve().parents[3] / "models" / "yolo11n-vehide.pt"
CONF_THRESHOLD = 0.25
IMGSZ = 640
MODEL_NAME = "yolo11n-vehide"


@dataclass(frozen=True)
class Detection:
    cls: str            # dataset class (tray_son, mop_lom, ...)
    label: str          # English label (scratch (paint), dent, ...)
    confidence: float
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1 in image pixels


class Detector:
    def __init__(self, weights: Path) -> None:
        from ultralytics import YOLO

        self.weights = weights
        self.weights_sha256 = hashlib.sha256(weights.read_bytes()).hexdigest()
        self._model = YOLO(str(weights), task="detect")
        names = getattr(self._model, "names", {})
        if [names[i] for i in sorted(names)] != CLASSES:
            raise ValueError(f"weights classes {names} do not match VehiDE classes")

    def detect(self, image: np.ndarray) -> list[Detection]:
        result = self._model.predict(image, imgsz=IMGSZ, conf=CONF_THRESHOLD, verbose=False, device="cpu"
                                     if os.environ.get("VERICLAIM_VISION_DEVICE") == "cpu" else None)[0]
        detections = []
        for box, conf, cls in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist()):
            name = CLASSES[int(cls)]
            detections.append(Detection(name, CLASS_LABELS[name], round(float(conf), 3),
                                        tuple(round(float(v), 1) for v in box)))  # type: ignore[arg-type]
        return sorted(detections, key=lambda d: -d.confidence)


_detector: Detector | None = None
_reason: str | None = None
_loaded = False


def weights_path() -> Path:
    env = os.environ.get("VERICLAIM_VISION_WEIGHTS")
    return Path(env) if env else DEFAULT_WEIGHTS


def get_detector() -> tuple[Detector | None, str | None]:
    """(detector, None) or (None, reason it is unavailable). Loaded once."""
    global _detector, _reason, _loaded
    if _loaded:
        return _detector, _reason
    _loaded = True
    path = weights_path()
    if os.environ.get("VERICLAIM_VISION", "").lower() in {"none", "off", "0"}:
        _reason = "vision model disabled (VERICLAIM_VISION=none)"
    elif not path.is_file():
        _reason = f"vision weights not found: {path.name} (see README, 'Vision on real photos')"
    else:
        try:
            _detector = Detector(path)
        except ImportError:
            _reason = "ultralytics is not installed (pip install -r requirements-vision.txt)"
        except Exception as exc:  # unreadable or incompatible weights
            _reason = f"vision model could not be loaded: {type(exc).__name__}: {exc}"
    return _detector, _reason


def set_detector(detector: object | None, reason: str | None = None) -> None:
    """Force a detector (tests) or its absence."""
    global _detector, _reason, _loaded
    _detector, _reason, _loaded = detector, reason, True  # type: ignore[assignment]


def reset_detector() -> None:
    global _detector, _reason, _loaded
    _detector, _reason, _loaded = None, None, False
