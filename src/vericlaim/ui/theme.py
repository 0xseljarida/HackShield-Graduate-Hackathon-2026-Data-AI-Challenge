"""Visual system of the back-office: palette, CSS and small HTML components.

Direction (see DESIGN.md): a claims desk. Quiet navy-grey chrome, one navy ink
accent, colour only where it means a status, and two moments, the estimate as a
paper page and the decision as an ink stamp. The method follows unslop by Damir
Sokolovsky (CC BY 4.0).

Every function returns an HTML string and does not import streamlit, so the
components can be unit-tested. The HTML is kept on one line: Streamlit's markdown
turns an indented line into a code block. Icons use Material Symbols, the font
Streamlit already ships, so nothing is fetched from the network.
"""

from __future__ import annotations

import datetime as dt
import html
import re
from typing import Any, Iterable

from . import views

# Graphite ramp, one accent ---------------------------------------------------------

BG = "#F6F7FB"
CARD = "#FFFFFF"
RAISED = "#F7F8FC"
INK = "#151833"        # primary text
SECONDARY = "#41465C"
MUTED = "#53596C"
LINE = "#DFE2EC"       # primary text at about 8 %
ACCENT = "#00008F"     # brand navy: primary action, selection, evidence references
SIGNAL = "#FF1721"     # brand red, only for the active-tab marker
ACCENT_SOFT = "#EEF1FF"
QUIET = "#ADB5D1"      # neutral bars that do not lead

# One tone per outcome, toned down to sit in the ramp: (ink, wash).
TONES = {
    "covered": ("#245337", "#E6F0E8"),
    "not_covered": ("#394B49", "#F1F3F3"),
    "human": ("#714F17", "#F7ECD8"),
    "fraud": ("#89202C", "#FFF0F1"),
    "manual": ("#535974", "#F7F8FC"),
    "accent": (ACCENT, ACCENT_SOFT),
    "ok": ("#245337", "#E6F0E8"),
    "warn": ("#714F17", "#F7ECD8"),
    "bad": ("#89202C", "#FFF0F1"),
    "neutral": ("#41465C", "#F7F8FC"),
}
STATUS_LABELS = {"covered": "Couvert", "not_covered": "Non couvert", "human": "Revue humaine",
                 "fraud": "Revue fraude", "manual": "Traitement manuel"}
SEVERITY_TONES = {"high": "bad", "medium": "warn", "low": "ok", "info": "neutral"}

# Material Symbols ligatures (the icon font bundled with Streamlit).
ICONS = {"check": "check", "minus": "remove", "alert": "warning", "user": "person", "tool": "build",
         "clock": "schedule", "x": "close", "skip": "skip_next", "doc": "description", "image": "image",
         "shield": "verified_user", "link": "link", "arrow": "arrow_forward", "inbox": "inbox"}


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def icon(name: str, size: int = 16) -> str:
    return f'<span class="vc-ico" style="font-size:{size}px" aria-hidden="true">{ICONS.get(name, name)}</span>'


def number(value: float | None, digits: int = 2) -> str:
    """French decimal format with a comma, the one format used for scores on screen."""
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


_AMOUNT = re.compile(r"(\d{1,3}(?:,\d{3})*|\d+)\.(\d{2}) €")


def fr_amounts(text: str) -> str:
    """Rewrite engine amounts like 9,800.00 € in the one on-screen format, 9 800 €."""
    def repl(m: re.Match[str]) -> str:
        value = float(m.group(1).replace(",", "") + "." + m.group(2))
        return views.euros(value)
    return _AMOUNT.sub(repl, text)


def status_key(case_or_decision: dict[str, Any] | None) -> str:
    """covered / not_covered / human / fraud / manual, from a case or a decision."""
    decision = case_or_decision.get("decision", case_or_decision) if case_or_decision else None
    if not decision or "route" not in decision:
        return "manual"
    if decision["route"] == "fraud_review":
        return "fraud"
    if decision["route"] == "human_review":
        return "human"
    return "covered" if decision.get("coverage_decision") == "covered" else "not_covered"


def dot(tone: str) -> str:
    return f'<span class="vc-dot" style="background:{TONES[tone][0]}"></span>'


def pill(text: str, tone: str = "neutral", icon_name: str | None = None, title: str | None = None) -> str:
    """A status: coloured dot and text. Quiet, never a filled badge."""
    tip = f' title="{esc(title)}"' if title else ""
    return f'<span class="vc-status"{tip}>{dot(tone)}{esc(text)}</span>'


def status_pill(case_or_decision: dict[str, Any] | None) -> str:
    key = status_key(case_or_decision)
    return pill(STATUS_LABELS[key], key)


def nobreak_refs(text: str) -> str:
    """Keep a clause or claim reference on one line: C-05 never splits after its hyphen."""
    return re.sub(r"\b([A-Z]{1,3})-(\d)", "\\1\u2011\\2", text)


def tag(text: str) -> str:
    """A quiet mono reference, like a clause number."""
    return f'<span class="vc-tag">{esc(text)}</span>'


