"""Evidence graph in Graphviz DOT: claim → files → evidence → risk signals → clauses → decision.

Streamlit draws DOT in the browser (st.graphviz_chart), so no Graphviz install is needed.
"""

from __future__ import annotations

import textwrap
from typing import Any

from .views import DECISION_LABELS, ROUTE_COLORS, ROUTE_LABELS, by_id, explanation_fr, signal_fr

SOURCE_COLORS = {"form": "#F1F3FF", "contract": "#E6F0E8", "pdf": "#FCF5E9", "image": "#FAFBFF", "audio": "#E9EBF5"}


def _q(text: str) -> str:
    """Quoted DOT string. Text is cleaned by _clean first, so the only backslashes left are line breaks."""
    return '"' + str(text).replace('"', "'") + '"'


def _clean(text: str) -> str:
    return str(text).replace("\\", "/").replace('"', "'").replace("\n", " ")


def _label(title: str, text: str = "", width: int = 34, lines: int = 3) -> str:
    """The title, then the text wrapped on a few short lines (DOT line breaks)."""
    text = _clean(text)
    wrapped = textwrap.wrap(textwrap.shorten(text, width * lines, placeholder=" …"), width) if text else []
    lines = [_clean(title)] + wrapped
    return "\\n".join(lines)


def _file_of(source_ref: str) -> str:
    return source_ref.split("#", 1)[0]


def build_graph(case: dict[str, Any], cited_only: bool = False) -> str:
    """DOT source of the evidence graph of one case (`cited_only`: cited evidence and signal evidence).

    Red dashed edges join each fraud signal to the evidence it contradicts; cited evidence
    has a green border; the clauses the decision cites lead to the decision.
    """
    items = by_id(case)
    decision = case.get("decision") or {}
    cited = set(decision.get("citations", []))
    signal_ids = {i for signal in case.get("conflicts", []) for i in signal["evidence_ids"]}
    shown = set(items) if not cited_only else cited | signal_ids  # signal evidence always stays visible
    out = ["digraph evidence {", 'rankdir=LR; bgcolor="transparent"; nodesep=0.18; ranksep=0.45;',
           'node [fontname="Helvetica", fontsize=11, style="filled,rounded", shape=box, color="#ADB5D1", margin="0.12,0.06"];',
           'edge [color="#ADB5D1", arrowsize=0.6];']
    out.append(f'claim [label={_q(_label(case["claim_id"], "dossier de sinistre"))}, '
               'fillcolor="#00008F", fontcolor="white", color="#00008F"];')

    files: dict[str, str] = {}
    for evidence_id, item in items.items():
        if evidence_id not in shown:
            continue
        ref = _file_of(item["source_ref"])
        if ref not in files:
            files[ref] = f"file{len(files)}"
            out.append(f'{files[ref]} [label={_q(ref.rsplit("/", 1)[-1])}, tooltip={_q(ref)}, shape=note, '
                       'fillcolor="white"];')
            out.append(f"claim -> {files[ref]};")
        fill = SOURCE_COLORS.get(item["source_type"], "#E9EBF5")
        pen = ', penwidth=2.2, color="#245337"' if evidence_id in cited else ""
        out.append(f'{_q(evidence_id)} [label={_q(_label(evidence_id, item["claim"], width=30, lines=2))}, '
                   f'fillcolor="{fill}"{pen}];')
        out.append(f"{files[ref]} -> {_q(evidence_id)};")

    clause_nodes = set()
    for evidence_id, item in items.items():
        clause = item.get("attributes", {}).get("clause_id")
        if item["source_type"] == "contract" and clause and evidence_id in shown:
            node = f"clause_{clause.replace('-', '_')}"
            clause_nodes.add(clause)
            out.append(f'{node} [label={_q(clause + " · " + item["attributes"].get("title", ""))}, shape=hexagon, '
                       'fillcolor="#EEF1FF", color="#00008F"];')
            out.append(f'{_q(evidence_id)} -> {node} [style=dotted];')

    for index, signal in enumerate(case.get("conflicts", [])):
        node = f"signal{index}"
        out.append(f'{node} [label={_q(_label("Signal de risque", signal_fr(signal["reason"]), width=30))}, shape=octagon, '
                   'fillcolor="#F8DCE0", color="#89202C", fontcolor="#872E27"];')
        for evidence_id in signal["evidence_ids"]:
            if evidence_id in shown:
                out.append(f'{_q(evidence_id)} -> {node} [color="#89202C", style=dashed, penwidth=1.6, '
                           'label="contradiction", fontcolor="#89202C", fontsize=8];')
        if "C-04" in clause_nodes:
            out.append(f'{node} -> clause_C_04 [color="#89202C", style=dashed];')

    color = ROUTE_COLORS.get(decision.get("route"), ROUTE_COLORS[None])
    label = (f"{DECISION_LABELS[decision.get('coverage_decision')]}\\n{ROUTE_LABELS[decision.get('route')]}"
             if decision else "Aucune décision\\nautomatique")
    out.append(f'decision [label={_q(label)}, shape=doubleoctagon, fillcolor="{color}", fontcolor="white", '
               f'color="{color}", fontsize=12];')
    for clause in decision.get("clause_ids", []):
        if clause in clause_nodes:
            out.append(f'clause_{clause.replace("-", "_")} -> decision [color="{color}", penwidth=2];')
    out.append("}")
    return "\n".join(out)


