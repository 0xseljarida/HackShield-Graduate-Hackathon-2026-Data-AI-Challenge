"""VeriClaim back-office (Streamlit). Launch: `vericlaim ui` or `streamlit run src/vericlaim/ui/app.py`.

Prototype built for the AXA HackShield hackathon, on synthetic data. It runs offline:
no external API, no database. State is kept in local JSON files under results/ui/.
"""

import streamlit as st

from vericlaim.ui import screens as p

st.set_page_config(page_title="VeriClaim · gestion de sinistres auto", page_icon="🛡️", layout="wide")

p.PAGES.update({
    "dashboard": st.Page(p.page_dashboard, title="Tableau de bord", icon=":material/dashboard:", url_path="tableau-de-bord",
                         default=True),
    "new": st.Page(p.page_new_claim, title="Nouveau dossier", icon=":material/note_add:", url_path="nouveau"),
    "fiche": st.Page(p.page_case, title="Fiche dossier", icon=":material/description:", url_path="fiche"),
    "review": st.Page(p.page_review, title="Revue humaine", icon=":material/fact_check:", url_path="revue"),
    "graph": st.Page(p.page_graph, title="Graphe des preuves", icon=":material/hub:", url_path="graphe"),
    "evaluation": st.Page(p.page_evaluation, title="Évaluation", icon=":material/monitoring:", url_path="evaluation"),
    "audit": st.Page(p.page_audit, title="Journal d'audit", icon=":material/history:", url_path="audit"),
})

navigation = st.navigation({"Gestion": [p.PAGES["dashboard"], p.PAGES["new"], p.PAGES["fiche"], p.PAGES["review"]],
                            "Analyse": [p.PAGES["graph"], p.PAGES["evaluation"], p.PAGES["audit"]]})
with st.sidebar:
    st.markdown("**VeriClaim** · prototype")
    st.caption("Tout tourne en local : OCR ONNX, YOLO11n, règles d'arbitrage. Aucune API externe, aucune base "
               "de données. Données 100 % synthétiques.")
navigation.run()
