"""Screens of the VeriClaim back-office. `app.py` registers them in the navigation."""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from vericlaim.ui import documents as docs
from vericlaim.ui import evaluation, graph, letter, views
from vericlaim.ui.audit import ACTIONS, AuditLog
from vericlaim.ui.pipeline import run_claim
from vericlaim.ui.workspace import ESTIMATE_TYPES, INCIDENT_TYPES, PHOTO_TYPES, Workspace, case_key


NAVY, BLUE, INK = "#12355B", "#1F4E9E", "#1B2733"
CSS = f"""
<style>
  .block-container {{ padding-top: 1.2rem; max-width: 1400px; }}
  .vc-header {{ background: linear-gradient(90deg, {NAVY} 0%, {BLUE} 100%); color: white; border-radius: 10px;
               padding: 14px 22px; margin-bottom: 14px; display: flex; justify-content: space-between;
               align-items: center; }}
  .vc-header h1 {{ font-size: 1.35rem; margin: 0; color: white; font-weight: 650; letter-spacing: .2px; }}
  .vc-header p {{ margin: 2px 0 0 0; opacity: .85; font-size: .85rem; }}
  .vc-proto {{ background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.4); border-radius: 999px;
              padding: 4px 12px; font-size: .78rem; white-space: nowrap; }}
  .vc-badge {{ display: inline-block; border-radius: 999px; padding: 3px 10px; font-size: .78rem;
              margin: 0 6px 6px 0; font-weight: 600; border: 1px solid transparent; }}
  .vc-ok {{ background: #E6F4EC; color: #1F7A4D; border-color: #B9E0C9; }}
  .vc-warn {{ background: #FFF4E0; color: #8A5A00; border-color: #F3D59B; }}
  .vc-bad {{ background: #FBE3E0; color: #9B2C2C; border-color: #F2B8B0; }}
  .vc-info {{ background: #E8EEF9; color: {BLUE}; border-color: #C5D4F0; }}
  .vc-banner {{ border-left: 5px solid {BLUE}; background: #F2F6FC; padding: 10px 14px; border-radius: 6px;
               margin: 6px 0 12px 0; color: {INK}; font-size: .92rem; }}
  .vc-route {{ border-radius: 10px; padding: 14px 18px; color: white; margin-bottom: 10px; }}
  .vc-route h2 {{ margin: 0; color: white; font-size: 1.25rem; }}
  .vc-route p {{ margin: 4px 0 0 0; opacity: .92; }}
  .vc-line {{ font-family: ui-monospace, Consolas, monospace; font-size: .86rem; padding: 2px 8px;
             border-radius: 4px; }}
  .vc-line.hit {{ background: #FFF8E1; }}
  .vc-line mark {{ background: #FFD54F; padding: 0 2px; border-radius: 3px; }}
  .vc-gauge {{ height: 12px; border-radius: 6px; background: #E9EDF2; overflow: hidden; }}
  .vc-gauge > div {{ height: 12px; }}
  div[data-testid="stMetricValue"] {{ font-size: 1.55rem; }}
  footer {{ visibility: hidden; }}
</style>
"""


PAGES: dict[str, Any] = {}  # filled by app.py: name -> st.Page


# Shared state -------------------------------------------------------------------

@st.cache_resource
def workspace() -> Workspace:
    root = os.environ.get("VERICLAIM_UI_ROOT")
    state = os.environ.get("VERICLAIM_UI_STATE")
    ws = Workspace(Path(root)) if root else Workspace()
    if state:
        ws = Workspace(ws.root, state_dir=Path(state))
    return ws


def audit() -> AuditLog:
    return AuditLog(workspace().state_dir / "audit.jsonl")


@st.cache_resource(show_spinner="Chargement des modèles locaux…")
def model_status() -> dict[str, tuple[bool, str]]:
    """Whether the local OCR and vision models can be used (loaded once)."""
    from vericlaim.evidence import ocr, vision_model

    status = {}
    try:
        backend = ocr.get_backend()
        status["OCR RapidOCR (ONNX)"] = (backend is not None, "chargé" if backend else "absent")
    except Exception as exc:  # never block the interface on a model
        status["OCR RapidOCR (ONNX)"] = (False, f"erreur : {exc}")
    if os.environ.get("VERICLAIM_UI_SKIP_VISION"):
        status["YOLO11n VehiDE"] = (False, "non chargé (VERICLAIM_UI_SKIP_VISION)")
    else:
        detector, reason = vision_model.get_detector()
        status["YOLO11n VehiDE"] = (detector is not None, "chargé" if detector else f"absent — {reason}")
    status["Arbitre à règles (sans LLM)"] = (True, "actif")
    return status


