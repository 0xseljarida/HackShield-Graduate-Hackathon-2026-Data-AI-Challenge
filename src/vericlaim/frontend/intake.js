"use strict";

const form = document.querySelector("#intake-form");
const statusMessage = document.querySelector("#intake-status");
const preview = document.querySelector("#previews");
const photos = form.elements.photos;
const estimate = form.elements.estimate;
let previewUrls = [];

function validateFiles(input, count) {
  let error = "";
  if (input.files.length > count) error = "Sélectionnez au maximum " + count + " fichiers.";
  if (Array.from(input.files).some(file => !file.size || file.size > 5 * 1024 * 1024)) {
    error = "Chaque fichier doit contenir entre 1 octet et 5 Mio.";
  }
  input.setCustomValidity(error);
  if (error) input.reportValidity();
}

photos.addEventListener("change", () => {
  validateFiles(photos, 4);
  preview.replaceChildren();
  for (const url of previewUrls) URL.revokeObjectURL(url);
  previewUrls = [];
  if (!photos.validity.valid) return;
  for (const file of photos.files) {
    const url = URL.createObjectURL(file);
    previewUrls.push(url);
    const image = document.createElement("img");
    image.src = url;
    image.alt = file.name;
    preview.append(image);
  }
});

estimate.addEventListener("change", () => validateFiles(estimate, 1));
form.elements.start.addEventListener("input", () => {
  form.elements.end.min = form.elements.start.value;
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button[type=submit]");
  if (button.disabled || reading) return;
  button.disabled = true;
  statusMessage.textContent = "Enregistrement des pièces…";
  try {
    const response = await fetch("/api/claims", {
      method: "POST", body: new FormData(form), headers: { "X-VeriClaim-Form": "1" },
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Impossible d’enregistrer le dossier.");
    location.assign("/?claim=" + encodeURIComponent(payload.claim.claim_id));
  } catch (error) {
    statusMessage.textContent = error.message;
    button.disabled = false;
  }
});

const declaration = form.elements.declaration;
let reading = false;
declaration.addEventListener("change", async () => {
  validateFiles(declaration, 1);
  const file = declaration.files[0];
  const hint = document.querySelector("#import-status");
  document.querySelector("#import-details").hidden = true;
  hint.textContent = "";
  if (!file || !declaration.validity.valid) return;
  const data = new FormData();
  data.append("declaration", file);
  hint.textContent = "Lecture du formulaire…";
  reading = true;
  declaration.disabled = true;
  form.querySelector("button[type=submit]").disabled = true;
  try {
    const response = await fetch("/api/declaration", {
      method: "POST", body: data, headers: { "X-VeriClaim-Form": "1" },
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Lecture impossible.");
    for (const [name, value] of Object.entries(result.fields)) {
      const field = form.elements.namedItem(name);
      if (field && !field.value) field.value = value;
    }
    document.querySelector("#import-text").textContent = result.text;
    document.querySelector("#import-details").hidden = !result.text;
    hint.textContent = result.text ? "Vérifiez les champs proposés et complétez les informations manquantes." :
      "Aucun texte lisible. Vous pouvez saisir la déclaration ci-dessous.";
  } catch (error) {
    hint.textContent = error.message;
  } finally {
    reading = false;
    declaration.disabled = false;
    form.querySelector("button[type=submit]").disabled = false;
  }
});
