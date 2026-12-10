# Interface VeriClaim (Streamlit)

Prototype de démonstration pour le Hackathon AXA HackShield 2026. Il n'est pas destiné à la production, n'utilise aucun logo ni élément de marque, et ne traite que des données synthétiques.

## Lancement

```text
python -m pip install -r requirements-ui.txt
vericlaim ui                 # port 8501, ouvre le navigateur
vericlaim ui --port 8600 --no-browser
```

Tout tourne en local : OCR ONNX (RapidOCR), détecteur de dommages YOLO11n, et les règles d'arbitrage du dépôt. Il n'y a ni API externe ni base de données. L'état de l'interface est écrit dans deux dossiers ignorés par git :

- `results/ui/` contient les dossiers traités, le journal d'audit (`audit.jsonl`) et la régression ;
- `data/ui-inbox/` contient les nouveaux dossiers saisis à l'écran et leurs pièces jointes.

Supprimer ces deux dossiers remet l'interface à zéro.

## Écrans

| Écran | Contenu |
| --- | --- |
| Tableau de bord | 10 indicateurs (décisions, taux de revue, latence moyenne et p95, validité des citations), répartition des décisions, derniers dossiers cliquables, traitement d'un jeu complet, état des modèles. |
| Nouveau dossier | Formulaire avec liste de contrôle des pièces, envoi de photos et de devis, puis traitement en direct étape par étape avec la durée de chaque agent. Un onglet permet de traiter un dossier d'un jeu existant. |
| Fiche dossier | Bandeau décision et route avec explication, montants (déclaré, devis, franchise, éligible), jauge de risque, confiance, citations vérifiées, bouton « Re-traiter ». Huit onglets : vue d'ensemble, documents et OCR (ligne exacte du devis surlignée), images (boîtes YOLO, réutilisation de photo), contrat et clauses, fraude, preuves, lettre, historique. |
| Revue humaine | File des dossiers à revoir et formulaire « Approuver / Refuser / Demander une pièce ». Le nom du gestionnaire et un commentaire d'au moins 10 caractères sont obligatoires, et chaque décision est inscrite au journal d'audit. |
| Graphe des preuves | Dossier → pièces → preuves → signaux de risque → clauses → décision. Les contradictions sont reliées en rouge pointillé et les preuves citées sont encadrées en vert. |
| Évaluation | Résultats figés du jeu final (lus depuis `results/final-evaluation.json`, jamais relancés), matrice de confusion, erreurs, et une régression relançable sur les jeux validation, test et perturbations. |
| Journal d'audit | Traitements et revues humaines, filtrables et téléchargeables (JSONL). |

Les jeux proposés à l'écran sont les dossiers officiels, validation, test, perturbations et les nouveaux dossiers. Le jeu final n'est jamais proposé.

## Garanties

- L'interface appelle les mêmes agents que `vericlaim run` (`src/vericlaim/ui/pipeline.py`) : les tests vérifient que le store et la décision sont identiques à ceux du CLI.
- Un agent en échec est signalé dans les étapes sans bloquer les autres. Le dossier part alors en traitement manuel.
- L'arbitre ne reçoit que l'EvidenceStore. Chaque citation de la décision est vérifiée contre le store.
- La lettre est un projet à relire. Une lettre de revue ne refuse jamais et n'accuse jamais.
- Un score de risque n'est jamais une preuve de fraude : la mention est affichée sur chaque écran concerné.

## Tests

```text
python -m pytest tests/ui -q
```

Les tests couvrent le pipeline, les fonctions métier, la lettre, l'audit, le graphe et l'espace de travail. Un test AppTest charge aussi chacune des pages.

## Limites connues

- Les explications sont traduites en français dans l'interface, mais le texte des clauses du contrat synthétique reste en anglais.
- Le premier chargement de YOLO prend plusieurs secondes. Les dossiers suivants sont rapides.
- Le risque affiché vient du moteur : sur certains dossiers en revue fraude il vaut « medium » alors que la route est juste.
- Une photo VehiDE envoyée à l'écran reste locale. Le bandeau de date et le nom sont masqués, mais d'autres plaques peuvent rester visibles sur l'image.
- Il n'y a pas d'authentification. Le nom du gestionnaire est déclaratif.
