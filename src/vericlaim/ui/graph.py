"""Evidence graph in Graphviz DOT: claim → files → evidence → risk signals → clauses → decision.

Streamlit draws DOT in the browser (st.graphviz_chart), so no Graphviz install is needed.
"""

from __future__ import annotations

import textwrap
from typing import Any

from .views import DECISION_LABELS, ROUTE_COLORS, ROUTE_LABELS, by_id, signal_fr

SOURCE_COLORS = {"form": "#E8EEF9", "contract": "#EAF4EC", "pdf": "#FFF6E5", "image": "#F3ECFA", "audio": "#EEEEEE"}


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
           'node [fontname="Helvetica", fontsize=11, style="filled,rounded", shape=box, color="#9AA9BB", margin="0.12,0.06"];',
           'edge [color="#9AA9BB", arrowsize=0.6];']
    out.append(f'claim [label={_q(_label(case["claim_id"], "dossier de sinistre"))}, '
               'fillcolor="#12355B", fontcolor="white", color="#12355B"];')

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
        fill = SOURCE_COLORS.get(item["source_type"], "#EEEEEE")
        pen = ', penwidth=2.2, color="#1F7A4D"' if evidence_id in cited else ""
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
                       'fillcolor="#DDE7F7", color="#1F4E9E"];')
            out.append(f'{_q(evidence_id)} -> {node} [style=dotted];')

    for index, signal in enumerate(case.get("conflicts", [])):
        node = f"signal{index}"
        out.append(f'{node} [label={_q(_label("Signal de risque", signal_fr(signal["reason"]), width=30))}, shape=octagon, '
                   'fillcolor="#FBE3E0", color="#C0392B", fontcolor="#7B241C"];')
        for evidence_id in signal["evidence_ids"]:
            if evidence_id in shown:
                out.append(f'{_q(evidence_id)} -> {node} [color="#C0392B", style=dashed, penwidth=1.6, '
                           'label="contradiction", fontcolor="#C0392B", fontsize=8];')
        if "C-04" in clause_nodes:
            out.append(f'{node} -> clause_C_04 [color="#C0392B", style=dashed];')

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
