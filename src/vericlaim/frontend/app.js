"use strict";

const $ = (id) => document.getElementById(id);
const titles = {
  "CLM-SYN-001": "Collision en stationnement",
  "CLM-SYN-002": "Collision sans devis",
  "CLM-SYN-003": "Déclaration contradictoire",
  "CLM-SYN-004": "Panne mécanique",
};
const coverageLabels = { covered: "Couvert", not_covered: "Non couvert", undetermined: "Couverture indéterminée" };
const routeLabels = { automatic: "Traitement automatique", human_review: "Revue humaine", fraud_review: "Revue fraude" };
const riskLabels = { low: "Faible", medium: "Moyen", high: "Élevé", unknown: "Indéterminé" };
const currency = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 2 });
const shortCurrency = new Intl.NumberFormat("fr-FR", {
  style: "currency", currency: "EUR", minimumFractionDigits: 0, maximumFractionDigits: 2,
});
const dateLabel = new Intl.DateTimeFormat("fr-FR", { dateStyle: "long", timeZone: "UTC" });
const actionDate = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });
const scoreLabel = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });
const analysisById = new Map();
const pendingById = new Map();
const failedIds = new Set();
const storageKey = "vericlaim.review-actions.v1";
const reviewActions = {
  request_estimate: { button: "Demander le devis", done: "Demande de devis enregistrée" },
  confirm_fraud: { button: "Confirmer la revue fraude", done: "Orientation en revue fraude confirmée" },
};
const reviewModes = {
  validate: "Valider la proposition",
  correct: "Corriger la décision",
  pending: "Demander un complément",
};

let claims = [];
let current = null;
let result = null;
let requestNumber = 0;
let reviewOnly = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function readJson(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Le serveur n’a pas pu répondre.");
  return body;
}

function analysisFor(claimId, force = false) {
  if (!force && analysisById.has(claimId)) return Promise.resolve(analysisById.get(claimId));
  if (pendingById.has(claimId)) return pendingById.get(claimId);

  const pending = readJson("/api/analyze/" + encodeURIComponent(claimId), { method: "POST" })
    .then((analysis) => {
      analysisById.set(claimId, analysis);
      failedIds.delete(claimId);
      return analysis;
    })
    .catch((error) => {
      analysisById.delete(claimId);
      failedIds.add(claimId);
      throw error;
    })
    .finally(() => {
      pendingById.delete(claimId);
      updateCases();
    });
  pendingById.set(claimId, pending);
  return pending;
}

function needsReview(claimId) {
  const decision = latestHumanDecision(claimId);
  if (decision) return decision.status === "pending";
  const route = (analysisById.get(claimId)?.decision || claims.find(claim => claim.claim_id === claimId)?.summary)?.route;
  return route === "human_review" || route === "fraud_review";
}

function renderCases() {
  const items = claims.map((claim) => {
    const button = element("button", undefined, "case");
    button.type = "button";
    button.dataset.claimId = claim.claim_id;
    const icon = element("span", undefined, "case-icon");
    const chevron = element("span", "›", "chevron");
    icon.setAttribute("aria-hidden", "true");
    chevron.setAttribute("aria-hidden", "true");
    const label = element("span");
    label.append(element("span", titles[claim.claim_id] || claim.incident.description, "case-name"));
    const footer = element("span", undefined, "case-footer");
    footer.append(element("span", claim.claim_id, "case-id"), element("span", undefined, "case-status"));
    label.append(footer);
    button.append(icon, label, chevron);
    button.addEventListener("click", () => selectClaim(claim));
    const item = element("li");
    item.append(button);
    return item;
  });
  $("case-list").replaceChildren(...items);
  updateCases();
}

