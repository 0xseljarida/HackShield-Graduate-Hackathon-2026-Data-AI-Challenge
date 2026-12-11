# Script de démonstration — VeriClaim (5 minutes)

Équipe EL_JARIDA_ALIOUALI. Le déroulé suit le format de démonstration de [SUBMISSION.md](../SUBMISSION.md).

Ce script a été répété en entier dans le navigateur, le 10/12/2026. Les 8 étapes passent sans erreur. Les actions à l'écran prennent environ 50 s au total ; le reste du temps sert au commentaire.

## À montrer au jury

Dans *Nouveau dossier* → *Rejouer un dossier existant*, comparer les trois dossiers suivants.

| Dossier | Pièce qui change | Résultat à montrer |
|---|---|---|
| `CLM-SYN-001` | Dossier de référence | 1 550 € couverts et les preuves du devis et de la franchise (C-01 et C-05). |
| `CLM-PRT-02` | Photo retirée | Revue humaine avec la preuve `ev-validation-missing-photo` (C-03). |
| `CLM-PRT-11` | Photo identique à celle de `CLM-SYN-001` | Revue fraude. Dans *Preuves*, ouvrir `ev-image-reuse-prt-11-left-reused` pour montrer le lien avec l’ancien dossier (C-04). |

Le test complémentaire utilise **24 photos VehiDE sélectionnées avant exécution** et des dossiers synthétiques. Sur 96 exécutions, les 24 photos manquantes ont déclenché une revue humaine et les 24 copies recadrées une revue fraude. Parmi ces copies, pHash en a retrouvé 17 et ORB a retrouvé les 7 restantes. Aucun des 24 fichiers de comparaison n’a déclenché de signal de réutilisation. Les 96 décisions ont passé le contrôle de justification par les preuves citées.

Ce test mesure le routage sur des cas contrôlés. Le jeu final de 40 dossiers conserve ses résultats. Les [résultats détaillés](../results/photo-reuse-e2e.json) sont reproductibles avec [l’archive VehiDE](../data/vehide/README.md).

```sh
python scripts/check_photo_reuse.py archive.zip
```

## Avant de commencer (5 minutes avant)

```powershell
.venv\Scripts\vericlaim ui
```

1. Ouvrir http://localhost:8501 et attendre que « Moteurs d'analyse » affiche « opérationnel ».
2. **Échauffement** : dans *Nouveau dossier* → *Rejouer un dossier existant*, analyser une fois `CLM-SYN-001`. La première analyse charge le modèle YOLO (environ 10 s) ; les suivantes prennent moins de 0,2 s.
3. Ouvrir *Revue humaine* et vérifier que `CLM-SYN-003` est dans la file. Une décision déjà enregistrée sort le dossier de la file.
4. Mettre le navigateur en plein écran, avec un zoom de 100 %.

## Déroulé