# Interactive graph ----------------------------------------------------------------
# Drawn as SVG by this module (layered left to right), with a small script for zoom,
# pan, hover and a details panel. No JavaScript library and no network access.

COLUMNS = ["Dossier", "Pièces", "Preuves", "Signaux de risque", "Clauses", "Décision"]
KIND_STYLE = {
    "claim": ("#151833", "#151833", "#FFFFFF"),
    "file": ("#FFFFFF", "#ADB5D1", "#151833"),
    "form": ("#F1F3FF", "#C5CEF1", "#151833"),
    "contract": ("#E6F0E8", "#DEE4E3", "#151833"),
    "pdf": ("#FCF5E9", "#F5E7C8", "#151833"),
    "image": ("#FAFBFF", "#DCE1FF", "#151833"),
    "audio": ("#F7F8FB", "#ADB1C3", "#151833"),
    "signal": ("#FFF0F1", "#EEBFC5", "#872E27"),
    "clause": ("#EEF1FF", "#00008F", "#151833"),
}
SOURCE_LABELS = {"form": "Formulaire", "contract": "Contrat / police", "pdf": "Devis", "image": "Image", "audio": "Audio"}
NODE_W, NODE_H, COL_GAP, ROW_GAP = 186, 56, 46, 12


def graph_model(case: dict[str, Any], cited_only: bool = False) -> dict[str, Any]:
    """Nodes (with column, label, details) and edges of the evidence graph."""
    items = by_id(case)
    decision = case.get("decision") or {}
    cited = set(decision.get("citations", []))
    signal_ids = {i for signal in case.get("conflicts", []) for i in signal["evidence_ids"]}
    shown = set(items) if not cited_only else cited | signal_ids
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    def add(node_id: str, col: int, kind: str, title: str, text: str, details: dict[str, Any], **extra: Any) -> None:
        nodes.append({"id": node_id, "col": col, "kind": kind, "title": title, "text": text, "details": details, **extra})

    add("claim", 0, "claim", case["claim_id"], "Dossier de sinistre",
        {"Jeu": case.get("dataset_label"), "Traité le": case.get("processed_at"), "Preuves": len(items)})
    files: dict[str, str] = {}
    ordered = sorted((i for i in items.items() if i[0] in shown), key=lambda kv: (_file_of(kv[1]["source_ref"]), kv[0]))
    for evidence_id, item in ordered:
        ref = _file_of(item["source_ref"])
        if ref not in files:
            files[ref] = f"file{len(files)}"
            add(files[ref], 1, "file", ref.rsplit("/", 1)[-1], ref, {"Chemin": ref})
            edges.append({"from": "claim", "to": files[ref], "kind": "plain"})
        attributes = {k: v for k, v in item.get("attributes", {}).items()
                      if k not in {"extractor_version", "source_sha256", "text"} and not isinstance(v, (dict, list))}
        add(evidence_id, 2, item["source_type"], evidence_id, item["claim"],
            {"Type": SOURCE_LABELS.get(item["source_type"], item["source_type"]), "Source": item["source_ref"],
             "Confiance": item["confidence"], **attributes}, cited=evidence_id in cited)
        edges.append({"from": files[ref], "to": evidence_id, "kind": "plain"})

    clause_nodes: set[str] = set()
    for evidence_id, item in ordered:
        clause = item.get("attributes", {}).get("clause_id")
        if item["source_type"] == "contract" and clause:
            node = f"clause:{clause}"
            if clause not in clause_nodes:
                clause_nodes.add(clause)
                add(node, 4, "clause", clause, item["attributes"].get("title", ""),
                    {"Texte": item["attributes"].get("text", item["claim"]), "Ligne": item["attributes"].get("line")},
                    cited=clause in decision.get("clause_ids", []))
            edges.append({"from": evidence_id, "to": node, "kind": "dotted"})

    for index, signal in enumerate(case.get("conflicts", [])):
        node = f"signal{index}"
        add(node, 3, "signal", "Signal de risque", signal_fr(signal["reason"]),
            {"Poids": signal["weight"], "Preuves": ", ".join(signal["evidence_ids"])})
        for evidence_id in signal["evidence_ids"]:
            if evidence_id in shown:
                edges.append({"from": evidence_id, "to": node, "kind": "contradiction"})
        if "C-04" in clause_nodes:
            edges.append({"from": node, "to": "clause:C-04", "kind": "contradiction"})

    route = decision.get("route")
    title = (f"{DECISION_LABELS[decision.get('coverage_decision')]} · {ROUTE_LABELS[route]}" if decision
             else "Aucune décision automatique")
    add("decision", 5, "decision", title, explanation_fr(decision.get("explanation", "")) if decision else "Traitement manuel",
        {"Montant éligible": decision.get("eligible_amount_eur"), "Confiance": decision.get("confidence"),
         "Clauses": ", ".join(decision.get("clause_ids", []))} if decision else {}, color=_decision_color(decision))
    for clause in decision.get("clause_ids", []):
        if clause in clause_nodes:
            edges.append({"from": f"clause:{clause}", "to": "decision", "kind": "decision"})
    _place(nodes)
    return {"nodes": nodes, "edges": edges, "decision_color": _decision_color(decision)}


