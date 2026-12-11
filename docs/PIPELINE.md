# VeriClaim Pipeline

Claim files → Validate → Extract facts and retrieve policy clauses → EvidenceStore → Assess fraud risk and decide → CLI or review UI

The final decision reads only the validated [EvidenceStore](../contracts/evidence-store.schema.json).

For Advanced, add extractors or run independent extractors in parallel. Each extractor writes evidence using the same schema.

## EvidenceStore agreement

- The evidence module provides `claim_id`, `domain`, and `evidences`. The decision module calculates `fraud` and `consistency`, validates the completed EvidenceStore, and passes it to the final decision function.
- Each fact has a stable `evidence_id` that is unique within the claim, a `source_ref` that identifies its origin, and structured `attributes` for any values used in decisions. For example, the repair estimate uses `ev-estimate-amount` with `attributes.amount_eur` set to `1850` for `CLM-SYN-001`.
- Each retrieved clause is stored as evidence with the clause ID and exact text. The output uses `citations` for evidence IDs and `clause_ids` for policy references. Every citation must resolve to an entry in the EvidenceStore.

## First integration checks

- `CLM-SYN-001` returns `covered`, `automatic`, and `eligible_amount_eur: 1550` (€1,850 estimate minus €300 deductible), with clauses `C-01` and `C-05`. Verify that the decision still runs with the raw files unavailable.
- `CLM-SYN-002` records the missing estimate and returns `undetermined`, `human_review`, and `eligible_amount_eur: null`, with clause `C-03`. A missing document alone does not raise fraud risk.
