"""Data shaping for the screens: amounts, clauses, risk indicators, KPIs, French wording."""

import unittest

from vericlaim.ui import views

from .helpers import case


class CaseViewTests(unittest.TestCase):
    def test_amounts_of_a_covered_claim(self) -> None:
        a = views.amounts(case("CLM-SYN-001"))
        self.assertEqual((a["estimate"], a["deductible"], a["eligible"]), (1850, 300, 1550))

    def test_cited_clauses_carry_their_exact_text(self) -> None:
        clauses = views.cited_clauses(case("CLM-SYN-001"))
        self.assertEqual([c["clause_id"] for c in clauses], ["C-01", "C-05"])
        self.assertTrue(all(c["text"] and c["evidence_id"].startswith("ev-clause-") for c in clauses))

    def test_fraud_signals_are_indicators_with_evidence(self) -> None:
        indicators = views.risk_indicators(case("CLM-SYN-003"))
        fraud = [i for i in indicators if i["kind"] == "Signal de fraude"]
        self.assertEqual(len(fraud), 3)
        self.assertEqual(fraud[0]["severity"], "high")  # exact photo reuse comes first
        self.assertIn("CLM-SYN-001", fraud[0]["message"])
        self.assertTrue(all(i["evidence_ids"] for i in indicators))

    def test_reused_estimate_alone_is_information_only(self) -> None:
        indicators = views.risk_indicators(case("CLM-SYN-004"))
        self.assertEqual([i["severity"] for i in indicators], ["info"])
        self.assertIn("pas un signal de fraude", indicators[0]["message"])

    def test_missing_estimate_is_listed(self) -> None:
        self.assertIn("Devis de réparation", views.missing_documents(case("CLM-SYN-002")))
        self.assertEqual(views.missing_documents(case("CLM-SYN-001")), [])

    def test_fraud_review_actions_never_refuse(self) -> None:
        actions = " ".join(views.recommended_actions(case("CLM-SYN-003")))
        self.assertIn("C-04", actions)
        self.assertIn("Ne pas refuser", actions)

    def test_kpis(self) -> None:
        cases = [case(f"CLM-SYN-00{i}") for i in range(1, 5)]
        k = views.kpis(cases)
        self.assertEqual((k["claims"], k["covered"], k["not_covered"], k["human_review"], k["fraud_review"]),
                         (4, 1, 1, 1, 1))
        self.assertEqual(k["review_rate"], 0.5)
        self.assertEqual(k["citation_validity"], 1.0)
        self.assertEqual(k["mean_fraud_score"], 0.25)

    def test_kpis_of_no_case(self) -> None:
        k = views.kpis([])
        self.assertEqual(k["claims"], 0)
        self.assertIsNone(k["review_rate"])

    def test_case_row(self) -> None:
        row = views.case_row(case("CLM-SYN-003"))
        self.assertEqual((row["Route"], row["Risque /100"], row["Revue"]), ("Revue fraude", 100, "En attente"))
        self.assertEqual(views.case_row(case("CLM-SYN-001"))["Montant éligible"], "1 550 €")

    def test_french_wording(self) -> None:
        self.assertEqual(views.euros(1234.5), "1 234,50 €")
        self.assertEqual(views.euros(None), "—")
        self.assertEqual(views.signal_fr("The repair estimate (2026-11-18) predates the declared incident (2026-11-25)."),
                         "Le devis (2026-11-18) est antérieur au sinistre déclaré (2026-11-25).")
        self.assertEqual(views.signal_fr("Something new."), "Something new.")
        text = views.explanation_fr(case("CLM-SYN-004")["decision"]["explanation"])
        self.assertIn("C-02", text)
        self.assertNotIn("Clause C-02 excludes", text)

    def test_audit_rows(self) -> None:
        rows = views.audit_rows([{"timestamp": "t", "event": "review", "case": "officiel__X", "claim_id": "X",
                                  "actor": "A", "action_label": "Approuvé", "comment": "ok", "system_route": "automatic"}])
        self.assertEqual(rows[0]["Événement"], "Décision du gestionnaire")
        self.assertIn("Approuvé", rows[0]["Détail"])


class FrenchFormatTests(unittest.TestCase):
    """Numbers on screen use the French format: comma decimals, spaced thousands, day-first dates."""

    def test_engine_messages_are_shown_in_french(self) -> None:
        self.assertEqual(views.message_fr("unsupported file type: attachments/prt-07-devis.txt"),
                         "type de fichier non pris en charge (attachments/prt-07-devis.txt)")
        self.assertIn("revue humaine (C-03)", views.message_fr(
            "repair estimate is missing; human review required (C-03), not a fraud signal"))
        self.assertEqual(views.message_fr("an unknown message"), "an unknown message")

    def test_reused_photo_signal_names_the_match_in_french(self) -> None:
        reason = "A claim photo matches a photo of earlier claim CLM-SYN-001 (exact match)."
        self.assertEqual(views.signal_fr(reason), "Une photo du dossier correspond à une photo du dossier "
                                                  "antérieur CLM-SYN-001 (copie identique).")

    def test_formats(self) -> None:
        self.assertEqual(views.decimal(0.987), "0,99")
        self.assertEqual(views.decimal(None), "—")
        self.assertEqual(views.ms(14433.6), "14 434 ms")
        self.assertEqual(views.fr_date("2026-12-31"), "31/12/2026")

    def test_case_row_has_no_decimal_point(self) -> None:
        row = views.case_row(case("CLM-SYN-001"))
        self.assertNotIn(".", row["Confiance"])
        self.assertTrue(row["Latence"].endswith(" ms"))


if __name__ == "__main__":
    unittest.main()