function updateCases() {
  let visibleCount = 0;
  for (const button of $("case-list").querySelectorAll("button")) {
    const id = button.dataset.claimId;
    const decision = analysisById.get(id)?.decision || claims.find(claim => claim.claim_id === id)?.summary;
    const humanDecision = latestHumanDecision(id);
    const status = button.querySelector(".case-status");
    status.dataset.route = decision?.route || "";
    status.dataset.coverage = decision?.coverage_decision || "";
    status.dataset.humanStatus = humanDecision?.status || "";
    if (humanDecision) status.textContent = humanDecision.status === "pending" ? "En attente de complément" : "Validé par un humain";
    else if (decision?.route === "automatic") status.textContent = coverageLabels[decision.coverage_decision];
    else if (decision?.route) status.textContent = routeLabels[decision.route];
    else status.textContent = decision || failedIds.has(id) ? "À vérifier" : "En attente";
    button.setAttribute("aria-pressed", String(current?.claim_id === id));
    button.parentElement.hidden = reviewOnly && !needsReview(id);
    if (!button.parentElement.hidden) visibleCount++;
  }
  $("case-count").textContent = visibleCount;
  $("case-empty").hidden = !reviewOnly || visibleCount > 0;
}

function setFilter(onlyReview) {
  reviewOnly = onlyReview;
  $("filter-all").setAttribute("aria-pressed", String(!onlyReview));
  $("filter-review").setAttribute("aria-pressed", String(onlyReview));
  updateCases();
  if (onlyReview && !needsReview(current?.claim_id)) {
    const firstReview = claims.find((claim) => needsReview(claim.claim_id));
    if (firstReview) selectClaim(firstReview);
  }
}

async function selectClaim(claim, force = false) {
  if (claim === current && !force) return;
  const requestId = ++requestNumber;
  current = claim;
  result = null;
  updateCases();
  $("claim-id").textContent = claim.claim_id;
  $("claim-title").textContent = titles[claim.claim_id] || claim.incident.description;
  $("claim-meta").textContent = [dateLabel.format(new Date(claim.incident.date)), claim.policy_id].join(" · ");
  $("view-bar").hidden = true;
  $("run").disabled = true;
  $("result").replaceChildren(element("p", "Analyse du dossier en cours…", "status-message"));
  try {
    const analysis = await analysisFor(claim.claim_id, force);
    if (requestId !== requestNumber) return;
    result = analysis;
    $("evidence-view").textContent = "Preuves (" + (result.evidence.evidences?.length ?? 0) + ")";
    $("view-bar").hidden = false;
    showDecision();
  } catch (error) {
    if (requestId === requestNumber) {
      $("result").replaceChildren(element("p", error.message, "status-message status-error"));
    }
  } finally {
    if (requestId === requestNumber) $("run").disabled = false;
  }
}

function switchView(evidence) {
  $("decision-view").setAttribute("aria-pressed", String(!evidence));
  $("evidence-view").setAttribute("aria-pressed", String(evidence));
  $("result").replaceChildren();
  return $("result");
}