| Temps | Écran et actions | Mesuré | À dire |
|---|---|---|---|
| 0:00 – 0:25 | **Tableau de bord** | 3 s | « VeriClaim transforme un dossier de sinistre auto en décision traçable. Tout est local : OCR, détecteur YOLO11n entraîné sur VehiDE, arbitre à règles. Aucun appel d'API, coût nul. » |
| 0:25 – 1:05 | **Nouveau dossier** → onglet *Rejouer un dossier existant* → jeu *Dossiers officiels*, dossier `CLM-SYN-001` → *Analyser ce dossier* | 12 s à froid, < 1 s après l'échauffement | Montrer les 10 étapes qui passent en « Terminé » avec leur durée. « Le dossier est validé, puis chaque agent écrit ses faits dans l'EvidenceStore : formulaire, police, devis, photo, clauses. » |
| 1:05 – 1:50 | *Ouvrir la fiche de CLM-SYN-001* → bandeau, puis onglets *Documents & OCR* et *Preuves* | 6 s | « Couvert : 1 850 € moins 300 € de franchise, soit 1 550 €, au titre de C-01 et C-05. Les valeurs surlignées viennent du devis. Les 9 citations existent dans l'EvidenceStore : une citation inventée ferait rejeter la décision. L'arbitre ne lit jamais les pièces brutes. » |
| 1:50 – 2:40 | Changer de dossier : `CLM-SYN-003` → onglet *Fraude* | 4 s | « Trois signaux, chacun avec ses preuves : un devis antérieur au sinistre, un montant déclaré 5 fois plus élevé que le devis, et une photo identique à celle de `CLM-SYN-001`. Revue fraude au titre de C-04. Le score oriente l'examen : ce n'est pas une preuve, et il n'y a jamais de refus automatique pour suspicion. » |
| 2:40 – 3:05 | Bouton **Graphe** | 3 s | « Le graphe montre toute la chaîne : pièces, preuves, signaux, clauses, décision. » Survoler un signal rouge. |
| 3:05 – 3:45 | **Revue humaine** → cliquer `CLM-SYN-003` dans la file → nom du gestionnaire, action **Demander une pièce**, commentaire « Demande du devis original au garage avant décision. » → *Enregistrer* → **Journal d'audit** | 8 s | « La décision finale revient au gestionnaire. Elle est motivée, horodatée et conservée à côté de la proposition du moteur. » |
| 3:45 – 4:20 | **Nouveau dossier** → *Rejouer* → jeu *Robustesse : perturbations*, dossier `CLM-PRT-07` → *Analyser* → *Ouvrir la fiche* | 13 s | « Ici, le devis a été remplacé par un fichier binaire. Le dossier est rejeté explicitement : “Type de fichier non pris en charge”. Il reste visible, sans décision inventée, et part en traitement manuel. » |
| 4:20 – 5:00 | **Évaluation** | 2 s | « Jeu final de 40 dossiers, généré à part et évalué une seule fois : décisions et routes 40/40, citations 236/236, fraude précision et rappel 1,0, revue 45 %, p95 51 ms. Nous montrons aussi nos 6 erreurs : un niveau de risque affiché “moyen” au lieu d'“élevé”, corrigé depuis et vérifié sur les jeux de développement. » |

## Points relevés pendant la répétition

- Le premier passage de YOLO prend environ 10 s : l'échauffement est indispensable.
- Dans la file de revue, choisir `CLM-SYN-003` explicitement. Sans clic, c'est le dossier en tête de file qui est revu.
- Pour une revue fraude, l'action cohérente est **Demander une pièce** ou **Refuser**. « Approuver » voudrait dire régler le sinistre.
- Les messages d'erreur du moteur s'affichent maintenant en français (par exemple « Type de fichier non pris en charge »).

## Variante en ligne de commande (si l'interface ne démarre pas)

```powershell
.venv\Scripts\vericlaim run
type results\run\decisions\CLM-SYN-003.json
```

## Questions de soutenance : réponses courtes

- **Déterministe ou probabiliste ?** Tout est déterministe, sauf la détection de dommages (YOLO11n) et l'OCR. Leurs sorties entrent dans l'EvidenceStore avec une confiance ; la décision reste à règles.
- **Arbitre aveugle ?** Le module décision ne reçoit que l'EvidenceStore validé. Un test supprime les fichiers bruts après l'extraction : la décision reste identique.
- **Citation inventée ?** `decide_claim` vérifie que chaque `evidence_id` cité existe et que les clauses citées correspondent ; sinon, aucune décision n'est émise. Deux tests le vérifient, l'un côté décision, l'autre côté interface.
- **Cas transmis à un humain ?** Pièce manquante ou illisible, aucune photo avec dommage visible, date future, contradiction ou photo réutilisée (revue fraude), dossier invalide.
- **Ce qui n'est pas mesuré ?** Les performances sur de vrais sinistres, la recherche de clauses sur un contrat réel (Recall@k) et la calibration du score de fraude.
