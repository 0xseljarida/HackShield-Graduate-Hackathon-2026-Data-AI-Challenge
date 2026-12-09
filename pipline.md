# VeriClaim Pipeline

Claim files → Validate → Extract facts and retrieve policy clauses → EvidenceStore → Assess fraud risk and decide → CLI or review UI

The final decision reads only the validated [EvidenceStore](contracts/evidence-store.schema.json).

For Advanced, add extractors or run independent extractors in parallel. Each extractor writes evidence using the same schema.