def process(dataset_key: str, claim_id: str, on_stage: Any = None) -> dict[str, Any]:
    ws = workspace()
    case = run_claim(ws, ws.datasets()[dataset_key], claim_id, on_stage=on_stage)
    ws.save_case(case)
    audit().record_processing(case)
    return case


def ensure_demo_cases() -> None:
    """First launch: process the four official claims so the dashboard is not empty."""
    ws = workspace()
    if ws.cases():
        return
    with st.spinner("Premier lancement : traitement des 4 dossiers officiels…"):
        for claim_id in ws.claim_ids(ws.datasets()["officiel"]):
            process("officiel", claim_id)


def open_case(key: str) -> None:
    st.session_state["case_key"] = key
    st.query_params["case"] = key
    st.switch_page(PAGES["fiche"])


def selected_case() -> dict[str, Any] | None:
    ws = workspace()
    key = st.query_params.get("case") or st.session_state.get("case_key")
    cases = ws.cases()
    if not cases:
        return None
    keys = [c["key"] for c in cases]
    labels = {c["key"]: f"{c['claim_id']} · {c.get('dataset_label', c['dataset'])} · "
                        f"{views.ROUTE_LABELS[views.route(c)]}" for c in cases}
    index = keys.index(key) if key in keys else 0
    chosen = st.selectbox("Dossier", keys, index=index, format_func=labels.get, key="case_picker")
    if chosen != key:
        st.session_state["case_key"] = chosen
        st.query_params["case"] = chosen
    return ws.load_case(chosen)


# Building blocks ----------------------------------------------------------------

def header() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        '<div class="vc-header"><div><h1>🛡️ VeriClaim — gestion de sinistres auto</h1>'
        "<p>Prototype de tri et d'arbitrage traçable · Hackathon AXA HackShield 2026 · données synthétiques</p>"
        '</div><span class="vc-proto">PROTOTYPE · hors production</span></div>', unsafe_allow_html=True)


def badge(text: str, kind: str = "info") -> str:
    return f'<span class="vc-badge vc-{kind}">{text}</span>'


def route_banner(case: dict[str, Any]) -> None:
    decision = case.get("decision")
    r = views.route(case)
    color = views.ROUTE_COLORS[r]
    if decision:
        title = f"{views.DECISION_LABELS[decision['coverage_decision']]} · {views.ROUTE_LABELS[r]}"
        text = views.explanation_fr(decision.get("explanation", ""))
    else:
        title = "Aucune décision automatique · traitement manuel"
        text = case["store"].get("error_message", "Le dossier n'a pas pu être traité automatiquement.")
    st.markdown(f'<div class="vc-route" style="background:{color}"><h2>{title}</h2><p>{text}</p></div>',
                unsafe_allow_html=True)


def gauge(score: int | None) -> str:
    if score is None:
        return '<div class="vc-gauge"></div>'
    color = "#1F7A4D" if score < 30 else ("#B7791F" if score < 75 else "#C0392B")
    return f'<div class="vc-gauge"><div style="width:{max(score, 2)}%;background:{color}"></div></div>'


def case_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    for column in ("Risque /100", "Confiance", "Latence (ms)"):
        if column in frame:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def stage_table(case: dict[str, Any]) -> None:
    st.dataframe(pd.DataFrame(views.stage_rows(case)), hide_index=True, width="stretch")


# Pages --------------------------------------------------------------------------

