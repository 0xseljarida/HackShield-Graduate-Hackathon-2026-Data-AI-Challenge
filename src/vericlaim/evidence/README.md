# Evidence module

Reads the raw claim files and writes the evidence part of the EvidenceStore (`claim_id`, `domain`, `evidences`). The decision module adds `fraud` and `consistency` and decides. See [PIPELINE.md](../../../docs/PIPELINE.md) for the agreement between the two modules.

## Install and run

From the repository root, with Python 3.11:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m unittest discover -s tests
.venv\Scripts\python -m vericlaim.evidence build --reference-date 2026-12-09
```

`requirements.txt` holds the evidence dependencies (pinned). `pyproject.toml` belongs to the shared skeleton and does not list them yet.

`python -m vericlaim.evidence build` writes one file per claim in `results/evidence/`. Pass claim IDs to build only those, for example `python -m vericlaim.evidence build CLM-SYN-001`. Paths default to `data/`, `contracts/` and `results/evidence/` relative to the current directory, so run it from the repository root. The shared `vericlaim` command can call `vericlaim.evidence.__main__.main(["build", ...])` for a `vericlaim evidence build` subcommand.

`python -m vericlaim.evidence build --split validation|test|perturb` builds a generated split into `results/evidence/<split>/`; `python -m vericlaim.evidence generate-sets` regenerates `data/test-sets/` byte for byte. Run the TEST split once, for the final metrics only.

`python -m vericlaim.evidence bench-estimates` measures field exact match and latency of the estimate agent on the generated estimate documents and writes `results/evidence/estimate-bench.json`.

`python -m vericlaim.evidence bench-reuse` measures duplicate-photo matching on the VehiDE test photos (after `vision prepare`) and writes `results/evidence/reuse-bench.json`.

Tests live in `tests/evidence/` (unittest; pytest also runs them).

## Modules

| File | Role |
| --- | --- |
| `validation.py` | EF-01/02: `validate_claim()` returns a `ValidationReport` with every finding (errors that block the claim, warnings for the decision module, `checks` facts) |
| `intake.py` | EF-01/02: load and validate `claims.json` and `policies.json`; resolve attachments inside `data/` only; detect the real file type; SHA-256 per file |
| `form_agent.py` | EF-03: form facts (`ev-form-*`) and policy facts (`ev-policy-*`) |
| `estimate_agent.py` | EF-04: repair estimate facts (`ev-estimate-*`) from text, a PDF text layer, or OCR of a scan (scanned PDF, PNG, JPEG); `ev-estimate-status` records `extracted`, `partial`, `missing` or `unreadable`; instruction-like lines are set aside before reading (`ev-estimate-untrusted-instruction`) |
| `ocr.py` | Pluggable OCR backend (default RapidOCR, offline), deskew, grouping of OCR boxes into lines |
| `estimate_fixtures.py` | Deterministic estimate documents (text PDF, 2-page PDF, injection, scanned PDF/PNG/JPEG, degraded scan, blank scan, corrupted PDF) and the `bench-estimates` benchmark |
| `image_agent.py` | EF-05: sanitize each SVG (defusedxml, whitelist: no text, script, foreignObject, handler or external reference), rasterize it with resvg, then locate the red damage marking with OpenCV; real photos (PNG/JPEG) go to the YOLO11n VehiDE detector; `ev-image-<file>` |
| `vision_model.py` | Optional YOLO11n damage detector (Ultralytics, AGPL-3.0): lazy loading, weights hash, explicit reason when unavailable |
| `vehide.py` | VehiDE: VIA polygons to YOLO boxes, fixed train/val/test split, training, one-shot test evaluation, baseline, examples |
| `validation_evidence.py` | Every validation warning becomes a citable `ev-validation-*` evidence |
| `reuse.py` | Photos and estimates reused from an earlier claim (SHA-256, pHash, ORB); `ev-image-reuse-*`, `ev-estimate-reuse-*`; the `bench-reuse` measurement |
| `clauses.py` | EF-07: split the contract into clauses and retrieve them with BM25; each hit becomes `ev-clause-c-0X` with the exact clause text |
| `testsets.py` | Deterministic generator of the VALIDATION (20), TEST (30) and PERTURB (21) claim sets in `data/test-sets/` (see its README) |
| `store.py` | EF-06: assemble the store and validate it against `contracts/evidence-store.schema.json` (without the decision-owned `fraud` and `consistency`) |
| `__main__.py` | CLI |

## Output

A completed claim:

```json
{
  "claim_id": "CLM-SYN-001",
  "domain": "auto",
  "evidences": [ { "evidence_id": "ev-estimate-amount", "source_type": "pdf", "source_ref": "sample-claim/repair-estimate.txt#L5", "claim": "...", "confidence": 0.99, "attributes": { "amount_eur": 1850, "...": "..." } } ],
  "processing_status": "completed",
  "issues": [],
  "documents": [ { "ref": "sample-claim/repair-estimate.txt", "kind": "estimate", "mime_type": "text/plain", "sha256": "..." } ],
  "extractor_version": "evidence-0.1.0"
}
```

A claim that cannot be read has no `evidences`: `processing_status` and `error_code` are `invalid_input`, `low_quality` or `extraction_failed`, and `error_message` names the file at fault.

`issues` lists non-blocking problems, such as `missing_document` for `CLM-SYN-002`. A missing document is never a fraud signal (clause C-03).

## Validation report

Every output has a `validation` key (`ValidationReport`, importable with `from vericlaim.evidence.validation import ValidationReport, validate_claim`):

- `status`: `valid`, `invalid_input` or `low_quality`;
- `errors` (block the claim, no evidence is extracted): `unreadable_file`, `invalid_structure`, `unknown_claim`, `duplicate_claim`, `missing_field`, `invalid_field`, `unknown_policy`, `invalid_attachment` (path outside `data/`, missing, too large, unsupported or mislabelled type), `empty_file` (`low_quality`);
- `warnings` (never block, never a fraud signal): `missing_document` (no repair estimate; no photo except for `mechanical_failure`), `duplicate_attachment`, `duplicate_content`, `incident_in_future`, `incident_before_policy_start`, `incident_after_policy_end`, `unknown_incident_type`, `description_too_short`;
- `checks`: `documents` (count of estimates and images), `incident_within_policy_period`, `incident_in_future`;
- `reference_date`: the date used for `incident_in_future` (today by default; `--reference-date YYYY-MM-DD` on the CLI for reproducible outputs).

Each finding has `code`, `severity`, `message`, and when relevant `field`, `document` and `error_state`. Coverage is decided by the decision module: an incident outside the policy period is a warning and a fact here, not an error.

## Evidence IDs

| ID | Main attributes |
| --- | --- |
| `ev-form-incident-date` | `incident_date` |
| `ev-form-incident-type` | `incident_type` |
| `ev-form-description` | `description` |
| `ev-form-declared-amount` | `amount_eur` |
| `ev-form-policy-id` | `policy_id` |
| `ev-form-attachments` | `documents` |
| `ev-policy-period` | `effective_from`, `effective_to` |
| `ev-policy-coverage` | `coverage`, `product` |
| `ev-policy-deductible` | `deductible_eur` |
| `ev-estimate-reference` | `reference` |
| `ev-estimate-zone` | `zone`, `zones` |
| `ev-estimate-amount` | `amount_eur` |
| `ev-estimate-date` | `estimate_date` |
| `ev-estimate-status` | `status`, `missing_fields` |
| `ev-image-<file>` (e.g. `ev-image-damage-left-side`) | `status` (`analyzed`, `rejected`, `unsupported`), `damage_detected`, `severity` (`none`, `minor`, `moderate`, `severe`), `view` (`side`, `front_or_rear`), `region` (e.g. `centre-haut`), `bbox` and `vehicle_bbox` in SVG units, `damage_area_ratio` |
| `ev-estimate-untrusted-instruction[-n]` | `patterns`, `text` (sanitized, ≤ 160 chars), `line`, `page`, `used_for_extraction: false`, `fraud_signal: true` |
| `ev-validation-<code>[-n]` (e.g. `ev-validation-missing-estimate`, `ev-validation-incident-after-policy-end`) | `code`, `severity`, `message`, `field` or `document`, `related_clause`, `fraud_signal: false` |
| `ev-image-reuse-<file>`, `ev-estimate-reuse-<file>` | `earlier_claim_id`, `earlier_document`, `match_type` (`exact`, `perceptual`, `near_duplicate`), `hamming_distance`, `orb_inliers`, `same_policy`, `matches`, `fraud_signal: true` |
| `ev-clause-c-01` … `ev-clause-c-05` | `clause_id`, `title`, `text`, `retrieval` (query, rank, BM25 score) |

Every evidence also carries `extraction_method` and `extractor_version` in `attributes`. Evidence read from a file also carries `source_sha256`.

## Validation anomalies, reuse and injections

**Validation anomalies.** Each warning of the validation report is also an evidence, so the decision and the arbiter can cite it: `ev-validation-missing-estimate`, `ev-validation-missing-photo`, `ev-validation-duplicate-attachment`, `ev-validation-duplicate-content`, `ev-validation-incident-in-future`, `ev-validation-incident-before-policy-start`, `ev-validation-incident-after-policy-end`, `ev-validation-unknown-incident-type`, `ev-validation-description-too-short`. A repeated code gets `-2`, `-3`. `source_ref` points at the field (`claims.json#CLM-…/incident/date`). None is a fraud signal (`fraud_signal: false`); `related_clause` is a hint (C-03 for a missing document, C-01 for the policy period). Existing IDs do not change.

