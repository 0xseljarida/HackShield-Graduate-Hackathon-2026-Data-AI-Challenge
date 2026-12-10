# VeriClaim — rapport de projet

HackShield Graduate Hackathon 2026, défi Data & AI. Traitement d'un sinistre automobile avec une décision explicable et traçable.

## 1. Équipe

| Élément | Valeur |
|---|---|
| Nom de l'équipe (inscription) | **EL_JARIDA_ALIOUALI** |
| Membre 1 — nom | **[À COMPLÉTER]** |
| Membre 1 — e-mail | **[À COMPLÉTER]** |
| Membre 2 — nom | **[À COMPLÉTER]** |
| Membre 2 — e-mail | **[À COMPLÉTER]** |
| Dépôt | `0xseljarida/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge` |
| Branche d'équipe | `BRANCH_EL_JARIDA_ALIOUALI` (moteur et front end React) |
| Branche de rendu de l'interface | `BRANCH_EL_JARIDA_ALIOUALI-frontend` (moteur + back-office Streamlit) |

## 2. Description du projet

VeriClaim reçoit un dossier de sinistre automobile : une déclaration, un contrat, un devis de réparation (texte, PDF ou scan) et des photos des dommages. Il produit une décision structurée :

- **couvert**, **non couvert** ou **à revoir** par un gestionnaire (revue humaine ou revue fraude) ;
- le montant éligible (devis moins franchise) ;
- un score de risque de fraude avec ses signaux ;
- la liste des preuves et des clauses du contrat qui justifient la décision.

Chaque affirmation de la décision cite un identifiant de preuve (`evidence_id`) qui existe dans l'EvidenceStore du dossier. Une décision qui cite une preuve absente est rejetée. L'arbitre ne lit jamais les pièces brutes, seulement l'EvidenceStore validé.

Le système est entièrement local : aucune API externe, aucun modèle de langage, aucune base de données. Le coût par dossier est donc nul en dehors du matériel.