function frenchReason(message) {
  const phrases = [
    ["The active policy covers the collision. The repair estimate is reduced by the deductible.",
      "La police en vigueur couvre la collision. La franchise est déduite du montant du devis."],
    ["Clause C-02 excludes a mechanical failure without an insured collision. The policy provides no breakdown coverage.",
      "La clause C-02 exclut les pannes mécaniques sans collision couverte. La police ne prévoit pas de garantie panne."],
    ["The repair estimate is missing.", "Le devis est manquant."],
    ["The repair estimate is incomplete.", "Le devis est incomplet."],
    ["The repair estimate is unreadable.", "Le devis est illisible."],
    ["The declared incident date is in the future.", "La date déclarée du sinistre est dans le futur."],
    ["No photo shows a visible damage (photos rejected, unsupported or without damage).",
      "Aucune photo exploitable ne montre de dommage visible."],
    ["No photo of the damage was provided.", "Aucune photo du dommage n’a été fournie."],
    ["Clause C-03 requires human review.", "La clause C-03 impose une revue humaine."],
    ["Clause C-01 covers only incidents between the policy effective dates.",
      "La clause C-01 couvre uniquement les sinistres survenus pendant la période de validité de la police."],
  ];
  for (const [english, french] of phrases) message = message.replace(english, french);

  return message
    .replace(/The incident \(([\d-]+)\) occurred (before the policy start|after the policy end) \(([\d-]+) to ([\d-]+)\)\./,
      (_, incident, when, start, end) =>
        `Le sinistre du ${dateLabel.format(new Date(incident))} est survenu ${when.startsWith("before") ? "avant" : "après"} la période de couverture (du ${dateLabel.format(new Date(start))} au ${dateLabel.format(new Date(end))}).`)
    .replace(/The repair estimate \(([\d-]+)\) predates the declared incident \(([\d-]+)\)\./,
      (_, estimate, incident) =>
        `Le devis du ${dateLabel.format(new Date(estimate))} précède le sinistre déclaré le ${dateLabel.format(new Date(incident))}.`)
    .replace(/The declared amount \(([\d,.]+) EUR\) differs from the repair estimate \(([\d,.]+) EUR\)\./,
      (_, declared, estimate) =>
        `Le montant déclaré (${shortCurrency.format(Number(declared.replaceAll(",", "")))}) diffère du devis (${shortCurrency.format(Number(estimate.replaceAll(",", "")))}).`)
    .replace(/A claim photo matches a photo of earlier claim ([\w-]+) \((exact|perceptual|near_duplicate) match\)\./,
      (_, claimId, match) =>
        `Une photo correspond à celle du dossier antérieur ${claimId} (${match === "exact" ? "photo identique" : "forte ressemblance"}).`);
}

function evidenceTitle(evidence) {
  const id = evidence.evidence_id;
  const fields = evidence.attributes || {};
  const money = (title, value) => Number.isFinite(value) ? title + " · " + shortCurrency.format(value) : title;

  const known = {
    "ev-form-incident-date": "Date du sinistre",
    "ev-form-incident-type": "Type de sinistre",
    "ev-form-description": "Description du sinistre",
    "ev-form-policy-id": "Police indiquée",
    "ev-form-attachments": "Pièces jointes",
    "ev-form-declared-amount": money("Montant déclaré", fields.amount_eur),
    "ev-policy-period": "Période de couverture",
    "ev-policy-coverage": "Garanties de la police",
    "ev-policy-deductible": money("Franchise", fields.deductible_eur),
    "ev-estimate-amount": money("Devis", fields.amount_eur),
    "ev-estimate-date": "Date du devis",
    "ev-estimate-reference": "Référence du devis",
    "ev-estimate-zone": "Zone à réparer",
    "ev-estimate-status": fields.status === "missing" ? "Devis manquant" : "État du devis",
  };
  if (known[id]) return known[id];
  if (fields.clause_id) return "Clause " + fields.clause_id;
  if (id.startsWith("ev-image-reuse-")) return "Correspondance avec une autre photo";
  if (id.startsWith("ev-image-")) return "Analyse de l’image";
  return id;
}

function actionHistory(claimId) {
  try {
    const stored = JSON.parse(localStorage.getItem(storageKey) || "[]");
    if (Array.isArray(stored)) return stored.filter((entry) => entry?.claimId === claimId);
  } catch {
    // A browser can block local storage. The form reports a failed save.
  }
  return [];
}

function latestHumanDecision(claimId) {
  return actionHistory(claimId).findLast((entry) => entry.action === "human_decision");
}

function saveAction(entry, once = false) {
  const stored = JSON.parse(localStorage.getItem(storageKey) || "[]");
  const entries = Array.isArray(stored) ? stored : [];
  if (once && entries.some((item) => item?.claimId === entry.claimId && item.action === entry.action)) return;
  entries.push({ ...entry, at: new Date().toISOString() });
  localStorage.setItem(storageKey, JSON.stringify(entries));
}