def page_dashboard() -> None:
    header()
    ensure_demo_cases()
    ws = workspace()
    cases = ws.cases()
    k = views.kpis(cases)
    st.markdown(f'<div class="vc-banner">⚖️ {views.DISCLAIMER}</div>', unsafe_allow_html=True)
    status = model_status()
    st.markdown("".join(badge(f"{name} : {text}", "ok" if ok else "warn") for name, (ok, text) in status.items())
                + badge("Aucune API externe · aucune base de données", "info"), unsafe_allow_html=True)

    row1 = st.columns(5)
    row1[0].metric("Dossiers traités", k["claims"], border=True)
    row1[1].metric("Couverts", k["covered"], border=True)
    row1[2].metric("Non couverts", k["not_covered"], border=True)
    row1[3].metric("Revue humaine", k["human_review"] + k["no_decision"], border=True,
                   help="Revue humaine, plus les dossiers sans décision automatique (pièce illisible)")
    row1[4].metric("Revue fraude", k["fraud_review"], border=True)
    row2 = st.columns(5)
    row2[0].metric("Score de risque moyen", "—" if k["mean_fraud_score"] is None else f"{100 * k['mean_fraud_score']:.0f}/100",
                   border=True)
    row2[1].metric("Taux de revue", "—" if k["review_rate"] is None else f"{100 * k['review_rate']:.0f} %", border=True)
    row2[2].metric("Latence moyenne", "—" if k["latency_mean_ms"] is None else f"{k['latency_mean_ms']:.0f} ms",
                   border=True)
    row2[3].metric("Latence p95", "—" if k["latency_p95_ms"] is None else f"{k['latency_p95_ms']:.0f} ms", border=True)
    row2[4].metric("Citations valides", "—" if k["citation_validity"] is None else f"{100 * k['citation_validity']:.0f} %",
                   border=True, help="Décisions dont chaque evidence_id cité existe dans l'EvidenceStore")

    left, right = st.columns([1, 2])
    with left, st.container(border=True):
        st.subheader("Décisions")
        counts = pd.DataFrame(views.decision_counts(cases))
        if not counts.empty:
            palette = {"Couvert · Automatique": "#1F7A4D", "Non couvert · Automatique": "#5A6B7B",
                       "Indéterminé · Revue humaine": "#B7791F", "Indéterminé · Revue fraude": "#C0392B",
                       "Traitement manuel": "#8E9AAF"}
            chart = alt.Chart(counts).mark_arc(innerRadius=55, outerRadius=105).encode(
                theta="Dossiers:Q",
                color=alt.Color("Décision:N", scale=alt.Scale(domain=list(palette), range=list(palette.values())),
                                legend=alt.Legend(orient="bottom", columns=1, title=None)),
                tooltip=["Décision", "Dossiers"]).properties(height=320)
            st.altair_chart(chart, width="stretch")
    with right, st.container(border=True):
        st.subheader("Derniers dossiers")
        reviews = audit().latest_reviews()
        rows = [views.case_row(c, reviews.get(c["key"])) for c in cases[:40]]
        frame = case_frame(rows)
        event = st.dataframe(
            frame.drop(columns=["key"]), hide_index=True, width="stretch", on_select="rerun",
            selection_mode="single-row", height=min(360, 38 + 35 * max(len(rows), 1)),
            column_config={"Risque /100": st.column_config.ProgressColumn("Risque /100", min_value=0, max_value=100,
                                                                          format="%d")})
        if event.selection.rows:
            open_case(rows[event.selection.rows[0]]["key"])
        st.caption("Cliquez sur une ligne pour ouvrir la fiche du dossier.")

    with st.expander("Traiter un jeu complet (dossiers déjà examinés pendant le développement)"):
        datasets = {k2: ds for k2, ds in ws.datasets().items() if k2 != "nouveaux"}
        choice = st.selectbox("Jeu", list(datasets), format_func=lambda key: datasets[key].label)
        if st.button("Traiter tout le jeu", type="secondary"):
            ids = ws.claim_ids(datasets[choice])
            bar = st.progress(0.0)
            for i, claim_id in enumerate(ids, start=1):
                process(choice, claim_id)
                bar.progress(i / len(ids), f"{claim_id} ({i}/{len(ids)})")
            st.rerun()


def _live_processing(dataset_key: str, claim_id: str) -> dict[str, Any]:
    with st.status(f"Traitement de {claim_id}…", expanded=True) as box:
        def on_stage(stage: dict[str, Any]) -> None:
            box.write(f"{views.STAGE_ICONS[stage['status']]} **{stage['label']}** — {stage['duration_ms']:.0f} ms · "
                      f"{stage['detail']}")
        case = process(dataset_key, claim_id, on_stage)
        failed = any(s["status"] == "error" for s in case["stages"])
        box.update(label=f"{claim_id} traité en {case['total_ms']:.0f} ms — "
                         f"{views.ROUTE_LABELS[views.route(case)]}",
                   state="error" if failed else "complete", expanded=True)
    return case