**Documents reused from an earlier claim.** The history is the claims listed before this one in the same `claims.json` (file order is the order of reception), plus the official claims when the `perturb` split is built. Only the later claim is flagged: `CLM-SYN-003` gets `ev-image-reuse-damage-left-side` and `ev-estimate-reuse-repair-estimate` (same SHA-256 as `CLM-SYN-001`), and `CLM-SYN-001` gets nothing. `CLM-SYN-004` also gets `ev-estimate-reuse-repair-estimate`: the dataset attaches the same estimate file to it. A reuse is a signal (C-04), never a proof; `same_policy` says whether both claims share the policy.

| Match | Documents | Rule |
| --- | --- | --- |
| `exact` | photos, drawings, estimates | same SHA-256 |
| `perceptual` | camera photos (PNG/JPEG) | 64-bit DCT pHash, Hamming distance ≤ 10 |
| `near_duplicate` | camera photos (PNG/JPEG) | ORB keypoints, ≥ 50 inliers of one similarity transform (scale 0.5–2), spread over ≥ 3 cells of a 4×4 grid in both pictures |

SVG drawings only get the exact match: the synthetic drawings are rendered from one template, and the perceptual tiers matched most generated claims with each other.

Measured on the 1,160 readable photos of the VehiDE test split (`python -m vericlaim.evidence bench-reuse`, results in `results/evidence/reuse-bench.json`):