function showReviewAction(panel, decision, byId) {
  let action;
  if (decision.route === "fraud_review") action = "confirm_fraud";
  if (decision.route === "human_review" &&
      byId.get("ev-estimate-status")?.attributes.status === "missing" &&
      decision.citations.includes("ev-estimate-status")) action = "request_estimate";
  if (!action) return;

  const history = actionHistory(decision.claim_id);
  const saved = history.find((entry) => entry.action === action);
  if (!saved && latestHumanDecision(decision.claim_id)?.status === "final") return;
  const box = element("section", undefined, "review-action");
  box.append(element("h3", "Action du gestionnaire", "section-title"));
  if (saved) {
    box.append(element("p", reviewActions[action].done, "action-done"));
    box.append(element("p", actionDate.format(new Date(saved.at)) + (saved.note ? " · " + saved.note : ""), "explanation"));
  } else {
    const form = element("form");
    const noteLabel = element("label", "Commentaire (facultatif)");
    const note = element("input");
    note.type = "text";
    note.maxLength = 500;
    note.id = "review-note";
    noteLabel.htmlFor = note.id;
    const submit = element("button", reviewActions[action].button, "primary");
    submit.type = "submit";
    const fields = element("div", undefined, "action-fields");
    const message = element("p", "L’action est enregistrée dans ce navigateur, sans envoi de message.", "action-help");
    message.setAttribute("role", "status");
    fields.append(note, submit);
    form.append(noteLabel, fields, message);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      try {
        saveAction({ claimId: decision.claim_id, action, note: note.value.trim() }, true);
        showDecision();
        $("result").querySelector(".review-action").focus();
      } catch {
        message.textContent = "Impossible d’enregistrer l’action dans ce navigateur.";
        message.classList.add("status-error");
      }
    });
    box.append(form);
  }
  box.tabIndex = -1;
  panel.append(box);
}

function formField(label, control) {
  const field = element("label", undefined, "review-field");
  field.append(element("span", label), control);
  return field;
}

function reviewSelect(options, prompt) {
  const select = element("select");
  const placeholder = element("option", prompt);
  placeholder.value = "";
  placeholder.selected = true;
  placeholder.disabled = true;
  select.append(placeholder);
  for (const [value, label] of Object.entries(options)) {
    const option = element("option", label);
    option.value = value;
    select.append(option);
  }
  select.required = true;
  return select;
}

function reviewTextInput(maxLength) {
  const input = element("input");
  input.type = "text";
  input.maxLength = maxLength;
  return input;
}

function coverageSummary(coverage, amount) {
  const label = coverageLabels[coverage] || "Indéterminée";
  return amount == null ? label : label + " · " + currency.format(amount);
}