def page_new_claim() -> None:
    header()
    ws = workspace()
    st.subheader("Nouveau dossier")
    tab_new, tab_existing = st.tabs(["Déclarer un sinistre", "Charger un dossier existant"])

    with tab_new:
        policies = ws.policies()
        with st.form("claim_form"):
            c1, c2 = st.columns(2)
            policy = c1.selectbox(
                "Contrat", [p["policy_id"] for p in policies],
                format_func=lambda pid: next(f"{p['policy_id']} · {p['product']} · {p['effective_from']} → "
                                             f"{p['effective_to']} · franchise {p['deductible_eur']} €"
                                             for p in policies if p["policy_id"] == pid))
            incident_type = c2.selectbox("Type d'incident", list(INCIDENT_TYPES), format_func=INCIDENT_TYPES.get)
            c3, c4 = st.columns(2)
            incident_date = c3.date_input("Date du sinistre", value=dt.date.today() - dt.timedelta(days=3),
                                          format="DD/MM/YYYY")
            amount = c4.number_input("Montant déclaré (€)", min_value=0.0, value=1500.0, step=50.0)
            description = st.text_area("Description de l'incident", placeholder="Ex. : choc latéral en manœuvre de "
                                                                              "stationnement, portière avant gauche enfoncée.")
            photos = st.file_uploader("Photos des dommages (JPG, PNG, SVG)", type=list(PHOTO_TYPES),
                                      accept_multiple_files=True)
            estimate = st.file_uploader("Devis de réparation (TXT, PDF ou scan JPG/PNG)", type=list(ESTIMATE_TYPES))
            st.markdown("**Contrôles avant envoi**")
            checks = {
                "Description d'au moins 10 caractères": len(description.strip()) >= 10,
                "Montant déclaré supérieur à 0": amount > 0,
                "Au moins une photo": bool(photos),
                "Un devis de réparation": estimate is not None,
                "Date du sinistre non future": incident_date <= dt.date.today(),
            }
            st.markdown("".join(badge(("✓ " if ok else "• ") + name, "ok" if ok else "warn")
                                for name, ok in checks.items()), unsafe_allow_html=True)
            st.caption("Une pièce manquante n'empêche pas l'envoi : le dossier sera orienté vers une revue humaine "
                       "(clause C-03). Les contrôles sont recalculés à l'envoi.")
            submitted = st.form_submit_button("Envoyer et traiter le dossier", type="primary")
        if submitted:
            if not description.strip() or amount <= 0:
                st.error("La description et un montant supérieur à 0 sont obligatoires.")
            else:
                files = [(f.name, f.getvalue()) for f in photos or []]
                if estimate is not None:
                    files.append((estimate.name, estimate.getvalue()))
                claim_id = ws.submit_claim({"policy_id": policy, "incident_date": incident_date,
                                            "incident_type": incident_type, "description": description.strip(),
                                            "amount_eur": amount}, files)
                audit().append("submission", case_key("nouveaux", claim_id), claim_id=claim_id,
                               files=len(files), actor="formulaire")
                case = _live_processing("nouveaux", claim_id)
                st.session_state["last_case"] = case["key"]

    with tab_existing:
        datasets = ws.datasets()
        c1, c2 = st.columns(2)
        key = c1.selectbox("Jeu de dossiers", list(datasets), format_func=lambda k2: datasets[k2].label)
        ids = ws.claim_ids(datasets[key])
        claim_id = c2.selectbox("Dossier", ids) if ids else None
        st.caption("Le jeu final gelé (40 dossiers) n'est pas proposé : il a été exécuté une seule fois pour le "
                   "rapport, voir la page Évaluation.")
        if claim_id and st.button("Traiter ce dossier", type="primary"):
            case = _live_processing(key, claim_id)
            st.session_state["last_case"] = case["key"]

    last = st.session_state.get("last_case")
    if last and (case := ws.load_case(last)):
        stage_table(case)
        if st.button(f"Ouvrir la fiche de {case['claim_id']}", type="primary"):
            open_case(last)