| | Result |
| --- | --- |
| pHash, all 672,220 pairs of photos | 1 match: the same photo stored twice (a thumbnail); 0 between different photos |
| ORB, 5,000 random pairs | 0 matches (at most 5 consistent keypoints) |
| ORB, the 40,564 pairs with pHash ≤ 24 | 3 matches, each the same damage on the same car shot 4–10 s apart |
| Recompressed copy (JPEG quality 60) | 100 % found (pHash) |
| Resized copy (50 %) | 100 % found (pHash) |
| Cropped copy (~10 %) | 54.5 % with pHash alone, 99.0 % with ORB |

Without the ORB checks on scale and spread, the stamp printed on VehiDE photos (date, inspector, plate) was enough to match two different cars.

**Instructions inside an estimate.** Before any field is read, each line is checked against instruction patterns in French and English (`ignore_instructions`, `role_marker` such as `SYSTEM:`, `role_play` such as "you are now", `decision_order` such as "accept the claim", `override`), also on the line without spaces, as OCR often drops them. A matching line is removed from parsing, so an amount or a date on it is never used, wherever it is in the document; it becomes `ev-estimate-untrusted-instruction` with the sanitized text and its position. `ev-estimate-status` counts them in `untrusted_instruction_lines`. If the only amount was on such a line, the estimate is `unreadable`.

## Image agent limits

