"""Documents reused from an earlier claim (photos and repair estimates).

The history is every claim received before this one: the claims listed
earlier in the same claims.json (file order is the order of reception), plus
optional history files (for example the official DEV claims when the
perturbation split is built), which all count as earlier. Only the later
claim is flagged: CLM-SYN-003 reuses the photo and the estimate of
CLM-SYN-001, so 003 gets `ev-image-reuse-*` / `ev-estimate-reuse-*`, and 001
gets nothing.

Matching:
- exact: same SHA-256 (photos and estimates);
- perceptual (camera photos, PNG/JPEG only): 64-bit DCT perceptual hash (pHash) of the picture,
  Hamming distance <= PHASH_THRESHOLD. It survives recompression and resizing.
  At this threshold no two different photos of the VehiDE test split match
  (see README and `bench_reuse`);
- near_duplicate (camera photos only): a crop or a reframing changes the pHash, so
  ORB keypoints are matched and a similarity transform is fitted (RANSAC);
  ORB_MIN_INLIERS consistent keypoints mean the same picture or the same
  scene shot again. The transform must keep the scale (0.5-2x) and the
  keypoints must be spread over the picture: otherwise a shared overlay
  (a stamp, a date printed by the camera) is enough to "match" two different
  photos, which the VehiDE measurement showed.

SVG drawings only get the exact match: the synthetic drawings are rendered
from one shared template, so two different claims look alike by construction
(the perceptual tiers matched most generated claims with each other).

A reuse is a fraud *signal* for the decision module (C-04, "available
history"), never a proof.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from .intake import inspect_attachment
from .models import ClaimPackage, Document, EvidenceError, Evidence
from .provenance import provenance

PHASH_THRESHOLD = 10  # of 64 bits
RASTER = {"image/png", "image/jpeg"}
ORB_MIN_INLIERS = 50
ORB_SIDE = 640  # longest side used for keypoints
ORB_SCALE_RANGE = (0.5, 2.0)  # a reused picture keeps roughly its scale
ORB_MIN_CELLS = 3  # inliers must cover >= 3 cells of a 4x4 grid, in both pictures


def phash(gray: np.ndarray) -> int:
    """DCT perceptual hash: 32x32 grey thumbnail, 8x8 low frequencies vs their median."""
    import cv2

    small = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    low = cv2.dct(small)[:8, :8].flatten()
    median = np.median(low[1:])
    bits = 0
    for value in low:
        bits = (bits << 1) | int(value > median)
    return bits


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _gray(path: Path, mime: str) -> np.ndarray | None:
    import cv2

    if mime not in RASTER:
        return None
    data = path.read_bytes()
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    return image if image is not None and image.size else None


@lru_cache(maxsize=4096)
def _phash_cached(path: str, size: int, mtime_ns: int, mime: str) -> int | None:
    gray = _gray(Path(path), mime)
    return None if gray is None else phash(gray)


def image_phash(path: Path, mime: str) -> int | None:
    stat = path.stat()
    return _phash_cached(str(path.resolve()), stat.st_size, stat.st_mtime_ns, mime)


def _orb_features(gray: np.ndarray):
    import cv2

    h, w = gray.shape[:2]
    scale = ORB_SIDE / max(h, w)
    if scale < 1:
        gray = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    keypoints, descriptors = cv2.ORB_create(1000).detectAndCompute(gray, None)
    return keypoints, descriptors, gray.shape[:2]


def _cells(points: np.ndarray, shape: tuple[int, int]) -> int:
    h, w = shape
    return len({(min(3, int(x * 4 / w)), min(3, int(y * 4 / h))) for x, y in points})


def orb_inliers(fa, fb) -> int:
    """Keypoints that agree on one similarity transform between two pictures."""
    import cv2

    (ka, da, sa), (kb, db, sb) = fa, fb
    if da is None or db is None or len(ka) < 8 or len(kb) < 8:
        return 0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < 8:
        return 0
    a = np.float32([ka[m.queryIdx].pt for m in good])
    b = np.float32([kb[m.trainIdx].pt for m in good])
    transform, mask = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=4)
    if transform is None or mask is None:
        return 0
    scale = float(np.hypot(transform[0, 0], transform[1, 0]))
    keep = mask.ravel() == 1
    if not ORB_SCALE_RANGE[0] <= scale <= ORB_SCALE_RANGE[1]:
        return 0
    if min(_cells(a[keep], sa), _cells(b[keep], sb)) < ORB_MIN_CELLS:
        return 0
    return int(keep.sum())


@lru_cache(maxsize=1024)
def _orb_cached(path: str, size: int, mtime_ns: int, mime: str):
    gray = _gray(Path(path), mime)
    return None if gray is None else _orb_features(gray)


def image_orb(path: Path, mime: str):
    stat = path.stat()
    return _orb_cached(str(path.resolve()), stat.st_size, stat.st_mtime_ns, mime)


@dataclass(frozen=True)
class PastDocument:
    claim_id: str
    policy_id: str
    document: Document
    path: Path


def _claims_of(claims_path: Path) -> list[dict]:
    try:
        raw = json.loads(claims_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [c for c in raw if isinstance(c, dict)] if isinstance(raw, list) else []


def _documents(claim: dict, claims_path: Path, data_root: Path) -> list[PastDocument]:
    docs = []
    for ref in dict.fromkeys(claim.get("attachments") or []):
        try:
            doc = inspect_attachment(str(ref), claims_path.resolve().parent, data_root)
        except EvidenceError:
            continue
        docs.append(PastDocument(str(claim.get("claim_id")), str(claim.get("policy_id")), doc, data_root / doc.ref))
    return docs


def earlier_documents(claim_id: str, claims_path: Path, data_root: Path,
                      history: tuple[Path, ...] = ()) -> list[PastDocument]:
    """Documents of the claims received before `claim_id`, oldest first."""
    past: list[PastDocument] = []
    for path in history:
        if path.resolve() == claims_path.resolve():
            continue
        for claim in _claims_of(path):
            if claim.get("claim_id") != claim_id:
                past += _documents(claim, path, data_root)
    for claim in _claims_of(claims_path):
        if claim.get("claim_id") == claim_id:
            break
        past += _documents(claim, claims_path, data_root)
    return past


def _slug(ref: str) -> str:
    from .image_agent import _slug as image_slug

    return image_slug(ref)


def reuse_evidences(package: ClaimPackage, claims_path: Path, data_root: Path,
                    history: tuple[Path, ...] = (), taken: set[str] | None = None) -> list[Evidence]:
    taken = set(taken or ())
    past = earlier_documents(package.claim.claim_id, claims_path, data_root, history)
    if not past:
        return []
    evidences = []
    for doc in package.documents:
        same_kind = [p for p in past if p.document.kind == doc.kind]
        if not same_kind:
            continue
        matches = []
        exact = [p for p in same_kind if p.document.sha256 == doc.sha256]
        for p in exact:
            matches.append({"claim_id": p.claim_id, "policy_id": p.policy_id, "document": p.document.ref,
                            "sha256": p.document.sha256,
                            "match_type": "exact", "hamming_distance": 0})
        if doc.kind == "image" and not exact and doc.mime_type in RASTER:
            same_kind = [p for p in same_kind if p.document.mime_type in RASTER]
            mine = image_phash(data_root / doc.ref, doc.mime_type)
            if mine is not None:
                for p in same_kind:
                    theirs = image_phash(p.path, p.document.mime_type)
                    if theirs is not None and (d := hamming(mine, theirs)) <= PHASH_THRESHOLD:
                        matches.append({"claim_id": p.claim_id, "policy_id": p.policy_id, "document": p.document.ref,
                                        "sha256": p.document.sha256,
                                        "match_type": "perceptual", "hamming_distance": d})
            if not matches:
                mine_orb = image_orb(data_root / doc.ref, doc.mime_type)
                for p in same_kind if mine_orb is not None else []:
                    theirs_orb = image_orb(p.path, p.document.mime_type)
                    n = orb_inliers(mine_orb, theirs_orb) if theirs_orb is not None else 0
                    if n >= ORB_MIN_INLIERS:
                        theirs = image_phash(p.path, p.document.mime_type)
                        matches.append({"claim_id": p.claim_id, "policy_id": p.policy_id, "document": p.document.ref,
                                        "sha256": p.document.sha256,
                                        "match_type": "near_duplicate", "orb_inliers": n,
                                        "hamming_distance": hamming(mine, theirs) if theirs is not None else 64})
        if not matches:
            continue
        rank = {"exact": 0, "perceptual": 1, "near_duplicate": 2}
        matches.sort(key=lambda m: (rank[m["match_type"]], m["hamming_distance"], -m.get("orb_inliers", 0)))
        best = matches[0]
        kind = "image" if doc.kind == "image" else "estimate"
        eid = f"ev-{kind}-reuse-{_slug(doc.ref)}"
        while eid in taken:
            eid += "-x"
        taken.add(eid)
        what = "La photo" if kind == "image" else "Le devis"
        how = {
            "exact": "est identique (meme SHA-256) a",
            "perceptual": f"est tres proche (distance pHash {best['hamming_distance']}/64) de",
            "near_duplicate": f"reprend la meme image recadree ou la meme scene ({best.get('orb_inliers')} points ORB concordants) que",
        }[best["match_type"]]
        evidences.append(Evidence(
            evidence_id=eid,
            source_type="image" if kind == "image" else "pdf",
            source_ref=doc.ref,
            claim=f"{what} {doc.ref} {how} la piece {best['document']} du dossier {best['claim_id']}, recu avant.",
            confidence={"exact": 1.0, "perceptual": round(1 - best["hamming_distance"] / 64, 3),
                        "near_duplicate": 0.8}[best["match_type"]],
            attributes={
                "earlier_claim_id": best["claim_id"],
                "earlier_document": best["document"],
                "match_type": best["match_type"],
                "same_policy": best["policy_id"] == package.claim.policy_id,
                "hamming_distance": best["hamming_distance"],
                "phash_threshold": PHASH_THRESHOLD,
                "orb_min_inliers": ORB_MIN_INLIERS,
                "matches": matches,
                "fraud_signal": True,
                "note": "reuse of a document from an earlier claim (C-04): a signal, not a proof",
                "mime_type": doc.mime_type,
                **provenance("sha256+phash+orb" if kind == "image" else "sha256", doc.sha256),
            },
        ))
    return evidences


def _variants(gray: np.ndarray) -> dict[str, np.ndarray]:
    """Copies a fraudster could resubmit: recompressed, resized, cropped ~10 %."""
    import cv2

    h, w = gray.shape[:2]
    ok, jpg = cv2.imencode(".jpg", gray, [cv2.IMWRITE_JPEG_QUALITY, 60])
    dy, dx = int(h * 0.05), int(w * 0.05)
    return {
        "recompressed_q60": cv2.imdecode(jpg, cv2.IMREAD_GRAYSCALE),
        "resized_50pct": cv2.resize(gray, (w // 2, h // 2), interpolation=cv2.INTER_AREA),
        "cropped_10pct": gray[dy:h - dy, dx:w - dx],
    }


def bench_reuse(image_dir: Path, random_pairs: int = 5000, seed: int = 0) -> dict:
    """Measure the matcher on real photos (VehiDE test split).

    - false matches: pHash over every pair of different photos; ORB over a
      fixed random sample of pairs and over every pair with pHash <= 24 (the
      only pairs where a near-duplicate is plausible);
    - recall on copies a fraudster could resubmit: recompressed, resized,
      cropped ~10 %.
    """
    import random

    import cv2

    paths = sorted(p for p in image_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    names, grays = [], {}
    for path in paths:
        gray = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_GRAYSCALE)
        if gray is not None and gray.size:
            names.append(path.name)
            grays[path.name] = gray
    ph = {n: phash(g) for n, g in grays.items()}
    feats = {n: _orb_features(g) for n, g in grays.items()}

    values = np.array([ph[n] for n in names], dtype=np.uint64)
    bits = np.unpackbits(values.view(np.uint8).reshape(-1, 8), axis=1)
    all_d, close, near = [], [], []
    for i in range(len(names) - 1):
        d = (bits[i + 1:] != bits[i]).sum(axis=1)
        all_d.append(d)
        for j in np.nonzero(d <= 24)[0]:
            near.append((names[i], names[i + 1 + j], int(d[j])))
    all_d = np.concatenate(all_d)
    close = [(a, b, d) for a, b, d in near if d <= PHASH_THRESHOLD]
    near_orb = [(a, b, d, orb_inliers(feats[a], feats[b])) for a, b, d in near if d > PHASH_THRESHOLD]
    rng = random.Random(seed)
    sample = [tuple(rng.sample(names, 2)) for _ in range(random_pairs)]
    sample_orb = [orb_inliers(feats[a], feats[b]) for a, b in sample]

    copies: dict[str, dict] = {}
    for n in names:
        for kind, copy in _variants(grays[n]).items():
            dist = hamming(ph[n], phash(copy))
            found = dist <= PHASH_THRESHOLD or orb_inliers(_orb_features(copy), feats[n]) >= ORB_MIN_INLIERS
            c = copies.setdefault(kind, {"n": 0, "phash": 0, "found": 0, "dist": []})
            c["n"] += 1
            c["phash"] += dist <= PHASH_THRESHOLD
            c["found"] += found
            c["dist"].append(dist)
    orb_hits = [(a, b, d, k) for a, b, d, k in near_orb if k >= ORB_MIN_INLIERS]
    return {
        "dataset": "VehiDE test split (fixed seed), real photos",
        "images": len(names),
        "phash_threshold": PHASH_THRESHOLD,
        "orb_min_inliers": ORB_MIN_INLIERS,
        "phash_all_pairs": int(all_d.size),
        "phash_matches": [list(x) for x in close],
        "phash_match_rate": len(close) / all_d.size,
        "phash_pair_distance_median": float(np.median(all_d)),
        "phash_by_threshold": {t: int((all_d <= t).sum()) for t in (4, 6, 8, 10, 12, 14, 16)},
        "orb_random_pairs": random_pairs,
        "orb_random_pair_matches": int(sum(k >= ORB_MIN_INLIERS for k in sample_orb)),
        "orb_random_pair_inliers_max": int(max(sample_orb)),
        "orb_close_pairs_checked": len(near_orb),
        "orb_close_pair_matches": [list(x) for x in orb_hits],
        "modified_copies": {
            kind: {
                "copies": c["n"],
                "recall_phash_only": c["phash"] / c["n"],
                "recall_phash_or_orb": c["found"] / c["n"],
                "phash_distance_median": float(np.median(c["dist"])),
            }
            for kind, c in copies.items()
        },
    }