def page_case() -> None:
    header()
    ws = workspace()
    case = selected_case()
    if case is None:
        st.info("Aucun dossier traité pour l'instant.")
        return
    decision = case.get("decision") or {}
    route_banner(case)
    m = st.columns(6)
    score = views.risk_score(case)
    check = case["citation_check"]
    m[0].metric("Montant éligible", views.euros(decision.get("eligible_amount_eur")) if decision else "—", border=True)
    m[1].metric("Risque", "—" if score is None else f"{score}/100", border=True)
    m[2].metric("Confiance", f"{decision['confidence']:.2f}" if "confidence" in decision else "—", border=True,
                help="Plus faible confiance parmi les preuves citées")
    m[3].metric("Citations", f"{check['existing']}/{check['cited']}" if decision else "—", border=True,
                help="Preuves citées trouvées dans l'EvidenceStore")
    m[4].metric("Preuves", len(case["store"].get("evidences", [])), border=True)
    m[5].metric("Traitement", f"{case['total_ms']:.0f} ms", border=True)
    c1, c2 = st.columns([4, 1])
    c1.caption(f"{case.get('dataset_label')} · traité le {case['processed_at']} · date de référence "
               f"{case.get('reference_date')} · {case['citation_check']['detail']}")
    if c2.button("🔄 Re-traiter", width="stretch"):
        process(case["dataset"], case["claim_id"])
        st.rerun()

    tabs = st.tabs(["Vue d'ensemble", "Documents & OCR", "Images", "Contrat & clauses", "Fraude", "Preuves",
                    "Lettre", "Historique"])
    with tabs[0]:
        _tab_overview(case)
    with tabs[1]:
        _tab_documents(case, ws)
    with tabs[2]:
        _tab_images(case, ws)
    with tabs[3]:
        _tab_clauses(case)
    with tabs[4]:
        _tab_fraud(case)
    with tabs[5]:
        _tab_evidence(case)
    with tabs[6]:
        text = letter.draft_letter(case)
        st.info("Projet généré à partir de la décision et des preuves citées (modèles de texte, sans LLM). "
                "Un dossier en revue ne reçoit jamais de refus ni d'accusation.")
        st.code(text, language=None, wrap_lines=True)
        st.download_button("Télécharger le projet de lettre (.txt)", text.encode("utf-8"),
                           file_name=f"lettre-{case['claim_id']}.txt", mime="text/plain")
    with tabs[7]:
        entries = audit().for_case(case["key"])
        if entries:
            st.dataframe(pd.DataFrame(views.audit_rows(entries)).drop(columns=["case"]), hide_index=True,
                         width="stretch")
        else:
            st.caption("Aucun événement.")


def _tab_overview(case: dict[str, Any]) -> None:
    left, right = st.columns([3, 2])
    with left:
        with st.container(border=True):
            st.markdown("**Montants**")
            a = views.amounts(case)
            cols = st.columns(4)
            cols[0].metric("Déclaré", views.euros(a["declared"]))
            cols[1].metric("Devis", views.euros(a["estimate"]))
            cols[2].metric("Franchise", views.euros(a["deductible"]))
            cols[3].metric("Éligible", views.euros(a["eligible"]))
        with st.container(border=True):
            st.markdown("**Clauses citées**")
            for c in views.cited_clauses(case) or []:
                st.markdown(f"{badge(c['clause_id'], 'info')} **{c['title']}** — {c['text']}  \n"
                            f"<small>preuve `{c['evidence_id']}` · contrat ligne {c['line']}</small>",
                            unsafe_allow_html=True)
            if not views.cited_clauses(case):
                st.caption("Aucune clause : pas de décision automatique.")
        with st.container(border=True):
            st.markdown("**Étapes du traitement**")
            stage_table(case)
    with right:
        with st.container(border=True):
            st.markdown("**Actions recommandées**")
            for action in views.recommended_actions(case):
                st.markdown(f"- {action}")
        with st.container(border=True):
            st.markdown("**Documents manquants ou inexploitables**")
            missing = views.missing_documents(case)
            st.markdown("\n".join(f"- {m}" for m in missing) if missing else "Aucun.")
        with st.container(border=True):
            st.markdown("**Indicateurs de risque**")
            indicators = views.risk_indicators(case)
            kind = {"high": "bad", "medium": "warn", "low": "ok", "info": "info"}
            for r in indicators:
                st.markdown(f"{badge(views.SEVERITY_LABELS[r['severity']], kind[r['severity']])} {r['message']}  \n"
                            f"<small>{r['kind']} · preuves {', '.join(f'`{i}`' for i in r['evidence_ids'])}</small>",
                            unsafe_allow_html=True)
            if not indicators:
                st.markdown("Aucun indicateur.")
            st.caption(views.DISCLAIMER)
        with st.container(border=True):
            st.markdown("**Anomalies de validation**")
            rows = views.anomalies(case)
            if rows:
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            else:
                st.markdown("Aucune.")


