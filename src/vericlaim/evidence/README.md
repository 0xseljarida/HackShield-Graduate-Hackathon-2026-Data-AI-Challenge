# Evidence module

Reads the raw claim files and writes the evidence part of the EvidenceStore (`claim_id`, `domain`, `evidences`). The decision module adds `fraud` and `consistency` and decides. See [PIPELINE.md](../../../PIPELINE.md) for the agreement between the two modules.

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

Tests live in `tests/evidence/` (unittest; pytest also runs them).

## Modules

| File | Role |
| --- | --- |
| `validation.py` | EF-01/02: `validate_claim()` returns a `ValidationReport` with every finding (errors that block the claim, warnings for the decision module, `checks` facts) |
| `intake.py` | EF-01/02: load and validate `claims.json` and `policies.json`; resolve attachments inside `data/` only; detect the real file type; SHA-256 per file |
| `form_agent.py` | EF-03: form facts (`ev-form-*`) and policy facts (`ev-policy-*`) |
| `estimate_agent.py` | EF-04: repair estimate facts (`ev-estimate-*`) from text, a PDF text layer, or OCR of a scan (scanned PDF, PNG, JPEG); `ev-estimate-status` records `extracted`, `partial`, `missing` or `unreadable` |
| `ocr.py` | Pluggable OCR backend (default RapidOCR, offline), deskew, grouping of OCR boxes into lines |
| `estimate_fixtures.py` | Deterministic estimate documents (text PDF, 2-page PDF, injection, scanned PDF/PNG/JPEG, degraded scan, blank scan, corrupted PDF) and the `bench-estimates` benchmark |
| `image_agent.py` | EF-05: sanitize each SVG (defusedxml, whitelist: no text, script, foreignObject, handler or external reference), rasterize it with resvg, then locate the red damage marking with OpenCV; `ev-image-<file>` |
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
| `ev-clause-c-01` … `ev-clause-c-05` | `clause_id`, `title`, `text`, `retrieval` (query, rank, BM25 score) |

Every evidence also carries `extraction_method` and `extractor_version` in `attributes`. Evidence read from a file also carries `source_sha256`.

## Image agent limits

The image agent reads only the drawing, never the SVG text, so a trap such as a `<text>` saying "no damage" does not change its result. It finds the damage through the saturated red marking used by the synthetic SVGs. It does not name a car part (door, bumper): it reports a region of the vehicle box and a view (side, or front/rear). Real photos (PNG/JPEG, VehiDE) are recorded as `unsupported` with a `low_quality` issue, for human review.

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