The image agent reads only the drawing, never the SVG text, so a trap such as a `<text>` saying "no damage" does not change its result. It finds the damage through the saturated red marking used by the synthetic SVGs. It does not name a car part (door, bumper): it reports a region of the vehicle box and a view (side, or front/rear). Real photos (PNG/JPEG) are analysed by the VehiDE detector below; without it they are recorded as `unsupported` with a `low_quality` issue (`vision_unavailable`), for human review.

## Estimates: PDF and OCR

| Input | Reader (`attributes.reader`) | `source_ref` | Confidence |
| --- | --- | --- | --- |
| `.txt` | `text` | `file#L5` | 0.99 |
| PDF with a text layer (PyMuPDF) | `pdf_text` | `file#p2-L1` (page, line in the page) | 0.95 |
| Scanned PDF page, PNG, JPEG | `ocr` | `file#p1-L5` | 0.9 × OCR line confidence |

- **Type detection:** from the bytes, never the extension. A PNG/JPEG is treated as a scanned estimate when its name says so (`devis`, `estimate`, `scan`, `facture`...) or when it looks like a printed page (mostly white, little colour, some dark ink); otherwise it stays an image.
- **PDF, page by page** (`page_needs_ocr`): a page goes to OCR when it has no text layer but holds an image, or when images cover at least 50 % of it and its text layer is under 20 characters or holds no estimate label (a scan with a typed header such as "Copie scannee"). Other pages use the text layer, so a small logo does not trigger OCR and an empty page is skipped. A PDF can mix both: each evidence carries its own `reader` and page, and the status lists `pages` (`page`, `reader`: `pdf_text`, `ocr`, `empty` or `skipped`, `text_chars`, `image_coverage`) with `reader: mixed` for the document. Two different amounts on a text page and a scanned page are ambiguous, as within one page.
- **OCR engine:** `rapidocr-onnxruntime` (pip only, ONNX models in the wheel, no network and no system install). Tesseract is not required. `VERICLAIM_OCR=none` disables OCR; another engine can be plugged with `ocr.set_backend()`.
- **Before OCR:** large scans are downscaled, the page is straightened (median angle of the text lines, up to 10 degrees), and OCR boxes are merged into lines by their centre and text height.
- **After OCR:** the same patterns and normalization as for text. Labels tolerate missing spaces (`Datedu devis:`). A zone whose words were glued by OCR is split back with a small lexicon of car parts (`etportiere` -> `et portiere`); the raw text stays in `ocr_raw`. OCR evidence also carries `ocr_confidence` and `ocr_engine`.
- **Failures are explicit:** no OCR engine gives `extraction_failed` with `ocr_unavailable`; a blank scan gives `low_quality`; a field read with OCR confidence below 0.8 is kept but the status becomes `partial` with a `low_quality` issue (`low_confidence_fields`); a corrupted PDF gives `extraction_failed`. At most 5 pages of a PDF are OCR'd. When OCR is off, the text pages of a mixed PDF are still read, the scanned pages are `skipped` and the status is at most `partial`, because an unread page could hold another value.
- **Measured** (`bench-estimates`, 14 generated documents, CPU): field exact match 100 % (16/16 on text PDFs, 20/20 on scans, 8/8 on mixed PDFs), status 14/14; median latency about 2 ms per text PDF, about 1.4 s per scanned page and about 1 s per mixed PDF with one scanned page, plus 0.4 to 0.6 s to load the OCR models once. On an extra sweep with heavy noise and 8 to 14 degree rotation, the amount and date were never misread: they were missing (status `unreadable`), while the reference or zone were sometimes wrong.
- **Limits:** the OCR models are mainly trained on Chinese and English, so accents may be lost; handwritten estimates and tables with columns are not handled; the fixtures are printed text, so real scans will score lower.

## Vision on real photos (VehiDE)

**Dataset.** VehiDE (Kaggle, `hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`, Apache-2.0): 13 945 photos, polygon annotations in VIA JSON, 7 damage classes: `tray_son` (paint scratch), `mop_lom` (dent), `rach` (tear), `mat_bo_phan` (missing part), `be_den` (broken lamp), `thung` (puncture), `vo_kinh` (broken glass). Extract it into `data/vehide/` (git-ignored except its README). Every photo is damaged: there are no negative images.