function showHumanDecision(panel, proposal, missingEstimate) {
  const history = actionHistory(proposal.claim_id).filter((entry) => entry.action === "human_decision");
  const latest = history.at(-1);
  const box = element("section", undefined, "human-decision");
  box.tabIndex = -1;
  box.append(element("h3", "Décision du gestionnaire", "section-title"));
  const comparison = element("div", undefined, "decision-comparison");
  for (const [label, value] of [
    ["Proposition du moteur", coverageSummary(proposal.coverage_decision, proposal.eligible_amount_eur)],
    ["Décision humaine", !latest ? "À valider" : latest.status === "pending"
      ? "En attente de complément" : coverageSummary(latest.coverage_decision, latest.eligible_amount_eur)],
  ]) {
    const card = element("div");
    card.append(element("h4", label), element("p", value));
    comparison.append(card);
  }
  box.append(comparison);
  if (latest) {
    box.append(element("p", latest.reviewer + " · " + actionDate.format(new Date(latest.at)), "human-review-meta"));
    if (latest.note) box.append(element("p", latest.note, "explanation"));
    if (latest.document_ref) box.append(element("p", "Devis vérifié · " + latest.document_ref, "explanation"));
  }

  const editor = element("details", undefined, "human-editor");
  editor.append(element("summary", latest ? "Enregistrer une nouvelle décision" : "Saisir la décision"));
  const form = element("form", undefined, "human-form");
  const mode = reviewSelect(reviewModes, "Choisir une action");
  mode.id = "human-mode";
  const canValidate = proposal.coverage_decision !== "undetermined" && Number.isFinite(proposal.eligible_amount_eur);
  mode.querySelector('[value="validate"]').disabled = !canValidate;
  const reviewer = reviewTextInput(100);
  reviewer.id = "human-reviewer";
  reviewer.required = true;
  const coverage = reviewSelect({ covered: "Couvert", not_covered: "Non couvert" }, "Choisir la couverture");
  coverage.id = "human-coverage";
  const amount = element("input");
  amount.type = "number";
  amount.id = "human-amount";
  amount.min = "0";
  amount.step = "0.01";
  const doc = reviewTextInput(150);
  doc.id = "human-document";
  const note = element("textarea");
  note.rows = 2;
  note.id = "human-note";
  note.maxLength = 500;
  const coverageField = formField("Couverture retenue", coverage);
  const amountField = formField("Montant éligible (€)", amount);
  const docField = formField("Référence du devis vérifié", doc);
  const noteField = formField("", note);
  const noteLabel = noteField.firstElementChild;
  const message = element("p", "", "action-help");
  message.setAttribute("role", "status");
  const submit = element("button", "Enregistrer", "primary");
  submit.type = "submit";

  function updateFields() {
    const correcting = mode.value === "correct";
    const covering = correcting && coverage.value === "covered";
    coverage.required = correcting;
    coverage.disabled = !correcting;
    coverageField.hidden = !correcting;
    amount.required = covering;
    amount.disabled = !covering;
    amountField.hidden = !covering;
    doc.required = covering && missingEstimate;
    doc.disabled = !doc.required;
    docField.hidden = !doc.required;
    note.required = correcting || mode.value === "pending";
    noteLabel.textContent = correcting ? "Motif de la correction" :
      mode.value === "pending" ? "Complément nécessaire" : "Commentaire (facultatif)";
    submit.textContent = mode.value ? reviewModes[mode.value] : "Enregistrer";
    message.textContent = !canValidate && !mode.value
      ? "La proposition est indéterminée. Choisissez une décision motivée ou demandez un complément."
      : "";
    message.classList.remove("status-error");
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const name = reviewer.value.trim();
    const reason = note.value.trim();
    const documentRef = doc.required ? doc.value.trim() : "";
    if (!name || (note.required && !reason) || (doc.required && !documentRef)) {
      message.textContent = "Renseignez le nom du gestionnaire, le motif ou la référence obligatoire.";
      message.classList.add("status-error");
      return;
    }
    const pending = mode.value === "pending";
    const validating = mode.value === "validate";
    const finalCoverage = pending ? null : validating ? proposal.coverage_decision : coverage.value;
    const finalAmount = pending ? null : validating ? proposal.eligible_amount_eur :
      finalCoverage === "covered" ? amount.valueAsNumber : 0;
    try {
      saveAction({
        action: "human_decision",
        claimId: proposal.claim_id,
        mode: mode.value,
        status: pending ? "pending" : "final",
        reviewer: name,
        coverage_decision: finalCoverage,
        eligible_amount_eur: finalAmount,
        document_ref: documentRef || null,
        note: reason,
        proposal: {
          coverage_decision: proposal.coverage_decision,
          eligible_amount_eur: proposal.eligible_amount_eur,
          route: proposal.route,
          citations: proposal.citations,
        },
      });
      updateCases();
      showDecision();
      $("result").querySelector(".human-decision").focus();
    } catch {
      message.textContent = "Impossible d’enregistrer la décision dans ce navigateur.";
      message.classList.add("status-error");
    }
  });
  mode.addEventListener("change", updateFields);
  coverage.addEventListener("change", updateFields);
  updateFields();
  form.append(formField("Action", mode), formField("Nom du gestionnaire", reviewer),
    coverageField, amountField, docField, noteField, message, submit);
  editor.append(form);
  box.append(editor);
  if (history.length > 1) {
    const log = element("details", undefined, "human-history");
    log.append(element("summary", "Historique des décisions (" + history.length + ")"));
    const list = element("ol");
    for (const entry of [...history].reverse()) {
      const label = entry.status === "pending" ? "En attente de complément" :
        coverageSummary(entry.coverage_decision, entry.eligible_amount_eur);
      const details = [actionDate.format(new Date(entry.at)), entry.reviewer, label, entry.note, entry.document_ref];
      list.append(element("li", details.filter(Boolean).join(" · ")));
    }
    log.append(list);
    box.append(log);
  }
  panel.append(box);
}

