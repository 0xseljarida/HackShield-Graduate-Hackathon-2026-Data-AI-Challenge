"""The HTML components of the interface and the interactive evidence graph."""

import re
import unittest

from vericlaim.ui import graph, theme

from .helpers import case


class ThemeTests(unittest.TestCase):
    def test_status_follows_decision_and_route(self) -> None:
        self.assertEqual(theme.status_key(case("CLM-SYN-001")), "covered")
        self.assertEqual(theme.status_key(case("CLM-SYN-002")), "human")
        self.assertEqual(theme.status_key(case("CLM-SYN-003")), "fraud")
        self.assertEqual(theme.status_key(case("CLM-SYN-004")), "not_covered")
        self.assertEqual(theme.status_key({"decision": None}), "manual")

    def test_components_are_one_line_and_escaped(self) -> None:
        # Streamlit's markdown turns an indented line into a code block: the HTML stays on one line.
        for markup in (theme.hero(case("CLM-SYN-003")), theme.stepper(case("CLM-SYN-001")["stages"]),
                       theme.risk_list(case("CLM-SYN-003"), [{"severity": "high", "kind": "k", "message": "<b>x</b>",
                                                              "evidence_ids": ["ev-a"], "clause": "C-04"}])):
            self.assertNotIn("\n", markup)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", theme.risk_list(case("CLM-SYN-003"), [
            {"severity": "high", "kind": "k", "message": "<b>x</b>", "evidence_ids": [], "clause": None}]))
        self.assertNotIn("\n", theme.css())

    def test_hero_shows_the_route_and_the_amount(self) -> None:
        covered = theme.hero(case("CLM-SYN-001"))
        self.assertIn("Couvert · Automatique", covered)
        self.assertIn("1 550 €", covered)
        self.assertIn("Revue fraude", theme.hero(case("CLM-SYN-003")))

    def test_stepper_marks_pending_and_running_stages(self) -> None:
        stages = case("CLM-SYN-001")["stages"]
        labels = [s["label"] for s in stages]
        markup = theme.stepper(stages[:2], labels, running=labels[2])
        self.assertEqual(markup.count('class="vc-step ok"'), 2)
        self.assertEqual(markup.count('class="vc-step running"'), 1)
        self.assertEqual(markup.count('class="vc-step pending"'), len(labels) - 3)

    def test_evidence_chips_link_to_the_case_sheet(self) -> None:
        chip = theme.evidence_chip("officiel__CLM-SYN-003", "ev-estimate-date")
        self.assertIn('href="fiche?case=officiel__CLM-SYN-003&amp;ev=ev-estimate-date"', chip)

    def test_attention_list_puts_the_riskiest_claim_first(self) -> None:
        cases = [case(c) for c in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003")]
        markup = theme.attention_list(cases, {})
        self.assertLess(markup.index("CLM-SYN-003"), markup.index("CLM-SYN-002"))
        self.assertNotIn("case=officiel__CLM-SYN-001", markup)  # automatic: nothing to review
        self.assertIn("Rien en attente", theme.attention_list(cases, {c["key"]: {} for c in cases}))


class ReadingTests(unittest.TestCase):
    def test_clause_reference_never_breaks(self) -> None:
        self.assertEqual(theme.nobreak_refs("franchise (C-05)"), "franchise (C‑05)")

    def test_top_level_page_has_no_trail(self) -> None:
        self.assertNotIn("vc-crumbs", theme.topbar("Tableau de bord"))
        self.assertIn("vc-crumbs", theme.topbar("Évaluation", crumbs=("Analyse",)))


class InteractiveGraphTests(unittest.TestCase):
    def test_graph_has_one_node_per_item_and_red_contradictions(self) -> None:
        model = graph.graph_model(case("CLM-SYN-003"))
        ids = [n["id"] for n in model["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("decision", ids)
        self.assertEqual(sum(e["kind"] == "contradiction" for e in model["edges"]),
                         sum(len(s["evidence_ids"]) for s in case("CLM-SYN-003")["conflicts"]) + 3)
        endpoints = {e["from"] for e in model["edges"]} | {e["to"] for e in model["edges"]}
        self.assertLessEqual(endpoints, set(ids))

    def test_html_page_is_self_contained(self) -> None:
        page = graph.graph_html(case("CLM-SYN-003"), cited_only=True)
        self.assertIn("<svg", page)
        self.assertIsNone(re.search(r"""(src|href)=["']https?://""", page))  # works offline
        self.assertNotIn("</script><", page.split("<script>", 1)[1][:-30])  # data cannot close the script
        self.assertGreaterEqual(graph.graph_height(case("CLM-SYN-003")), 380)


if __name__ == "__main__":
    unittest.main()
