"""VehiDE (Kaggle, Apache-2.0): VIA polygon annotations -> YOLO detection dataset.

The dataset itself stays in data/vehide/ (git-ignored). This module only reads
it and writes a YOLO layout next to it:

    data/vehide/yolo/
      images/{train,val,test}/   hard links to the original photos (no copy)
      labels/{train,val,test}/   one "class cx cy w h" line per damage (normalized)
      data.yaml
      split.json                 image names of each split (fixed seed)

Splits: the official validation folder is `val` (used for tuning and early
stopping); `test` is carved from the official train folder by image with a
fixed seed and is never used for tuning.
"""

from __future__ import annotations

import json
import os
import random
import shutil
from dataclasses import dataclass
from pathlib import Path

CLASSES = ["tray_son", "mop_lom", "rach", "mat_bo_phan", "be_den", "thung", "vo_kinh"]
CLASS_LABELS = {
    "tray_son": "scratch (paint)",
    "mop_lom": "dent",
    "rach": "tear",
    "mat_bo_phan": "missing part",
    "be_den": "broken lamp",
    "thung": "puncture",
    "vo_kinh": "broken glass",
}
SPLIT_SEED = 20261212
TEST_FRACTION = 0.10


@dataclass(frozen=True)
class Box:
    cls: int
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class Record:
    name: str
    path: Path
    width: int
    height: int
    boxes: tuple[Box, ...]


def _image_size(path: Path) -> tuple[int, int]:
    from PIL import Image

    with Image.open(path) as image:
        return image.size


def load_via(annotations: Path, images_dir: Path) -> list[Record]:
    """Read a VIA file; polygons become clipped bounding boxes."""
    raw = json.loads(annotations.read_text(encoding="utf-8"))
    records = []
    for key in sorted(raw):
        item = raw[key]
        path = images_dir / item["name"]
        if not path.is_file():
            continue
        width, height = _image_size(path)
        boxes = []
        for region in item.get("regions", []):
            if region.get("class") not in CLASSES:
                continue
            xs = [min(max(float(x), 0.0), width) for x in region["all_x"]]
            ys = [min(max(float(y), 0.0), height) for y in region["all_y"]]
            if not xs or max(xs) - min(xs) < 2 or max(ys) - min(ys) < 2:
                continue
            boxes.append(Box(CLASSES.index(region["class"]), min(xs), min(ys), max(xs), max(ys)))
        records.append(Record(item["name"], path, width, height, tuple(boxes)))
    return records


def split_train_test(records: list[Record]) -> tuple[list[Record], list[Record]]:
    names = sorted(r.name for r in records)
    rng = random.Random(SPLIT_SEED)
    rng.shuffle(names)
    test = set(names[: round(len(names) * TEST_FRACTION)])
    return [r for r in records if r.name not in test], [r for r in records if r.name in test]


def yolo_lines(record: Record) -> list[str]:
    lines = []
    for b in record.boxes:
        cx = (b.x0 + b.x1) / 2 / record.width
        cy = (b.y0 + b.y1) / 2 / record.height
        w = (b.x1 - b.x0) / record.width
        h = (b.y1 - b.y0) / record.height
        lines.append(f"{b.cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}")
    return lines


def _link(src: Path, dst: Path) -> None:
    if dst.exists():
        return
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def build_yolo(root: Path) -> dict[str, object]:
    """Write data/vehide/yolo/ and return the class counts per split."""
    train_all = load_via(root / "0Train_via_annos.json", root / "image" / "image")
    val = load_via(root / "0Val_via_annos.json", root / "validation" / "validation")
    train, test = split_train_test(train_all)
    out = root / "yolo"
    splits = {"train": train, "val": val, "test": test}
    counts: dict[str, object] = {}
    for split, records in splits.items():
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
        per_class = [0] * len(CLASSES)
        for record in records:
            _link(record.path, out / "images" / split / record.name)
            (out / "labels" / split / (Path(record.name).stem + ".txt")).write_text(
                "\n".join(yolo_lines(record)) + "\n", encoding="utf-8")
            for b in record.boxes:
                per_class[b.cls] += 1
        counts[split] = {"images": len(records), "boxes": sum(per_class),
                         "per_class": dict(zip(CLASSES, per_class))}
    (out / "data.yaml").write_text(
        f"path: {out.resolve().as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n" + "".join(f"  {i}: {name}\n" for i, name in enumerate(CLASSES)), encoding="utf-8")
    (out / "split.json").write_text(json.dumps(
        {"seed": SPLIT_SEED, "test_fraction": TEST_FRACTION,
         "splits": {k: sorted(r.name for r in v) for k, v in splits.items()}}, indent=1), encoding="utf-8")
    return counts