def _decision_color(decision: dict[str, Any]) -> str:
    from .theme import TONES, status_key
    return TONES[status_key(decision or None)][0]


def _place(nodes: list[dict[str, Any]]) -> None:
    by_col: dict[int, list[dict[str, Any]]] = {}
    for node in nodes:
        by_col.setdefault(node["col"], []).append(node)
    tallest = max(len(v) for v in by_col.values())
    full = tallest * (NODE_H + ROW_GAP)
    for col, column in by_col.items():
        top = 56 + (full - len(column) * (NODE_H + ROW_GAP)) / 2
        for row, node in enumerate(column):
            node["x"] = 24 + col * (NODE_W + COL_GAP)
            node["y"] = round(top + row * (NODE_H + ROW_GAP), 1)


def _esc(text: Any) -> str:
    import html
    return html.escape("" if text is None else str(text), quote=True)


def graph_height(case: dict[str, Any], cited_only: bool = False, frame_width: int = 980) -> int:
    """A frame height that shows the whole graph at the width it is drawn in."""
    nodes = graph_model(case, cited_only)["nodes"]
    width = 24 + len(COLUMNS) * (NODE_W + COL_GAP)
    content_h = max(n["y"] for n in nodes) + NODE_H + 30
    return int(min(820, max(380, content_h * frame_width / width + 30)))