def _tab_documents(case: dict[str, Any], ws: Workspace) -> None:
    estimates = docs.documents(case, "estimate")
    if not estimates:
        st.warning("Aucun devis exploitable dans ce dossier.")
    for doc in estimates:
        with st.container(border=True):
            st.markdown(f"**{doc.ref}** · {doc.mime_type} · {doc.size_bytes} octets · SHA-256 `{doc.sha256[:16]}…`")
            try:
                read = docs.estimate_lines(case, doc, ws.data_root)
            except Exception as exc:  # a display problem must not hide the rest of the case
                st.error(f"Lecture impossible : {exc}")
                continue
            st.caption(f"Lecteur : {read['reader']}" + (f" · moteur OCR {read['ocr_engine']}" if read["ocr_engine"] else "")
                       + " · les valeurs surlignées sont celles extraites dans l'EvidenceStore.")
            html_lines = []
            for line in read["lines"]:
                where = f"p{line['page']}-L{line['line']}" if line["page"] else f"L{line['line']}"
                ids = " ".join(f"<code>{i}</code>" for i in line["evidence_ids"])
                conf = f" · OCR {line['ocr_confidence']:.2f}" if line["ocr_confidence"] is not None else ""
                html_lines.append(
                    f'<div class="vc-line{" hit" if line["evidence_ids"] else ""}"><b>{where}</b>&nbsp; '
                    f"{docs.highlight(line['text'], line['values'])} <small>{ids}{conf}</small></div>")
            st.markdown("".join(html_lines) or "<i>Aucune ligne lue.</i>", unsafe_allow_html=True)
            for issue in read["issues"]:
                st.warning(issue)
    reuse = docs.reuse_matches(case)
    if reuse:
        st.markdown("**Pièces déjà vues dans un dossier antérieur**")
        st.dataframe(pd.DataFrame(reuse), hide_index=True, width="stretch")


def _tab_images(case: dict[str, Any], ws: Workspace) -> None:
    images = docs.documents(case, "image")
    if not images:
        st.warning("Aucune image dans ce dossier.")
    cols = st.columns(2)
    for i, doc in enumerate(images):
        with cols[i % 2], st.container(border=True):
            st.markdown(f"**{doc.ref}** · {doc.mime_type}")
            image, caption = docs.annotated_image(case, doc, ws.data_root)
            if image is not None:
                st.image(image, width="stretch")
            st.caption(caption)
            for item in docs.evidences_of(case, doc):
                if not item["evidence_id"].startswith("ev-image-reuse-"):
                    a = item["attributes"]
                    st.markdown(" ".join(badge(f"{k} : {a[k]}", "info") for k in
                                         ("status", "severity", "view", "region", "damage_area_ratio") if a.get(k)
                                         is not None), unsafe_allow_html=True)
    st.caption("Images SVG : nettoyage du SVG, rendu resvg puis détection de la zone rouge (OpenCV). "
               "Photos JPG/PNG : YOLO11n entraîné sur VehiDE (mAP50 0,45 sur le split de test VehiDE).")


def _tab_clauses(case: dict[str, Any]) -> None:
    st.caption("Clauses retrouvées par BM25 dans le contrat synthétique. ★ = citée par la décision.")
    for c in views.clause_evidences(case):
        with st.container(border=True):
            star = "★ " if c["cited"] else ""
            st.markdown(f"{star}**{c['clause_id']} — {c['title']}**  ·  `{c['evidence_id']}` · "
                        f"{c['source_ref']} · requête « {c['query']} » · score BM25 {c['bm25']}")
            st.markdown(f"> {c['text']}")


def _tab_fraud(case: dict[str, Any]) -> None:
    score = views.risk_score(case)
    st.markdown(f"**Score de risque : {'—' if score is None else f'{score}/100'}**", unsafe_allow_html=True)
    st.markdown(gauge(score), unsafe_allow_html=True)
    st.markdown(f'<div class="vc-banner">⚖️ {views.DISCLAIMER} Un signal envoie le dossier en revue fraude '
                "(clause C-04) : il n'y a jamais de refus automatique pour suspicion.</div>", unsafe_allow_html=True)
    consistency = case.get("consistency") or {}
    st.markdown(f"Cohérence du dossier : **{consistency.get('status', '—')}**")
    signals = case.get("conflicts", [])
    if signals:
        st.dataframe(pd.DataFrame([{"Signal": views.signal_fr(s["reason"]), "Poids": s["weight"],
                                    "Preuves": ", ".join(s["evidence_ids"])} for s in signals]),
                     hide_index=True, width="stretch")
    else:
        st.success("Aucun signal de fraude.")
    st.caption("Poids : contradiction de date ou de montant 0,5 ; photo réutilisée à l'identique 1,0 ; "
               "réutilisation perceptuelle 0,75. Le score est la somme plafonnée à 1. Un devis déjà vu seul "
               "n'est pas un signal.")


