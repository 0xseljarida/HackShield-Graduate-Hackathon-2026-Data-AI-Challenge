# VeriClaim — équipe EL_JARIDA_ALIOUALI

VeriClaim reçoit un dossier de sinistre automobile (déclaration, contrat, devis, photos) et produit une décision explicable et traçable : couvert, non couvert ou transmis à un gestionnaire, avec le montant éligible, un score de risque de fraude et la liste des preuves et des clauses citées. Prototype réalisé pour le HackShield Graduate Hackathon 2026 (défi Data & AI).

## Rendu de l'équipe

| Élément | Valeur |
|---|---|
| Équipe | **EL_JARIDA_ALIOUALI** |
| Membre 1 | **[À COMPLÉTER : nom]** · **[À COMPLÉTER : e-mail]** |
| Membre 2 | **[À COMPLÉTER : nom]** · **[À COMPLÉTER : e-mail]** |
| Rapport | [docs/rapport/rapport-vericlaim.pdf](docs/rapport/rapport-vericlaim.pdf) (source : [rapport-vericlaim.md](docs/rapport/rapport-vericlaim.md)) |
| Démonstration | [docs/demo-script.md](docs/demo-script.md) |
| Checklist de rendu | [SUBMISSION.md](SUBMISSION.md) |

Tout tourne en local (OCR ONNX, détecteur YOLO11n, arbitre à règles) : aucune clé d'API n'est nécessaire, et le coût par dossier est nul.

Les commandes `vericlaim …` ci-dessous supposent l'environnement virtuel activé.

## Installation (Python 3.11)

Windows (PowerShell) :

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-ui.txt
.venv\Scripts\python -m pip install --no-deps -e .
.venv\Scripts\Activate.ps1
```

macOS / Linux :

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-ui.txt
.venv/bin/python -m pip install --no-deps -e .
source .venv/bin/activate
```

Sous Linux sans interface graphique, OpenCV demande aussi `libgl1` et `libglib2.0-0` (`sudo apt-get install libgl1 libglib2.0-0`).

Le détecteur de dommages sur photos réelles est optionnel : `requirements-vision.txt` (PyTorch et Ultralytics, voir le fichier). Les poids `models/yolo11n-vehide.pt` sont dans le dépôt. Sans eux, les photos SVG des jeux synthétiques restent analysées, et une photo réelle produit un signalement explicite.

## Lancement

| Commande | Effet |
|---|---|
| `vericlaim run` | Traite les 4 cas officiels : preuves dans `results/run/evidence/`, décisions dans `results/run/decisions/` |
| `vericlaim run CLM-SYN-003` | Traite un seul dossier |
| `vericlaim ui` | Back-office Streamlit (7 pages) sur http://localhost:8501 — [guide](src/vericlaim/ui/README.md) |
| `vericlaim web` | Front end React de dépôt d'un sinistre sur http://127.0.0.1:8000 — [guide](docs/DEPOT.md) (compiler d'abord l'interface avec Node.js 22) |

## Tests

```bash
python -m pytest -q
```

Résultat : **245 tests réussis, 2 ignorés** (les deux tests E2E sur photos réelles demandent le jeu VehiDE en local). L'intégration continue ([.github/workflows/tests.yml](.github/workflows/tests.yml)) lance les mêmes tests sur Ubuntu à chaque push et à chaque pull request, sans GPU ni VehiDE.

Mesures sur les jeux de développement (le jeu final gelé n'est pas relu) :

```bash
python scripts/measure_dev.py      # -> results/dev-metrics.json
```

## Résultats sur les quatre cas synthétiques

| Cas | Attendu | Obtenu | Clauses citées | Montant éligible |
|---|---|---|---|---|
| `CLM-SYN-001` | couvert, automatique, risque faible | couvert, automatique, faible | C-01, C-05 | 1 550 € (1 850 − 300) |
| `CLM-SYN-002` | revue humaine, pièce manquante | indéterminé, revue humaine | C-03 | — |
| `CLM-SYN-003` | revue fraude, contradictions | indéterminé, revue fraude, risque élevé (3 signaux) | C-01, C-04 | — |
| `CLM-SYN-004` | non couvert, exclusion | non couvert, automatique, faible | C-02 | 0 € |

**4/4 correct**, et toutes les citations existent dans l'EvidenceStore. Le détail est dans [results/synthetic-results.json](results/synthetic-results.json), et un exemple de sortie dans [results/example-decision.json](results/example-decision.json).

Sur le jeu de test final gelé (40 dossiers, évalué une seule fois, [results/final-evaluation.json](results/final-evaluation.json)) :

- décision et routage exacts à 100 % ;
- 236/236 citations valides ;
- revue fraude : précision, rappel et F1 de 1,0 ;
- taux de revue : 45 % ;
- latence : 44,6 ms en moyenne, 51,1 ms au p95 ;
- coût : 0 €.

Les limites et les erreurs sont détaillées dans le rapport.

Sur les jeux de développement (75 dossiers : officiel, validation, TEST, perturbations ; [results/dev-metrics.json](results/dev-metrics.json)) :

- 70/70 décisions dont les citations, relues seules, suffisent à retrouver la conclusion ;
- aucun agent en échec ; les 5 rejets à la validation sont les dossiers piégés attendus.

## Structure du code

```text
src/vericlaim/evidence/   Validation du dossier et agents (formulaire, devis + OCR, photos + YOLO, réutilisation, clauses)
src/vericlaim/decision/   Cohérence, signaux de fraude, arbitre à règles, vérification des citations
src/vericlaim/ui/         Back-office Streamlit (7 pages)
src/vericlaim/frontend/   Front end React de dépôt d'un sinistre (vericlaim web)
contracts/                Schéma JSON de l'EvidenceStore
data/test-sets/           Jeux validation, TEST, perturbations et final gelé, avec résultats attendus
scripts/                  Évaluation du jeu final (exécutée une fois) et mesures sur les jeux de développement
results/                  Sorties de référence : décisions, évaluation finale, vision, bancs d'extraction
docs/                     Rapport (PDF + source), script de démo, guide de dépôt
```

## Annexe — kit de départ du hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

### Demarrage rapide

Depuis la racine du dépôt, installez les dépendances dans votre environnement virtuel et lancez le prototype :

```text
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
vericlaim run
```

Cette commande traite les quatre dossiers officiels et écrit les preuves dans `results/run/evidence/` et les décisions dans `results/run/decisions/`. Pour traiter un seul dossier, utilisez `vericlaim run CLM-SYN-001`. L’option `--out` permet de choisir un autre dossier de sortie. Le [schéma du flux](PIPELINE.md) décrit les étapes.

#### Interface utilisateur

Une interface Streamlit en français permet de suivre le même pipeline à l'écran. Elle tourne entièrement en local, sans API externe ni base de données :

```text
python -m pip install -r requirements-ui.txt
vericlaim ui
```

L'interface s'ouvre sur http://localhost:8501. Le [guide de l'interface](src/vericlaim/ui/README.md) décrit les écrans et leurs limites.

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

Pour déposer un nouveau sinistre, lancez `vericlaim web` et suivez le [guide de dépôt](docs/DEPOT.md).

### Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

### Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



### Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

### Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

### Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

### Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.