function showDecision() {
  if (!result) return;
  const panel = switchView(false);
  const decision = result.decision;
  if (!decision.route) {
    panel.append(element("p", "Aucune décision disponible.", "status-message status-error"));
    if (decision.error_message) panel.append(element("p", decision.error_message, "explanation"));
    return;
  }

  const summary = element("section", undefined, "summary");
  summary.dataset.route = decision.route;
  summary.dataset.coverage = decision.coverage_decision;
  const summaryMain = element("div", undefined, "summary-main");
  const icon = element("span", decision.route !== "automatic" ? "!" : decision.coverage_decision === "covered" ? "✓" : "−", "status-icon");
  icon.setAttribute("aria-hidden", "true");
  const labels = element("div");
  labels.append(element("h3", coverageLabels[decision.coverage_decision] || decision.coverage_decision));
  labels.append(element("p", "Proposition du moteur · " + (routeLabels[decision.route] || decision.route), "route"));
  summaryMain.append(icon, labels);
  summary.append(summaryMain);

  const metrics = element("dl", undefined, "metrics");
  const amount = decision.eligible_amount_eur == null ? "—" : currency.format(decision.eligible_amount_eur);
  const risk = riskLabels[decision.fraud_risk] || decision.fraud_risk;
  const score = decision.fraud_risk === "unknown" ? "" : scoreLabel.format(decision.fraud_score) + " / 1";
  for (const [label, value, context] of [
    ["Montant éligible", amount],
    ["Risque de fraude", risk, score],
    ["Clauses appliquées", decision.clause_ids.join(", ") || "—"],
  ]) {
    const cell = element("div");
    const detail = element("dd", value);
    if (context) detail.append(element("span", context, "metric-context"));
    cell.append(element("dt", label), detail);
    metrics.append(cell);
  }

  panel.append(summary, metrics, element("h3", "Justification", "section-title"));
  const reason = decision.route === "fraud_review"
    ? "La clause C-04 impose une revue fraude en raison des contradictions relevées."
    : frenchReason(decision.explanation);
  const explanation = element("p", reason, "explanation");
  if (reason === decision.explanation) explanation.lang = "en";
  panel.append(explanation);
  if (decision.fraud_signals.length) {
    const signals = element("ul", undefined, "signals explanation");
    for (const signal of decision.fraud_signals) {
      const localized = frenchReason(signal);
      const item = element("li", localized);
      if (localized === signal) item.lang = "en";
      signals.append(item);
    }
    panel.append(signals);
  }

  const byId = new Map((result.evidence.evidences || []).map((evidence) => [evidence.evidence_id, evidence]));
  showReviewAction(panel, decision, byId);
  if (decision.citations.length) {
    panel.append(element("h3", "Preuves citées", "section-title citation-heading"));
    const citations = element("div", undefined, "citations");
    const primaryFacts = ["ev-estimate-amount", "ev-policy-deductible"];
    const ordered = [...new Set([...primaryFacts.filter((id) => decision.citations.includes(id)), ...decision.citations])];
    for (const citation of ordered) {
      const evidence = byId.get(citation);
      const button = element("button", evidence ? evidenceTitle(evidence) : citation, "citation");
      button.type = "button";
      button.dataset.evidenceId = citation;
      button.addEventListener("click", () => showEvidence(citation));
      citations.append(button);
    }
    panel.append(citations);
  }
  showHumanDecision(panel, decision, byId.get("ev-estimate-status")?.attributes?.status === "missing");
}

