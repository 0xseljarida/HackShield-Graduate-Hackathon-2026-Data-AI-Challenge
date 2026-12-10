"""Shape processed cases for the screens: labels, amounts, clauses, risks, indicators."""

from __future__ import annotations

import math
import re
from statistics import mean
from typing import Any

DECISION_LABELS = {"covered": "Couvert", "not_covered": "Non couvert", "undetermined": "Indéterminé", None: "Sans décision"}
ROUTE_LABELS = {"automatic": "Automatique", "human_review": "Revue humaine", "fraud_review": "Revue fraude",
                None: "Traitement manuel"}
ROUTE_COLORS = {"automatic": "#245337", "human_review": "#714F17", "fraud_review": "#89202C", None: "#53596C"}
SEVERITY_LABELS = {"high": "Élevée", "medium": "Moyenne", "low": "Faible", "info": "Information"}
STAGE_ICONS = {"ok": "✅", "warning": "⚠️", "error": "❌", "skipped": "⏭️"}
DATASET_SHORT = {"officiel": "Officiel", "validation": "Validation", "test": "Test", "perturb": "Perturbation",
                 "nouveaux": "Nouveau"}
DISCLAIMER = "Le score de risque oriente le dossier vers un examen ; il ne constitue pas une preuve de fraude."


