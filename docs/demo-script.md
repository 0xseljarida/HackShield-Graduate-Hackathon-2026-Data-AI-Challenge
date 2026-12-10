# Script de démonstration — VeriClaim (4 à 5 minutes)

Équipe EL_JARIDA_ALIOUALI. Le déroulé suit le format de démonstration de [SUBMISSION.md](../SUBMISSION.md).

## Avant de commencer

```powershell
.venv\Scripts\vericlaim ui
```

Ouvrir http://localhost:8501 et attendre que « Moteurs d'analyse » affiche « opérationnel » (premier chargement du modèle : 5 à 10 s). Garder un terminal ouvert pour l'étape 6.

## Déroulé

| Temps | Écran | À montrer | À dire |
|---|---|---|---|
| 0:00 – 0:30 | **Tableau de bord** | Indicateurs, décisions par jeu, file « À traiter en priorité » | « VeriClaim transforme un dossier de sinistre auto en décision traçable. Tout est local : OCR, détecteur YOLO11n entraîné sur VehiDE et arbitre à règles. Aucun appel d'API, coût nul. » |
| 0:30 – 1:15 | **Nouveau dossier** → onglet « Rejouer un dossier existant », jeu Officiel, `CLM-SYN-001` → *Analyser ce dossier* | Les agents passent un à un en « Terminé » avec leur durée | « Le dossier est validé, puis chaque agent écrit ses faits dans l'EvidenceStore : formulaire, police, devis, photo, clauses du contrat. » |
| 1:15 – 2:00 | **Fiche dossier** `CLM-SYN-001` : bandeau, puis onglets *Documents & OCR* et *Preuves* | Tampon « Couvert », 1 850 € − 300 € = **1 550 €**, C-01 et C-05 ; devis surligné ; identifiants `ev-…` | « Chaque chiffre renvoie à une preuve. L'arbitre ne lit que l'EvidenceStore, jamais les pièces brutes. Les 9 citations existent : une citation inventée ferait rejeter la décision. » |
| 2:00 – 3:00 | **Fiche dossier** `CLM-SYN-003` : onglet *Fraude*, puis **Graphe des preuves** | Score 100, trois signaux (devis antérieur au sinistre, montant +430 %, photo identique à celle de `CLM-SYN-001`), chacun avec ses preuves ; graphe pièces → preuves → signaux → clauses | « Le dossier part en revue fraude au titre de C-04. Le score oriente l'examen : ce n'est pas une preuve, et il n'y a jamais de refus automatique pour suspicion. » |
| 3:00 – 3:40 | **Revue humaine** | File triée par risque ; décision du gestionnaire : nom, action, commentaire obligatoire → *Enregistrer* ; puis le **Journal d'audit** | « La décision finale revient au gestionnaire. Elle est motivée et tracée, à côté de la proposition du moteur. » |
| 3:40 – 4:15 | **Cas dégradé** : *Nouveau dossier* → rejouer `CLM-PRT-07` (jeu Perturbations, devis remplacé par du binaire) | Dossier « non exploitable automatiquement », motif affiché, transmis à un gestionnaire | « Une pièce invalide est rejetée explicitement. Le dossier reste visible et passe à un humain, sans décision inventée. » |
| 4:15 – 5:00 | **Évaluation** | Jeu final gelé : 40/40 décisions et routes, 236/236 citations, fraude P = R = 1,0, revue 45 %, p95 51 ms ; les 6 écarts de niveau de risque | « Le jeu final a été généré à part et évalué une seule fois. Nous montrons aussi nos erreurs : 6 niveaux de risque affichés “moyen” au lieu d'“élevé”, corrigés depuis et vérifiés sur les jeux de développement. » |

## Variante ligne de commande (si l'interface ne démarre pas)

```powershell
.venv\Scripts\vericlaim run
type results\run\decisions\CLM-SYN-003.json
```

## Questions de soutenance : réponses courtes

- **Déterministe ou probabiliste ?** Tout est déterministe sauf la détection de dommages (YOLO11n) et l'OCR. Leurs sorties entrent dans l'EvidenceStore avec une confiance ; la décision reste à règles.
- **Arbitre aveugle ?** Le module décision ne reçoit que l'EvidenceStore validé. Un test supprime les fichiers bruts après l'extraction, et la décision reste identique.
- **Citation inventée ?** `decide_claim` vérifie que chaque `evidence_id` cité existe et que les clauses citées correspondent ; sinon, aucune décision n'est émise. Deux tests le vérifient, l'un côté décision, l'autre côté interface.
- **Cas transmis à un humain ?** Pièce manquante ou illisible, aucune photo montrant un dommage, date future, contradiction ou photo réutilisée (revue fraude), dossier invalide.
- **Ce qui n'est pas mesuré ?** Les performances sur de vrais sinistres, la recherche de clauses sur un contrat réel (Recall@k) et la calibration du score de fraude.