function showEvidence(openId) {
  if (!result) return;
  const panel = switchView(true);
  const files = current.files || [];
  if (files.length) {
    const originals = element("section", undefined, "originals");
    originals.append(element("h3", "Pièces déposées", "section-title"));
    for (const file of files) {
      const link = element("a", file, "citation");
      link.href = "/api/files/" + encodeURIComponent(current.claim_id) + "/" + encodeURIComponent(file);
      link.download = file;
      originals.append(link);
    }
    panel.append(originals);
  }
  const entries = result.evidence.evidences || [];
  const issues = result.evidence.issues || [];
  if (issues.length) {
    panel.append(element("h3", "Signalements du dossier", "section-title"));
    const list = element("ul", undefined, "signals explanation");
    for (const issue of issues) list.append(element("li", issue.message || issue.code));
    panel.append(list);
  }
  if (!entries.length) {
    panel.append(element("p", "Aucune preuve disponible.", "status-message"));
    return;
  }

  const list = element("div", undefined, "evidence-list");
  let target;
  for (const evidence of entries) {
    const entry = element("details");
    entry.append(element("summary", evidenceTitle(evidence)));
    entry.append(element("p", evidence.evidence_id, "evidence-reference"));
    if (evidence.source_ref) entry.append(element("p", "Source · " + evidence.source_ref, "explanation"));
    if (evidence.attributes?.raw) entry.append(element("p", evidence.attributes.raw, "explanation"));
    if (evidence.attributes?.clause_id && evidence.attributes.text) {
      entry.append(element("p", evidence.attributes.text, "explanation"));
    }
    entry.append(element("pre", JSON.stringify(evidence.attributes, null, 2)));
    if (evidence.evidence_id === openId) {
      entry.open = true;
      target = entry;
    }
    list.append(entry);
  }
  panel.append(list);
  if (target) target.querySelector("summary").focus();
}

function exportJson() {
  if (!result) return;
  const actions = actionHistory(current.claim_id);
  const latest = latestHumanDecision(current.claim_id);
  const payload = { ...result };
  if (actions.length) payload.review_actions = actions;
  if (latest) payload.human_decision = latest;
  const json = new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(json);
  const download = element("a");
  download.href = url;
  download.download = current.claim_id + ".json";
  download.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function start() {
  $("filter-all").addEventListener("click", () => setFilter(false));
  $("filter-review").addEventListener("click", () => setFilter(true));
  $("run").addEventListener("click", () => selectClaim(current, true));
  $("decision-view").addEventListener("click", showDecision);
  $("evidence-view").addEventListener("click", () => showEvidence());
  $("export").addEventListener("click", exportJson);
  try {
    ({ claims } = await readJson("/api/claims"));
    const params = new URLSearchParams(location.search);
    const examples = params.get("examples") === "1";
    claims = claims.filter(claim => claim.claim_id.startsWith("CLM-SYN-") === examples);
    if (examples) {
      document.querySelector(".intro h1").textContent = "Dossiers de démonstration";
      document.querySelector(".workspace-nav .back").textContent = "Mes dossiers";
      document.querySelector(".workspace-nav .back").href = "/";
    }
    renderCases();
    if (claims.length) {
      await selectClaim(claims.find(claim => claim.claim_id === params.get("claim")) || claims[0]);
      if (examples) await Promise.allSettled(claims.map((claim) => analysisFor(claim.claim_id)));
      $("filter-review").disabled = false;
    } else {
      $("claim-title").textContent = "Votre premier dossier";
      $("run").hidden = true;
      $("view-bar").hidden = true;
      const link = element("a", "Déclarer un sinistre", "primary");
      link.href = "/new";
      $("result").append(element("p", "Rassemblez votre police, le devis et les photos disponibles.", "empty-inbox"), link);
    }
  } catch (error) {
    $("claim-title").textContent = "Impossible de charger les dossiers";
    $("result").replaceChildren(element("p", error.message, "status-message status-error"));
  }
}

start();
