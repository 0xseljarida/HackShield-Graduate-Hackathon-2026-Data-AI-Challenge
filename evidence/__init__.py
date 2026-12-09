"""VeriClaim evidence module.

Reads the raw claim files (form, policy, repair estimate, contract) and writes
structured, sourced facts for the EvidenceStore. It never decides coverage:
fraud, consistency and the final decision belong to the decision module.
"""

EXTRACTOR_VERSION = "evidence-0.1.0"
