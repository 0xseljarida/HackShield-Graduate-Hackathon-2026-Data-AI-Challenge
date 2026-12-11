import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { readJson } from "./review";

function checkFiles(input, maximum) {
  const files = Array.from(input.files);
  const error = files.length > maximum ? "Nombre de fichiers trop élevé." :
    files.some((file) => !file.size || file.size > 5 * 1024 * 1024) ? "Chaque fichier doit contenir entre 1 octet et 5 Mio." : "";
  input.setCustomValidity(error);
  if (error) input.reportValidity();
  return !error;
}

export function Intake() {
  const form = useRef(null);
  const [step, setStep] = useState(0);
  const [incidentType, setIncidentType] = useState("collision");
  const [busy, setBusy] = useState(false);
  const [startDate, setStartDate] = useState("");
  const [status, setStatus] = useState("");
  const [importStatus, setImportStatus] = useState("");
  const [importText, setImportText] = useState("");
  const [previews, setPreviews] = useState([]);

  useEffect(() => () => previews.forEach(({ url }) => URL.revokeObjectURL(url)), [previews]);

  function move(index, invalid) {
    flushSync(() => setStep(index));
    if (invalid) invalid.reportValidity();
    else form.current.querySelectorAll("section h2")[index].focus();
  }

  function validateBefore(limit) {
    const sections = [...form.current.querySelectorAll(":scope > section")];
    for (let index = 0; index < limit; index++) {
      const invalid = sections[index].querySelector(":invalid");
      if (invalid) {
        move(index, invalid);
        return false;
      }
    }
    return true;
  }

  function navigate(index) {
    if (!busy && (index <= step || validateBefore(index))) move(index);
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (step < 2) {
      navigate(step + 1);
      return;
    }
    if (!validateBefore(3)) return;
    const body = new FormData(form.current);
    setBusy(true);
    setStatus("Enregistrement des pièces…");
    try {
      const { claim } = await readJson("/api/claims", { method: "POST", body, headers: { "X-VeriClaim-Form": "1" } });
      location.assign("/?claim=" + encodeURIComponent(claim.claim_id));
    } catch (error) {
      setStatus(error.message);
      setBusy(false);
    }
  }

  async function importDeclaration(event) {
    const input = event.target;
    setImportText("");
    setImportStatus("");
    if (!checkFiles(input, 1) || !input.files[0]) return;
    setBusy(true);
    setImportStatus("Lecture du formulaire…");
    const body = new FormData();
    body.append("declaration", input.files[0]);
    try {
      const { fields, text } = await readJson("/api/declaration", { method: "POST", body, headers: { "X-VeriClaim-Form": "1" } });
      for (const [name, value] of Object.entries(fields)) {
        const field = form.current.elements.namedItem(name);
        if (field && !field.value) field.value = value;
      }
      setImportText(text);
      setImportStatus(text ? "Vérifiez les champs proposés et complétez les informations manquantes." :
        "Aucun texte lisible. Vous pouvez saisir la déclaration ci-dessous.");
    } catch (error) {
      setImportStatus(error.message);
    } finally {
      setBusy(false);
    }
  }

  function changePhotos(event) {
    const input = event.target;
    setPreviews(checkFiles(input, 4) ? Array.from(input.files, (file) => ({
      url: URL.createObjectURL(file), name: file.name,
    })) : []);
  }

  return <main className="shell intake-layout">

<header className="intake-heading">
<h1>Déclarer un sinistre</h1>
<p>Renseignez votre déclaration, puis ajoutez vos justificatifs.</p>
</header>
<nav className="steps" aria-label="Étapes de la déclaration">
{["Incident", "Police", "Justificatifs"].map((name, index) =>
  <button key={name} type="button" aria-current={step === index ? "step" : undefined}
    className={index < step ? "complete" : ""} onClick={() => navigate(index)} disabled={busy}>
    <span>{index + 1}</span> {name}
  </button>)}
</nav>
<form ref={form} className="intake-form" noValidate onSubmit={submit}>
<section id="incident" hidden={step !== 0}><h2 tabIndex={-1}>Incident</h2>
<details className="import-box"><summary>Importer une déclaration déjà remplie</summary>
<label htmlFor="declaration">Formulaire PDF, texte ou scan JPEG / PNG · 5 Mio maximum</label>
<input type="file" id="declaration" name="declaration" onChange={importDeclaration} disabled={busy} accept=".pdf,.txt,.jpg,.jpeg,.png" />
<p role="status">{importStatus}</p>
<details id="import-details" hidden={!importText}><summary>Texte extrait</summary><pre id="import-text">{importText}</pre></details>
</details>
<div className="input-grid"><label>Nature du sinistre<select name="incident_type" value={incidentType} onChange={event => setIncidentType(event.target.value)}><option value="collision">Collision</option><option value="mechanical_failure">Panne mécanique</option></select></label>
<label>Date du sinistre<input type="date" name="incident_date" required /></label>
<label className="full">Description<textarea name="description" rows="3" maxLength="1600" placeholder="Décrivez les circonstances et les dommages observés." required></textarea></label>
<label>Montant déclaré (€)<input name="amount" type="number" min="0.01" step="0.01" required /></label></div></section>
<section id="police" hidden={step !== 1}><h2 tabIndex={-1}>Police d’assurance</h2><p>Recopiez les conditions de votre police. L’analyse utilise les clauses du contrat automobile de démonstration.</p>
<div className="input-grid"><label>Référence de police<input name="policy_id" maxLength="100" required /></label>
<label>Garantie<select name="coverage"><option value="collision_damage">Dommages par collision</option><option value="third_party_liability">Responsabilité civile seule</option></select></label>
<label>Début de couverture<input type="date" name="start" onChange={event => setStartDate(event.target.value)} required /></label><label>Fin de couverture<input type="date" name="end" min={startDate} required /></label>
<label>Franchise (€)<input name="deductible" type="number" min="0" step="0.01" required /></label></div></section>
<section id="pieces" hidden={step !== 2}><h2 tabIndex={-1}>Pièces justificatives</h2><p>Une collision exige au moins une photo des dommages. Un devis manquant peut entraîner une demande de complément.</p>
<div className="file-field"><label htmlFor="estimate">Devis de réparation</label><small id="estimate-help">PDF, texte ou scan JPEG / PNG · 5 Mio maximum</small><input id="estimate" name="estimate" onChange={event => checkFiles(event.target, 1)} type="file" accept=".pdf,.txt,.jpg,.jpeg,.png" aria-describedby="estimate-help" /></div>
<div className="file-field">
  <label htmlFor="photos">Photos des dommages {incidentType === "collision" && "(obligatoire)"}</label>
  <small id="photo-help">Jusqu’à quatre photos JPEG ou PNG · 5 Mio par photo</small>
  <input id="photos" name="photos" onChange={changePhotos} type="file" multiple required={incidentType === "collision"}
    accept="image/jpeg,image/png" aria-describedby="photo-help" />
  <div className="mt-2 flex flex-wrap gap-2">
    {previews.map(({ url, name }) => <img key={url} src={url} alt={name} className="size-16 rounded object-cover" />)}
  </div>
</div>
</section>
<div className="intake-submit">
  {step > 0 && <button className="back step-back" type="button" onClick={() => navigate(step - 1)} disabled={busy}>Retour</button>}
  <button className="primary" type="submit" disabled={busy}>{step < 2 ? "Continuer →" : "Enregistrer et analyser"}</button>
</div>
<p id="intake-status" role="status">{status}</p>
</form></main>;
}
