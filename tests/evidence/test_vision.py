"""EF-05 on real photos: VehiDE conversion, matching helpers and the photo branch of the image agent.

Fast: no dataset and no GPU needed. The test with the trained model is skipped
when the weights, Ultralytics or data/vehide/ are missing.
"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from vericlaim.evidence import vehide, vision_model
from vericlaim.evidence.image_agent import extract_images
from vericlaim.evidence.store import build_evidence_store
from vericlaim.evidence.validation import validate_claim
from vericlaim.evidence.vision_model import Detection

from .helpers import REPO_ROOT, SCHEMA, DataCopyTestCase


def photo(seed: int = 3, size: tuple[int, int] = (480, 640)) -> bytes:
    """A colourful random picture: classified as a photo, not as a scanned page."""
    rng = np.random.default_rng(seed)
    image = rng.integers(0, 255, (*size, 3), dtype=np.uint8)
    image[:, :, 2] = 180
    ok, buf = cv2.imencode(".jpg", image)
    assert ok
    return buf.tobytes()


class ViaConversionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "vehide"
        train_dir = self.root / "image" / "image"
        val_dir = self.root / "validation" / "validation"
        train_dir.mkdir(parents=True)
        val_dir.mkdir(parents=True)
        train, val = {}, {}
        for i in range(20):
            name = f"t{i:02d}.jpg"
            cv2.imwrite(str(train_dir / name), np.full((100, 200, 3), 128, np.uint8))
            train[name] = {"name": name, "regions": [
                {"all_x": [-10, 50, 50, -10], "all_y": [10, 10, 60, 60], "class": "mop_lom"},   # clipped at 0
                {"all_x": [100, 101], "all_y": [5, 5], "class": "rach"},                     # degenerate: dropped
                {"all_x": [10, 20, 20], "all_y": [10, 10, 20], "class": "unknown_class"},     # unknown: dropped
            ]}
        for i in range(4):
            name = f"v{i}.jpg"
            cv2.imwrite(str(val_dir / name), np.full((100, 200, 3), 128, np.uint8))
            val[name] = {"name": name, "regions": [{"all_x": [0, 200, 200, 0], "all_y": [0, 0, 100, 100],
                                                    "class": "vo_kinh"}]}
        (self.root / "0Train_via_annos.json").write_text(json.dumps(train), encoding="utf-8")
        (self.root / "0Val_via_annos.json").write_text(json.dumps(val), encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_build_yolo_layout_labels_and_split(self) -> None:
        counts = vehide.build_yolo(self.root)
        self.assertEqual(counts["test"]["images"], 2)          # 10 % of 20, carved from train
        self.assertEqual(counts["train"]["images"], 18)
        self.assertEqual(counts["val"]["images"], 4)           # official validation folder
        self.assertEqual(counts["train"]["per_class"]["mop_lom"], 18)
        self.assertEqual(counts["train"]["per_class"]["rach"], 0)
        labels = self.root / "yolo" / "labels"
        found = [labels / s / "t00.txt" for s in ("train", "test") if (labels / s / "t00.txt").is_file()]
        label = found[0].read_text(encoding="utf-8").split()
        self.assertEqual(label, ["1", "0.125000", "0.350000", "0.250000", "0.500000"])
        split = json.loads((self.root / "yolo" / "split.json").read_text(encoding="utf-8"))
        self.assertFalse(set(split["splits"]["test"]) & set(split["splits"]["train"]))
        self.assertIn("names:\n  0: tray_son", (self.root / "yolo" / "data.yaml").read_text(encoding="utf-8"))

    def test_split_is_deterministic(self) -> None:
        records = vehide.load_via(self.root / "0Train_via_annos.json", self.root / "image" / "image")
        first = [r.name for r in vehide.split_train_test(records)[1]]
        second = [r.name for r in vehide.split_train_test(list(reversed(records)))[1]]
        self.assertEqual(sorted(first), sorted(second))


class MatchingTests(unittest.TestCase):
    def test_iou(self) -> None:
        self.assertAlmostEqual(vehide.iou((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)
        self.assertAlmostEqual(vehide.iou((0, 0, 10, 10), (5, 0, 15, 10)), 1 / 3)
        self.assertEqual(vehide.iou((0, 0, 1, 1), (2, 2, 3, 3)), 0.0)

    def test_example_kinds(self) -> None:
        gt = [(1, (0.0, 0.0, 10.0, 10.0))]
        self.assertEqual(vehide._classify([(1, 0.9, (0.0, 0.0, 10.0, 10.0))], gt), {"correct"})
        self.assertEqual(vehide._classify([(2, 0.9, (0.0, 0.0, 10.0, 10.0))], gt), {"class_error"})
        self.assertEqual(vehide._classify([], gt), {"missed"})
        self.assertIn("false_positive", vehide._classify([(1, 0.9, (0.0, 0.0, 10.0, 10.0)),
                                                         (0, 0.8, (50.0, 50.0, 60.0, 60.0))], gt))


class FakeDetector:
    weights_sha256 = "f" * 64

    def __init__(self, detections: list[Detection]) -> None:
        self.detections = detections

    def detect(self, image):
        return self.detections


class PhotoAgentTests(DataCopyTestCase):
    def tearDown(self) -> None:
        vision_model.reset_detector()
        super().tearDown()

    def claim_with_photo(self):
        (self.data_copy / "sample-claim" / "photo-avant.jpg").write_bytes(photo())
        claims = self.claims_with(attachments=["../sample-claim/photo-avant.jpg", "../sample-claim/repair-estimate.txt"])
        report, package = validate_claim("CLM-SYN-001", claims, self.copy_policies, self.data_copy)
        self.assertEqual(report.checks["documents"], {"repair_estimate": 1, "image": 1})
        return claims, package

    def test_detections_become_image_evidence(self) -> None:
        vision_model.set_detector(FakeDetector([
            Detection("mop_lom", "dent", 0.81, (100.0, 120.0, 300.0, 260.0)),
            Detection("tray_son", "scratch (paint)", 0.55, (320.0, 100.0, 400.0, 150.0)),
        ]))
        claims, package = self.claim_with_photo()
        evs, issues = extract_images(package, self.data_copy)
        self.assertEqual(issues, [])
        ev = evs[0]
        self.assertEqual(ev.evidence_id, "ev-image-photo-avant")
        self.assertTrue(ev.source_ref.endswith("#bbox=100.0,120.0,300.0,260.0"))
        self.assertEqual(ev.confidence, 0.81)
        attrs = ev.attributes
        self.assertEqual((attrs["status"], attrs["damage_detected"]), ("analyzed", True))
        self.assertEqual(attrs["damage_classes"], {"dent": 1, "scratch (paint)": 1})
        self.assertEqual(attrs["image_size"], [640, 480])
        self.assertEqual(attrs["severity"], "moderate")      # boxes cover about 10 % of the photo
        self.assertEqual(attrs["model_weights_sha256"], "f" * 64)
        self.assertEqual(attrs["detections"][0]["class"], "mop_lom")
        store = build_evidence_store("CLM-SYN-001", claims, self.copy_policies, self.copy_contract, SCHEMA,
                                     self.data_copy)
        image_evs = [e for e in store["evidences"] if e["evidence_id"] == "ev-image-photo-avant"]
        self.assertEqual(image_evs[0]["attributes"]["damage_classes"], {"dent": 1, "scratch (paint)": 1})

    def test_no_detection_is_weak_evidence(self) -> None:
        vision_model.set_detector(FakeDetector([]))
        _, package = self.claim_with_photo()
        evs, _ = extract_images(package, self.data_copy)
        self.assertEqual((evs[0].attributes["damage_detected"], evs[0].attributes["severity"]), (False, "none"))
        self.assertEqual(evs[0].confidence, 0.5)

    def test_missing_model_is_an_explicit_issue(self) -> None:
        vision_model.set_detector(None, "vision weights not found: yolo11n-vehide.pt")
        _, package = self.claim_with_photo()
        evs, issues = extract_images(package, self.data_copy)
        self.assertEqual(evs[0].attributes["status"], "unsupported")
        self.assertIsNone(evs[0].attributes["damage_detected"])
        self.assertEqual(issues[0].code, "low_quality")
        self.assertIn("vision_unavailable", issues[0].message)

    def test_detector_crash_is_extraction_failed(self) -> None:
        class Broken:
            weights_sha256 = "0" * 64

            def detect(self, image):
                raise RuntimeError("CUDA error")

        vision_model.set_detector(Broken())
        _, package = self.claim_with_photo()
        evs, issues = extract_images(package, self.data_copy)
        self.assertEqual(evs[0].attributes["status"], "unsupported")
        self.assertEqual(issues[0].code, "extraction_failed")

    def test_weights_not_found_reason(self) -> None:
        vision_model.reset_detector()
        import os

        old = os.environ.get("VERICLAIM_VISION_WEIGHTS")
        os.environ["VERICLAIM_VISION_WEIGHTS"] = str(self.tmp_path / "missing.pt")
        try:
            detector, reason = vision_model.get_detector()
        finally:
            if old is None:
                del os.environ["VERICLAIM_VISION_WEIGHTS"]
            else:
                os.environ["VERICLAIM_VISION_WEIGHTS"] = old
        self.assertIsNone(detector)
        self.assertIn("not found", reason or "")


TEST_IMAGES = REPO_ROOT / "data" / "vehide" / "yolo" / "images" / "test"
HAS_MODEL = (vision_model.DEFAULT_WEIGHTS.is_file() and importlib.util.find_spec("ultralytics") is not None
             and TEST_IMAGES.is_dir())


@unittest.skipUnless(HAS_MODEL, "trained weights, ultralytics or data/vehide/ missing")
class TrainedModelTests(unittest.TestCase):
    def test_trained_model_on_one_test_photo(self) -> None:
        vision_model.reset_detector()
        detector, reason = vision_model.get_detector()
        self.assertIsNotNone(detector, reason)
        image = cv2.imread(str(sorted(TEST_IMAGES.iterdir())[0]), cv2.IMREAD_COLOR)
        detections = detector.detect(image)  # type: ignore[union-attr]
        for d in detections:
            self.assertIn(d.cls, vehide.CLASSES)
            self.assertGreaterEqual(d.confidence, vision_model.CONF_THRESHOLD)
            self.assertLessEqual(d.bbox[2], image.shape[1] + 1)
        vision_model.reset_detector()


if __name__ == "__main__":
    unittest.main()