def graph_html(case: dict[str, Any], cited_only: bool = False, height: int = 640) -> str:
    """A self-contained HTML page with the interactive evidence graph."""
    import json

    model = graph_model(case, cited_only)
    nodes, edges = model["nodes"], model["edges"]
    width = 24 + len(COLUMNS) * (NODE_W + COL_GAP)
    content_h = max(n["y"] for n in nodes) + NODE_H + 30
    where = {n["id"]: n for n in nodes}
    svg = []
    for col, name in enumerate(COLUMNS):
        svg.append(f'<text x="{24 + col * (NODE_W + COL_GAP)}" y="28" class="colhead">{_esc(name)}</text>')
    for index, e in enumerate(edges):
        a, b = where[e["from"]], where[e["to"]]
        x1, y1 = a["x"] + NODE_W, a["y"] + NODE_H / 2
        x2, y2 = b["x"], b["y"] + NODE_H / 2
        if b["col"] <= a["col"]:  # same column (rare): route around
            x2 = b["x"] + NODE_W
        mid = (x1 + x2) / 2
        style = {"plain": 'stroke="#ADB5D1" stroke-width="1.3"',
                 "dotted": 'stroke="#C5CEF1" stroke-width="1.3" stroke-dasharray="2 4"',
                 "contradiction": 'stroke="#89202C" stroke-width="1.8" stroke-dasharray="6 4"',
                 "decision": f'stroke="{model["decision_color"]}" stroke-width="2.6"'}[e["kind"]]
        marker = ' marker-end="url(#arr-red)"' if e["kind"] == "contradiction" else ' marker-end="url(#arr)"'
        svg.append(f'<path class="edge {e["kind"]}" data-a="{_esc(e["from"])}" data-b="{_esc(e["to"])}" '
                   f'd="M{x1:.1f},{y1:.1f} C{mid:.1f},{y1:.1f} {mid:.1f},{y2:.1f} {x2:.1f},{y2:.1f}" fill="none" {style}{marker}>'
                   + ("<title>contradiction</title>" if e["kind"] == "contradiction" else "") + "</path>")
    for n in nodes:
        if n["kind"] == "decision":
            fill = stroke = n.get("color") or "#53596C"
            ink = "#FFFFFF"
        else:
            fill, stroke, ink = KIND_STYLE.get(n["kind"], KIND_STYLE["audio"])
        if n.get("cited"):
            stroke = "#245337"
        width_px = 2.4 if n.get("cited") or n["kind"] in {"decision", "clause"} else 1.2
        dash = ' stroke-dasharray="5 3"' if n["kind"] == "signal" else ""
        rx = 4 if n["kind"] == "file" else 10
        badge = ('<circle cx="{0}" cy="{1}" r="8" fill="#245337"/><path d="M{2},{1} l3,3 l5,-6" stroke="#fff" '
                 'stroke-width="1.8" fill="none"/>').format(n["x"] + NODE_W - 2, n["y"] + 2, n["x"] + NODE_W - 6) \
            if n.get("cited") and n["kind"] != "clause" else ""
        svg.append(
            f'<g class="node" data-id="{_esc(n["id"])}" tabindex="0" role="button" aria-label="{_esc(n["title"])}">'
            f'<rect x="{n["x"]}" y="{n["y"]}" width="{NODE_W}" height="{NODE_H}" rx="{rx}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width_px}"{dash}/>'
            f'<foreignObject x="{n["x"] + 9}" y="{n["y"] + 6}" width="{NODE_W - 18}" height="{NODE_H - 10}">'
            f'<div xmlns="http://www.w3.org/1999/xhtml" class="lbl" style="color:{ink}"><b>{_esc(n["title"])}</b>'
            f'<span>{_esc(n["text"])}</span></div></foreignObject>{badge}</g>')
    data = json.dumps({n["id"]: {"title": n["title"], "text": n["text"], "kind": n["kind"],
                                 "details": n["details"]} for n in nodes}, ensure_ascii=False, default=str)
    data = data.replace("</", "<\\/")
    return _TEMPLATE.replace("%HEIGHT%", str(height)).replace("%W%", str(width)).replace("%H%", str(int(content_h))) \
        .replace("%SVG%", "".join(svg)).replace("%DATA%", data)


