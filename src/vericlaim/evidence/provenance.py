"""Small helpers shared by the extractors."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import EXTRACTOR_VERSION


def json_number(value: Decimal) -> int | float:
    """Decimal -> JSON number, exact for integers (1850 stays 1850)."""
    if value == value.to_integral_value():
        return int(value)
    return float(str(value))


def provenance(method: str, sha256: str | None = None, **extra: Any) -> dict[str, Any]:
    attrs: dict[str, Any] = {"extraction_method": method, "extractor_version": EXTRACTOR_VERSION}
    if sha256 is not None:
        attrs["source_sha256"] = sha256
    attrs.update(extra)
    return attrs