def case_link(key: str, text: str, evidence_id: str | None = None) -> str:
    extra = f"&amp;ev={esc(evidence_id)}" if evidence_id else ""
    return f'<a class="vc-link" href="fiche?case={esc(key)}{extra}" target="_self">{esc(text)}</a>'


def evidence_chip(case_key: str, evidence_id: str) -> str:
    """The signature: an evidence reference that opens the evidence it names."""
    return (f'<a class="vc-ev" href="fiche?case={esc(case_key)}&amp;ev={esc(evidence_id)}" target="_self" '
            f'title="Ouvrir la preuve">{esc(evidence_id)}</a>')


# Page frame ------------------------------------------------------------------------

def topbar(title: str, subtitle: str = "", crumbs: Iterable[str] = (), user: str | None = None) -> str:
    # A top-level page needs no trail: it would only repeat the title.
    trail = "".join(f'<span>{esc(c)}</span><span class="vc-sep">/</span>' for c in crumbs)
    head = f'<div class="vc-crumbs">{trail}<span>{esc(title)}</span></div>' if trail else ""
    return (f'<div class="vc-top"><div class="vc-top-main">{head}<h1 class="vc-title">{esc(title)}</h1>'
            + (f'<p class="vc-sub">{esc(subtitle)}</p>' if subtitle else "")
            + '</div><div class="vc-top-meta"><span class="vc-env">' + dot("human")
            + 'Prototype · hors production</span>'
            + f'<span class="vc-user">{icon("user", 16)}{esc(user or "Gestionnaire")}</span></div></div>')


def sidebar_footer() -> str:
    return ('<div class="vc-side-foot"><div class="vc-side-foot-title">Prototype · Hackathon AXA HackShield 2026'
            '</div></div>')


def section(label: str, aside: str = "") -> str:
    return f'<div class="vc-section"><span>{esc(label)}</span>{aside}</div>'


def meta(text: str) -> str:
    return f'<span class="vc-meta">{esc(text)}</span>'


def empty_state(title: str, text: str, icon_name: str = "doc") -> str:
    return (f'<div class="vc-empty">{icon(icon_name, 20)}<div class="vc-empty-title">{esc(title)}</div>'
            f'<div class="vc-empty-text">{esc(text)}</div></div>')


def note(text: str, tone: str = "neutral", icon_name: str = "shield") -> str:
    """A quiet line of guidance: icon in the text colour, no tinted box."""
    return f'<div class="vc-note">{icon(icon_name, 16)}<span>{esc(text)}</span></div>'


# Figures ---------------------------------------------------------------------------

def kpi(label: str, value: str, context: str = "", figure: str = "", tone: str | None = None) -> str:
    """A stat card: label, figure, and what the figure compares to. Nothing else.

    `figure` and `tone` are accepted for compatibility and ignored: stat cards hold no mini chart.
    """
    return (f'<div class="vc-kpi"><div class="vc-klabel">{esc(label)}</div><div class="vc-kvalue">{esc(value)}</div>'
            + (f'<div class="vc-kctx">{context}</div>' if context else "") + "</div>")


def kpi_grid(cards: list[str], columns: int = 4) -> str:
    return f'<div class="vc-kgrid" style="--cols:{columns}">{"".join(cards)}</div>'


def ranked_bars(rows: list[tuple[str, float, str]]) -> str:
    """A ranked list with thin bars: (label, value, shown text). The longest bar takes the accent."""
    if not rows:
        return ""
    top = max(v for _, v, _ in rows) or 1.0
    items = []
    for label, value, shown in rows:
        color = ACCENT if value == top else QUIET
        items.append(f'<div class="vc-rank"><span class="vc-rank-label" title="{esc(label)}">{esc(label)}</span>'
                     f'<span class="vc-rank-bar"><span style="width:{max(1.5, 100 * value / top):.1f}%;'
                     f'background:{color}"></span></span><span class="vc-rank-v">{esc(shown)}</span></div>')
    return f'<div class="vc-ranks">{"".join(items)}</div>'


def risk_color(score: int | None) -> str:
    if score is None:
        return TONES["manual"][0]
    return TONES["ok"][0] if score < 30 else (TONES["warn"][0] if score < 75 else TONES["bad"][0])


def ring(fraction: float | None, color: str, center: str, caption: str, size: int = 92) -> str:
    """The score as a figure over a thin meter (the name is kept from the first version)."""
    width = 0 if not fraction else max(2.0, 100 * max(0.0, min(1.0, fraction)))
    return (f'<div class="vc-score"><div class="vc-score-v" style="color:{color}">{esc(center)}'
            f'<span>{esc(caption)}</span></div><div class="vc-meter"><span style="width:{width:.0f}%;'
            f'background:{color}"></span></div></div>')


# Claim sheet -----------------------------------------------------------------------

