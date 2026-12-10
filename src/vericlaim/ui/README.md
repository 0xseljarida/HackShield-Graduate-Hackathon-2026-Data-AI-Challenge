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
| Tableau de bord | 4 chiffres (dossiers, décision automatique, en attente, latence p95), graphique principal des décisions par jeu de dossiers (cliquer la légende filtre), liste « À traiter en priorité » triée par risque, temps moyen par étape en liste classée, état des moteurs locaux, tableau de tous les dossiers filtrable par statut. |
| Nouveau dossier | Formulaire en deux colonnes, contrôles avant envoi recalculés à chaque saisie, puis analyse en direct : chaque agent passe de « En attente » à « En cours » puis « Terminé », avec sa durée. Un onglet rejoue un dossier d'un jeu existant. |
| Fiche dossier | Bandeau de décision (statut, explication, montant éligible, risque, confiance et citations, la décision posée comme un tampon), boutons Relancer, Graphe et Revoir. Huit onglets : vue d'ensemble, documents et OCR (le devis affiché comme une page, valeurs extraites surlignées), images (boîtes YOLO), contrat et clauses, fraude, preuves (recherche et filtres), lettre (mise en page de courrier), historique. Chaque identifiant de preuve est cliquable et ouvre son détail. |
| Revue humaine | File triée par risque, vue partagée : le dossier à gauche, la décision du gestionnaire à droite (Approuver, Refuser, Demander une pièce). Le nom et un commentaire d'au moins 10 caractères sont obligatoires ; la décision s'inscrit au journal d'audit et apparaît aussitôt. |
| Graphe des preuves | Graphe interactif dessiné localement (SVG, sans bibliothèque ni réseau) : colonnes dossier → pièces → preuves → signaux → clauses → décision, zoom à la molette, déplacement, survol qui isole les liens, clic qui ouvre le détail, recherche. Contradictions en rouge pointillé, preuves citées en vert. Export DOT. |
| Évaluation | Résultats figés du jeu final (lus depuis `results/final-evaluation.json`, jamais relancés), matrice de confusion, erreurs, et une régression relançable sur les jeux validation, test et perturbations. |
| Journal d'audit | Compteurs par type d'événement, chronologie ou tableau, filtres, téléchargement JSONL. |

Le style vient de `theme.py` et suit la direction écrite dans [DESIGN.md](DESIGN.md) : surfaces graphite neutres, un seul accent (encre cobalt) pour l'action principale, la sélection et les cotes de preuve, une couleur par statut (vert couvert, ardoise non couvert, ambre revue humaine, rouge revue fraude, gris traitement manuel), les icônes Material livrées avec Streamlit et la police du système. La méthode vient d'unslop (Damir Sokolovsky, CC BY 4.0). Les graphiques utilisent Altair, déjà fourni avec Streamlit : aucune dépendance de plus. Le jeu final n'est jamais proposé à l'écran.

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

Les tests couvrent le pipeline, les fonctions métier, les composants HTML, la lettre, l'audit, les deux graphes et l'espace de travail. Un test AppTest charge aussi chacune des pages.

## Limites connues

- Les explications sont traduites en français dans l'interface, mais le texte des clauses du contrat synthétique reste en anglais.
- Le premier chargement de YOLO prend plusieurs secondes. Les dossiers suivants sont rapides.
- Le risque affiché vient du moteur : sur certains dossiers en revue fraude il vaut « medium » alors que la route est juste.
- Une photo VehiDE envoyée à l'écran reste locale. Le bandeau de date et le nom sont masqués, mais d'autres plaques peuvent rester visibles sur l'image.
- Il n'y a pas d'authentification. Le nom du gestionnaire est déclaratif.