_TEMPLATE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;font-family:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;color:#151833;background:#FFFFFF}
#wrap{position:relative;height:%HEIGHT%px;border:1px solid rgba(21,24,51,.08);border-radius:12px;overflow:hidden;
background:#F6F7FB}
svg{width:100%;height:100%;cursor:grab;user-select:none}svg.drag{cursor:grabbing}
.colhead{font-size:12px;font-weight:400;fill:#53596C}
.lbl{font-size:11px;line-height:1.3;overflow:hidden;height:100%}.lbl b{display:block;font-size:11.5px;white-space:nowrap;
overflow:hidden;text-overflow:ellipsis}.lbl span{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;
overflow:hidden;opacity:.8}
.node{cursor:pointer;transition:opacity .15s}.node:hover rect,.node.sel rect{filter:drop-shadow(0 2px 6px rgba(0,0,0,.10))}
.node:focus{outline:none}.node:focus-visible rect{stroke:#00008F;stroke-width:2.6}
.edge{transition:opacity .15s}.dim{opacity:.13}.hit rect{stroke:#00008F!important;stroke-width:2.6!important}
#tools{position:absolute;bottom:10px;right:10px;display:flex;gap:6px}
#tools button,#tools input{font:inherit;font-size:12px;border:1px solid rgba(21,24,51,.14);background:#fff;border-radius:8px;padding:4px 8px;color:#151833}
#tools button{cursor:pointer;font-weight:500;transition:background-color .15s}#tools button:hover{background:#F7F8FC}#tools input{width:170px}
#panel{position:absolute;top:10px;right:10px;width:300px;max-height:calc(100% - 64px);overflow:auto;background:#fff;
border:1px solid rgba(21,24,51,.08);border-radius:12px;box-shadow:0 8px 24px rgba(0,0,0,.08);padding:16px;display:none;font-size:12.5px}
#panel h3{margin:0 0 2px 0;font-size:14px}#panel .k{font-size:12px;color:#53596C;font-weight:400}
#panel p{margin:8px 0;line-height:1.45;color:#41465C}#panel dl{display:grid;grid-template-columns:96px 1fr;gap:4px 10px;margin:8px 0 0 0}
#panel dt{color:#53596C}#panel dd{margin:0;word-break:break-word}#close{float:right;border:none;background:none;font-size:16px;cursor:pointer;color:#53596C}
#hint{position:absolute;left:12px;bottom:12px;font-size:12px;color:#53596C;background:rgba(255,255,255,.9);padding:4px 8px;border-radius:8px}
</style></head><body><div id="wrap"><svg id="g" viewBox="0 0 %W% %H%" preserveAspectRatio="xMidYMid meet"><defs>
<marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10z" fill="#ADB1C3"/></marker>
<marker id="arr-red" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10z" fill="#89202C"/></marker>
</defs><g id="vp">%SVG%</g></svg>
<div id="tools"><input id="q" placeholder="Chercher" aria-label="Chercher une preuve"><button id="zin" title="Zoomer">+</button>
<button id="zout" title="Dézoomer">−</button><button id="fit">Recentrer</button></div>
<div id="panel" role="dialog" aria-live="polite"></div>
<div id="hint">Molette : zoom · glisser : déplacer · survol : liens · clic : détail</div></div>
<script>
const DATA=%DATA%;const svg=document.getElementById('g'),vp=document.getElementById('vp'),panel=document.getElementById('panel');
let s=1,tx=0,ty=0;function apply(){vp.setAttribute('transform',`translate(${tx},${ty}) scale(${s})`)}
function pt(e){const r=svg.getBoundingClientRect(),vb=svg.viewBox.baseVal,k=Math.min(r.width/vb.width,r.height/vb.height),
ox=(r.width-vb.width*k)/2,oy=(r.height-vb.height*k)/2;return [(e.clientX-r.left-ox)/k,(e.clientY-r.top-oy)/k]}
function zoom(f,cx,cy){const n=Math.min(4,Math.max(.35,s*f));tx=cx-(cx-tx)*n/s;ty=cy-(cy-ty)*n/s;s=n;apply()}
svg.addEventListener('wheel',e=>{e.preventDefault();const [x,y]=pt(e);zoom(e.deltaY<0?1.15:1/1.15,x,y)},{passive:false});
let drag=null;svg.addEventListener('mousedown',e=>{if(e.target.closest('.node'))return;drag=pt(e);svg.classList.add('drag')});
window.addEventListener('mousemove',e=>{if(!drag)return;const [x,y]=pt(e);tx+=x-drag[0];ty+=y-drag[1];drag=[x,y];apply()});
window.addEventListener('mouseup',()=>{drag=null;svg.classList.remove('drag')});
const vb=svg.viewBox.baseVal;document.getElementById('zin').onclick=()=>zoom(1.25,vb.width/2,vb.height/2);
document.getElementById('zout').onclick=()=>zoom(.8,vb.width/2,vb.height/2);
document.getElementById('fit').onclick=()=>{s=1;tx=0;ty=0;apply()};
const nodes=[...document.querySelectorAll('.node')],edges=[...document.querySelectorAll('.edge')];
function focus(id){if(!id){nodes.concat(edges).forEach(x=>x.classList.remove('dim'));return}
const keep=new Set([id]);edges.forEach(e=>{const on=e.dataset.a===id||e.dataset.b===id;e.classList.toggle('dim',!on);
if(on){keep.add(e.dataset.a);keep.add(e.dataset.b)}});nodes.forEach(n=>n.classList.toggle('dim',!keep.has(n.dataset.id)))}
function esc(t){return String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
const KIND={claim:'Dossier',file:'Pièce',form:'Preuve · formulaire',contract:'Preuve · contrat',pdf:'Preuve · devis',
image:'Preuve · image',signal:'Signal de risque',clause:'Clause du contrat',decision:'Décision'};
function show(id){const d=DATA[id];nodes.forEach(n=>n.classList.toggle('sel',n.dataset.id===id));
panel.innerHTML=`<button id="close" aria-label="Fermer">×</button><div class="k">${esc(KIND[d.kind]||d.kind)}</div>
<h3>${esc(d.title)}</h3><p>${esc(d.text)}</p><dl>${Object.entries(d.details).filter(([k,v])=>v!==null&&v!=='')
.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`;panel.style.display='block';
document.getElementById('close').onclick=()=>{panel.style.display='none';nodes.forEach(n=>n.classList.remove('sel'))}}
nodes.forEach(n=>{n.addEventListener('mouseenter',()=>focus(n.dataset.id));n.addEventListener('mouseleave',()=>focus(null));
n.addEventListener('click',()=>show(n.dataset.id));n.addEventListener('keydown',e=>{if(e.key==='Enter')show(n.dataset.id)})});
document.getElementById('q').addEventListener('input',e=>{const q=e.target.value.trim().toLowerCase();
nodes.forEach(n=>{const d=DATA[n.dataset.id];const hit=q&&(n.dataset.id+' '+d.title+' '+d.text).toLowerCase().includes(q);
n.classList.toggle('hit',!!hit);n.classList.toggle('dim',!!q&&!hit)});edges.forEach(x=>x.classList.toggle('dim',!!q))});
</script></body></html>"""
