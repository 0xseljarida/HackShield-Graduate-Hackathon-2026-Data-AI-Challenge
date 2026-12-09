"""EF-07: split the policy contract into clauses and retrieve them with BM25.

Every retrieved clause becomes an evidence (`ev-clause-c-01`, ...) carrying
the clause ID and its exact text, so the decision module can cite it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi

from .intake import _ensure_inside, rel_ref, sha256_bytes
from .models import ClaimPackage, ErrorCode, Evidence, EvidenceError
from .provenance import provenance

_HEADING = re.compile(r"^##\s+Clause\s+(?P<id>C-\d{2})\s*[-–—:]\s*(?P<title>.+?)\s*$")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "between", "by", "does", "for", "from", "has", "in", "is",
    "it", "its", "of", "on", "or", "that", "the", "their", "this", "to", "was", "when", "while", "with",
    "not", "itself", "any",
}


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    text: str
    line: int


@dataclass(frozen=True)
class ClauseHit:
    clause_id: str
    rank: int
    score: float


_SUFFIXES = ("ing", "age", "ed", "es", "s")


def stem(token: str) -> str:
    """Tiny suffix stemmer: covered / coverage / cover -> cover."""
    for suffix in _SUFFIXES:
        if len(token) - len(suffix) >= 4 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower().replace("_", " "))
    out = []
    for tok in tokens:
        if tok in _STOPWORDS:
            continue
        out.append(stem(tok))
    return out


def parse_contract(text: str) -> list[Clause]:
    clauses: list[Clause] = []
    current: tuple[str, str, int] | None = None
    body: list[str] = []

    def flush() -> None:
        if current is not None:
            clauses.append(Clause(current[0], current[1], "\n".join(body).strip(), current[2]))

    for lineno, line in enumerate(text.splitlines(), start=1):
        m = _HEADING.match(line)
        if m:
            flush()
            current, body = (m.group("id"), m.group("title"), lineno), []
        elif current is not None:
            body.append(line)
    flush()
    ids = [c.clause_id for c in clauses]
    if not clauses or len(ids) != len(set(ids)) or any(not c.text for c in clauses):
        raise EvidenceError(ErrorCode.EXTRACTION_FAILED, "contract has no clauses, a duplicate ID or an empty clause")
    return clauses


class ClauseIndex:
    def __init__(self, clauses: list[Clause]) -> None:
        self.clauses = clauses
        self._bm25 = BM25Okapi([tokenize(f"{c.title} {c.text}") for c in clauses])

    def search(self, query: str, k: int = 3) -> list[ClauseHit]:
        """Top-k clauses with a positive score; an empty list means abstention."""
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], self.clauses[i].clause_id))
        hits = [i for i in order if scores[i] > 0][:k]
        return [ClauseHit(self.clauses[i].clause_id, rank, round(float(scores[i]), 4)) for rank, i in enumerate(hits, 1)]

    def get(self, clause_id: str) -> Clause:
        return next(c for c in self.clauses if c.clause_id == clause_id)


def claim_queries(package: ClaimPackage) -> dict[str, str]:
    """Questions asked to the contract for one claim, built from its facts."""
    inc = package.claim.incident
    return {
        "coverage": f"{inc.type} {inc.description} damage coverage incident within policy effective dates",
        "evidence": "evidence of the damage repair estimate description required missing",
        "fraud": "material contradiction declared date damage repair estimate history fraud review",
        "deductible": "deductible subtracted from eligible repair amount accepted claim",
    }


def extract_clauses(package: ClaimPackage, contract_path: Path, data_root: Path) -> list[Evidence]:
    _ensure_inside(contract_path, data_root)
    if not contract_path.is_file():
        raise EvidenceError(ErrorCode.INVALID_INPUT, f"contract not found: {contract_path.name}", contract_path.name)
    raw = contract_path.read_bytes()
    clauses = parse_contract(raw.decode("utf-8"))
    index = ClauseIndex(clauses)
    ref = rel_ref(contract_path, data_root)
    sha = sha256_bytes(raw)

    retrieved: dict[str, list[dict[str, object]]] = {}
    for name, query in claim_queries(package).items():
        hits = index.search(query, k=1)
        for hit in hits:
            retrieved.setdefault(hit.clause_id, []).append(
                {"query_name": name, "query": query, "rank": hit.rank, "bm25_score": hit.score}
            )

    evidences = []
    for clause_id in sorted(retrieved):
        clause = index.get(clause_id)
        evidences.append(
            Evidence(
                evidence_id=f"ev-clause-{clause_id.lower()}",
                source_type="contract",
                source_ref=f"{ref}#{clause_id}",
                claim=f"Clause {clause_id} - {clause.title} : {clause.text}",
                confidence=1.0,
                attributes={
                    "clause_id": clause_id,
                    "title": clause.title,
                    "text": clause.text,
                    "line": clause.line,
                    "retrieval": retrieved[clause_id],
                    **provenance("bm25", sha),
                },
            )
        )
    return evidences
