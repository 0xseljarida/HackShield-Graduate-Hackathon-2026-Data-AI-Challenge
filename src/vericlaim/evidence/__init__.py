"""Claim intake, evidence extraction, and policy clause retrieval.

Reads the raw claim files (form, policy, repair estimate, images, contract)
and writes structured, sourced facts for the EvidenceStore. It never decides
coverage: fraud, consistency and the decision belong to vericlaim.decision.
"""

EXTRACTOR_VERSION = "evidence-0.1.0"
