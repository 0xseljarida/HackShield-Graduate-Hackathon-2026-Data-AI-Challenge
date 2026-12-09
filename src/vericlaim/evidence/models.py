"""Data contracts for the evidence module (Pydantic v2)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"


class ErrorCode(str, Enum):
    """Official error states (ARCHITECTURE.md) that the evidence module can raise."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"


class EvidenceError(Exception):
    """A blocking problem with the claim file: no evidence store can be built."""

    def __init__(self, code: ErrorCode, message: str, document: str | None = None) -> None:
        super().__init__(f"{code.value}: {message}")
        self.code = code
        self.message = message
        self.document = document


class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: dt.date
    type: str = Field(min_length=1)
    description: str = Field(min_length=1)


class ClaimForm(BaseModel):
    """One entry of claims.json, validated."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(pattern=r"^[A-Z0-9-]+$")
    policy_id: str = Field(min_length=1)
    incident: Incident
    estimated_amount_eur: Decimal = Field(gt=0)
    attachments: list[str] = Field(default_factory=list)
    reported_by: str | None = None

    @field_validator("estimated_amount_eur", mode="before")
    @classmethod
    def _no_float_or_bool(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("amount must be a number, not a boolean")
        if isinstance(value, float):
            # Go through str so 1850.1 does not become 1850.0999999...
            return Decimal(str(value))
        return value


class Policy(BaseModel):
    """One entry of policies.json, validated."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str = Field(min_length=1)
    product: str
    effective_from: dt.date
    effective_to: dt.date
    coverage: list[str]
    deductible_eur: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def _period_is_ordered(self) -> "Policy":
        if self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        return self


DocumentKind = Literal["image", "estimate", "unknown"]


class Document(BaseModel):
    """An attachment that passed the safety checks."""

    model_config = ConfigDict(frozen=True)

    ref: str  # path relative to the data root, POSIX style
    kind: DocumentKind
    mime_type: str
    sha256: str
    size_bytes: int


class Issue(BaseModel):
    """A non-blocking problem recorded for the decision module (never a fraud signal)."""

    code: str
    message: str
    document: str | None = None
    evidence_id: str | None = None


class Evidence(BaseModel):
    """One fact in the EvidenceStore (fields of the official schema)."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class ClaimPackage(BaseModel):
    """A validated claim with its policy and safe attachments. Never given to the arbiter."""

    claim: ClaimForm
    policy: Policy
    claims_ref: str
    policies_ref: str
    documents: list[Document]
    issues: list[Issue] = Field(default_factory=list)
