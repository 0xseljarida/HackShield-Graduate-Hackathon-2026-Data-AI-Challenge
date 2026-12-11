"""Screens of the VeriClaim back-office. `app.py` registers them in the navigation.

The look comes from `theme.py` (palette, CSS, HTML components); this module only
lays the screens out and wires the widgets to the pipeline, the workspace and the
audit log.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from vericlaim.ui import documents as docs
from vericlaim.ui import evaluation, graph, letter, theme, views
from vericlaim.ui.audit import ACTIONS, AuditLog
from vericlaim.ui.pipeline import STAGES, run_claim
from vericlaim.ui.workspace import ESTIMATE_TYPES, INCIDENT_TYPES, PHOTO_TYPES, Workspace, case_key

PAGES: dict[str, Any] = {}  # filled by app.py: name -> st.Page
ACTION_LABELS = {"approve": "Approuver", "reject": "Refuser", "request_document": "Demander une pièce"}
STATUS_ORDER = ["covered", "not_covered", "human", "fraud", "manual"]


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
        status["OCR RapidOCR (ONNX)"] = (backend is not None, "opérationnel" if backend else "indisponible")
    except Exception as exc:  # never block the interface on a model
        status["OCR RapidOCR (ONNX)"] = (False, f"erreur : {exc}")
    if os.environ.get("VERICLAIM_UI_SKIP_VISION"):
        status["YOLO11n VehiDE"] = (False, "désactivé")
    else:
        detector, reason = vision_model.get_detector()
        status["YOLO11n VehiDE"] = (detector is not None, "opérationnel" if detector else "indisponible")
    status["Arbitre à règles"] = (True, "opérationnel")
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
    with st.spinner("Premier lancement : analyse des 4 dossiers officiels…"):
        for claim_id in ws.claim_ids(ws.datasets()["officiel"]):
            process("officiel", claim_id)


def open_case(key: str, page: str = "fiche") -> None:
    st.session_state["case_key"] = key
    st.query_params["case"] = key
    st.switch_page(PAGES[page])


def selected_case(label: str = "Dossier") -> dict[str, Any] | None:
    ws = workspace()
    key = st.query_params.get("case") or st.session_state.get("case_key")
    cases = ws.cases()
    if not cases:
        return None
    keys = [c["key"] for c in cases]
    labels = {c["key"]: f"{c['claim_id']} · {theme.STATUS_LABELS[theme.status_key(c)]} · "
                        f"{views.DATASET_SHORT.get(c['dataset'], c['dataset'])}" for c in cases}
    index = keys.index(key) if key in keys else 0
    chosen = st.selectbox(label, keys, index=index, format_func=labels.get, key="case_picker")
    if chosen != key:
        st.session_state["case_key"] = chosen
        st.query_params["case"] = chosen
    return ws.load_case(chosen)


# Building blocks ----------------------------------------------------------------

def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def frame(title: str, subtitle: str = "", crumbs: tuple[str, ...] = ()) -> None:
    html(theme.css())
    html(theme.topbar(title, subtitle, crumbs, st.session_state.get("reviewer") or "Gestionnaire"))


def case_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame_ = pd.DataFrame(rows)
    for column in ("Risque /100",):
        if column in frame_:
            frame_[column] = pd.to_numeric(frame_[column], errors="coerce")
    return frame_


def chart(spec: alt.TopLevelMixin) -> alt.TopLevelMixin:
    """The one chart style: no grid, muted axes, the interface font."""
    font = "Segoe UI, system-ui, sans-serif"
    return (spec.configure_view(strokeWidth=0)
            .configure_axis(grid=False, domainColor=theme.LINE, tickColor=theme.LINE, labelColor=theme.MUTED,
                            titleColor=theme.MUTED, labelFont=font, titleFont=font, titleFontWeight=400,
                            labelFontSize=12, titleFontSize=12, gridColor="#E9EBF5")
            .configure_legend(labelFont=font, titleFont=font, labelColor=theme.INK, titleColor=theme.MUTED,
                              symbolType="circle", labelFontSize=12)
            .configure_text(font=font))


def status_scale() -> alt.Scale:
    return alt.Scale(domain=[theme.STATUS_LABELS[k] for k in STATUS_ORDER],
                     range=[theme.TONES[k][0] for k in STATUS_ORDER])


def live_processing(slot: Any, dataset_key: str, claim_id: str) -> dict[str, Any]:
    """Run one claim and redraw the stepper after each agent."""
    labels = list(STAGES.values())
    done: list[dict[str, Any]] = []
    slot.markdown(theme.stepper([], labels, running=labels[0]), unsafe_allow_html=True)

    def on_stage(stage: dict[str, Any]) -> None:
        done.append(stage)
        running = labels[len(done)] if len(done) < len(labels) else None
        slot.markdown(theme.stepper(done, labels, running), unsafe_allow_html=True)

    return process(dataset_key, claim_id, on_stage)


# Dashboard ----------------------------------------------------------------------

def page_dashboard() -> None:
    frame("Tableau de bord", "Vue d'ensemble des sinistres traités et des dossiers en attente de décision")
    ensure_demo_cases()
    ws = workspace()
    cases = ws.cases()
    reviews = audit().latest_reviews()
    k = views.kpis(cases)
    count = k["claims"] or 1
    statuses = [theme.status_key(c) for c in cases]
    n = {key: statuses.count(key) for key in STATUS_ORDER}
    pending = sum(1 for c in cases if views.needs_review(c) and c["key"] not in reviews)
    pct = lambda v: "—" if v is None else f"{100 * v:.0f} %"  # noqa: E731
    risk = "—" if k["mean_fraud_score"] is None else f"{100 * k['mean_fraud_score']:.0f}/100"

    html(theme.kpi_grid([
        theme.kpi("Dossiers analysés", str(k["claims"]),
                  f"{len({c['dataset'] for c in cases})} jeux · "
                  f"{sum(c['dataset'] == 'nouveaux' for c in cases)} déclarés via le formulaire"),
        theme.kpi("Décision automatique", pct(k["automatic"] / count if k["claims"] else None),
                  f"{n['covered']} couverts et {n['not_covered']} non couverts sur {k['claims']}"),
        theme.kpi("En attente d'un gestionnaire", str(pending),
                  f"{len(reviews)} déjà décidés · risque moyen {risk}"),
        theme.kpi("Latence p95", "—" if k["latency_p95_ms"] is None else f"{k['latency_p95_ms']:.0f} ms",
                  "—" if k["latency_mean_ms"] is None else f"moyenne {k['latency_mean_ms']:.0f} ms par dossier"),
    ]))

    left, right = st.columns([2, 1], gap="medium")
    with left:
        with st.container(border=True):
            html(theme.section("Décisions par jeu de dossiers",
                               theme.meta(f"revue {pct(k['review_rate'])} · citations {pct(k['citation_validity'])}")))
            _decisions_by_dataset(cases)
            html(theme.note(views.DISCLAIMER))
        with st.container(border=True):
            html(theme.section("Temps moyen par étape", theme.meta("tous dossiers")))
            _stage_ranks(cases)
    with right:
        with st.container(border=True):
            html(theme.section("À traiter en priorité", theme.meta(f"{pending} en attente")))
            html(theme.attention_list(cases, reviews, limit=5))
        with st.container(border=True):
            html(theme.section("Moteurs d'analyse"))
            html(theme.model_list(model_status()))

    with st.container(border=True):
        html(theme.section("Tous les dossiers", theme.meta(f"{len(cases)} dossiers")))
        c1, c2 = st.columns([3, 2])
        choice = c1.segmented_control("Statut", ["Tous"] + [theme.STATUS_LABELS[s] for s in STATUS_ORDER],
                                      default="Tous", label_visibility="collapsed", key="dash_status")
        query = c2.text_input("Rechercher", placeholder="Rechercher", label_visibility="collapsed",
                              key="dash_query")
        shown = [c for c in cases if choice in (None, "Tous") or theme.STATUS_LABELS[theme.status_key(c)] == choice]
        if query:
            shown = [c for c in shown if query.lower() in c["claim_id"].lower()]
        rows = [{"Statut": theme.STATUS_LABELS[theme.status_key(c)], **views.case_row(c, reviews.get(c["key"]))}
                for c in shown]
        if rows:
            event = st.dataframe(
                case_frame(rows).drop(columns=["key", "Décision", "Route"]), hide_index=True, width="stretch",
                on_select="rerun", selection_mode="single-row", height=min(420, 38 + 35 * len(rows)),
                column_config={
                    "Risque /100": st.column_config.ProgressColumn("Risque /100", min_value=0, max_value=100, format="%d")})
            if event.selection.rows:
                open_case(rows[event.selection.rows[0]]["key"])
        else:
            html(theme.empty_state("Aucun dossier", "Aucun dossier ne correspond à ce filtre", "doc"))

    with st.expander("Analyser un jeu de dossiers"):
        datasets = {key: ds for key, ds in ws.datasets().items() if key != "nouveaux"}
        choice = st.selectbox("Jeu", list(datasets), format_func=lambda key: datasets[key].label)
        if st.button("Analyser tout le jeu", type="secondary"):
            ids = ws.claim_ids(datasets[choice])
            bar = st.progress(0.0)
            for i, claim_id in enumerate(ids, start=1):
                process(choice, claim_id)
                bar.progress(i / len(ids), f"{claim_id} ({i}/{len(ids)})")
            st.rerun()


def _decisions_by_dataset(cases: list[dict[str, Any]]) -> None:
    """The main chart of the dashboard: one stacked bar per dataset, one colour per outcome."""
    rows = [{"Jeu": views.DATASET_SHORT.get(c["dataset"], c["dataset"]),
             "Statut": theme.STATUS_LABELS[theme.status_key(c)], "ordre": STATUS_ORDER.index(theme.status_key(c))}
            for c in cases]
    if not rows:
        html(theme.empty_state("Pas encore de décision", "Analysez un dossier pour remplir ce graphique", "doc"))
        return
    data = pd.DataFrame(rows).groupby(["Jeu", "Statut", "ordre"], as_index=False).size().rename(
        columns={"size": "Dossiers"})
    order = list(pd.DataFrame(rows)["Jeu"].value_counts().index)
    pick = alt.selection_point(fields=["Statut"], bind="legend")
    bars = alt.Chart(data).mark_bar(height=28, stroke="#FFFFFF", strokeWidth=1.5).encode(
        y=alt.Y("Jeu:N", sort=order, title=None, axis=alt.Axis(labelLimit=220, labelPadding=12, ticks=False,
                                                                 domain=False)),
        x=alt.X("Dossiers:Q", title=None, stack="zero", axis=alt.Axis(grid=True, gridColor="#E9EBF5",
                                                                      tickMinStep=1, domain=False, ticks=False)),
        color=alt.Color("Statut:N", scale=status_scale(),
                        legend=alt.Legend(title=None, orient="bottom", direction="horizontal", columns=3, symbolSize=80,
                                          labelFontSize=12, columnPadding=16, labelLimit=160)),
        order=alt.Order("ordre:Q"),
        opacity=alt.condition(pick, alt.value(1), alt.value(0.2)),
        tooltip=[alt.Tooltip("Jeu:N"), alt.Tooltip("Statut:N"), alt.Tooltip("Dossiers:Q")]).add_params(pick)
    st.altair_chart(chart(bars.properties(height=max(240, 64 * len(order)))), width="stretch")


def _stage_ranks(cases: list[dict[str, Any]]) -> None:
    rows = [{"Étape": s["label"], "ms": s["duration_ms"]}
            for c in cases for s in c.get("stages", []) if s["status"] != "skipped"]
    if not rows:
        html(theme.empty_state("Aucune mesure", "Les durées apparaissent après la première analyse", "clock"))
        return
    means = pd.DataFrame(rows).groupby("Étape")["ms"].mean().sort_values(ascending=False)
    html(theme.ranked_bars([(label, float(v), f"{v:.0f} ms") for label, v in means.items()]))


# New claim ----------------------------------------------------------------------

def page_new_claim() -> None:
    frame("Nouveau dossier", "Déclaration d'un sinistre et suivi de l'analyse en temps réel", ("Dossiers",))
    ws = workspace()
    tab_new, tab_existing = st.tabs(["Déclarer un sinistre", "Rejouer un dossier existant"])
    labels = list(STAGES.values())

    with tab_new:
        policies = ws.policies()
        form_col, side = st.columns([3, 2], gap="medium")
        with form_col, st.container(border=True):
            html(theme.section("Contrat et incident"))
            c1, c2 = st.columns(2)
            policy = c1.selectbox(
                "Contrat", [p["policy_id"] for p in policies], key="nc_policy",
                format_func=lambda pid: next(f"{p['policy_id']} · {p['product']} · franchise {p['deductible_eur']} €"
                                             for p in policies if p["policy_id"] == pid))
            incident_type = c2.selectbox("Type d'incident", list(INCIDENT_TYPES), format_func=INCIDENT_TYPES.get,
                                         key="nc_type")
            c3, c4 = st.columns(2)
            incident_date = c3.date_input("Date du sinistre", value=dt.date.today() - dt.timedelta(days=3),
                                          format="DD/MM/YYYY", key="nc_date")
            amount = c4.number_input("Montant déclaré (€)", min_value=0.0, value=1500.0, step=50.0, key="nc_amount")
            description = st.text_area("Description de l'incident", key="nc_desc", height=96,
                                       placeholder="Ex. : choc latéral en manœuvre de stationnement, portière avant "
                                                   "gauche enfoncée.")
            html(theme.section("Pièces jointes"))
            photo_required = incident_type == "collision"
            photo_label = "Photos des dommages (JPG, PNG, SVG)"
            if photo_required:
                photo_label += " — obligatoire"
            photos = st.file_uploader(photo_label, type=list(PHOTO_TYPES),
                                      accept_multiple_files=True, key="nc_photos")
            estimate = st.file_uploader("Devis de réparation (TXT, PDF ou scan JPG/PNG)", type=list(ESTIMATE_TYPES),
                                        key="nc_estimate")
            selected = next((p for p in policies if p["policy_id"] == policy), {})
            st.caption(f"Contrat valable du {views.fr_date(selected.get('effective_from'))} "
                       f"au {views.fr_date(selected.get('effective_to'))}")
        with side:
            with st.container(border=True):
                checks = {
                    "Description d'au moins 10 caractères": len(description.strip()) >= 10,
                    "Montant déclaré supérieur à 0": amount > 0,
                    "Un devis de réparation": estimate is not None,
                    "Date du sinistre non future": incident_date <= dt.date.today(),
                }
                if photo_required:
                    checks["Au moins une photo des dommages"] = bool(photos)
                ready = sum(checks.values())
                html(theme.section("Contrôles avant envoi", f'<span class="vc-muted">{ready}/{len(checks)}</span>'))
                html("".join(f'<div class="vc-model"><span class="vc-mdot {"on" if ok else "off"}"></span>'
                             f'<span>{theme.esc(name)}</span>{theme.pill("Conforme" if ok else "À compléter", "ok" if ok else "warn")}'
                             "</div>" for name, ok in checks.items()))
                st.caption("Une collision exige une photo des dommages. Un devis manquant peut entraîner une revue humaine (C-03).")
                send = st.button("Envoyer et analyser", type="primary", width="stretch", key="nc_send",
                                 disabled=not (description.strip() and amount > 0 and (photos or not photo_required)))
            with st.container(border=True):
                html(theme.section("Suivi de l'analyse"))
                slot = st.empty()
                slot.markdown(theme.stepper([], labels), unsafe_allow_html=True)
        if send:
            files = [(f.name, f.getvalue()) for f in photos or []]
            if estimate is not None:
                files.append((estimate.name, estimate.getvalue()))
            claim_id = ws.submit_claim({"policy_id": policy, "incident_date": incident_date,
                                        "incident_type": incident_type, "description": description.strip(),
                                        "amount_eur": amount}, files)
            audit().append("submission", case_key("nouveaux", claim_id), claim_id=claim_id, files=len(files),
                           actor=st.session_state.get("reviewer") or "formulaire")
            case = live_processing(slot, "nouveaux", claim_id)
            st.session_state["last_case"] = case["key"]
            st.toast(f"{claim_id} analysé en {case['total_ms']:.0f} ms", icon=":material/task_alt:")

    with tab_existing:
        datasets = ws.datasets()
        pick, side = st.columns([3, 2], gap="medium")
        with pick, st.container(border=True):
            html(theme.section("Choisir un dossier"))
            c1, c2 = st.columns(2)
            key = c1.selectbox("Jeu de dossiers", list(datasets), format_func=lambda k2: datasets[k2].label,
                               key="ex_set")
            ids = ws.claim_ids(datasets[key])
            claim_id = c2.selectbox("Dossier", ids, key="ex_claim") if ids else None
            st.caption("Les résultats du jeu de test final sont présentés dans la page Évaluation.")
            run = st.button("Analyser ce dossier", type="primary", key="ex_run", disabled=not claim_id)
        with side, st.container(border=True):
            html(theme.section("Suivi de l'analyse"))
            slot2 = st.empty()
            slot2.markdown(theme.stepper([], labels), unsafe_allow_html=True)
        if run and claim_id:
            case = live_processing(slot2, key, claim_id)
            st.session_state["last_case"] = case["key"]

    last = st.session_state.get("last_case")
    if last and (case := ws.load_case(last)):
        html(theme.section("Résultat"))
        html(theme.hero(case))
        if st.button(f"Ouvrir la fiche de {case['claim_id']}", type="primary", icon=":material/arrow_forward:"):
            open_case(last)


# Claim sheet --------------------------------------------------------------------

def page_case() -> None:
    top = st.empty()
    ws = workspace()
    picker, b1, b2, b3 = st.columns([5, 2, 2, 2], vertical_alignment="bottom", gap="small")
    with picker:
        case = selected_case("Changer de dossier")
    if case is None:
        with top.container():
            frame("Fiche dossier")
        html(theme.empty_state("Aucun dossier analysé", "Déclarez un sinistre dans « Nouveau dossier »", "doc"))
        return
    with top.container():
        processed = dt.datetime.fromisoformat(case["processed_at"]).strftime("%d/%m/%Y à %H:%M")
        frame(f"Dossier {case['claim_id']}", f"{case.get('dataset_label')} · analysé le {processed} UTC · "
              f"date de référence {case.get('reference_date')}", ("Dossiers",))
    if b1.button("Relancer", icon=":material/refresh:", width="stretch", help="Analyser à nouveau ce dossier"):
        with st.spinner("Nouvelle analyse…"):
            process(case["dataset"], case["claim_id"])
        st.toast("Dossier analysé à nouveau", icon=":material/task_alt:")
        st.rerun()
    if b2.button("Graphe", icon=":material/hub:", width="stretch", help="Ouvrir le graphe des preuves"):
        open_case(case["key"], "graph")
    if views.needs_review(case) and b3.button("Revoir", icon=":material/fact_check:", width="stretch",
                                              type="primary", help="Ouvrir la revue humaine"):
        open_case(case["key"], "review")

    evidence_id = st.query_params.get("ev")
    if evidence_id:
        del st.query_params["ev"]
        _evidence_dialog(case, evidence_id)

    html(theme.hero(case))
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
        _tab_fraud(case, ws)
    with tabs[5]:
        _tab_evidence(case)
    with tabs[6]:
        _tab_letter(case)
    with tabs[7]:
        entries = audit().for_case(case["key"])
        with st.container(border=True):
            html(theme.section("Historique du dossier", f'<span class="vc-muted">{len(entries)} événement(s)</span>'))
            html(theme.timeline(views.audit_rows(entries[::-1])))


@st.dialog("Preuve", width="large")
def _evidence_dialog(case: dict[str, Any], evidence_id: str) -> None:
    item = views.by_id(case).get(evidence_id)
    if item is None:
        st.warning(f"La preuve {evidence_id} n'existe pas dans ce dossier.")
        return
    cited = evidence_id in set((case.get("decision") or {}).get("citations", []))
    html(f'<div style="margin-bottom:8px"><code>{theme.esc(evidence_id)}</code> '
         + (theme.pill("Citée par la décision", "ok", "check") if cited else theme.pill("Non citée", "neutral"))
         + "</div>")
    html(f'<p style="font-size:15px;color:{theme.INK}">{theme.esc(item["claim"])}</p>')
    attributes = {k: v for k, v in item.get("attributes", {}).items() if not isinstance(v, (dict, list))}
    html(theme.key_values([("Source", item["source_ref"]), ("Type", item["source_type"]),
                           ("Confiance", f"{item['confidence']:.2f}")] + list(attributes.items())))
    nested = {k: v for k, v in item.get("attributes", {}).items() if isinstance(v, (dict, list))}
    if nested:
        st.json(nested, expanded=False)


def _tab_overview(case: dict[str, Any]) -> None:
    left, right = st.columns([3, 2], gap="medium")
    with left:
        with st.container(border=True):
            html(theme.section("Montants"))
            html(theme.amount_strip(views.amounts(case)))
        with st.container(border=True):
            cited = views.cited_clauses(case)
            html(theme.section("Clauses citées par la décision", f'<span class="vc-muted">{len(cited)}</span>'))
            if cited:
                html("".join(theme.clause_card({**c, "cited": True}, case["key"]) for c in cited))
            else:
                html(theme.empty_state("Aucune clause", "Pas de décision automatique pour ce dossier", "doc"))
        with st.container(border=True):
            html(theme.section("Étapes du traitement", f'<span class="vc-muted">{case["total_ms"]:.0f} ms au total</span>'))
            html(theme.stepper(case.get("stages", [])))
    with right:
        with st.container(border=True):
            html(theme.section("Actions recommandées"))
            html(theme.ordered(views.recommended_actions(case)))
        with st.container(border=True):
            indicators = views.risk_indicators(case)
            html(theme.section("Indicateurs de risque", f'<span class="vc-muted">{len(indicators)}</span>'))
            html(theme.risk_list(case, indicators))
            st.caption(views.DISCLAIMER)
        with st.container(border=True):
            html(theme.section("Documents manquants ou inexploitables"))
            html(theme.bullets(views.missing_documents(case)))
        rows = views.anomalies(case)
        if rows:
            with st.container(border=True):
                html(theme.section("Anomalies de validation"))
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _tab_documents(case: dict[str, Any], ws: Workspace) -> None:
    estimates = docs.documents(case, "estimate")
    if not estimates:
        html(theme.empty_state("Aucun devis exploitable", "Le dossier ne contient pas de devis lisible", "doc"))
    for doc in estimates:
        try:
            read = docs.estimate_lines(case, doc, ws.data_root)
        except Exception as exc:  # a display problem must not hide the rest of the case
            st.error(f"Lecture impossible : {exc}")
            continue
        reader = read["reader"] + (f" · OCR {read['ocr_engine']}" if read["ocr_engine"] else "")
        meta = f"{doc.mime_type} · {doc.size_bytes} octets · {reader} · SHA-256 {doc.sha256[:12]}…"
        html(theme.paper_estimate(doc.ref, meta, read["lines"], docs.highlight, case["key"]))
        st.caption("Les valeurs surlignées sont extraites du devis ; la référence à droite ouvre la preuve correspondante.")
        for issue in read["issues"]:
            st.warning(issue)
    reuse = docs.reuse_matches(case)
    if reuse:
        with st.container(border=True):
            html(theme.section("Pièces déjà vues dans un dossier antérieur"))
            st.dataframe(pd.DataFrame(reuse), hide_index=True, width="stretch")


def _tab_images(case: dict[str, Any], ws: Workspace) -> None:
    images = docs.documents(case, "image")
    if not images:
        html(theme.empty_state("Aucune image", "Le dossier ne contient pas de photo des dommages", "image"))
        return
    html('<div class="vc-legend">' + theme.pill("Cadre rouge : dommage détecté", "fraud")
         + theme.pill("Cadre bleu : véhicule", "accent")
         + theme.meta("Détection des dommages : modèle YOLO11n entraîné sur VehiDE") + "</div>")
    cols = st.columns(2, gap="medium")
    for i, doc in enumerate(images):
        with cols[i % 2], st.container(border=True):
            html(theme.section(doc.ref.rsplit("/", 1)[-1], f'<span class="vc-muted">{theme.esc(doc.mime_type)}</span>'))
            image, caption = docs.annotated_image(case, doc, ws.data_root)
            if image is not None:
                st.image(image, width="stretch")
            st.caption(caption)
            for item in docs.evidences_of(case, doc):
                if item["evidence_id"].startswith("ev-image-reuse-"):
                    html(theme.pill("Photo déjà vue dans un autre dossier", "fraud", "alert")
                         + theme.evidence_chip(case["key"], item["evidence_id"]))
                    continue
                a = item["attributes"]
                html("".join(theme.pill(f"{k} : {a[k]}", "neutral") for k in
                             ("status", "severity", "view", "region", "damage_area_ratio") if a.get(k) is not None)
                     + theme.evidence_chip(case["key"], item["evidence_id"]))


def _tab_clauses(case: dict[str, Any]) -> None:
    clauses = sorted(views.clause_evidences(case), key=lambda c: (not c["cited"], c["clause_id"]))
    st.caption("Clauses du contrat applicables au dossier ; celles citées par la décision apparaissent en premier.")
    if not clauses:
        html(theme.empty_state("Aucune clause", "Aucune clause retrouvée pour ce dossier", "doc"))
    cols = st.columns(2, gap="medium")
    for i, c in enumerate(clauses):
        with cols[i % 2]:
            html(theme.clause_card({**c, "source_ref": f"requête « {c['query']} »"}, case["key"]))


def _photo_reuse_panel(case: dict[str, Any], ws: Workspace) -> None:
    items = [item for key, item in views.by_id(case).items() if key.startswith("ev-image-reuse-")]
    if not items:
        return

    saved_cases = ws.cases()
    labels = {"exact": "Fichiers identiques", "perceptual": "Empreintes visuelles proches",
              "near_duplicate": "Points ORB concordants"}
    for item in items:
        attrs = item["attributes"]
        earlier_id = attrs.get("earlier_claim_id") or "Dossier antérieur"
        earlier_ref = attrs.get("earlier_document") or ""
        method = attrs.get("match_type")
        match = next((m for m in attrs.get("matches", []) if m.get("claim_id") == earlier_id
                      and m.get("document") == earlier_ref and m.get("match_type") == method), {})
        current_sha = attrs.get("source_sha256")
        earlier_sha = current_sha if method == "exact" else match.get("sha256")
        earlier_key = None
        for earlier in saved_cases:
            if earlier["key"] == case["key"] or earlier["claim_id"] != earlier_id:
                continue
            doc = next((d for d in earlier["store"].get("documents", [])
                        if d["ref"] == earlier_ref and (not earlier_sha or d.get("sha256") == earlier_sha)), None)
            if doc:
                earlier_key = earlier["key"]
                earlier_sha = earlier_sha or doc.get("sha256")
                break

        with st.container(border=True):
            html(theme.section("Comparer les photos", theme.pill(labels.get(method, "Correspondance"), "fraud")))
            left, right = st.columns(2, gap="medium")
            with left:
                st.markdown("**Photo du dossier**")
                image, message = docs.photo_preview(ws.data_root, item["source_ref"], current_sha)
                if image is not None:
                    st.image(image, width="stretch")
                else:
                    st.caption(message)
            with right:
                st.markdown("**Photo antérieure**")
                image, message = docs.photo_preview(ws.data_root, earlier_ref, earlier_sha)
                if image is not None:
                    st.image(image, width="stretch")
                else:
                    st.caption(message)
                html(theme.case_link(earlier_key, earlier_id) if earlier_key else theme.meta(earlier_id))
            if method == "near_duplicate" and match.get("orb_inliers") is not None:
                st.caption(f"{match['orb_inliers']} points ORB concordants")
            elif method == "perceptual" and attrs.get("hamming_distance") is not None:
                st.caption(f"Distance pHash {attrs['hamming_distance']}/64")
            html(theme.evidence_chip(case["key"], item["evidence_id"]))


def _tab_fraud(case: dict[str, Any], ws: Workspace) -> None:
    score = views.risk_score(case)
    left, right = st.columns([1, 2], gap="medium")
    with left, st.container(border=True):
        html(theme.section("Score de risque"))
        html('<div style="display:flex;justify-content:center">'
             + theme.ring(None if score is None else score / 100, theme.risk_color(score),
                          "—" if score is None else str(score), "sur 100", 150) + "</div>")
        status = (case.get("consistency") or {}).get("status")
        consistency = views.CONSISTENCY_LABELS.get(status, status or "—")
        html(theme.key_values([("Cohérence", consistency), ("Signaux", len(case.get("conflicts", []))),
                               ("Route", views.ROUTE_LABELS[views.route(case)])]))
        st.caption("Pondération : contradiction de date ou de montant 0,5 · photo identique à un dossier antérieur "
                   "1,0 · photo très proche 0,75 · score plafonné à 1. Un devis déjà présenté ne constitue pas un "
                   "signal à lui seul.")
    with right:
        html(theme.note(views.DISCLAIMER + " Un signal oriente le dossier vers une revue fraude (clause C-04) ; "
                        "jamais de refus automatique pour suspicion.", "warn", "alert"))
        signals = [r for r in views.risk_indicators(case) if r["kind"] == "Signal de fraude"]
        with st.container(border=True):
            html(theme.section("Signaux de fraude", f'<span class="vc-muted">{len(signals)}</span>'))
            if signals:
                html(theme.risk_list(case, signals))
            else:
                html(theme.empty_state("Aucun signal", "Les pièces et le formulaire sont cohérents", "check"))
    _photo_reuse_panel(case, ws)


def _tab_evidence(case: dict[str, Any]) -> None:
    rows = views.evidence_rows(case)
    if not rows:
        st.warning("Dossier non exploitable automatiquement : " + views.message_fr(case["store"].get("error_message")))
        st.json(case["store"].get("validation", {}), expanded=False)
        return
    c1, c2, c3 = st.columns([2, 3, 1], vertical_alignment="center")
    query = c1.text_input("Chercher", placeholder="Chercher une preuve ou un fait", label_visibility="collapsed",
                          key="ev_query")
    sources = sorted({r["Source"] for r in rows})
    source = c2.segmented_control("Source", ["toutes"] + sources, default="toutes", label_visibility="collapsed",
                                  key="ev_source")
    only_cited = c3.toggle("Citées", key="ev_cited")
    shown = [r for r in rows if (source in (None, "toutes") or r["Source"] == source)
             and (not only_cited or r["Citée"]) and (not query or query.lower() in (r["evidence_id"] + r["Fait"]).lower())]
    if not shown:
        html(theme.empty_state("Aucune preuve", "Aucune preuve ne correspond à ces filtres", "doc"))
    else:
        event = st.dataframe(pd.DataFrame(shown), hide_index=True, width="stretch", on_select="rerun",
                             selection_mode="single-row",
                             column_config={"Confiance": st.column_config.ProgressColumn("Confiance", min_value=0,
                                                                                         max_value=1, format="%.2f"),
                                            "Fait": st.column_config.TextColumn(width="large")})
        if event.selection.rows:
            chosen = shown[event.selection.rows[0]]["evidence_id"]
            item = views.by_id(case)[chosen]
            with st.container(border=True):
                html(theme.section(f"Détail · {chosen}"))
                html(f'<p style="color:{theme.INK}">{theme.esc(item["claim"])}</p>')
                html(theme.key_values([("Source", item["source_ref"]), ("Confiance", f"{item['confidence']:.2f}")]
                                      + [(k, v) for k, v in item.get("attributes", {}).items()
                                         if not isinstance(v, (dict, list))]))
        else:
            st.caption("Sélectionnez une ligne pour voir le détail")
    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button("Exporter les preuves (JSON)", json.dumps(case["store"], indent=2, ensure_ascii=False).encode("utf-8"),
                       file_name=f"evidence-{case['claim_id']}.json", mime="application/json",
                       icon=":material/download:", width="stretch")
    d2.download_button("Décision (JSON)", json.dumps(case.get("decision"), indent=2, ensure_ascii=False).encode("utf-8"),
                       file_name=f"decision-{case['claim_id']}.json", mime="application/json",
                       icon=":material/download:", width="stretch")


def _tab_letter(case: dict[str, Any]) -> None:
    text = letter.draft_letter(case)
    html(theme.note("Projet de courrier établi à partir de la décision et des preuves citées, à relire avant envoi.",
                    "accent", "doc"))
    html(theme.letter_paper(text))
    st.download_button("Télécharger le projet (.txt)", text.encode("utf-8"), file_name=f"lettre-{case['claim_id']}.txt",
                       mime="text/plain", icon=":material/download:")


# Human review -------------------------------------------------------------------

def page_review() -> None:
    frame("Revue humaine", "La décision finale revient au gestionnaire : chaque décision est motivée et tracée "
          "dans le journal d'audit.")
    if message := st.session_state.pop("review_saved", None):
        st.toast(message, icon=":material/task_alt:")
    ws = workspace()
    log = audit()
    reviews = log.latest_reviews()
    queue = [c for c in ws.cases() if views.needs_review(c)]
    queue.sort(key=lambda c: (c["key"] in reviews, -(views.risk_score(c) or 0)))
    if not queue:
        html(theme.empty_state("File vide", "Aucun dossier n'attend de revue", "check"))
        return
    pending = sum(1 for c in queue if c["key"] not in reviews)
    html(theme.kpi_grid([
        theme.kpi("En attente", str(pending), "à examiner", tone="human"),
        theme.kpi("Déjà revus", str(len(queue) - pending), "décision enregistrée", tone="covered"),
        theme.kpi("Revue fraude", str(sum(theme.status_key(c) == "fraud" for c in queue)), "clause C-04", tone="fraud"),
        theme.kpi("Sans décision", str(sum(theme.status_key(c) == "manual" for c in queue)), "pièce illisible",
                  tone="manual"),
    ]))

    with st.container(border=True):
        html(theme.section("File de revue", theme.meta("les plus risqués en premier")))
        rows = [{"Statut": theme.STATUS_LABELS[theme.status_key(c)], **views.case_row(c, reviews.get(c["key"]))}
                for c in queue]
        table = case_frame(rows)[["Dossier", "Statut", "Risque /100", "Jeu", "Revue"]]
        event = st.dataframe(table, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                             height=min(300, 38 + 35 * len(rows)), key="review_queue",
                             column_config={"Risque /100": st.column_config.ProgressColumn(
                                 "Risque /100", min_value=0, max_value=100, format="%d")})
    keys = [c["key"] for c in queue]
    if event.selection.rows:
        key = keys[event.selection.rows[0]]
    else:
        default = st.query_params.get("case") or st.session_state.get("case_key")
        key = default if default in keys else keys[0]
    case = ws.load_case(key)

    left, right = st.columns([3, 2], gap="medium")
    with left, st.container(border=True):
        html(theme.section(f"Dossier {case['claim_id']}", theme.status_pill(case)))
        decision = case.get("decision") or {}
        title = (f"{views.DECISION_LABELS[decision['coverage_decision']]} · {views.ROUTE_LABELS[decision['route']]}"
                 if decision else "Aucune décision automatique · Traitement manuel")
        text = (views.explanation_fr(decision.get("explanation", "")) if decision
                else views.message_fr(case["store"].get("error_message", "")))
        html(f'<h3 class="vc-hero-title">{theme.esc(title)}</h3><p class="vc-hero-text" style="margin-bottom:16px">{theme.esc(theme.fr_amounts(text))}</p>')
        html(theme.amount_strip(views.amounts(case)))
        html('<div style="height:16px"></div>' + theme.section("Indicateurs de risque"))
        html(theme.risk_list(case, views.risk_indicators(case)))
        _photo_reuse_panel(case, ws)
        missing = views.missing_documents(case)
        if missing:
            html(theme.section("À demander à l'assuré") + theme.bullets(missing))
        if st.button("Ouvrir la fiche complète", icon=":material/open_in_new:"):
            open_case(key)
    with right:
        with st.container(border=True), st.form("review_form", clear_on_submit=True, border=False):
            html(theme.section("Décision du gestionnaire"))
            reviewer = st.text_input("Gestionnaire (obligatoire)", value=st.session_state.get("reviewer", ""),
                                     placeholder="Nom du gestionnaire")
            action = st.radio("Action", list(ACTIONS), format_func=ACTION_LABELS.get, horizontal=True)
            comment = st.text_area("Commentaire (obligatoire, 10 caractères minimum)", height=120,
                                   placeholder="Motif, pièces vérifiées, échanges avec l'assuré…")
            st.caption(f"Proposition du moteur : {views.ROUTE_LABELS[views.route(case)]}. Votre décision est "
                       "conservée avec elle dans l'historique du dossier.")
            if st.form_submit_button("Enregistrer la décision", type="primary", width="stretch"):
                try:
                    log.record_review(case, action, reviewer, comment)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.session_state["reviewer"] = reviewer
                    st.session_state["case_key"] = key
                    st.session_state["review_saved"] = (f"{ACTION_LABELS[action]} · {case['claim_id']} : "
                                                        "décision inscrite au journal d'audit")
                    st.rerun()
        with st.container(border=True):
            previous = [e for e in log.for_case(key) if e["event"] == "review"]
            html(theme.section("Décisions précédentes", f'<span class="vc-muted">{len(previous)}</span>'))
            html(theme.timeline(views.audit_rows(previous[::-1])))


# Evidence graph -----------------------------------------------------------------

def page_graph() -> None:
    top = st.empty()
    c1, c2 = st.columns([3, 2], vertical_alignment="bottom")
    with c1:
        case = selected_case()
    with top.container():
        frame("Graphe des preuves", "Traçabilité de la décision : pièces, preuves, signaux et clauses",
              ("Analyse",))
    if case is None:
        html(theme.empty_state("Aucun dossier analysé", "Déclarez un sinistre dans « Nouveau dossier »", "doc"))
        return
    cited_only = c2.toggle("Seulement les preuves citées et les signaux", value=True)
    html(theme.pill("Bordure verte : preuve citée", "ok", "check") + theme.pill("Rouge pointillé : contradiction",
                                                                                "fraud", "alert")
         + theme.pill("Pointillé bleu : clause retrouvée", "accent") + theme.status_pill(case))
    height = graph.graph_height(case, cited_only)
    components.html(graph.graph_html(case, cited_only=cited_only, height=height), height=height + 8)
    st.download_button("Exporter le graphe (DOT)", graph.build_graph(case, cited_only=cited_only).encode("utf-8"),
                       file_name=f"graphe-{case['claim_id']}.dot", mime="text/vnd.graphviz",
                       icon=":material/download:")


# Evaluation ---------------------------------------------------------------------

def page_evaluation() -> None:
    frame("Évaluation", "Performance mesurée sur le jeu de test final et contrôle de non-régression", ("Analyse",))
    ws = workspace()
    final = evaluation.load_final(ws)
    if final is None:
        st.warning("Le rapport d'évaluation n'est pas disponible.")
    else:
        fr = final["fraud_review"]
        html(theme.section("Jeu de test final · 40 dossiers · évalué une seule fois sur une version figée"))
        html(theme.kpi_grid([
            theme.kpi("Décision et route justes", f"{final['counts'].get('route', 0)}/{final['claim_count']}",
                      f"{100 * final['fully_correct_rate']:.0f} % de dossiers corrects sur tous les champs", tone="covered"),
            theme.kpi("Taux de revue", f"{100 * final['review_rate']:.0f} %", "revue humaine ou fraude", tone="human"),
            theme.kpi("Fraude · précision / rappel", f"{theme.number(fr['precision'])} / {theme.number(fr['recall'])}", "route revue fraude",
                      tone="fraud"),
            theme.kpi("Latence p95", f"{final['latency_ms']['p95']:.0f} ms",
                      f"coût d'API externe : {final['external_api_cost_eur']} €", tone="accent"),
        ]))
        st.caption(f"Version évaluée {final['evaluated_commit'][:7]} · {final['counts']['valid_evidence_ids']}/"
                   f"{final['counts']['cited_evidence_ids']} citations vérifiées · résultats issus du rapport "
                   "d'évaluation.")
        left, right = st.columns([2, 3], gap="medium")
        with left, st.container(border=True):
            html(theme.section("Matrice de confusion des routes"))
            _confusion_chart(final)
        with right, st.container(border=True):
            rows = evaluation.final_case_rows(final)
            errors = [r for r in rows if r["Contrôles en échec"] != "—"]
            html(theme.section("Erreurs", f'<span class="vc-muted">{len(errors)} dossier{"s" if len(errors) > 1 else ""}</span>'))
            st.caption("Écart sur le niveau de risque affiché (« Moyenne » au lieu de « Élevée ») ; l'orientation "
                       "vers la revue fraude est correcte pour ces six dossiers.")
            st.dataframe(pd.DataFrame(errors)[["Dossier", "Route obtenue", "Risque attendu", "Risque obtenu",
                                               "Contrôles en échec"]], hide_index=True, width="stretch")
            with st.expander("Les 40 dossiers"):
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    with st.container(border=True):
        html(theme.section("Jeux de régression"))
        html(theme.note("Contrôle de non-régression sur les jeux utilisés pendant le développement. Les indicateurs "
                        "de performance sont ceux du jeu de test final.", "accent", "check"))
        regression = evaluation.load_regression(ws)
        if st.button("Lancer la régression (officiel, validation, test, perturbations)", icon=":material/play_arrow:"):
            bar = st.progress(0.0)
            regression = evaluation.run_regression(ws, lambda p, text: bar.progress(p, text))
        if regression:
            st.dataframe(pd.DataFrame([{"Jeu": s["label"], "Dossiers": s["claims"],
                                        "Corrects": f"{s['correct']}/{s['claims']}",
                                        "Taux de revue": f"{100 * s['review_rate']:.0f} %",
                                        "Citations valides": f"{s['citations_valid']}/{s['decisions']}",
                                        "Latence moyenne": views.ms(s["latency_mean_ms"]),
                                        "Latence p95": views.ms(s["latency_p95_ms"])}
                                       for s in regression["sets"].values()]), hide_index=True, width="stretch")
            if regression["errors"]:
                st.dataframe(pd.DataFrame(regression["errors"]), hide_index=True, width="stretch")
            else:
                st.success("Aucune erreur de décision ou de route sur les jeux de régression")
        else:
            st.caption("Aucun contrôle lancé pour le moment.")


def _confusion_chart(final: dict[str, Any]) -> None:
    short = {"automatic": "Automatique", "human_review": "Humaine", "fraud_review": "Fraude", "no_decision": "Aucune"}
    cells = [{"Attendu": short.get(expected, expected), "Obtenu": short.get(actual, actual), "Dossiers": n}
             for expected, row in final["route_confusion_expected_by_actual"].items() for actual, n in row.items()]
    data = pd.DataFrame(cells)
    order = [v for v in short.values() if v in set(data["Attendu"]) | set(data["Obtenu"])]
    base = alt.Chart(data).encode(x=alt.X("Obtenu:N", sort=order, title="route obtenue", axis=alt.Axis(labelAngle=0, labelOverlap=False,
                                                           labelExpr="datum.label == 'Automatique' ? 'Auto.' : datum.label")),
                                  y=alt.Y("Attendu:N", sort=order, title="route attendue"))
    heat = base.mark_rect(cornerRadius=6).encode(
        color=alt.Color("Dossiers:Q", scale=alt.Scale(domain=[0, int(data["Dossiers"].max())],
                                                       range=["#DCE1FF", theme.ACCENT], interpolate="rgb"),
                        legend=None),
        tooltip=["Attendu", "Obtenu", "Dossiers"])
    text = base.mark_text(fontSize=16, fontWeight=500).encode(
        text="Dossiers:Q", color=alt.condition(alt.datum.Dossiers >= 0.5 * int(data["Dossiers"].max()),
                                               alt.value("#FFFFFF"), alt.value(theme.INK)))
    st.altair_chart(chart((heat + text).properties(height=260)), width="stretch")


# Audit log ----------------------------------------------------------------------

def page_audit() -> None:
    frame("Journal d'audit", "Historique horodaté et non modifiable des analyses, dépôts et décisions", ("Analyse",))
    entries = audit().entries()
    if not entries:
        html(theme.empty_state("Journal vide", "Les événements apparaissent après la première analyse", "clock"))
        return
    frame_ = pd.DataFrame(views.audit_rows(entries[::-1]))
    counts = frame_["Événement"].value_counts()
    html(theme.kpi_grid([theme.kpi(name, str(int(counts.get(name, 0))), "", tone=tone) for name, tone in
                         [("Traitement automatique", "covered"), ("Décision du gestionnaire", "accent"),
                          ("Dépôt du dossier", "neutral"), ("Ligne illisible", "fraud")]]))
    events = sorted(frame_["Événement"].dropna().unique())
    c1, c2, c3 = st.columns([3, 2, 2], vertical_alignment="center")
    chosen = c1.multiselect("Événements", events, default=events, label_visibility="collapsed")
    claim = c2.text_input("Filtrer par dossier", placeholder="Filtrer par dossier", label_visibility="collapsed")
    mode = c3.segmented_control("Affichage", ["Chronologie", "Tableau"], default="Chronologie",
                                label_visibility="collapsed")
    view = frame_[frame_["Événement"].isin(chosen)]
    if claim:
        view = view[view["Dossier"].str.contains(claim, case=False, na=False)]
    with st.container(border=True):
        if mode == "Tableau":
            st.dataframe(view.drop(columns=["case"]), hide_index=True, width="stretch",
                         column_config={"Détail": st.column_config.TextColumn(width="large")})
        else:
            rows = view.head(60).to_dict("records")
            for r in rows:
                r["Événement"] = f"{r['Événement']} · {r['Dossier']}"
            html(theme.timeline(rows))
            if len(view) > 60:
                st.caption(f"60 derniers événements sur {len(view)} ; la vue Tableau affiche l'ensemble.")
    st.download_button("Télécharger le journal (JSONL)", audit().path.read_bytes(), file_name="audit.jsonl",
                       mime="application/json", icon=":material/download:")
