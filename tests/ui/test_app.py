"""Headless smoke test of every screen with Streamlit's AppTest (no browser)."""

import os
import tempfile
import unittest
from pathlib import Path

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # requirements-ui.txt not installed
    AppTest = None

PAGES = ["page_dashboard", "page_new_claim", "page_case", "page_review", "page_graph", "page_evaluation",
         "page_audit"]


@unittest.skipIf(AppTest is None, "streamlit is not installed (requirements-ui.txt)")
class AppSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._dir = tempfile.TemporaryDirectory()
        cls._env = {k: os.environ.get(k) for k in ("VERICLAIM_UI_STATE", "VERICLAIM_UI_SKIP_VISION")}
        os.environ["VERICLAIM_UI_STATE"] = str(Path(cls._dir.name) / "state")
        os.environ["VERICLAIM_UI_SKIP_VISION"] = "1"

    @classmethod
    def tearDownClass(cls) -> None:
        for key, value in cls._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls._dir.cleanup()

    def run_page(self, page: str, case: str | None = None) -> "AppTest":
        at = AppTest.from_string(f"from vericlaim.ui import screens\nscreens.{page}()", default_timeout=180)
        if case:
            at.query_params["case"] = case
        at.run()
        return at

    def test_every_page_renders_without_exception(self) -> None:
        # The dashboard runs first: it processes the four official claims on an empty state.
        for page in PAGES:
            with self.subTest(page=page):
                at = self.run_page(page, "officiel__CLM-SYN-003")
                self.assertEqual([str(e.value) for e in at.exception], [])
                self.assertEqual([e.value for e in at.error], [])

    def test_case_page_shows_the_fraud_review(self) -> None:
        self.run_page("page_dashboard")
        at = self.run_page("page_case", "officiel__CLM-SYN-003")
        text = " ".join(m.value for m in at.markdown)
        self.assertIn("Revue fraude", text)
        self.assertIn("ne constitue pas une preuve de fraude", text)
        self.assertIn("Comparer les photos", text)
        self.assertIn("Fichiers identiques", text)
        self.assertIn("fiche?case=officiel__CLM-SYN-001", text)
        self.assertIn("**Photo du dossier**", text)
        self.assertIn("**Photo antérieure**", text)
        self.assertEqual(len(at.get("image")), 3)

    def test_collision_submission_requires_a_photo(self) -> None:
        at = self.run_page("page_new_claim")
        at.text_area(key="nc_desc").input("Choc latéral en stationnement.").run()
        self.assertTrue(at.button(key="nc_send").disabled)
        at.selectbox(key="nc_type").set_value("mechanical_failure").run()
        self.assertFalse(at.button(key="nc_send").disabled)

    def test_review_form_requires_a_comment(self) -> None:
        self.run_page("page_dashboard")
        at = self.run_page("page_review")
        at.text_input[0].input("C. Martin")
        at.button[-1].click().run()  # submit with an empty comment
        self.assertTrue(any("commentaire est obligatoire" in e.value for e in at.error))


if __name__ == "__main__":
    unittest.main()