def _resize_one(args: tuple[str, str, int]) -> None:
    import cv2

    src, dst, size = args
    if Path(dst).exists():
        return
    image = cv2.imread(src, cv2.IMREAD_COLOR)
    if image is None:
        return
    scale = size / max(image.shape[:2])
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    cv2.imwrite(dst, image, [cv2.IMWRITE_JPEG_QUALITY, 92])


def build_resized(root: Path, size: int = 640, workers: int = 8) -> Path:
    """Copy of data/vehide/yolo with photos shrunk to `size` px (labels are normalized, so unchanged).

    Decoding 2-3 Mpx JPEGs is the training bottleneck; the copy makes each epoch much faster.
    """
    from concurrent.futures import ProcessPoolExecutor

    src_root, out = root / "yolo", root / f"yolo{size}"
    jobs = []
    for split in ("train", "val", "test"):
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        shutil.copytree(src_root / "labels" / split, out / "labels" / split, dirs_exist_ok=True)
        for image in sorted((src_root / "images" / split).iterdir()):
            jobs.append((str(image), str(out / "images" / split / image.name), size))
    with ProcessPoolExecutor(workers) as pool:
        list(pool.map(_resize_one, jobs, chunksize=64))
    text = (src_root / "data.yaml").read_text(encoding="utf-8")
    (out / "data.yaml").write_text(text.replace((src_root.resolve()).as_posix(), out.resolve().as_posix()),
                                   encoding="utf-8")
    return out


TRAIN_SEED = 0


def train(data_yaml: Path, project: Path, epochs: int = 40, imgsz: int = 640, batch: int = 32,
          name: str = "yolo11n-vehide", device: str | int = 0, workers: int = 8) -> Path:
    """Fine-tune the COCO-pretrained YOLO11n detector (Ultralytics, AGPL-3.0) on VehiDE.

    The official validation folder drives early stopping; the test split is not used here.
    """
    from ultralytics import YOLO

    model = YOLO("yolo11n.pt")
    model.train(data=str(data_yaml), epochs=epochs, imgsz=imgsz, batch=batch, device=device, workers=workers,
                seed=TRAIN_SEED, deterministic=True, patience=10, project=str(project.resolve()), name=name,
                exist_ok=True, plots=True, verbose=False)
    return project / name / "weights" / "best.pt"


def iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def read_labels(label_file: Path, width: int, height: int) -> list[tuple[int, tuple[float, float, float, float]]]:
    boxes = []
    for line in label_file.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            c, cx, cy, w, h = line.split()
            cx_, cy_, w_, h_ = float(cx) * width, float(cy) * height, float(w) * width, float(h) * height
            boxes.append((int(c), (cx_ - w_ / 2, cy_ - h_ / 2, cx_ + w_ / 2, cy_ + h_ / 2)))
    return boxes