def stamp(case: dict[str, Any]) -> str:
    """The decision as an ink stamp: the moment of the claim sheet."""
    key = status_key(case)
    decision = case.get("decision") or {}
    when = ""
    if case.get("processed_at"):
        when = dt.datetime.fromisoformat(str(case["processed_at"]).replace("Z", "+00:00")).strftime("%d.%m.%Y")
    clauses = " · ".join(decision.get("clause_ids", [])) or "sans clause"
    route = views.ROUTE_LABELS[decision["route"]] if decision else "Manuel"
    return (f'<div class="vc-stamp" style="--ink:{TONES[key][0]}" role="img" '
            f'aria-label="Tampon : {esc(STATUS_LABELS[key])}"><div class="vc-stamp-in">'
            f'<span class="vc-stamp-top">VeriClaim {esc(when)}</span>'
            f'<span class="vc-stamp-main">{esc(STATUS_LABELS[key])}</span>'
            f'<span class="vc-stamp-bot">{esc(route)} · {esc(clauses)}</span></div></div>')


def hero(case: dict[str, Any]) -> str:
    """Decision banner: outcome and reason on the left, the stamp on the right, four figures below."""
    decision = case.get("decision") or {}
    if decision:
        title = f"{views.DECISION_LABELS[decision['coverage_decision']]} · {views.ROUTE_LABELS[decision['route']]}"
        text = views.explanation_fr(decision.get("explanation", ""))
        amount = views.euros(decision.get("eligible_amount_eur"))
    else:
        title = "Aucune décision automatique · Traitement manuel"
        text = views.message_fr(case["store"].get("error_message", "Le dossier n'a pas pu être traité automatiquement."))
        text = text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")
        amount = "—"
    score = views.risk_score(case)
    check = case.get("citation_check", {})
    facts = [("Montant éligible", amount, "franchise déduite"),
             ("Risque", "—" if score is None else f"{score}/100", "indicateur, pas une preuve"),
             ("Confiance", number(decision.get("confidence")), "minimum des preuves citées"),
             ("Citations vérifiées", f"{check.get('existing', 0)}/{check.get('cited', 0)}", "retrouvées dans les preuves")]
    cells = "".join(f'<div class="vc-fact"><div class="vc-klabel">{esc(l)}</div><div class="vc-fact-v">{esc(v)}</div>'
                    f'<div class="vc-kctx">{esc(c)}</div></div>' for l, v, c in facts)
    return (f'<div class="vc-hero"><div class="vc-hero-head"><div class="vc-hero-main">'
            f'<div class="vc-hero-kicker">{status_pill(case)}<span class="vc-meta">{esc(case["claim_id"])} · '
            f'{case.get("total_ms", 0):.0f} ms</span></div><h2 class="vc-hero-title">{esc(title)}</h2>'
            f'<p class="vc-hero-text">{nobreak_refs(esc(fr_amounts(text)))}</p></div>{stamp(case)}</div>'
            f'<div class="vc-facts">{cells}</div></div>')


def amount_strip(a: dict[str, Any]) -> str:
    def cell(label: str, value: Any, strong: bool = False) -> str:
        return (f'<div class="vc-amt{" strong" if strong else ""}"><div class="vc-klabel">{esc(label)}</div>'
                f'<div class="vc-amt-v">{esc(views.euros(value))}</div></div>')
    return ('<div class="vc-amts">' + cell("Déclaré", a["declared"]) + '<span class="vc-op">·</span>'
            + cell("Devis", a["estimate"]) + '<span class="vc-op">−</span>' + cell("Franchise", a["deductible"])
            + '<span class="vc-op">=</span>' + cell("Éligible", a["eligible"], True) + "</div>")


STAGE_STATES = {"ok": ("Terminé", "ok", "check"), "warning": ("Avec réserve", "warn", "priority_high"),
                "error": ("Échec", "bad", "close"), "skipped": ("Non exécuté", "neutral", "remove"),
                "running": ("En cours", "accent", "more_horiz"), "pending": ("En attente", "neutral", "")}


def stepper(stages: list[dict[str, Any]], all_labels: list[str] | None = None, running: str | None = None) -> str:
    """Vertical list of the processing stages, with state and duration.

    `stages` are the finished ones; `all_labels` lists every stage so the ones still to
    come are shown as pending, and `running` is the label currently executing.
    """
    done = {s["label"]: s for s in stages}
    labels = all_labels or [s["label"] for s in stages]
    rows = []
    for label in labels:
        stage = done.get(label)
        state = stage["status"] if stage else ("running" if label == running else "pending")
        text, tone, glyph = STAGE_STATES[state]
        fg = TONES[tone][0]
        detail = esc(stage["detail"]) if stage else ""
        duration = f'{stage["duration_ms"]:.0f} ms' if stage else ""
        mark = f'<span class="vc-ico" style="font-size:14px;color:{fg}">{glyph}</span>' if glyph else ""
        rows.append(f'<li class="vc-step {state}"><span class="vc-step-dot" style="border-color:{fg}">{mark}</span>'
                    f'<div class="vc-step-body"><div class="vc-step-head"><span class="vc-step-name">{esc(label)}</span>'
                    f'<span class="vc-step-time">{duration}</span></div><div class="vc-step-detail">'
                    f'<span style="color:{fg}">{text}</span>{" · " + detail if detail else ""}</div></div></li>')
    return f'<ol class="vc-stepper">{"".join(rows)}</ol>'