def by_id(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {e["evidence_id"]: e for e in case["store"].get("evidences", [])}


def attr(case: dict[str, Any], evidence_id: str, key: str) -> Any:
    return by_id(case).get(evidence_id, {}).get("attributes", {}).get(key)


def route(case: dict[str, Any]) -> str | None:
    return (case.get("decision") or {}).get("route")


def needs_review(case: dict[str, Any]) -> bool:
    """Human or fraud review, or no automatic decision at all (unusable claim)."""
    return route(case) != "automatic"


def risk_score(case: dict[str, Any]) -> int | None:
    decision = case.get("decision")
    if decision is None:
        return None
    return round(100 * float(decision.get("fraud_score", 0.0)))


def euros(value: Any) -> str:
    if value is None:
        return "—"
    number = float(value)
    text = f"{number:,.2f}".replace(",", " ").replace(".", ",")
    return (text[:-3] if text.endswith(",00") else text) + " €"


def decimal(value: Any, digits: int = 2) -> str:
    """French decimal with a comma, a dash when the value is missing."""
    return "—" if value is None else f"{float(value):.{digits}f}".replace(".", ",")


def ms(value: Any) -> str:
    """A duration in whole milliseconds with a thin space every three digits: 14 434 ms."""
    return "—" if value is None else f"{float(value):,.0f}".replace(",", "\u202f") + " ms"


ACTORS = {"pipeline": "Moteur"}


def fr_date(value: Any) -> str:
    """2026-01-01 → 01/01/2026; anything else is shown as it is."""
    text = "" if value is None else str(value)
    parts = text[:10].split("-")
    return "/".join(reversed(parts)) if len(parts) == 3 and len(text) >= 10 else (text or "—")
_MESSAGES = [
    (r"unsupported file type: (.+)", "type de fichier non pris en charge ({0})"),
    (r"attachment not found: (.+)", "pièce jointe introuvable ({0})"),
    (r"attachment is empty: (.+)", "pièce jointe vide ({0})"),
    (r"attachment too large \((\d+) bytes\): (.+)", "pièce jointe trop volumineuse ({1})"),
    (r"repair estimate is missing; human review required \(C-03\), not a fraud signal",
     "devis absent : revue humaine (C-03), ce n'est pas un signal de fraude"),
    (r"PDF has no readable text", "le PDF ne contient pas de texte lisible"),
    (r"unreadable PDF: .+", "PDF illisible"),
    (r"photo could not be decoded", "la photo n'a pas pu être décodée"),
    (r"unreadable scanned image", "scan illisible"),
    (r"scanned estimate: no text recognized \(blank or unreadable scan\)", "devis scanné : aucun texte reconnu"),
    (r"amount unreadable or ambiguous: .+", "montant illisible ou ambigu"),
    (r"date unreadable or ambiguous: .+", "date illisible ou ambiguë"),
    (r"estimate field not found: (.+)", "champ du devis introuvable ({0})"),
    (r"low OCR confidence .*", "confiance OCR faible sur certains champs"),
    (r"unsupported estimate type (.+)", "type de devis non pris en charge ({0})"),
    (r"unsupported image type (.+?); human review", "type d'image non pris en charge ({0}) : revue humaine"),
    (r"vision_unavailable: .+", "détecteur de dommages indisponible : revue humaine"),
    (r"ocr_unavailable: .+", "OCR indisponible"),
    (r"(?:malformed SVG|SVG could not be rendered|SVG has no usable size): .+", "dessin SVG illisible"),
    (r"No supported decision with valid citations\.", "aucune décision étayée par des citations valides"),
]


def message_fr(text: Any) -> str:
    """French wording of an engine message for display (the stored JSON keeps the original)."""
    text = str(text or "")
    for pattern, template in _MESSAGES:
        match = re.fullmatch(pattern, text.strip())
        if match:
            return template.format(*match.groups())
    return text


CONSISTENCY_LABELS = {"consistent": "Cohérent", "inconsistent": "Contradictions relevées",
                      "ambiguous": "À vérifier"}


def case_row(case: dict[str, Any], review: dict[str, Any] | None = None) -> dict[str, Any]:
    decision = case.get("decision") or {}
    return {
        "Dossier": case["claim_id"],
        "Jeu": DATASET_SHORT.get(case.get("dataset"), case.get("dataset")),
        "Décision": DECISION_LABELS.get(decision.get("coverage_decision")),
        "Route": ROUTE_LABELS.get(decision.get("route")),
        "Risque /100": risk_score(case),
        "Montant éligible": euros(decision.get("eligible_amount_eur")) if decision else "—",
        "Confiance": decimal(decision.get("confidence")),
        "Latence": ms(case.get("total_ms")),
        "Revue": (review or {}).get("action_label", "—" if not needs_review(case) else "En attente"),
        "key": case["key"],
    }


def amounts(case: dict[str, Any]) -> dict[str, Any]:
    decision = case.get("decision") or {}
    return {
        "declared": attr(case, "ev-form-declared-amount", "amount_eur"),
        "estimate": attr(case, "ev-estimate-amount", "amount_eur"),
        "deductible": attr(case, "ev-policy-deductible", "deductible_eur"),
        "eligible": decision.get("eligible_amount_eur"),
    }


def clause_evidences(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Every clause the retriever found, with whether the decision cites it."""
    cited = set((case.get("decision") or {}).get("citations", []))
    rows = []
    for evidence_id, item in by_id(case).items():
        a = item.get("attributes", {})
        if item["source_type"] != "contract" or not a.get("clause_id"):
            continue
        retrieval = (a.get("retrieval") or [{}])[0]
        rows.append({"evidence_id": evidence_id, "clause_id": a["clause_id"], "title": a.get("title", ""),
                     "text": a.get("text", ""), "line": a.get("line"), "cited": evidence_id in cited,
                     "query": retrieval.get("query_name"), "bm25": retrieval.get("bm25_score"),
                     "source_ref": item["source_ref"]})
    return sorted(rows, key=lambda r: r["clause_id"])


def cited_clauses(case: dict[str, Any]) -> list[dict[str, Any]]:
    wanted = (case.get("decision") or {}).get("clause_ids", [])
    return [c for c in clause_evidences(case) if c["clause_id"] in wanted and c["cited"]]


_SIGNAL_PATTERNS = [
    (re.compile(r"The repair estimate \((.+?)\) predates the declared incident \((.+?)\)\."),
     "Le devis ({0}) est antérieur au sinistre déclaré ({1})."),
    (re.compile(r"The declared amount \((.+?) EUR\) differs from the repair estimate \((.+?) EUR\)\."),
     "Le montant déclaré ({0} €) s'écarte du devis ({1} €) de plus de 20 %."),
    (re.compile(r"A claim photo matches a photo of earlier claim (\S+) \((.+?) match\)\."),
     "Une photo du dossier correspond à une photo du dossier antérieur {0} ({1})."),
]

MATCH_TYPES = {"exact": "copie identique", "perceptual": "photo très proche", "near_duplicate": "quasi-doublon"}


def signal_fr(reason: str) -> str:
    """French wording of a fraud signal from the decision module (unknown wording kept as is)."""
    for pattern, template in _SIGNAL_PATTERNS:
        match = pattern.fullmatch(reason)
        if match:
            return _fill(template, match)
    return reason


_EXPLANATIONS = [
    ("Material contradictions require fraud review under clause C-04: ",
     "Contradictions matérielles : revue fraude au titre de la clause C-04. "),
    ("The active policy covers the collision. The repair estimate is reduced by the deductible.",
     "Le contrat actif couvre la collision. Le montant du devis est diminué de la franchise (C-05)."),
    ("Clause C-02 excludes a mechanical failure without an insured collision. The policy provides no breakdown "
     "coverage.", "La clause C-02 exclut une panne mécanique sans collision assurée. Le contrat ne prévoit pas de "
                  "garantie panne."),
    ("Clause C-01 covers only incidents between the policy effective dates.",
     "La clause C-01 ne couvre que les sinistres survenus pendant la période du contrat."),
    ("Clause C-03 requires human review.", "La clause C-03 impose une revue humaine."),
    ("The repair estimate is missing.", "Le devis de réparation est absent."),
    ("The repair estimate is incomplete.", "Le devis de réparation est incomplet."),
    ("The repair estimate is unreadable.", "Le devis de réparation est illisible."),
    ("The declared incident date is in the future.", "La date du sinistre déclarée est dans le futur."),
    ("No photo shows a visible damage (photos rejected, unsupported or without damage).",
     "Aucune photo ne montre de dommage visible (photos refusées, non prises en charge ou sans dommage)."),
    ("No photo of the damage was provided.", "Aucune photo du dommage n'a été fournie."),
]
_PERIOD = re.compile(r"The incident \((.+?)\) occurred (before the policy start|after the policy end) \((.+?) to (.+?)\)\.")


def explanation_fr(text: str) -> str:
    """French wording of the decision explanation (the JSON output keeps the original text)."""
    out = _PERIOD.sub(lambda m: f"Le sinistre ({m.group(1)}) est survenu "
                                f"{'avant le début' if 'before' in m.group(2) else 'après la fin'} du contrat "
                                f"({m.group(3)} au {m.group(4)}).", text)
    for english, french in _EXPLANATIONS:
        out = out.replace(english, french)
    for pattern, template in _SIGNAL_PATTERNS:
        out = pattern.sub(lambda m, t=template: _fill(t, m), out)
    return out


def _fill(template: str, match: re.Match) -> str:
    groups = list(match.groups())
    if template.startswith("Une photo"):
        groups[1] = MATCH_TYPES.get(groups[1], f"correspondance {groups[1]}")
    return template.format(*groups)


def _signal_severity(weight: float) -> str:
    return "high" if weight >= 0.75 else "medium"


def risk_indicators(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Fraud signals (contradictions, reuse) and other anomalies that call for a review."""
    rows = [{"severity": _signal_severity(c["weight"]), "kind": "Signal de fraude", "message": signal_fr(c["reason"]),
             "evidence_ids": c["evidence_ids"], "clause": "C-04"} for c in case.get("conflicts", [])]
    items = by_id(case)
    for evidence_id, item in items.items():
        a = item.get("attributes", {})
        if evidence_id.startswith("ev-validation-"):
            rows.append({"severity": "info", "kind": "Anomalie de validation", "message": item["claim"],
                         "evidence_ids": [evidence_id], "clause": a.get("related_clause")})
        elif evidence_id.startswith("ev-estimate-reuse-"):
            rows.append({"severity": "info", "kind": "Devis déjà vu",
                         "message": item["claim"] + " (pas un signal de fraude à lui seul : un même modèle de "
                                                    "devis peut revenir)", "evidence_ids": [evidence_id], "clause": None})
        elif evidence_id.startswith("ev-estimate-untrusted"):
            rows.append({"severity": "medium", "kind": "Instruction suspecte dans le devis", "message": item["claim"],
                         "evidence_ids": [evidence_id], "clause": None})
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    return sorted(rows, key=lambda r: order[r["severity"]])


def anomalies(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Validation errors and warnings, and the agents' non-blocking issues."""
    validation = case["store"].get("validation", {})
    rows = [{"Gravité": "Erreur", "Code": f["code"], "Message": f["message"], "Pièce": f.get("document") or "—"}
            for f in validation.get("errors", [])]
    rows += [{"Gravité": "Avertissement", "Code": f["code"], "Message": f["message"], "Pièce": f.get("document") or "—"}
             for f in validation.get("warnings", [])]
    rows += [{"Gravité": "Problème d'agent", "Code": i["code"], "Message": i["message"], "Pièce": i.get("document") or "—"}
             for i in case["store"].get("issues", [])]
    return rows


def missing_documents(case: dict[str, Any]) -> list[str]:
    missing = []
    items = by_id(case)
    if "ev-validation-missing-estimate" in items or attr(case, "ev-estimate-status", "status") == "missing":
        missing.append("Devis de réparation")
    if "ev-validation-missing-photo" in items:
        missing.append("Photo des dommages")
    for field in attr(case, "ev-estimate-status", "missing_fields") or []:
        missing.append(f"Devis : champ « {field} » illisible ou absent")
    for evidence_id, item in by_id(case).items():
        if evidence_id.startswith("ev-image-") and not evidence_id.startswith("ev-image-reuse-") \
                and item["attributes"].get("status") in {"rejected", "unsupported"}:
            missing.append(f"Photo exploitable (la pièce {item['source_ref']} n'a pas pu être analysée)")
    if case["store"].get("processing_status") != "completed":
        missing.append(f"Pièce lisible et conforme ({message_fr(case['store'].get('error_message'))})")
    return list(dict.fromkeys(missing))


def recommended_actions(case: dict[str, Any]) -> list[str]:
    decision = case.get("decision")
    r = route(case)
    if decision is None:
        return ["Contacter l'assuré pour obtenir des pièces lisibles, puis relancer le traitement.",
                "Aucune décision automatique n'a été produite : un gestionnaire traite le dossier."]
    if r == "automatic" and decision["coverage_decision"] == "covered":
        return [f"Valider le règlement de {euros(decision['eligible_amount_eur'])} (franchise déduite, clause C-05).",
                "Envoyer le courrier d'acceptation après relecture."]
    if r == "automatic":
        return ["Relire la clause citée et envoyer le courrier de non-prise en charge avec les voies de recours."]
    if r == "fraud_review":
        return ["Transmettre au gestionnaire chargé des examens complémentaires (clause C-04).",
                "Vérifier chaque contradiction citée auprès de l'assuré et du garage, sans accusation.",
                "Ne pas refuser ni accepter avant la fin de l'examen."]
    actions = [f"Demander : {m}." for m in missing_documents(case)]
    return actions or ["Examiner les preuves citées et compléter le dossier (clause C-03)."]


def stage_rows(case: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"Étape": s["label"], "Statut": f"{STAGE_ICONS[s['status']]} {s['status']}",
             "Durée (ms)": s["duration_ms"], "Détail": s["detail"]} for s in case.get("stages", [])]


def evidence_rows(case: dict[str, Any]) -> list[dict[str, Any]]:
    cited = set((case.get("decision") or {}).get("citations", []))
    return [{"Citée": "★" if e["evidence_id"] in cited else "", "evidence_id": e["evidence_id"],
             "Source": e["source_type"], "Référence": e["source_ref"], "Confiance": e["confidence"],
             "Fait": e["claim"]} for e in case["store"].get("evidences", [])]


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def kpis(cases: list[dict[str, Any]]) -> dict[str, Any]:
    decisions = [c["decision"] for c in cases if c.get("decision")]
    routes = [route(c) for c in cases]
    latencies = [c["total_ms"] for c in cases if c.get("total_ms") is not None]
    valid = [c for c in cases if c.get("decision") and c.get("citation_check", {}).get("valid")]
    count = len(cases)
    return {
        "claims": count,
        "covered": sum(d["coverage_decision"] == "covered" for d in decisions),
        "not_covered": sum(d["coverage_decision"] == "not_covered" for d in decisions),
        "human_review": routes.count("human_review"),
        "fraud_review": routes.count("fraud_review"),
        "no_decision": routes.count(None),
        "automatic": routes.count("automatic"),
        "mean_fraud_score": round(mean(d["fraud_score"] for d in decisions), 3) if decisions else None,
        "review_rate": (count - routes.count("automatic")) / count if count else None,
        "latency_mean_ms": round(mean(latencies), 1) if latencies else None,
        "latency_p95_ms": percentile(latencies, 0.95),
        "citation_validity": len(valid) / len(decisions) if decisions else None,
    }


def decision_counts(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for case in cases:
        decision = case.get("decision") or {}
        label = (f"{DECISION_LABELS[decision.get('coverage_decision')]} · {ROUTE_LABELS[decision.get('route')]}"
                 if decision else ROUTE_LABELS[None])
        counts[label] = counts.get(label, 0) + 1
    return [{"Décision": k, "Dossiers": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]


AUDIT_EVENTS = {"processing": "Traitement automatique", "review": "Décision du gestionnaire",
                "submission": "Dépôt du dossier", "corrupted_line": "Ligne illisible"}


def audit_rows(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for e in entries:
        if e.get("event") == "review":
            detail = f"{e.get('action_label')} — {e.get('comment')} (système : {ROUTE_LABELS.get(e.get('system_route'))})"
        elif e.get("event") == "processing":
            score = e.get("fraud_score")
            detail = (f"{DECISION_LABELS.get(e.get('coverage_decision'))} · {ROUTE_LABELS.get(e.get('route'))}"
                      + (f" · risque {round(100 * score)}/100" if score is not None else "")
                      + f" · {ms(e.get('total_ms'))}")
        elif e.get("event") == "submission":
            detail = f"{e.get('files')} pièce(s) jointe(s)"
        else:
            detail = e.get("raw", "")
        rows.append({"Horodatage (UTC)": e.get("timestamp", ""), "Événement": AUDIT_EVENTS.get(e.get("event"), e.get("event")),
                     "Dossier": e.get("claim_id") or e.get("case"), "Acteur": ACTORS.get(e.get("actor", ""), e.get("actor", "")), "Détail": detail,
                     "case": e.get("case")})
    return rows