def evaluate_red_zone_baseline(split_dir: Path) -> dict[str, object]:
    """The synthetic-SVG agent (saturated red marking) applied to real photos.

    Class-agnostic: its single damage box is a true positive if IoU >= 0.5 with any ground-truth box.
    """
    import time

    import cv2

    from .image_agent import analyze_image

    images = sorted((split_dir / "images" / "test").iterdir())
    detected = tp = gt_total = 0
    timings = []
    for path in images:
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            continue
        h, w = image.shape[:2]
        gts = read_labels(split_dir / "labels" / "test" / (path.stem + ".txt"), w, h)
        gt_total += len(gts)
        t0 = time.perf_counter()
        result = analyze_image(image, float(w), float(h))
        timings.append(time.perf_counter() - t0)
        if result.damage_detected and result.bbox:
            detected += 1
            if any(iou(tuple(result.bbox), g) >= 0.5 for _, g in gts):  # type: ignore[arg-type]
                tp += 1
    n = len(timings)
    return {
        "images": n,
        "ground_truth_boxes": gt_total,
        "images_with_a_detection": detected,
        "image_level_recall": round(detected / n, 4) if n else None,  # every test image is damaged
        "box_precision_iou50": round(tp / detected, 4) if detected else 0.0,
        "box_recall_iou50": round(tp / gt_total, 4) if gt_total else None,
        "latency_ms_mean": round(1000 * sum(timings) / n, 2) if n else None,
    }


def _latency(model: object, images: list[Path], device: str, warmup: int = 5) -> dict[str, float]:
    import statistics
    import time

    import cv2

    timings = []
    for i, path in enumerate(images):
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        t0 = time.perf_counter()
        model.predict(image, imgsz=640, conf=0.25, device=device, verbose=False)  # type: ignore[attr-defined]
        if i >= warmup:
            timings.append((time.perf_counter() - t0) * 1000)
    timings.sort()
    return {"images": len(timings), "mean_ms": round(statistics.mean(timings), 1),
            "p95_ms": round(timings[int(0.95 * (len(timings) - 1))], 1)}