def risk_list(case: dict[str, Any], indicators: list[dict[str, Any]]) -> str:
    if not indicators:
        return '<div class="vc-muted">Aucun indicateur de risque</div>'
    rows = []
    for r in indicators:
        chips = "".join(evidence_chip(case["key"], i) for i in r["evidence_ids"])
        clause = tag(r["clause"]) if r.get("clause") else ""
        rows.append(f'<div class="vc-risk"><div class="vc-risk-head">'
                    f'{pill(views.SEVERITY_LABELS[r["severity"]], SEVERITY_TONES[r["severity"]])}'
                    f'<span class="vc-meta">{esc(r["kind"])}</span>{clause}</div>'
                    f'<div class="vc-risk-msg">{esc(fr_amounts(r["message"]))}</div><div class="vc-chips">{chips}</div></div>')
    return f'<div class="vc-risks">{"".join(rows)}</div>'


def clause_card(c: dict[str, Any], case_key: str | None = None) -> str:
    cited = pill("Citée par la décision", "ok") if c.get("cited") else ""
    where = esc(c.get("source_ref") or f"contrat ligne {c.get('line')}")
    chip = evidence_chip(case_key, c["evidence_id"]) if case_key else tag(c["evidence_id"])
    score = f' · BM25 {number(float(c["bm25"]))}' if c.get("bm25") is not None else ""
    return (f'<figure class="vc-clause{" cited" if c.get("cited") else ""}"><div class="vc-clause-head">'
            f'{tag(c["clause_id"])}<span class="vc-clause-title">{esc(c["title"])}</span>{cited}</div>'
            f'<blockquote>{esc(c["text"])}</blockquote><figcaption>{chip}<span>{where}{score}</span></figcaption></figure>')


def ordered(items: list[str]) -> str:
    return '<ol class="vc-actions">' + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ol>"


def bullets(items: list[str], empty: str = "Aucun") -> str:
    if not items:
        return f'<div class="vc-muted">{esc(empty)}</div>'
    return '<ul class="vc-bullets">' + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>"


def paper_estimate(title: str, meta_text: str, lines: list[dict[str, Any]], highlight: Any, case_key: str) -> str:
    """The estimate drawn like a paper page; extracted values are marked."""
    rows = []
    for line in lines:
        where = f"p{line['page']}·{line['line']}" if line["page"] else str(line["line"])
        chips = "".join(evidence_chip(case_key, i) for i in line["evidence_ids"])
        conf = (f'<span class="vc-meta">OCR {number(line["ocr_confidence"])}</span>'
                if line.get("ocr_confidence") is not None else "")
        rows.append(f'<div class="vc-pline{" hit" if line["evidence_ids"] else ""}"><span class="vc-pno">{esc(where)}</span>'
                    f'<span class="vc-ptext">{highlight(line["text"], line["values"]) or "&nbsp;"}</span>'
                    f'<span class="vc-pref">{chips}{conf}</span></div>')
    body = "".join(rows) or '<div class="vc-muted">Aucune ligne lue</div>'
    return (f'<div class="vc-paper"><div class="vc-paper-head">{icon("doc", 16)}<span class="vc-paper-title">'
            f'{esc(title)}</span><span class="vc-meta">{esc(meta_text)}</span></div>'
            f'<div class="vc-paper-body">{body}</div></div>')


def letter_paper(text: str) -> str:
    paragraphs = "".join(f"<p>{esc(p)}</p>" if p.strip() else "" for p in text.split("\n\n"))
    return f'<div class="vc-letter">{paragraphs.replace(chr(10), "<br>")}</div>'