def _tab_evidence(case: dict[str, Any]) -> None:
    rows = views.evidence_rows(case)
    if not rows:
        st.warning("Pas d'EvidenceStore : " + str(case["store"].get("error_message")))
        st.json(case["store"].get("validation", {}), expanded=False)
        return
    frame = pd.DataFrame(rows)
    event = st.dataframe(frame, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row")
    if event.selection.rows:
        item = case["store"]["evidences"][event.selection.rows[0]]
        st.json(item, expanded=True)
    st.download_button("Télécharger l'EvidenceStore (JSON)",
                       json.dumps(case["store"], indent=2, ensure_ascii=False).encode("utf-8"),
                       file_name=f"evidence-{case['claim_id']}.json", mime="application/json")
    st.download_button("Télécharger la décision (JSON)",
                       json.dumps(case.get("decision"), indent=2, ensure_ascii=False).encode("utf-8"),
                       file_name=f"decision-{case['claim_id']}.json", mime="application/json")


def page_review() -> None:
    header()
    ws = workspace()
    log = audit()
    reviews = log.latest_reviews()
    queue = [c for c in ws.cases() if views.needs_review(c)]
    st.subheader("File de revue humaine")
    st.caption("Dossiers en revue humaine, en revue fraude, ou sans décision automatique. La décision finale "
               "appartient au gestionnaire ; le commentaire est obligatoire et enregistré dans le journal d'audit.")
    if not queue:
        st.success("Aucun dossier en attente.")
        return
    rows = [views.case_row(c, reviews.get(c["key"])) for c in queue]
    pending = sum(1 for c in queue if c["key"] not in reviews)
    st.markdown(badge(f"{pending} en attente", "warn") + badge(f"{len(queue) - pending} traité(s)", "ok"),
                unsafe_allow_html=True)
    st.dataframe(case_frame(rows).drop(columns=["key"]), hide_index=True, width="stretch")

    keys = [c["key"] for c in queue]
    default = st.session_state.get("case_key")
    key = st.selectbox("Dossier à examiner", keys, index=keys.index(default) if default in keys else 0,
                       format_func=lambda k2: next(f"{c['claim_id']} · {views.ROUTE_LABELS[views.route(c)]}"
                                                   for c in queue if c["key"] == k2))
    case = ws.load_case(key)
    left, right = st.columns([3, 2])
    with left:
        route_banner(case)
        for r in views.risk_indicators(case):
            st.markdown(f"- **{views.SEVERITY_LABELS[r['severity']]}** · {r['message']} "
                        f"(`{'`, `'.join(r['evidence_ids'])}`)")
        missing = views.missing_documents(case)
        if missing:
            st.markdown("**À demander :** " + " ; ".join(missing))
        if st.button("Ouvrir la fiche complète"):
            open_case(key)
        previous = [e for e in log.for_case(key) if e["event"] == "review"]
        if previous:
            st.markdown("**Décisions précédentes**")
            st.dataframe(pd.DataFrame(previous)[["timestamp", "actor", "action_label", "comment"]], hide_index=True,
                         width="stretch")
    with right, st.form("review_form", clear_on_submit=True):
        st.markdown("**Décision du gestionnaire**")
        reviewer = st.text_input("Gestionnaire", value=st.session_state.get("reviewer", ""))
        action = st.radio("Action", list(ACTIONS), format_func=lambda a: {"approve": "Approuver",
                                                                          "reject": "Refuser",
                                                                          "request_document": "Demander une pièce"}[a],
                          horizontal=True)
        comment = st.text_area("Commentaire (obligatoire)", placeholder="Motif, pièces vérifiées, échanges avec "
                                                                        "l'assuré…")
        if st.form_submit_button("Enregistrer la décision", type="primary"):
            try:
                log.record_review(case, action, reviewer, comment)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state["reviewer"] = reviewer
                st.success("Décision enregistrée dans le journal d'audit.")
                st.rerun()


def page_graph() -> None:
    header()
    case = selected_case()
    if case is None:
        st.info("Aucun dossier traité pour l'instant.")
        return
    cited_only = st.toggle("Seulement les preuves citées par la décision et les signaux", value=True)
    st.markdown(badge("dossier → fichiers → preuves → signaux → clauses → décision", "info")
                + badge("rouge pointillé : contradiction", "bad") + badge("bordure verte : preuve citée", "ok"),
                unsafe_allow_html=True)
    with st.container(border=True):
        st.graphviz_chart(graph.build_graph(case, cited_only=cited_only), width="content")


def page_evaluation() -> None:
    header()
    ws = workspace()
    st.subheader("Évaluation")
    final = evaluation.load_final(ws)
    with st.container(border=True):
        st.markdown("**Jeu final gelé (40 dossiers, exécuté une seule fois après le gel du code)**")
        if final is None:
            st.warning("results/final-evaluation.json est absent.")
        else:
            cols = st.columns(6)
            cols[0].metric("Décision + route", f"{final['counts'].get('route', 0)}/{final['claim_count']}")
            cols[1].metric("Tous champs corrects", f"{100 * final['fully_correct_rate']:.0f} %")
            cols[2].metric("Taux de revue", f"{100 * final['review_rate']:.0f} %")
            fr = final["fraud_review"]
            cols[3].metric("Fraude P / R", f"{fr['precision']:.2f} / {fr['recall']:.2f}")
            cols[4].metric("Latence p95", f"{final['latency_ms']['p95']:.0f} ms")
            cols[5].metric("Coût API", f"{final['external_api_cost_eur']} €")
            st.caption(f"Commit évalué {final['evaluated_commit'][:7]} · manifeste SHA-256 "
                       f"{final['manifest_sha256'][:12]}… · {final['environment']['platform']} · "
                       f"{final['counts']['valid_evidence_ids']}/{final['counts']['cited_evidence_ids']} citations valides")
            short = {"automatic": "auto", "human_review": "humaine", "fraud_review": "fraude", "no_decision": "aucune"}
            confusion = pd.DataFrame(final["route_confusion_expected_by_actual"]).T.fillna(0).astype(int)
            confusion = confusion.rename(index=short, columns=short)
            confusion.index.name = "attendu ↓ / obtenu →"
            c1, c2 = st.columns([1, 2])
            c1.markdown("Matrice de confusion des routes")
            c1.dataframe(confusion, width="stretch")
            rows = evaluation.final_case_rows(final)
            errors = [r for r in rows if r["Contrôles en échec"] != "—"]
            c2.markdown(f"Erreurs ({len(errors)}) : le niveau de risque affiché est « medium » alors que le label "
                        "attend « high » ; la route vers la revue fraude est juste.")
            c2.dataframe(pd.DataFrame(errors)[["Dossier", "Route obtenue", "Risque attendu", "Risque obtenu",
                                               "Contrôles en échec"]], hide_index=True, width="stretch")
            with st.expander("Les 40 dossiers"):
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    with st.container(border=True):
        st.markdown("**Jeux de régression**")
        st.warning("Ces jeux ont été lus pendant l'écriture des règles : ils vérifient qu'aucune régression "
                   "n'apparaît, ils ne mesurent pas la performance. Les chiffres à retenir sont ceux du jeu final.")
        regression = evaluation.load_regression(ws)
        if st.button("Lancer la régression (officiel, validation, test, perturbations)"):
            bar = st.progress(0.0)
            regression = evaluation.run_regression(ws, lambda p, text: bar.progress(p, text))
        if regression:
            st.dataframe(pd.DataFrame([{"Jeu": s["label"], "Dossiers": s["claims"],
                                        "Corrects": f"{s['correct']}/{s['claims']}",
                                        "Taux de revue": f"{100 * s['review_rate']:.0f} %",
                                        "Citations valides": f"{s['citations_valid']}/{s['decisions']}",
                                        "Latence moyenne (ms)": s["latency_mean_ms"],
                                        "Latence p95 (ms)": s["latency_p95_ms"]}
                                       for s in regression["sets"].values()]), hide_index=True, width="stretch")
            if regression["errors"]:
                st.dataframe(pd.DataFrame(regression["errors"]), hide_index=True, width="stretch")
            else:
                st.success("Aucune erreur de décision ou de route sur les jeux de régression.")
        else:
            st.caption("Pas encore lancée sur cette machine.")


def page_audit() -> None:
    header()
    st.subheader("Journal d'audit")
    entries = audit().entries()
    if not entries:
        st.info("Journal vide.")
        return
    frame = pd.DataFrame(views.audit_rows(entries[::-1]))
    events = sorted(frame["Événement"].dropna().unique())
    c1, c2 = st.columns(2)
    chosen = c1.multiselect("Événements", events, default=events)
    claim = c2.text_input("Filtrer par dossier")
    view = frame[frame["Événement"].isin(chosen)]
    if claim:
        view = view[view["Dossier"].str.contains(claim, case=False, na=False)]
    st.dataframe(view.drop(columns=["case"]), hide_index=True, width="stretch",
                 column_config={"Détail": st.column_config.TextColumn(width="large")})
    st.download_button("Télécharger le journal (JSONL)", audit().path.read_bytes(), file_name="audit.jsonl",
                       mime="application/json")
    st.caption("Fichier local, en ajout seulement : results/ui/audit.jsonl.")
