# Evidence module

Reads the raw claim files and writes the evidence part of the EvidenceStore (`claim_id`, `domain`, `evidences`). The decision module adds `fraud` and `consistency` and decides. See [PIPELINE.md](../PIPELINE.md) for the agreement between the two modules.

## Install and run

From the repository root, with Python 3.11:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q evidence
.venv\Scripts\python -m evidence build
```

`python -m evidence build` writes one file per claim in `evidence/output/`. Pass claim IDs to build only those, for example `python -m evidence build CLM-SYN-001`.

## Modules

| File | Role |
| --- | --- |
| `intake.py` | EF-01/02: load and validate `claims.json` and `policies.json`; resolve attachments inside `data/` only; detect the real file type; SHA-256 per file |
| `form_agent.py` | EF-03: form facts (`ev-form-*`) and policy facts (`ev-policy-*`) |
| `estimate_agent.py` | EF-04: repair estimate facts (`ev-estimate-*`) from text or PDF; `ev-estimate-status` records `extracted`, `partial`, `missing` or `unreadable` |
| `clauses.py` | EF-07: split the contract into clauses and retrieve them with BM25; each hit becomes `ev-clause-c-0X` with the exact clause text |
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
| `ev-clause-c-01` … `ev-clause-c-05` | `clause_id`, `title`, `text`, `retrieval` (query, rank, BM25 score) |

Every evidence also carries `extraction_method` and `extractor_version` in `attributes`. Evidence read from a file also carries `source_sha256`.