def timeline(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return '<div class="vc-muted">Aucun événement</div>'
    items = []
    for r in rows:
        event = str(r["Événement"])
        tone = ("accent" if event.startswith("Décision") else "neutral" if event.startswith("Dépôt")
                else "bad" if event.startswith("Ligne") else "ok")
        items.append(f'<li>{dot(tone)}<div class="vc-tl-body"><div class="vc-tl-head"><span>{esc(event)}</span>'
                     f'<span class="vc-meta">{esc(str(r["Horodatage (UTC)"]).replace("T", " ")[:16])}</span></div>'
                     f'<div class="vc-tl-text">{esc(r["Détail"])}</div>'
                     + (f'<div class="vc-meta">{esc(r["Acteur"])}</div>' if r.get("Acteur") else "")
                     + "</div></li>")
    return f'<ul class="vc-timeline">{"".join(items)}</ul>'


def attention_list(cases: list[dict[str, Any]], reviews: dict[str, Any], limit: int = 6) -> str:
    """Claims waiting for a person, the riskiest first."""
    waiting = [c for c in cases if views.needs_review(c) and c["key"] not in reviews]
    waiting.sort(key=lambda c: -(views.risk_score(c) or 0))
    if not waiting:
        return empty_state("Rien en attente", "Chaque dossier en revue a reçu une décision du gestionnaire", "check")
    rows = []
    for c in waiting[:limit]:
        reason = views.risk_indicators(c)
        why = reason[0]["message"] if reason else (views.missing_documents(c) or ["À examiner"])[0]
        score = views.risk_score(c)
        rows.append(f'<a class="vc-att" href="fiche?case={esc(c["key"])}" target="_self">'
                    f'<div class="vc-att-top"><span class="vc-att-id">{esc(c["claim_id"])}</span>{status_pill(c)}'
                    f'<span class="vc-att-score" title="Risque /100">{"—" if score is None else score}</span></div>'
                    f'<div class="vc-att-why">{esc(fr_amounts(why))}</div></a>')
    more = len(waiting) - limit
    tail = f'<div class="vc-more">{more} autres dans la file de revue</div>' if more > 0 else ""
    return '<div class="vc-attlist">' + "".join(rows) + tail + "</div>"


def model_list(status: dict[str, tuple[bool, str]]) -> str:
    rows = "".join(f'<div class="vc-model">{dot("ok" if ok else "warn")}<span>{esc(name)}</span>'
                   f'<span class="vc-meta">{esc(text)}</span></div>' for name, (ok, text) in status.items())
    return ('<div class="vc-models">' + rows + f'<div class="vc-model">{dot("ok")}<span>Stockage</span>'
            '<span class="vc-meta">local, horodaté</span></div></div>')


def key_values(pairs: list[tuple[str, Any]]) -> str:
    rows = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in pairs)
    return f'<dl class="vc-kv">{rows}</dl>'