def evaluate_test(weights: Path, root: Path, out: Path, latency_images: int = 200) -> dict[str, object]:
    """Run ONCE on the held-out test split (full-size photos). Writes metrics and plots to `out`."""
    import shutil as _shutil

    from ultralytics import YOLO

    out.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(weights))
    metrics = model.val(data=str(root / "yolo" / "data.yaml"), split="test", imgsz=640, batch=16, conf=0.001,
                        iou=0.7, device=0, plots=True, project=str((root / "runs").resolve()), name="test-eval",
                        exist_ok=True, verbose=False)
    box = metrics.box
    per_class = {}
    for i, name in enumerate(CLASSES):
        p, r, ap50, ap = box.class_result(i)
        per_class[name] = {"label": CLASS_LABELS[name], "precision": round(float(p), 4), "recall": round(float(r), 4),
                           "ap50": round(float(ap50), 4), "ap50_95": round(float(ap), 4)}
    matrix = metrics.confusion_matrix.matrix.astype(int).tolist()  # rows: predicted, cols: true (last = background)
    for plot in ("confusion_matrix_normalized.png", "BoxPR_curve.png"):
        src = Path(metrics.save_dir) / plot
        if src.is_file():
            _shutil.copy2(src, out / plot)

    test_images = sorted((root / "yolo" / "images" / "test").iterdir())
    import cv2

    image_hits = readable = 0
    for path in test_images:
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:  # a few VehiDE JPEGs are truncated
            continue
        readable += 1
        result = model.predict(image, imgsz=640, conf=0.25, device=0, verbose=False)[0]
        image_hits += int(len(result.boxes) > 0)
    sample = test_images[:latency_images]
    report = {
        "model": "yolo11n fine-tuned on VehiDE (Ultralytics, AGPL-3.0)",
        "weights_size_mb": round(weights.stat().st_size / 1e6, 2),
        "weights_sha256": __import__("hashlib").sha256(weights.read_bytes()).hexdigest(),
        "test_images": len(test_images),
        "test_images_evaluated": int(metrics.seen) if hasattr(metrics, "seen") else None,
        "overall": {"precision": round(float(box.mp), 4), "recall": round(float(box.mr), 4),
                    "map50": round(float(box.map50), 4), "map50_95": round(float(box.map), 4)},
        "per_class": per_class,
        "confusion_matrix": {"classes": CLASSES + ["background"], "rows": "predicted", "cols": "true",
                             "matrix": matrix},
        "image_level": {"note": "every VehiDE test image is damaged: only recall can be measured",
                        "images_read": readable, "images_with_a_detection_conf25": image_hits,
                        "recall": round(image_hits / readable, 4)},
        "latency_gpu": _latency(model, sample, "0"),
        "latency_cpu": _latency(model, sample[:100], "cpu"),
    }
    (out / "test-metrics.json").write_text(__import__("json").dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def _classify(preds: list[tuple[int, float, tuple[float, float, float, float]]],
              gts: list[tuple[int, tuple[float, float, float, float]]]) -> set[str]:
    kinds = set()
    matched = set()
    for cls, conf, box in preds:
        best = max(((iou(box, g), j) for j, (_, g) in enumerate(gts)), default=(0.0, -1))
        if best[0] >= 0.5:
            matched.add(best[1])
            if gts[best[1]][0] != cls:
                kinds.add("class_error")
        elif best[0] < 0.1 and conf >= 0.5:
            kinds.add("false_positive")
    if len(matched) < len(gts):
        kinds.add("missed")
    if not kinds and preds:
        kinds.add("correct")
    return kinds


def redact_stamp(image: "object") -> "object":
    """Blur the stamp many VehiDE photos carry in the top-left corner (inspector e-mail,
    licence plate, date): personal data that must not leave the machine. Licence plates
    elsewhere in a photo are not detected, so the examples stay out of git."""
    import cv2

    h, w = image.shape[:2]  # type: ignore[attr-defined]
    y1, x1 = max(1, int(0.12 * h)), max(1, int(0.45 * w))
    image[:y1, :x1] = cv2.GaussianBlur(image[:y1, :x1], (0, 0), 12)  # type: ignore[index]
    return image


def save_examples(weights: Path, root: Path, out: Path, per_kind: int = 2) -> dict[str, list[str]]:
    """A few annotated test predictions: green = ground truth, red = model (class, confidence)."""
    import cv2
    from ultralytics import YOLO

    model = YOLO(str(weights))
    wanted = {"correct": [], "class_error": [], "false_positive": [], "missed": []}  # type: dict[str, list[str]]
    out.mkdir(parents=True, exist_ok=True)
    for path in sorted((root / "yolo640" / "images" / "test").iterdir()):
        if all(len(v) >= per_kind for v in wanted.values()):
            break
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            continue
        h, w = image.shape[:2]
        gts = read_labels(root / "yolo640" / "labels" / "test" / (path.stem + ".txt"), w, h)
        result = model.predict(image, imgsz=640, conf=0.25, device=0, verbose=False)[0]
        image = redact_stamp(image)
        preds = [(int(c), float(s), tuple(b)) for b, s, c in
                 zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist())]
        kinds = _classify(preds, gts)  # type: ignore[arg-type]
        kind = next((k for k in ("false_positive", "class_error", "missed", "correct")
                     if k in kinds and len(wanted[k]) < per_kind), None)
        if kind is None or (kind == "missed" and len(kinds) > 1):
            continue
        for cls, box in gts:
            cv2.rectangle(image, (int(box[0]), int(box[1])), (int(box[2]), int(box[3])), (0, 200, 0), 2)
            cv2.putText(image, CLASSES[cls], (int(box[0]) + 2, int(box[3]) - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (0, 200, 0), 1, cv2.LINE_AA)
        for cls, conf, box in preds:
            cv2.rectangle(image, (int(box[0]), int(box[1])), (int(box[2]), int(box[3])), (0, 0, 230), 2)
            cv2.putText(image, f"{CLASSES[cls]} {conf:.2f}", (int(box[0]) + 2, int(box[1]) + 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 230), 1, cv2.LINE_AA)
        name = f"{kind}-{len(wanted[kind]) + 1}.jpg"
        cv2.imwrite(str(out / name), image, [cv2.IMWRITE_JPEG_QUALITY, 80])
        wanted[kind].append(f"{name} <- {path.name}")
    return wanted
