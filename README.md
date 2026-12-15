<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/vericlaim-logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/vericlaim-logo-light.svg">
    <img src="assets/vericlaim-logo-dark.svg" alt="VeriClaim" width="88">
  </picture>
</p>

# VeriClaim

**VeriClaim** trie les dossiers de sinistres automobiles à partir d’éléments vérifiables, de clauses citées et de signaux de risque de fraude expliqués. Lorsque le dossier est suffisamment clair, l’outil rend une décision de garantie dont on peut retracer les motifs. Les dossiers incomplets ou contradictoires sont transmis à un gestionnaire pour examen.

<pre align="center">
┌────────────────────┐                              ┌──────────────────────┐
│ Déclaration        │──┐                     ┌───> │ Décision de garantie │
│ Devis réparation   │──┤      ╭───────────╮  │     └──────────────────────┘
│ Photos dommages    │──┼────> │ <strong>VeriClaim</strong> │ ─┤                            &#32;
│ Police d’assurance │──┤      ╰───────────╯  │     ┌──────────────────────┐
│ Clauses du contrat │──┘                     └───> │    Revue humaine     │
└────────────────────┘                              └──────────────────────┘
</pre>

## Prérequis

- Python 3.11 avec `pip` et `venv`.
- Node.js 22.12 ou plus récent et npm pour compiler l’interface React de dépôt des sinistres.

Les quatre cas de référence s’exécutent localement sur CPU sans clé API.

## Utilisation

Définissez `VERICLAIM_REPO_URL` avec l’URL de clonage du dépôt, puis clonez la branche du projet.

```sh
git clone --branch vericlaim "$VERICLAIM_REPO_URL" vericlaim
cd vericlaim
```

### Sous Linux/macOS

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e .
vericlaim run
```

### Sous Windows (PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\vericlaim.exe run
```

La commande `run` traite les quatre sinistres de référence et enregistre les preuves et décisions dans `results/run/`.

[Démonstration](docs/demo-script.md) · [Rapport PDF](docs/rapport/rapport-vericlaim.pdf)