Niveau visé du sujet : **intermédiaire complet, avec plusieurs éléments du niveau avancé** (plusieurs modalités, arbitre aveugle, portail de revue, tableau de bord d'évaluation).

## 3. Architecture et workflow

```text
Dossier entrant (formulaire, contrat, devis, photos)
   │
   ▼
1. Validation du dossier ─────────────► rejet explicite : invalid_input / low_quality
   (schéma, pièces, types, taille, SHA-256, chemins)      (dossier conservé, transmis à un gestionnaire)
   │
   ▼
2. Agents spécialisés (déterministes)
   ├─ Formulaire et police : date, type, montant déclaré, période, garanties, franchise
   ├─ Devis : texte, PDF (PyMuPDF), scan (OCR RapidOCR ONNX) ; filtre des lignes « instructions »
   ├─ Photos : rendu SVG (resvg) ou photo réelle → YOLO11n entraîné sur VehiDE
   ├─ Réutilisation : SHA-256, pHash, ORB + RANSAC contre les dossiers antérieurs
   └─ Contrat : recherche des clauses (BM25), texte exact de chaque clause
   │
   ▼
3. EvidenceStore (schéma JSON officiel, chaque fait = evidence_id + source + attributs + confiance)
   │
   ▼
4. Module décision (ne lit que l'EvidenceStore)
   ├─ Cohérence et fraude : contradictions date / montant, photo réutilisée → signaux pondérés
   ├─ Arbitre à règles, dans l'ordre : exclusion (C-02) → hors période (C-01)
   │   → contradiction (C-04, revue fraude) → preuves insuffisantes (C-03, revue humaine)
   │   → couverture (C-01 + franchise C-05)
   └─ Vérification : chaque citation existe, les clauses citées correspondent → sinon pas de décision
   │
   ▼
5. Sorties : JSON de décision, projet de courrier, journal d'audit
   Interfaces : CLI `vericlaim run`, back-office Streamlit `vericlaim ui`, front end React `vericlaim web`
```

**Règles d'architecture respectées**

- Le coordinateur est du code. Aucun modèle ne choisit les étapes de contrôle.
- L'arbitre est aveugle aux pièces brutes. Un test exécute la décision avec les fichiers bruts indisponibles.
- Une sortie invalide est rejetée et reste observable : statut `invalid_input`, `low_quality` ou `no_decision`, message d'erreur et `needs_human_review: true`.

**Back-office (branche `-frontend`)** — 7 pages :

| Page | Rôle |
|---|---|
| Tableau de bord | Indicateurs, décisions par jeu, file prioritaire, temps par étape, état des moteurs |
| Nouveau dossier | Déclaration d'un sinistre et suivi de l'analyse agent par agent |
| Fiche dossier | Décision (tampon, montant, risque, confiance, citations), devis surligné, photos annotées, clauses, fraude, preuves, courrier, historique |
| Revue humaine | File triée par risque ; décision du gestionnaire avec commentaire obligatoire |
| Graphe des preuves | Dossier → pièces → preuves → signaux → clauses → décision |
| Évaluation | Résultats du jeu de test final et contrôle de non-régression |
| Journal d'audit | Historique horodaté des analyses, dépôts et décisions |

## 4. Jeux de données

| Données | Source | Taille | Usage |
|---|---|---|---|
| Cas officiels `CLM-SYN-001` à `004` | Kit de départ, `data/synthetic-dataset/` et `data/sample-claim/` | 4 dossiers | Démonstration, tests minimaux |
| Contrat synthétique (clauses C-01 à C-05) | Kit de départ | 1 contrat | Recherche de clauses |
| Jeu de validation | Généré par l'équipe, `data/test-sets/validation/` | 20 dossiers | Mise au point des règles |
| Jeu TEST | Généré par l'équipe, `data/test-sets/test/` | 30 dossiers | Contrôle pendant le développement |
| Perturbations | Généré par l'équipe, `data/test-sets/perturb/` | 21 dossiers | Pièce absente, illisible, piégée, date modifiée… |
| **Jeu final gelé** | Généré par l'équipe, `data/test-sets/final/`, manifeste SHA-256 | 40 dossiers | **Évalué une seule fois, après le gel du code** |
| VehiDE | Kaggle, licence Apache 2.0, téléchargé localement (hors Git) | ≈ 13 945 photos ; split TEST 1 162 photos | Entraînement et test du détecteur de dommages |

Les jeux générés sont synthétiques : aucune donnée personnelle. Les photos VehiDE ne sont pas dans le dépôt, à cause de leur taille et des plaques visibles.

## 5. Modèles, algorithmes et technologies

| Composant | Choix | Pourquoi |
|---|---|---|
| Langage, schémas | Python 3.11, Pydantic 2, jsonschema | Contrats d'échange vérifiés à chaque étape |
| Clauses du contrat | BM25 (`rank-bm25`) | Recherche lexicale reproductible, texte exact cité |
| Devis PDF | PyMuPDF | Lecture du texte en ≈ 2 ms |
| Devis scannés | RapidOCR (ONNX Runtime, local) | OCR hors ligne, sans API |
| Photos des dommages | **YOLO11n** affiné sur VehiDE (Ultralytics, 40 époques, 640 px, 1,03 h sur RTX 5060) | Petit modèle (5,5 Mo), rapide sur CPU comme sur GPU |
| Réutilisation de photos | SHA-256, pHash (64 bits, seuil 10), ORB + RANSAC | Copie exacte, recompressée, redimensionnée ou recadrée |
| Fraude | Signaux pondérés et plafonnés : contradiction 0,5 ; photo identique 1,0 ; photo très proche 0,75 | Score explicable, chaque signal cite ses preuves |
| Décision | Arbitre à règles déterministe, sans LLM | Reproductible, auditable, coût nul |
| Interfaces | Streamlit 1.68 (back-office), React + Vite + Tailwind (front end du coéquipier), CLI | Démonstration et revue humaine |
| Tests, CI | pytest / unittest, Streamlit AppTest, GitHub Actions | 245 tests, lancés à chaque push |

## 6. Modifications du kit de départ

Le kit fournissait le sujet, le schéma de l'EvidenceStore, le contrat synthétique et les 4 cas. Par rapport à `main` : 326 fichiers ajoutés ou modifiés, 62 commits.

- **Module preuves** (`src/vericlaim/evidence/`) : validation du dossier, agents formulaire, devis (texte, PDF, OCR), photos (SVG et YOLO), réutilisation, clauses ; anomalies citables (`ev-validation-*`) ; filtre des injections dans les devis.
- **Module décision** (`src/vericlaim/decision/`) : cohérence, fraude, arbitre, vérification des citations.
- **CLI** `vericlaim run | web | ui`.
- **Jeux de test** validation, TEST, perturbations et final gelé, avec leurs résultats attendus et un script d'évaluation (`scripts/evaluate_final.py`).
- **Modèle de vision** `models/yolo11n-vehide.pt` et ses métriques (`results/vision/`).
- **Interfaces** : front end React (dépôt d'un sinistre) et back-office Streamlit à 7 pages.
- **Après le gel** (branche `-frontend`, signalé ici en toute transparence) :
    - le niveau de risque d'une revue fraude avec une seule contradiction passe de « moyen » à « élevé », comme l'attendent les labels (voir § 9) ;
    - une sortie sans décision porte `needs_human_review: true` ;
    - un test vérifie qu'une décision citant une preuve inventée est rejetée par le module décision ;
    - les messages d'erreur du moteur s'affichent en français dans l'interface ;
    - intégration continue et script de mesure sur les jeux de développement.

## 7. Cas de test et protocole expérimental

1. **Tests automatisés** : 245 tests réussis, 2 ignorés (les tests E2E sur les vraies photos VehiDE demandent le jeu de données local). Ils couvrent les extracteurs, la validation, la réutilisation, les règles d'arbitrage, le rejet des citations invalides, la CLI et chaque page de l'interface. L'intégration continue (`.github/workflows/tests.yml`) les relance sur Ubuntu, sans GPU, à chaque push.
2. **Quatre cas officiels** : exécutés avec `vericlaim run` et comparés à `expected-results.json` (`results/synthetic-results.json`).
3. **Séparation des jeux** : les règles ont été écrites avec les jeux validation, TEST et perturbations. Le **jeu final** (40 dossiers, manifeste SHA-256) a été généré à part, puis **évalué une seule fois** sur le commit gelé `dc1af74`, le 9 décembre 2026 (`results/final-evaluation.json`). Il n'a jamais été relancé.
4. **Perturbations** : devis remplacé par du binaire, fichier vide, mauvaise extension, chemin `../../`, police inconnue, date modifiée, photo réutilisée, devis piégé par une instruction, etc.
5. **Vision** : YOLO11n évalué sur le split TEST de VehiDE (1 162 images jamais vues à l'entraînement).
6. **Extraction** : banc des devis (14 documents, 3 formats) et banc de réutilisation (1 160 photos réelles).

## 8. Résultats

### 8.1 Les quatre cas synthétiques

| Cas | Attendu | Obtenu | Clauses | Montant | Correct |
|---|---|---|---|---|---|
| CLM-SYN-001 | couvert, automatique, risque faible | couvert, automatique, faible (score 0) | C-01, C-05 | 1 550 € (1 850 − 300) | ✔ |
| CLM-SYN-002 | revue humaine (pièce manquante) | indéterminé, revue humaine | C-03 | — | ✔ |
| CLM-SYN-003 | revue fraude, contradictions | indéterminé, revue fraude, risque élevé (score 1,0, 3 signaux) | C-01, C-04 | — | ✔ |
| CLM-SYN-004 | non couvert, exclusion | non couvert, automatique, faible | C-02 | 0 € | ✔ |

**4/4 correct.** Toutes les citations existent dans l'EvidenceStore. Le fichier `results/example-decision.json` reprend la décision de `CLM-SYN-001`.

### 8.2 Jeu de test final gelé (40 dossiers, une seule exécution)

| Métrique | Valeur |
|---|---|
| Décisions émises | 40/40 |
| Exactitude de la décision de couverture | **100 %** (40/40) |
| Exactitude du routage (automatique / revue humaine / revue fraude) | **100 %** (40/40) |
| Dossiers entièrement corrects (tous les champs) | 85 % (34/40) |
| Citations valides (présentes dans l'EvidenceStore) | **236/236** (0 décision sans citation valide) |
| Clauses obligatoires citées | 40/40 |
| Taux de revue (humaine + fraude) | **45 %** (9 + 9 sur 40) |
| Revue fraude — précision / rappel / F1 | **1,0 / 1,0 / 1,0** (9 VP, 0 FP, 0 FN) |
| Latence par dossier — moyenne / p50 / p95 | 44,6 / 45,1 / 51,1 ms |
| Coût d'API externe | 0 € |

Matrice de routage (attendu en ligne, obtenu en colonne) :

| | automatique | revue humaine | revue fraude |
|---|---|---|---|
| automatique | 22 | 0 | 0 |
| revue humaine | 0 | 9 | 0 |
| revue fraude | 0 | 0 | 9 |

### 8.3 Jeux de développement (après les correctifs du § 6)

| Jeu | Dossiers | Décision + route correctes | Taux de revue | Décisions avec citations valides | Latence moyenne / p95 |
|---|---|---|---|---|---|
| Officiel | 4 | 4/4 | 50 % | 4/4 | 109 / 153 ms |
| Validation | 20 | 20/20 | 45 % | 20/20 | 163 / 239 ms |
| TEST | 30 | 30/30 | 47 % | 30/30 | 178 / 265 ms |
| Perturbations | 21 | 21/21 | 71 % | 16/16 (5 dossiers rejetés comme invalides, comme attendu) | 136 / 250 ms |

Niveau de risque de fraude : 75/75 conformes aux labels sur ces jeux après le correctif, contre 63/75 avant.

### 8.4 Échecs par agent et citations qui soutiennent la conclusion

Mesuré par `scripts/measure_dev.py` sur les 75 dossiers des jeux de développement (`results/dev-metrics.json`). Le jeu final gelé n'est pas relu.

| Étape | Terminé | Avec réserve | En échec | Non exécutée |
|---|---|---|---|---|
| Validation du dossier et des pièces | 56 | 14 | 5 | — |
| Formulaire et police | 70 | — | 0 | 5 |
| Devis (texte, PDF, OCR) | 61 | 9 | 0 | 5 |
| Images (SVG, YOLO) | 68 | 2 | 0 | 5 |
| Clauses du contrat | 70 | — | 0 | 5 |
| Réutilisation de pièces | 70 | — | 0 | 5 |
| EvidenceStore (schéma) | 70 | — | 0 | 5 |
| Fraude et cohérence | 53 | 17 | 0 | 5 |
| Décision | 70 | — | 0 | 5 |
| Vérification des citations | 70 | — | 0 | 5 |

- Les 5 échecs de validation sont les dossiers piégés attendus : binaire, extension trompeuse, chemin `../`, police inconnue, et fichier vide (`low_quality`). Les étapes suivantes ne s'exécutent pas pour ces dossiers.
- « Avec réserve » signale un problème lisible et cité, par exemple un devis absent, des champs manquants ou une photo sans dommage. Ce n'est pas une panne.
- Aucun agent n'a planté (taux d'échec technique : 0 %).

**Citations qui soutiennent la conclusion : 70/70 (100 %).** Pour chaque décision, le script recalcule la conclusion à partir des seules preuves citées, sans le code de l'arbitre :

- montant éligible = devis cité − franchise citée ;
- date citée dans la période citée ;
- contradiction recalculable à partir des valeurs citées ;
- motif de revue humaine présent dans une preuve citée ;
- exclusion C-02 justifiée par le type d'incident et les garanties.

Des tests vérifient que ce contrôle rejette une décision dont le montant est faux, dont la franchise n'est pas citée, ou dont les signaux de fraude ne sont pas cités.

### 8.5 Extraction et preuves

| Mesure | Valeur |
|---|---|
| Devis : champs exacts (référence, zone, montant, date) | 44/44 sur 14 documents (texte, PDF, scan, mixte) |
| Devis : latence médiane | PDF texte 1,7 ms ; scan OCR 1,4 s |
| Réutilisation de photos réelles (1 160 photos VehiDE) | 0 fausse correspondance entre photos différentes (672 220 paires) ; copies recompressées et redimensionnées : rappel 100 % ; recadrées à 10 % : 99 % (pHash + ORB) |
| Injection d'instructions dans un devis | Lignes filtrées, montant inchangé (tests dédiés) |

### 8.6 Vision : YOLO11n sur VehiDE (split TEST, 1 162 images)

| Mesure | Valeur |
|---|---|
| Précision / rappel (boîtes) | 0,570 / 0,427 |
| mAP50 / mAP50-95 | **0,447** / 0,279 |
| Meilleures classes (AP50) | vitre brisée 0,797 ; pièce manquante 0,677 |
| Classes difficiles (AP50) | rayure 0,233 ; enfoncement 0,263 ; déchirure 0,257 |
| Référence naïve (« zone rouge ») | précision des boîtes 0,107, rappel 0,014 |

Le détecteur ne sert qu'à établir qu'un dommage est visible : il ne fixe pas le montant, qui vient du devis.

## 9. Exemples : décisions justes, erreurs, faux positifs

**Décisions justes**

- `CLM-SYN-001` : collision couverte, 1 850 € − 300 € = 1 550 €. Citations : formulaire, police, franchise, devis, C-01, C-05. Confiance 0,99.
- `CLM-SYN-003` : revue fraude, sans accusation. Le devis (18/11) est antérieur au sinistre (25/11), le montant déclaré (9 800 €) dépasse le devis (1 850 €) de plus de 20 %, et une photo est identique à celle de `CLM-SYN-001`. Chaque signal cite ses preuves.
- `CLM-PRT-13` (perturbation) : une pièce jointe `../../../secret.txt` est refusée (`invalid_input`). Aucun fichier hors du dossier n'est lu.

**Erreurs mesurées sur le jeu final** : 6 dossiers sur 40 (`CLM-FIN-003`, `010`, `019`, `022`, `026`, `036`).

- Le routage vers la revue fraude était juste, mais le niveau de risque affiché était « moyen » au lieu d'« élevé ».
- **Cause** : une seule contradiction pèse 0,5, et la règle ne donnait « élevé » qu'à un score de 1,0.
- **Même erreur sur les jeux de développement** (12 dossiers) : elle aurait pu être corrigée avant le gel.
- **Correctif après le gel** : une contradiction matérielle suffit pour « élevé ». Le jeu final n'a pas été relancé, donc **les chiffres officiels restent 34/40**. L'effet est mesuré uniquement sur les jeux de développement.

**Faux positifs fraude** : aucun sur le jeu final ni sur les jeux de développement. Ce résultat est à prendre avec prudence :

- les jeux sont synthétiques et générés par l'équipe ;
- un écart de montant supérieur à 20 % peut être légitime, par exemple avec un devis complémentaire ;
- une photo prise deux fois sur la même scène peut ressembler à une réutilisation (le banc VehiDE montre 3 paires de photos voisines retrouvées par ORB).

C'est pourquoi un signal envoie toujours vers un gestionnaire, et jamais vers un refus automatique.

## 10. Performance fraude, précision des décisions et taux de revue

- **Fraude** (jeu final) : précision 1,0, rappel 1,0, F1 1,0 sur 9 dossiers de revue fraude. Seuil de revue : au moins un signal.
- **Décision** : couverture et routage exacts à 100 % sur le jeu final. 85 % des dossiers sont entièrement corrects avant le correctif du niveau de risque.
- **Taux de revue** : 45 % sur le jeu final (22,5 % revue humaine, 22,5 % revue fraude). Ce taux suit la composition du jeu : les cas ambigus y sont nombreux, à dessein. 100 % des cas ambigus sont transmis à un humain.

## 11. Temps de traitement, coût et limites

| Mesure | Valeur |
|---|---|
| Latence, jeu final (photos SVG, devis texte/PDF) | moyenne 44,6 ms, p95 51,1 ms |
| Latence avec photos réelles et OCR (campagne E2E, GPU) | moyenne 0,51 s, p95 1,69 s ; ≈ 117 dossiers/min |
| Étapes les plus lentes | OCR d'un scan (1 à 3 s), recherche de réutilisation (0,2 à 0,6 s) |
| Coût | 0 € par dossier (tout est local) ; matériel : CPU suffisant, GPU optionnel |
| Mémoire | ≈ 1,5 Go (CPU) à 2,2 Go (GPU) |

**Limites**

- Les dossiers de test sont synthétiques et générés par l'équipe. Les chiffres de décision ne valent pas une mesure sur de vrais sinistres.
- Le contrat ne compte que 5 clauses ; la recherche BM25 n'a pas été mesurée (Recall@k) sur un vrai contrat.
- Le détecteur de dommages reste moyen sur les rayures et les enfoncements (AP50 ≈ 0,25).
- La recherche de réutilisation compare chaque photo à tout l'historique, donc son temps grandit avec le volume.
- Le courrier est un modèle de texte ; il doit être relu par un gestionnaire.
- L'interface tourne sur un poste, sans authentification ; ce n'est pas une application de production.

## 12. Difficultés et améliorations possibles

**Difficultés rencontrées**

- Fins de ligne Windows : la conversion CRLF changeait le SHA-256 des pièces et cassait la détection de réutilisation. Corrigé par `.gitattributes`.
- Photos réutilisées puis recadrées : le pHash seul ne les retrouvait qu'à 54 %. L'ajout d'ORB + RANSAC porte ce taux à 99 %.
- Un tampon de date commun à deux photos différentes suffisait à les faire « correspondre ». Corrigé par une contrainte d'échelle et de répartition des points.
- Garder un protocole honnête : le jeu final est gelé et évalué une seule fois, et l'erreur trouvée après le gel est signalée plutôt que masquée.

**Améliorations possibles**

- Score de fraude par familles de signaux, calibré sur des données réelles et étiquetées.
- Mesure Recall@3 / MRR de la recherche de clauses avec un jeu de questions.
- Index de réutilisation (pHash dans un arbre BK) pour un historique de grande taille.
- Détecteur plus grand (YOLO11s/m) ou segmentation des dommages pour estimer la zone touchée.
- Authentification, base de données et file de traitement pour un usage multi-postes.

## Annexe A — Captures de l'interface (données synthétiques)

![Tableau de bord](img/01-tableau-de-bord.png)

![Fiche du dossier CLM-SYN-001 : couvert, montant éligible 1 550 €](img/02-fiche-001.png)

![Onglet Fraude du dossier CLM-SYN-003 : trois signaux, chacun avec ses preuves](img/03-fraude-003.png)

![Revue humaine : file triée par risque et décision du gestionnaire](img/04-revue.png)

![Graphe des preuves du dossier CLM-SYN-003](img/05-graphe-003.png)

![Évaluation : jeu de test final et non-régression](img/06-evaluation.png)

## Annexe B — Reproduire

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-ui.txt
.venv\Scripts\python -m pip install --no-deps -e .
.venv\Scripts\vericlaim run              # 4 cas officiels -> results/run/
.venv\Scripts\python -m pytest -q        # 245 tests
.venv\Scripts\vericlaim ui               # back-office sur http://localhost:8501
```
