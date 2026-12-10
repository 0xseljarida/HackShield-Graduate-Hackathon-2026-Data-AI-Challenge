"""Draft letter to the policyholder, written from the decision only (templates, no LLM).

Rules:
- a draft is never sent automatically: a claims handler reviews it first;
- a claim under review (human or fraud review) never gets a refusal or an accusation:
  the letter says the file is being examined and asks for what is missing;
- a refusal cites the clause and gives a way to contest it.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from .views import amounts, attr, cited_clauses, euros, message_fr, missing_documents

HEADER = "PROJET DE COURRIER — à relire et valider par un gestionnaire avant tout envoi"
SIGNATURE = "Le service Sinistres automobile\n(prototype VeriClaim — données synthétiques)"


def _french_date(value: str | None) -> str:
    try:
        return dt.date.fromisoformat(str(value)).strftime("%d/%m/%Y")
    except ValueError:
        return str(value or "date non renseignée")


def draft_letter(case: dict[str, Any], today: dt.date | None = None) -> str:
    decision = case.get("decision")
    today = today or dt.date.today()
    policy = attr(case, "ev-form-policy-id", "policy_id") or "—"
    incident = _french_date(attr(case, "ev-form-incident-date", "incident_date"))
    lines = [HEADER, "", f"Le {today.strftime('%d/%m/%Y')}", "",
             f"Objet : votre déclaration de sinistre {case['claim_id']} (contrat {policy})", "",
             "Madame, Monsieur,", ""]
    route = (decision or {}).get("route")

    if decision is None:
        reason = message_fr(case["store"].get("error_message")) or "une pièce n'a pas pu être lue"
        lines += [f"Nous avons bien reçu votre déclaration concernant le sinistre du {incident}.",
                  "Nous ne pouvons pas encore l'examiner, car une pièce jointe n'a pas pu être exploitée "
                  f"({reason}).",
                  "Pourriez-vous nous transmettre à nouveau vos documents (photos et devis lisibles) ? "
                  "Votre dossier sera examiné dès leur réception."]
    elif route == "automatic" and decision["coverage_decision"] == "covered":
        a = amounts(case)
        lines += [f"Nous avons examiné votre déclaration concernant le sinistre du {incident}.",
                  "Nous avons le plaisir de vous informer que les dommages sont pris en charge au titre "
                  "de la garantie collision (clause C-01) de votre contrat.", "",
                  f"- Montant du devis de réparation : {euros(a['estimate'])}",
                  f"- Franchise prévue au contrat (clause C-05) : {euros(a['deductible'])}",
                  f"- Montant pris en charge : {euros(a['eligible'])}", "",
                  "Le règlement sera effectué après validation par votre gestionnaire."]
    elif route == "automatic":
        clauses = cited_clauses(case)
        lines += [f"Nous avons examiné votre déclaration concernant le sinistre du {incident}.",
                  "Nous sommes au regret de vous informer que ce sinistre ne peut pas être pris en charge "
                  "au titre de votre contrat, pour le motif suivant :", ""]
        lines += [f"- Clause {c['clause_id']} ({c['title']}) : « {c['text']} »" for c in clauses]
        lines += ["", decision.get("explanation", ""), "",
                  "Si vous disposez d'éléments complémentaires, vous pouvez demander un nouvel examen "
                  "de votre dossier en répondant à ce courrier."]
    elif route == "fraud_review":
        lines += [f"Nous avons bien reçu votre déclaration concernant le sinistre du {incident}.",
                  "Votre dossier fait l'objet d'un examen complémentaire par un gestionnaire, conformément "
                  "à la clause C-04 de votre contrat. Cet examen est une procédure habituelle : il ne préjuge "
                  "pas de la décision qui sera prise.",
                  "Votre gestionnaire pourra vous contacter pour vérifier certains éléments de votre "
                  "déclaration. Nous reviendrons vers vous dès la fin de l'examen."]
    else:  # human_review
        missing = missing_documents(case)
        lines += [f"Nous avons bien reçu votre déclaration concernant le sinistre du {incident}.",
                  "Votre dossier est en cours d'examen par un gestionnaire (clause C-03 de votre contrat)."]
        if missing:
            lines += ["Afin de le finaliser, merci de nous transmettre :", ""]
            lines += [f"- {m}" for m in missing]
        lines += ["", "Nous reviendrons vers vous dès réception de ces éléments."]

    lines += ["", "Nous vous prions d'agréer, Madame, Monsieur, nos salutations distinguées.", "", SIGNATURE]
    return "\n".join(lines)
