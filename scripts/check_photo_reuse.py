"""Run controlled photo-reuse scenarios through the complete VeriClaim pipeline."""

from __future__ import annotations

import argparse
import json
import os
import random
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cv2
import numpy as np
from measure_dev import REFERENCE_DATE, ROOT, supported

from vericlaim.evidence.intake import MAX_FILE_BYTES
from vericlaim.evidence.vision_model import get_detector
from vericlaim.ui.pipeline import run_claim
from vericlaim.ui.workspace import Dataset, Workspace

SAMPLE_SIZE = 24
SEED = 20261211
ARCHIVE_PREFIX = "validation/validation/"


def sample_photos(archive: ZipFile) -> list[str]:
    """Choose before processing, with no filtering by model output."""
    eligible = sorted({
        item.filename for item in archive.infolist()
        if item.filename.startswith(ARCHIVE_PREFIX)
        and Path(item.filename).suffix.lower() in {".jpg", ".jpeg"}
        and 0 < item.file_size <= MAX_FILE_BYTES
    })
    if len(eligible) < SAMPLE_SIZE:
        raise ValueError(f"Expected at least {SAMPLE_SIZE} JPEGs under {ARCHIVE_PREFIX}")
    return random.Random(SEED).sample(eligible, SAMPLE_SIZE)


def write_crop(original: bytes, output: Path) -> str | None:
    image = cv2.imdecode(np.frombuffer(original, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return "JPEG decoding failed"
    height, width = image.shape[:2]
    dy, dx = height // 20, width // 20
    encoded, jpeg = cv2.imencode(".jpg", image[dy:height - dy, dx:width - dx], [
        cv2.IMWRITE_JPEG_QUALITY, 95,
    ])
    if not encoded or jpeg.nbytes > MAX_FILE_BYTES:
        return "Cropped JPEG encoding failed or exceeded the attachment size limit"
    output.write_bytes(jpeg.tobytes())
    return None


def inspect_pair(workspace: Workspace, group: Path, template: dict, original: bytes, other: bytes) -> dict:
    group.mkdir()
    (group / "original.jpg").write_bytes(original)
    (group / "other.jpg").write_bytes(other)
    crop_error = write_crop(original, group / "cropped.jpg")

    past = deepcopy(template)
    past.update(claim_id="CLM-PHOTO-HISTORY", attachments=["original.jpg"])
    history = group / "history.json"
    history.write_text(json.dumps([past]), encoding="utf-8")

    variations = [
        ("original", "original.jpg", ()),
        ("missing_photo", None, ()),
        ("cropped_copy", "cropped.jpg", (history,)),
        ("different_file", "other.jpg", (history,)),
    ]
    results = {}
    for label, photo, past_cases in variations:
        if label == "cropped_copy" and crop_error:
            results[label] = {"route": "input_error", "error": crop_error}
            continue
        case = deepcopy(template)
        case.update(claim_id=f"CLM-PHOTO-{label.upper().replace('_', '-')}", attachments=["../estimate.txt"])
        if photo:
            case["attachments"].append(photo)
        (group / "claims.json").write_text(json.dumps([case]), encoding="utf-8")
        dataset = Dataset(label, label, group, history=past_cases,
                          policies=workspace.official / "policies.json", reference_date=REFERENCE_DATE)
        result = run_claim(workspace, dataset, case["claim_id"])
        store = result["store"]
        decision = result["decision"]
        citations = set((decision or {}).get("citations", []))
        matches = [evidence["attributes"]["match_type"] for evidence in store.get("evidences", [])
                   if evidence["evidence_id"] in citations and evidence["evidence_id"].startswith("ev-image-reuse-")]
        results[label] = {
            "route": decision["route"] if decision else "no_decision",
            "clauses": decision["clause_ids"] if decision else [],
            "photo_reuse_cited": matches,
            "citation_support": supported(decision, store)[0] if decision else None,
        }
    return results


def evaluate(archive: ZipFile) -> dict:
    names = sample_photos(archive)
    os.environ["VERICLAIM_VISION_DEVICE"] = "cpu"
    detector, error = get_detector()
    if detector is None:
        raise RuntimeError(error or "The local image detector is unavailable")

    official = ROOT / "data" / "synthetic-dataset"
    claims = json.loads((official / "claims.json").read_text(encoding="utf-8"))
    template = next(claim for claim in claims if claim["claim_id"] == "CLM-SYN-001")
    # The same claim, policy and estimate are used across all four variations.
    with TemporaryDirectory(prefix="vericlaim-photo-check-") as temporary:
        data = Path(temporary)
        workspace = Workspace(ROOT, data_root=data, state_dir=data / "state")
        workspace.contract.parent.mkdir(parents=True)
        copyfile(official / "policies.json", workspace.official / "policies.json")
        copyfile(official / "contracts" / "auto-policy-synthetic.md", workspace.contract)
        copyfile(ROOT / "data" / "sample-claim" / "repair-estimate.txt", data / "estimate.txt")
        others = names[1:] + names[:1]
        cases = [inspect_pair(workspace, data / f"pair-{i:02d}", template,
                              archive.read(name), archive.read(other))
                 for i, (name, other) in enumerate(zip(names, others), 1)]

    variants = tuple(cases[0])
    routes = {}
    cited_reuse = {}
    for name in variants:
        variants_cases = [row[name] for row in cases]
        routes[name] = dict(sorted(Counter(case["route"] for case in variants_cases).items()))
        matches = Counter(kind for case in variants_cases for kind in case.get("photo_reuse_cited", []))
        cited_reuse[name] = dict(sorted(matches.items()))

    return {
        "protocol": "VehiDE validation archive, fixed JPEG sample, synthetic claims, 5% crop from each edge",
        "sample_size": SAMPLE_SIZE,
        "seed": SEED,
        "reference_date": REFERENCE_DATE.isoformat(),
        "selection_sha256": sha256("\n".join(names).encode()).hexdigest(),
        "model_weights_sha256": detector.weights_sha256,
        "routes": routes,
        "cited_reuse": cited_reuse,
        "unsupported_decisions": sum(row[name].get("citation_support") is False
                                     for row in cases for name in variants),
        "decisions_checked": sum(row[name].get("citation_support") is not None
                                 for row in cases for name in variants),
        "cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Local VehiDE ZIP archive")
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        print(json.dumps(evaluate(archive), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