CSS = """
<style>
:root{--bg:#F6F7FB;--card:#FFFFFF;--raised:#F7F8FC;--ink:#151833;--ink2:#41465C;--ink3:#53596C;
--line:rgba(21,24,51,.08);--line2:rgba(21,24,51,.14);--accent:#00008F;--accent-soft:#EEF1FF;--signal:#FF1721;
--mono:"Cascadia Mono","Cascadia Code",Consolas,ui-monospace,monospace;--ease:cubic-bezier(.22,1,.36,1);}
html,body,.stApp,.stMarkdown,p,label,input,textarea,button{font-family:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,sans-serif;}
[data-testid="stIconMaterial"],.vc-ico{font-family:"Material Symbols Rounded"!important;font-weight:400;font-style:normal;line-height:1;letter-spacing:0;text-transform:none;white-space:nowrap;font-feature-settings:"liga";display:inline-block;vertical-align:-3px;color:var(--ink3);}
.stApp{background:var(--bg);color:var(--ink);}
header[data-testid="stHeader"]{background:transparent;}
[data-testid="stDecoration"],#MainMenu,footer{display:none!important;}
.block-container{padding:32px 32px 64px 32px!important;max-width:1440px;}
[data-testid="stSidebar"]{background:#F7F8FC!important;border-right:1px solid var(--line);}
[data-testid="stSidebar"]>div:first-child{background:#F7F8FC!important;}
[data-testid="stSidebarHeader"]{padding:20px 16px 8px 16px;}
[data-testid="stSidebarHeader"] img{height:28px!important;max-width:none;}
[data-testid="stSidebarNav"]{padding:0 4px;}
[data-testid="stSidebarNavSeparator"]{display:none;}
[data-testid="stNavSectionHeader"],[data-testid="stNavSectionHeader"] *{font-size:12px!important;font-weight:400!important;color:var(--ink3)!important;text-transform:none!important;letter-spacing:0!important;}
[data-testid="stNavSectionHeader"]{margin:24px 0 8px 12px!important;padding:0!important;}
[data-testid="stSidebarNavLink"]{min-height:36px;height:36px;border-radius:8px!important;padding:0 12px!important;margin:2px 0!important;gap:10px;background:transparent;transition:background-color .15s var(--ease);}
[data-testid="stSidebarNavLink"] span{font-size:14px!important;color:var(--ink2)!important;font-weight:400!important;}
[data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"]{font-size:18px!important;color:var(--ink3)!important;}
[data-testid="stSidebarNavLink"]:hover{background:rgba(21,24,51,.05)!important;}
[data-testid="stSidebarNavLink"][aria-current="page"]{background:#FFFFFF!important;box-shadow:inset 0 0 0 1px var(--line);}
[data-testid="stSidebarNavLink"][aria-current="page"] span{color:var(--ink)!important;font-weight:500!important;}
[data-testid="stSidebarNavLink"][aria-current="page"] [data-testid="stIconMaterial"]{color:var(--accent)!important;}
.vc-side-foot{margin-top:24px;padding:16px 4px 0 4px;border-top:1px solid var(--line);font-size:12px;line-height:18px;color:var(--ink3);}
.vc-side-foot-title{color:var(--ink2);font-weight:500;margin-bottom:4px;}
.vc-top{display:flex;justify-content:space-between;align-items:flex-start;gap:24px;flex-wrap:wrap;margin:0 0 24px 0;}
.vc-top-main{min-width:0;flex:1 1 420px;}
.vc-crumbs{font-size:12px;line-height:16px;color:var(--ink3);display:flex;gap:6px;margin-bottom:8px;}
.vc-sep{color:#ADB5D1;}
.vc-title{font-size:28px!important;line-height:36px!important;font-weight:500!important;color:var(--ink)!important;margin:0!important;padding:0!important;letter-spacing:-.01em;}
.vc-sub{margin:4px 0 0 0;color:var(--ink2);font-size:14px;line-height:20px;max-width:760px;}
.vc-top-meta{display:flex;gap:16px;align-items:center;padding-top:24px;font-size:13px;color:var(--ink2);}
.vc-env,.vc-user{display:inline-flex;align-items:center;gap:8px;white-space:nowrap;}
.vc-dot{width:8px;height:8px;border-radius:50%;display:inline-block;flex-shrink:0;}
.vc-section{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:4px 12px;font-size:15px;line-height:20px;font-weight:500;color:var(--ink);margin:4px 0 12px 0;}
.vc-meta{font-family:var(--mono);font-size:12px;line-height:16px;color:var(--ink3);font-weight:400;}
.vc-muted{color:var(--ink3);font-size:13px;}
.vc-section .vc-meta{font-family:inherit;font-size:12px;white-space:nowrap;}
.vc-link{color:var(--ink)!important;text-decoration:none!important;border-bottom:1px solid var(--line2);}
div[data-testid="stVerticalBlockBorderWrapper"]{background:var(--card);border-color:var(--line)!important;border-radius:12px!important;}
[data-testid="stHorizontalBlock"]{flex-wrap:wrap;}
[data-testid="stColumn"]:has([data-testid="stVerticalBlockBorderWrapper"]){min-width:min(100%,320px);}
.vc-legend{display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-bottom:12px;}
.stButton>button p{white-space:nowrap;}
.vc-status{display:inline-flex;align-items:center;gap:6px;font-size:13px;line-height:20px;color:var(--ink2);white-space:nowrap;margin-right:12px;}
.vc-tag{font-family:var(--mono);font-size:12px;color:var(--ink2);background:var(--raised);border-radius:4px;padding:2px 6px;margin-right:8px;}
.vc-ev{font-family:var(--mono);font-size:12px;line-height:20px;color:var(--accent)!important;text-decoration:none!important;border-bottom:1px solid rgba(0,0,143,.25);transition:border-color .15s var(--ease);}
.vc-ev:hover{border-bottom-color:var(--accent);}
.vc-note{display:flex;gap:8px;align-items:flex-start;font-size:13px;line-height:20px;color:var(--ink2);margin:0 0 16px 0;}
.vc-kgrid{display:grid;grid-template-columns:repeat(var(--cols),minmax(0,1fr));gap:16px;margin-bottom:24px;}
@media (max-width:1180px){.vc-kgrid{grid-template-columns:repeat(2,minmax(0,1fr));}}
.vc-kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;}
.vc-klabel{font-size:13px;color:var(--ink2);line-height:20px;}
.vc-kvalue{font-size:28px;line-height:36px;font-weight:500;color:var(--ink);font-variant-numeric:tabular-nums;margin-top:4px;}
.vc-kctx{font-size:12px;line-height:16px;color:var(--ink3);margin-top:4px;}
.vc-ranks{display:flex;flex-direction:column;gap:8px;}
.vc-rank{display:grid;grid-template-columns:minmax(0,1fr) 96px 64px;gap:12px;align-items:center;font-size:13px;line-height:20px;}
.vc-rank-label{color:var(--ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.vc-rank-bar{height:4px;background:var(--raised);border-radius:2px;overflow:hidden;}
.vc-rank-bar span{display:block;height:100%;border-radius:2px;}
.vc-rank-v{font-family:var(--mono);font-size:12px;color:var(--ink2);text-align:right;font-variant-numeric:tabular-nums;}
.vc-hero{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:24px;margin-bottom:24px;}
.vc-hero-head{display:flex;flex-wrap:wrap;gap:16px 32px;justify-content:space-between;align-items:flex-start;}
.vc-hero-main{min-width:0;flex:1 1 420px;}
.vc-hero-kicker{display:flex;align-items:center;flex-wrap:wrap;}
.vc-hero-title{font-size:22px!important;line-height:28px!important;font-weight:500!important;color:var(--ink)!important;margin:8px 0!important;padding:0!important;}
.vc-hero-text{color:var(--ink2);font-size:14px;line-height:22px;margin:0;max-width:72ch;}
.vc-facts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:24px;border-top:1px solid var(--line);}
.vc-fact{padding:16px 16px 0 0;}
.vc-fact+.vc-fact{padding-left:16px;border-left:1px solid var(--line);}
.vc-fact-v{font-size:24px;line-height:32px;font-weight:500;color:var(--ink);font-variant-numeric:tabular-nums;}
.vc-stamp{--ink:#89202C;flex-shrink:0;transform:rotate(-4deg);margin:8px 8px 0 0;border:2px solid var(--ink);border-radius:6px;padding:3px;color:var(--ink);opacity:.9;}
.vc-stamp-in{border:1px solid var(--ink);border-radius:3px;padding:8px 16px;display:flex;flex-direction:column;align-items:center;gap:2px;font-family:var(--mono);}
.vc-stamp-top,.vc-stamp-bot{font-size:10px;line-height:14px;letter-spacing:.08em;text-transform:uppercase;white-space:nowrap;}
.vc-stamp-main{font-size:18px;line-height:24px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;white-space:nowrap;}
.vc-amts{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
.vc-amt{flex:1;min-width:96px;border:1px solid var(--line);border-radius:8px;padding:8px 12px;}
.vc-amt.strong{border-color:rgba(0,0,143,.35);}
.vc-amt-v{font-size:18px;line-height:24px;font-weight:500;color:var(--ink);font-variant-numeric:tabular-nums;}
.vc-amt.strong .vc-amt-v{color:var(--accent);}
.vc-op{color:var(--ink3);font-size:16px;min-width:8px;text-align:center;}
.vc-stepper{list-style:none;margin:0;padding:0;}
.vc-step{display:flex;gap:12px;position:relative;padding-bottom:12px;}
.vc-step:not(:last-child)::before{content:"";position:absolute;left:11px;top:24px;bottom:0;width:1px;background:var(--line2);}
.vc-step-dot{width:24px;height:24px;border-radius:50%;border:1px solid;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;background:var(--card);z-index:1;}
.vc-step.pending .vc-step-dot{border-color:var(--line2)!important;}
.vc-step.running .vc-step-dot{border-width:2px;}
.vc-step-body{flex:1;min-width:0;padding-top:2px;}
.vc-step-head{display:flex;justify-content:space-between;gap:12px;}
.vc-step-name{font-size:14px;line-height:20px;color:var(--ink);}
.vc-step.pending .vc-step-name{color:var(--ink3);}
.vc-step-time{font-family:var(--mono);font-size:12px;color:var(--ink3);font-variant-numeric:tabular-nums;white-space:nowrap;}
.vc-step-detail{font-size:12px;line-height:16px;color:var(--ink3);}
.vc-risks{display:flex;flex-direction:column;}
.vc-risk{padding:12px 0;border-top:1px solid var(--line);}
.vc-risk:first-child{border-top:none;padding-top:0;}
.vc-risk-head{display:flex;align-items:center;flex-wrap:wrap;}
.vc-risk-head .vc-meta{margin-right:8px;}
.vc-risk-msg{font-size:14px;line-height:20px;color:var(--ink);margin:4px 0;}
.vc-chips{display:flex;gap:12px;flex-wrap:wrap;}
.vc-clause{margin:0 0 12px 0;border:1px solid var(--line);border-radius:12px;padding:16px;background:var(--card);}
.vc-clause.cited{border-color:rgba(36,83,55,.35);}
.vc-clause-head{display:flex;align-items:center;flex-wrap:wrap;margin-bottom:8px;}
.vc-clause-title{font-weight:500;color:var(--ink);font-size:14px;margin-right:12px;}
.vc-clause blockquote{margin:0;padding:0 0 0 12px;border-left:2px solid var(--line2);color:var(--ink2);font-size:14px;line-height:22px;}
.vc-clause figcaption{display:flex;gap:12px;align-items:center;flex-wrap:wrap;font-size:12px;color:var(--ink3);margin-top:8px;}
.vc-actions{margin:0;padding-left:20px;color:var(--ink);font-size:14px;line-height:22px;}
.vc-actions li{margin-bottom:8px;}
.vc-actions li::marker{color:var(--ink3);font-family:var(--mono);font-size:12px;}
.vc-bullets{margin:0;padding-left:20px;font-size:14px;line-height:22px;color:var(--ink);}
.vc-paper{background:#FFFFFF;border:1px solid var(--line2);border-radius:4px;box-shadow:0 1px 0 rgba(0,0,0,.03),0 8px 24px rgba(0,0,0,.06);max-width:880px;}
.vc-paper-head{display:flex;gap:8px;align-items:center;padding:12px 16px;border-bottom:1px solid var(--line);flex-wrap:wrap;}
.vc-paper-title{font-size:14px;color:var(--ink);font-weight:500;margin-right:auto;}
.vc-paper-body{padding:16px 0;font-family:var(--mono);font-size:13px;color:#15183A;}
.vc-pline{display:grid;grid-template-columns:48px minmax(0,1fr) auto;gap:12px;padding:2px 16px;align-items:baseline;}
.vc-pline.hit{background:#FCF5E9;}
.vc-pno{color:var(--ink3);font-size:11px;text-align:right;}
.vc-ptext{white-space:pre-wrap;word-break:break-word;}
.vc-ptext mark{background:#F5E7C8;color:#151833;padding:0 2px;border-radius:2px;}
.vc-pref{display:flex;gap:8px;align-items:center;}
.vc-letter{background:#FFFFFF;max-width:720px;margin:4px auto 16px auto;padding:48px 56px;border:1px solid var(--line2);border-radius:4px;box-shadow:0 8px 24px rgba(0,0,0,.06);font-family:Georgia,"Times New Roman",serif;color:#15183A;}
.vc-letter p{margin:0 0 16px 0;font-family:Georgia,"Times New Roman",serif!important;font-size:16px;line-height:26px;}
.vc-timeline{list-style:none;margin:0;padding:0;}
.vc-timeline li{display:flex;gap:12px;align-items:flex-start;position:relative;padding-bottom:16px;}
.vc-timeline li .vc-dot{margin-top:6px;}
.vc-timeline li:not(:last-child)::before{content:"";position:absolute;left:3.5px;top:18px;bottom:0;width:1px;background:var(--line2);}
.vc-tl-body{min-width:0;}
.vc-tl-head{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;font-size:14px;color:var(--ink);}
.vc-tl-text{font-size:13px;line-height:20px;color:var(--ink2);}
.vc-attlist{display:flex;flex-direction:column;}
.vc-att{display:block;text-decoration:none!important;padding:12px 8px;margin:0 -8px;border-radius:8px;border-top:1px solid var(--line);transition:background-color .15s var(--ease);}
.vc-att:first-child{border-top:none;}
.vc-att:hover{background:var(--raised);}
.vc-att-top{display:flex;align-items:center;flex-wrap:wrap;gap:4px 12px;}
.vc-att-id{font-family:var(--mono);font-size:13px;color:var(--ink);white-space:nowrap;}
.vc-att-top .vc-status{margin:0;}
.vc-att-score{margin-left:auto;font-family:var(--mono);font-size:13px;color:var(--ink2);font-variant-numeric:tabular-nums;}
.vc-att-why{font-size:13px;line-height:20px;color:var(--ink3);margin-top:4px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;}
.vc-more{font-size:13px;color:var(--ink3);padding-top:12px;border-top:1px solid var(--line);}
.vc-model{display:flex;gap:8px;align-items:center;font-size:14px;line-height:20px;color:var(--ink);padding:8px 0;border-top:1px solid var(--line);}
.vc-model:first-child{border-top:none;}
.vc-model .vc-meta{margin-left:auto;text-align:right;}
.vc-score{padding:8px 0 16px 0;}
.vc-score-v{font-size:40px;line-height:48px;font-weight:500;font-variant-numeric:tabular-nums;}
.vc-score-v span{font-size:14px;color:var(--ink3);margin-left:8px;font-weight:400;}
.vc-meter{height:4px;background:var(--raised);border-radius:2px;overflow:hidden;margin-top:8px;}
.vc-meter span{display:block;height:100%;}
.vc-empty{text-align:center;padding:24px 16px;color:var(--ink3);}
.vc-empty-title{color:var(--ink);font-size:14px;margin-top:8px;}
.vc-empty-text{font-size:13px;}
.vc-kv{display:grid;grid-template-columns:160px minmax(0,1fr);gap:8px 16px;font-size:13px;line-height:20px;margin:0;}
.vc-kv dt{color:var(--ink3);}
.vc-kv dd{margin:0;color:var(--ink);word-break:break-word;font-variant-numeric:tabular-nums;}
.stTabs [data-baseweb="tab-list"]{gap:24px;border-bottom:1px solid var(--line);}
.stTabs [data-baseweb="tab"]{padding:8px 0;font-size:14px;color:var(--ink2);}
.stTabs [aria-selected="true"]{color:var(--ink)!important;}
.stTabs [aria-selected="true"]{border-bottom-color:var(--signal)!important;}
.stButton>button,.stDownloadButton>button,.stFormSubmitButton>button{border-radius:8px;font-weight:500;min-height:36px;transition:background-color .15s var(--ease),border-color .15s var(--ease),transform .12s var(--ease);}
.stButton>button:active,.stFormSubmitButton>button:active{transform:scale(.98);}
*:focus-visible{outline:2px solid var(--accent)!important;outline-offset:2px;}
[data-testid="stDataFrame"]{border:1px solid var(--line);border-radius:8px;overflow:hidden;}
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] p{color:var(--ink3)!important;opacity:1!important;font-size:13px;line-height:20px;}
.vc-model .vc-status{margin-left:auto;padding-left:12px;font-size:13px;color:var(--ink2);white-space:nowrap;}
[data-testid="stMultiSelectTagsContainer"]>span>span{background:var(--accent-soft)!important;color:var(--accent)!important;}
[data-testid="stMultiSelectTagsContainer"]>span>span *{color:var(--accent)!important;fill:var(--accent)!important;}
[data-testid="stFileUploaderDropzoneInstructions"] span{font-size:0!important;}
[data-testid="stFileUploaderDropzoneInstructions"] span::after{content:"20 Mo maximum par fichier";font-size:13px;color:var(--ink3);}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p{display:none;}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"]::after{content:"Choisir des fichiers";}
@media (max-width:1180px){.vc-stamp{margin-left:auto;}.vc-top-meta{padding-top:0;}.vc-facts{grid-template-columns:repeat(2,minmax(0,1fr));}.vc-fact:nth-child(3){border-left:none;padding-left:0;}}
</style>
"""


def css() -> str:
    """The stylesheet on one line (markdown-safe)."""
    return " ".join(line.strip() for line in CSS.strip().splitlines())
