"""The VeriClaim pipeline run stage by stage, with the status and duration of each stage.

It calls the same functions as `vericlaim.evidence.store.build_evidence_store`, in the
same order, and builds the same EvidenceStore (checked by tests/ui/test_pipeline.py).
The difference is for display: a failing agent is recorded and the next agents still
run, so the screen shows every problem at once. The store is still an error result
when any agent fails, exactly as in the CLI, and the arbiter then gives no decision.

The arbiter (`decide_claim`) only receives the EvidenceStore, never the raw files.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from time import perf_counter
from typing import Any

from vericlaim.decision.adjudicate import decide_claim
from vericlaim.decision.handoff import complete_evidence_store
from vericlaim.evidence import EXTRACTOR_VERSION
from vericlaim.evidence.clauses import extract_clauses
from vericlaim.evidence.estimate_agent import extract_estimates
from vericlaim.evidence.form_agent import extract_form, extract_policy
from vericlaim.evidence.image_agent import extract_images
from vericlaim.evidence.models import ErrorCode, EvidenceError
from vericlaim.evidence.reuse import reuse_evidences
from vericlaim.evidence.store import validate_store
from vericlaim.evidence.validation import validate_claim
from vericlaim.evidence.validation_evidence import validation_evidences

from .views import CONSISTENCY_LABELS, DECISION_LABELS, ROUTE_LABELS, message_fr
from .workspace import Dataset, Workspace, case_key

STAGES = {
    "validation": "Validation du dossier et des pièces",
    "form": "Formulaire et police",
    "estimate": "Devis (texte, PDF, OCR)",
    "images": "Images (SVG, YOLO VehiDE)",
    "clauses": "Clauses du contrat (BM25)",
    "reuse": "Réutilisation de pièces",
    "store": "EvidenceStore (schéma JSON)",
    "fraud": "Signaux de fraude et cohérence",
    "decision": "Décision (arbitre aveugle)",
    "citations": "Vérification des citations",
}

StageCallback = Callable[[dict[str, Any]], None]


def _stage(name: str, status: str, started: float, detail: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "label": STAGES[name], "status": status,
            "duration_ms": round((perf_counter() - started) * 1000, 1), "detail": detail, **extra}


def _error_store(claim_id: str, code: str, message: str, validation: dict[str, Any]) -> dict[str, Any]:
    return {"claim_id": claim_id, "domain": "auto", "processing_status": code, "error_code": code,
            "error_message": message, "validation": validation, "extractor_version": EXTRACTOR_VERSION}


def run_claim(ws: Workspace, dataset: Dataset, claim_id: str, on_stage: StageCallback | None = None,
              reference_date: dt.date | None = None) -> dict[str, Any]:
    """Process one claim and return the case shown by the interface (not saved)."""
    stages: list[dict[str, Any]] = []
    total_start = perf_counter()

    def emit(stage: dict[str, Any]) -> None:
        stages.append(stage)
        if on_stage:
            on_stage(stage)

    ref_date = reference_date or dataset.reference_date
    start = perf_counter()
    report, package = validate_claim(claim_id, dataset.claims_path, dataset.policies_path, ws.data_root, ref_date)
    validation = report.model_dump(mode="json")
    if package is None:
        first = report.errors[0]
        emit(_stage("validation", "error", start, message_fr(first.message), code=report.status))
        for name in ("form", "estimate", "images", "clauses", "reuse", "store"):
            emit({"name": name, "label": STAGES[name], "status": "skipped", "duration_ms": 0.0,
                  "detail": "Non exécuté : le dossier n'a pas passé la validation."})
        store = _error_store(claim_id, report.status, first.message, validation)
    else:
        warn = f"{len(report.warnings)} avertissement(s)" if report.warnings else "Dossier valide"
        emit(_stage("validation", "warning" if report.warnings else "ok", start,
                    f"{warn}, {len(package.documents)} pièce(s) acceptée(s)."))
        store = _extract(ws, dataset, package, report, validation, emit)

    decision, completed = None, None
    if store.get("processing_status") == "completed":
        start = perf_counter()
        completed = complete_evidence_store(store)
        if completed is None:
            emit(_stage("fraud", "error", start, "L'EvidenceStore complété ne respecte pas le schéma."))
        else:
            n = len(completed.conflicts)
            emit(_stage("fraud", "warning" if n else "ok", start,
                        f"Score {completed.store['fraud']['score']:.2f}, {n} signal(aux), "
                        f"cohérence : {CONSISTENCY_LABELS.get(completed.store['consistency']['status'], completed.store['consistency']['status']).lower()}."))
        start = perf_counter()
        decision = decide_claim(store)  # only the EvidenceStore: the arbiter never sees the raw files
        if decision is None:
            emit(_stage("decision", "error", start, "Aucune décision avec des citations valides : traitement manuel."))
        else:
            emit(_stage("decision", "ok", start,
                        f"{DECISION_LABELS[decision['coverage_decision']]} · {ROUTE_LABELS[decision['route']]}, "
                        f"clauses {', '.join(decision['clause_ids'])}."))
    else:
        for name in ("fraud", "decision"):
            emit({"name": name, "label": STAGES[name], "status": "skipped", "duration_ms": 0.0,
                  "detail": "Non exécuté : aucune EvidenceStore exploitable."})

    start = perf_counter()
    check = citation_check(store, decision)
    status = "ok" if check["valid"] else ("skipped" if decision is None else "error")
    emit(_stage("citations", status, start, check["detail"]))

    fraud = completed.store["fraud"] if completed else None
    consistency = completed.store["consistency"] if completed else None
    conflicts = [{"reason": s.reason, "evidence_ids": list(s.evidence_ids), "weight": s.weight}
                 for s in (completed.conflicts if completed else [])]
    return {
        "key": case_key(dataset.key, claim_id),
        "dataset": dataset.key,
        "dataset_label": dataset.label,
        "claim_id": claim_id,
        "processed_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "reference_date": validation.get("reference_date"),
        "stages": stages,
        "total_ms": round((perf_counter() - total_start) * 1000, 1),
        "store": store,
        "fraud": fraud,
        "consistency": consistency,
        "conflicts": conflicts,
        "decision": decision,
        "citation_check": check,
    }


def _extract(ws: Workspace, dataset: Dataset, package: Any, report: Any, validation: dict[str, Any],
             emit: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Run each agent; record a failure and go on with the others."""
    evidences: list[Any] = []
    issues: list[Any] = []
    errors: list[tuple[str, str]] = []

    def agent(name: str, run: Callable[[], tuple[list[Any], list[Any]]]) -> None:
        start = perf_counter()
        try:
            found, found_issues = run()
        except EvidenceError as err:
            errors.append((err.code.value, err.message))
            emit(_stage(name, "error", start, message_fr(err.message), code=err.code.value))
            return
        except Exception as exc:  # an agent bug must not stop the other agents
            errors.append((ErrorCode.EXTRACTION_FAILED.value, f"{type(exc).__name__}: {exc}"))
            emit(_stage(name, "error", start, f"{type(exc).__name__}: {exc}", code="extraction_failed"))
            return
        evidences.extend(found)
        issues.extend(found_issues)
        ids = [e.evidence_id for e in found]
        status = "warning" if found_issues else "ok"
        detail = f"{len(ids)} preuve(s)" + (f", {len(found_issues)} problème(s) : "
                                            + "; ".join(message_fr(i.message) for i in found_issues) if found_issues else "")
        emit(_stage(name, status, start, detail, evidence_ids=ids))

    agent("form", lambda: (extract_form(package, ws.data_root) + extract_policy(package, ws.data_root)
                           + validation_evidences(report, package), []))
    agent("estimate", lambda: extract_estimates(package, ws.data_root))
    agent("images", lambda: extract_images(package, ws.data_root))
    agent("clauses", lambda: (extract_clauses(package, ws.contract, ws.data_root), []))
    agent("reuse", lambda: (reuse_evidences(package, dataset.claims_path, ws.data_root, dataset.history,
                                            taken={e.evidence_id for e in evidences}), []))

    start = perf_counter()
    if errors:
        code, message = errors[0]
        emit(_stage("store", "error", start, f"Pas d'EvidenceStore : {message}"))
        return _error_store(package.claim.claim_id, code, message, validation)
    store = {
        "claim_id": package.claim.claim_id,
        "domain": "auto",
        "evidences": [e.model_dump(mode="json") for e in evidences],
        "processing_status": "completed",
        "issues": [i.model_dump(mode="json") for i in issues],
        "validation": validation,
        "documents": [d.model_dump(mode="json") for d in package.documents],
        "extractor_version": EXTRACTOR_VERSION,
    }
    problems = validate_store(store, ws.schema)
    if problems:
        emit(_stage("store", "error", start, "; ".join(problems[:3])))
        return _error_store(package.claim.claim_id, ErrorCode.EXTRACTION_FAILED.value,
                            "evidence store does not match the schema", validation)
    emit(_stage("store", "ok", start, f"{len(evidences)} preuves, schéma valide."))
    return store


def citation_check(store: dict[str, Any], decision: dict[str, Any] | None) -> dict[str, Any]:
    """Every cited evidence must exist in the store, and the cited clauses must be retrieved clauses."""
    if decision is None:
        return {"valid": False, "cited": 0, "existing": 0, "missing": [],
                "detail": "Pas de décision, donc pas de citation à vérifier."}
    by_id = {e["evidence_id"]: e for e in store.get("evidences", [])}
    cited = decision.get("citations", [])
    missing = [i for i in cited if i not in by_id]
    clauses = {by_id[i]["attributes"].get("clause_id") for i in cited
               if i in by_id and by_id[i]["source_type"] == "contract"} - {None}
    valid = bool(cited) and not missing and clauses == set(decision.get("clause_ids", []))
    detail = f"{len(cited) - len(missing)}/{len(cited)} citations trouvées dans l'EvidenceStore"
    detail += ", clauses cohérentes." if valid else (f", inconnues : {missing}." if missing else ", clauses incohérentes.")
    return {"valid": valid, "cited": len(cited), "existing": len(cited) - len(missing), "missing": missing,
            "detail": detail}
