"""Audit log of the interface: one JSON object per line, appended, never rewritten."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

ACTIONS = {
    "approve": "Approuvé",
    "reject": "Refusé",
    "request_document": "Pièce demandée",
}
MIN_COMMENT_CHARS = 10


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path

    def append(self, event: str, case_key: str, **details: Any) -> dict[str, Any]:
        entry = {"timestamp": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                 "event": event, "case": case_key, **details}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def record_processing(self, case: dict[str, Any]) -> dict[str, Any]:
        decision = case.get("decision") or {}
        return self.append("processing", case["key"], claim_id=case["claim_id"],
                           route=decision.get("route"), coverage_decision=decision.get("coverage_decision"),
                           fraud_score=decision.get("fraud_score"), total_ms=case.get("total_ms"),
                           actor="pipeline")

    def record_review(self, case: dict[str, Any], action: str, reviewer: str, comment: str) -> dict[str, Any]:
        """A human decision on a claim. The comment and the reviewer's name are mandatory."""
        if action not in ACTIONS:
            raise ValueError(f"Action inconnue : {action}")
        reviewer, comment = reviewer.strip(), comment.strip()
        if not reviewer:
            raise ValueError("Le nom du gestionnaire est obligatoire.")
        if len(comment) < MIN_COMMENT_CHARS:
            raise ValueError(f"Le commentaire est obligatoire ({MIN_COMMENT_CHARS} caractères minimum).")
        decision = case.get("decision") or {}
        return self.append("review", case["key"], claim_id=case["claim_id"], action=action,
                           action_label=ACTIONS[action], actor=reviewer, comment=comment,
                           system_route=decision.get("route"),
                           system_decision=decision.get("coverage_decision"))

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        rows = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    rows.append({"event": "corrupted_line", "raw": line[:200]})
        return rows

    def for_case(self, case_key: str) -> list[dict[str, Any]]:
        return [e for e in self.entries() if e.get("case") == case_key]

    def latest_reviews(self) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for entry in self.entries():
            if entry.get("event") == "review":
                latest[entry["case"]] = entry
        return latest
