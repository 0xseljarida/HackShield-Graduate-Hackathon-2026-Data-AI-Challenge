import { useEffect, useRef, useState } from "react";
import { coverageLabels, dateLabel, latestHumanDecision, mountReview, readJson, routeLabels, titles } from "./review";

const claimTitle = (claim) => titles[claim.claim_id] || claim.incident.description;

function CaseList({ claims, selected, onSelect, needsReview, reviewOnly, onFilter, outcome }) {
  const visible = reviewOnly ? claims.filter(needsReview) : claims;
  return <aside className="sidebar" aria-labelledby="cases-heading">
    <div className="sidebar-heading">
      <h2 id="cases-heading">Dossiers</h2>
      <span>{visible.length}</span>
    </div>
    <div className="filters" role="group" aria-label="Filtrer les dossiers">
      <button type="button" aria-pressed={!reviewOnly} onClick={() => onFilter(false)}>Tous</button>
      <button type="button" aria-pressed={reviewOnly} onClick={() => onFilter(true)}>À examiner</button>
    </div>
    <ul className="cases">
      {visible.map((claim) => {
        const { decision, human, status } = outcome(claim);
        return <li key={claim.claim_id}>
          <button type="button" className="case" aria-pressed={selected?.claim_id === claim.claim_id}
            onClick={() => onSelect(claim)}>
            <span className="case-icon" aria-hidden="true" />
            <span className="min-w-0">
              <span className="case-name">{claimTitle(claim)}</span>
              <span className="case-footer">
                <span className="case-id">{claim.claim_id}</span>
                <span className="case-status" data-route={decision?.route || ""}
                  data-coverage={decision?.coverage_decision || ""} data-human-status={human?.status || ""}>
                  {status}
                </span>
              </span>
            </span>
            <span className="chevron" aria-hidden="true">›</span>
          </button>
        </li>;
      })}
    </ul>
    {reviewOnly && !visible.length && <p className="status-message mx-1 my-2 text-sm">Aucun dossier à examiner.</p>}
  </aside>;
}

function ClaimDetail({ claim, analysis, error, onRun, onReview }) {
  const container = useRef(null);
  const controller = useRef(null);
  const [evidenceView, setEvidenceView] = useState(false);
  const refreshSidebar = useRef(onReview);
  refreshSidebar.current = onReview;

  useEffect(() => {
    if (!analysis) return;
    const panel = container.current;
    controller.current = mountReview(panel, claim, analysis, setEvidenceView, () => refreshSidebar.current());
    return () => {
      controller.current = null;
      panel.replaceChildren();
    };
  }, [claim, analysis]);

  return <article className="panel" aria-labelledby="claim-title">
    <header className="claim-header">
      <div className="min-w-0">
        <p className="claim-id">{claim.claim_id}</p>
        <h2 id="claim-title">{claimTitle(claim)}</h2>
        <p className="claim-meta">{dateLabel.format(new Date(claim.incident.date))} · {claim.policy_id}</p>
      </div>
      <button className="primary" type="button" onClick={onRun} disabled={!analysis && !error}>Relancer l’analyse ↻</button>
    </header>
    {analysis && <div className="view-bar">
      <div className="views" role="group" aria-label="Vue du dossier">
        <button type="button" aria-pressed={!evidenceView} onClick={() => controller.current?.showDecision()}>Décision</button>
        <button type="button" aria-pressed={evidenceView} onClick={() => controller.current?.showEvidence()}>
          Preuves ({analysis.evidence.evidences?.length ?? 0})
        </button>
      </div>
      <button type="button" className="export" onClick={() => controller.current?.exportJson()}>Exporter le JSON ↓</button>
    </div>}
    {!analysis && <p role="status" className={"result status-message " + (error ? "status-error" : "")}>
      {error || "Analyse du dossier en cours…"}
    </p>}
    <div className="result" ref={container} hidden={!analysis} aria-live="polite" />
  </article>;
}

export function Dashboard({ examples }) {
  const [claims, setClaims] = useState(null);
  const [selected, setSelected] = useState(null);
  const [listError, setListError] = useState("");
  const [results, setResults] = useState({});
  const [reviewOnly, setReviewOnly] = useState(false);
  const [, redraw] = useState(0);
  const pending = useRef(new Set());

  function analyze(claim) {
    const id = claim.claim_id;
    if (pending.current.has(id)) return;
    pending.current.add(id);
    setResults((previous) => ({ ...previous, [id]: {} }));
    readJson("/api/analyze/" + encodeURIComponent(id), { method: "POST" })
      .then((analysis) => setResults((previous) => ({ ...previous, [id]: { analysis } })))
      .catch((error) => setResults((previous) => ({ ...previous, [id]: { error: error.message } })))
      .finally(() => pending.current.delete(id));
  }

  useEffect(() => {
    readJson("/api/claims").then(({ claims: all }) => {
      const entries = all.filter((claim) => claim.claim_id.startsWith("CLM-SYN-") === examples);
      const requested = new URLSearchParams(location.search).get("claim");
      const initial = entries.find((claim) => claim.claim_id === requested) || entries[0];
      setClaims(entries);
      setSelected(initial);
      if (initial) analyze(initial);
      if (examples) entries.forEach(analyze);
    }).catch((error) => setListError(error.message));
  }, [examples]);

  function select(claim) {
    setSelected(claim);
    if (!results[claim.claim_id]?.analysis) analyze(claim);
  }

  function outcome(claim) {
    const entry = results[claim.claim_id];
    const decision = entry?.analysis?.decision || claim.summary;
    const human = latestHumanDecision(claim.claim_id);
    let status = decision || entry?.error ? "À vérifier" : "En attente";
    if (human) status = human.status === "pending" ? "En attente de complément" : "Validé par un humain";
    else if (decision?.route === "automatic") status = coverageLabels[decision.coverage_decision];
    else if (decision?.route) status = routeLabels[decision.route];
    return { decision, human, status };
  }

  function needsReview(claim) {
    const { decision, human } = outcome(claim);
    if (human) return human.status === "pending";
    return decision?.route === "human_review" || decision?.route === "fraud_review";
  }

  function filter(onlyReview) {
    setReviewOnly(onlyReview);
    if (onlyReview && selected && !needsReview(selected)) {
      const first = claims.find(needsReview);
      if (first) select(first);
    }
  }

  const detail = selected && results[selected.claim_id];
  return <main className="shell">
    <header className="intro">
      <h1>{examples ? "Dossiers de démonstration" : "Mes dossiers"}</h1>
      <p>Consultez les décisions, les justificatifs et les dossiers à examiner.</p>
    </header>
    {listError ? <p role="alert" className="status-error">{listError}</p> :
      !claims ? <p role="status">Chargement des dossiers…</p> :
      !claims.length ? <section className="panel p-7 sm:p-10">
        <h2 className="mb-3 text-xl font-semibold">Votre premier dossier</h2>
        <p className="mb-5 text-[var(--muted)]">Rassemblez votre police, le devis et les photos disponibles.</p>
        <a className="primary" href="/new">Déclarer un sinistre</a>
      </section> :
      <div className="workspace">
        <CaseList claims={claims} selected={selected} onSelect={select} needsReview={needsReview}
          reviewOnly={reviewOnly} onFilter={filter} outcome={outcome} />
        {selected && <ClaimDetail key={selected.claim_id} claim={selected} analysis={detail?.analysis}
          error={detail?.error} onRun={() => analyze(selected)} onReview={() => redraw((count) => count + 1)} />}
      </div>}
  </main>;
}