**Split.** The official `validation/` folder is `val` (early stopping). `test` is 10 % of the official training images, drawn by image with a fixed seed (20261212) and used once, after training. Train 10 459 images / 27 116 boxes, val 2 324 / 6 034, test 1 162 / 2 926. Polygons become their bounding boxes (detection, not segmentation).

**Model.** YOLO11n (COCO-pretrained, 2.6 M parameters) fine-tuned with Ultralytics, 40 epochs, imgsz 640, batch 32, seed 0, on photos pre-shrunk to 640 px. Training took 1.03 h on an RTX 5060 Laptop GPU. Weights: `models/yolo11n-vehide.pt` (5.5 MB); the SHA-256 is stored in each image evidence. **Licence: Ultralytics is AGPL-3.0**; it is installed by `requirements.txt`. Install the PyTorch build for your machine first when you need a specific CPU or CUDA build.

```powershell
.venv\Scripts\python -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cu128
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m vericlaim.evidence vision prepare    # VIA -> YOLO, split, 640 px copy
.venv\Scripts\python -m vericlaim.evidence vision baseline   # red-zone agent on the test split
.venv\Scripts\python -m vericlaim.evidence vision train      # about 1 h on an 8 GB laptop GPU
.venv\Scripts\python -m vericlaim.evidence vision evaluate   # once: results/vision/test-metrics.json
```

**Results on TEST** (1 158 readable photos, 2 920 boxes; 4 VehiDE JPEGs are truncated):

| Class | P | R | AP50 | AP50-95 |
| --- | --: | --: | --: | --: |
| tray_son (scratch) | 0.447 | 0.224 | 0.233 | 0.121 |
| mop_lom (dent) | 0.547 | 0.224 | 0.263 | 0.125 |
| rach (tear) | 0.423 | 0.257 | 0.257 | 0.139 |
| mat_bo_phan (missing part) | 0.685 | 0.647 | 0.677 | 0.495 |
| be_den (broken lamp) | 0.583 | 0.429 | 0.452 | 0.236 |
| thung (puncture) | 0.506 | 0.490 | 0.449 | 0.252 |
| vo_kinh (broken glass) | 0.794 | 0.719 | 0.797 | 0.584 |
| **all** | **0.570** | **0.427** | **0.447** (mAP50) | **0.279** (mAP50-95) |

- Image level: 84.8 % of the test photos get at least one detection (confidence >= 0.25). Precision cannot be measured: VehiDE has no undamaged photos.
- Confusions (confusion matrix in `results/vision/`): dents are often read as scratches (105 of 459), punctures as tears (34 of 202); scratches are the most missed class (198 of 1 154 never detected).
- Latency per photo (full-size JPEG, decoding excluded): GPU mean 37 ms, p95 44 ms; CPU (i7-13620H) mean 134 ms, p95 151 ms.
- Baseline: the SVG red-zone agent on the same photos finds a "damage" in 33 % of them, but only 1.4 % of the boxes (precision 10.7 % at IoU 0.5): it only works on the synthetic drawings.

**Evidence.** `ev-image-<file>` gets `status: analyzed`, `damage_detected`, `detections` (class, English label, confidence, box in pixels), `damage_classes`, `severity` (share of the photo covered by boxes; a missing part or broken glass is at least `moderate`), `image_size`, `model`, `model_weights_sha256`. Its confidence is the best detection's confidence, and 0.5 when nothing is detected (absence is weak evidence with a 43 % box recall). Without Ultralytics or weights, or with `VERICLAIM_VISION=none`, the photo is `unsupported` with a `vision_unavailable` issue; an inference error gives `extraction_failed`.

**Privacy.** Many VehiDE photos carry a stamp with an inspector e-mail and the licence plate, and plates are visible in some photos. The annotated examples in `results/vision/examples/` (correct, class error, false positive, missed) have the stamp blurred but stay out of git.

**Limits.** Small, thin damage (scratches, dents) is hard at 640 px with a nano model; the labels themselves overlap (a broken lamp is often also annotated as scratches); no undamaged photos, so the false-alarm rate on intact cars is unknown; a bigger model (YOLO11s/m), a larger image size or more epochs would likely help.
