"""Draft letters, audit log and evidence graph."""

import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from vericlaim.ui.audit import AuditLog
from vericlaim.ui.graph import build_graph
from vericlaim.ui.letter import HEADER, draft_letter

from .helpers import case

TODAY = dt.date(2026, 12, 9)
REFUSAL_WORDS = ("refus", "regret", "ne peut pas être pris en charge", "fraude", "frauduleu")


class LetterTests(unittest.TestCase):
    def test_covered_letter_gives_the_amounts(self) -> None:
        text = draft_letter(case("CLM-SYN-001"), TODAY)
        self.assertTrue(text.startswith(HEADER))
        for part in ("1 850 €", "300 €", "1 550 €", "C-01", "C-05", "17/11/2026"):
            self.assertIn(part, text)

    def test_not_covered_letter_cites_the_clause_and_a_recourse(self) -> None:
        text = draft_letter(case("CLM-SYN-004"), TODAY)
        self.assertIn("C-02", text)
        self.assertIn("Mechanical failure", text)
        self.assertIn("nouvel examen", text)

    def test_review_letters_never_refuse_or_accuse(self) -> None:
        no_decision = copy.deepcopy(case("CLM-SYN-001"))
        no_decision["decision"] = None
        no_decision["store"]["error_message"] = "attachment not found: photo.jpg"
        for item in (case("CLM-SYN-002"), case("CLM-SYN-003"), no_decision):
            text = draft_letter(item, TODAY).lower()
            for word in REFUSAL_WORDS:
                self.assertNotIn(word, text, f"{item['claim_id']}: {word}")

    def test_human_review_letter_asks_for_the_missing_estimate(self) -> None:
        self.assertIn("Devis de réparation", draft_letter(case("CLM-SYN-002"), TODAY))


class AuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.log = AuditLog(Path(self._dir.name) / "audit" / "audit.jsonl")
        self.case = {**case("CLM-SYN-003"), "key": "officiel__CLM-SYN-003"}

    def tearDown(self) -> None:
        self._dir.cleanup()

    def test_review_needs_a_reviewer_and_a_comment(self) -> None:
        with self.assertRaises(ValueError):
            self.log.record_review(self.case, "approve", "", "Pièces vérifiées avec le garage.")
        with self.assertRaises(ValueError):
            self.log.record_review(self.case, "approve", "C. Martin", "  ok ")
        with self.assertRaises(ValueError):
            self.log.record_review(self.case, "delete", "C. Martin", "Pièces vérifiées avec le garage.")
        self.assertEqual(self.log.entries(), [])

    def test_entries_are_appended_and_the_latest_review_wins(self) -> None:
        self.log.record_processing(self.case)
        self.log.record_review(self.case, "request_document", "C. Martin", "Demande du devis original au garage.")
        self.log.record_review(self.case, "approve", "C. Martin", "Devis original reçu, montant confirmé.")
        entries = self.log.entries()
        self.assertEqual([e["event"] for e in entries], ["processing", "review", "review"])
        latest = self.log.latest_reviews()["officiel__CLM-SYN-003"]
        self.assertEqual((latest["action"], latest["system_route"]), ("approve", "fraud_review"))
        lines = self.log.path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(json.loads(line)["timestamp"] for line in lines))

    def test_a_corrupted_line_does_not_break_the_log(self) -> None:
        self.log.record_processing(self.case)
        with self.log.path.open("a", encoding="utf-8") as file:
            file.write("{not json\n")
        self.assertEqual([e["event"] for e in self.log.entries()], ["processing", "corrupted_line"])


class GraphTests(unittest.TestCase):
    def test_contradictions_are_red_dashed_edges_to_c04(self) -> None:
        dot = build_graph(case("CLM-SYN-003"))
        self.assertEqual(dot.count("label=\"contradiction\""), 5)  # 3 signals: 1 + 2 + 2 evidences
        self.assertIn("-> clause_C_04", dot)
        self.assertIn('"ev-image-reuse-damage-left-side" -> signal', dot)
        self.assertTrue(dot.startswith("digraph") and dot.rstrip().endswith("}"))

    def test_no_signal_no_red_edge(self) -> None:
        dot = build_graph(case("CLM-SYN-001"))
        self.assertNotIn('label="contradiction"', dot)
        self.assertIn("clause_C_01 -> decision", dot)
        self.assertIn("clause_C_05 -> decision", dot)

    def test_cited_only_keeps_cited_and_signal_evidence(self) -> None:
        item = case("CLM-SYN-001")
        full, cited = build_graph(item), build_graph(item, cited_only=True)
        self.assertLess(len(cited), len(full))
        for evidence_id in item["decision"]["citations"]:
            self.assertIn(f'"{evidence_id}"', cited)
        self.assertNotIn('"ev-form-description"', cited)

    def test_labels_are_safe_dot_strings(self) -> None:
        item = copy.deepcopy(case("CLM-SYN-001"))
        item["store"]["evidences"][0]["claim"] = 'Un "guillemet" et un \\ antislash\net une ligne'
        dot = build_graph(item)
        self.assertNotIn('"guillemet"', dot)
        self.assertNotIn("\\ antislash", dot)

    def test_case_without_decision(self) -> None:
        item = copy.deepcopy(case("CLM-SYN-001"))
        item["decision"] = None
        self.assertIn("Aucune décision", build_graph(item))


if __name__ == "__main__":
    unittest.main()
