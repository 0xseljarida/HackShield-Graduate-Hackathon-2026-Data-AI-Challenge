# Evaluation

## Grille de notation

| Critere | Points |
| --- | ---: |
| Fonctionnement et completude du prototype | 25 |
| Qualite de l'approche multimodale | 20 |
| Pertinence de la fraude et de la decision | 15 |
| Rigueur des mesures et de l'evaluation | 15 |
| Tracabilite et explicabilite | 10 |
| Qualite du code et de la documentation | 10 |
| Presentation et demonstration | 5 |
| **Total** | **100** |

## Mesures attendues

Chaque equipe doit publier les resultats sur un jeu de cas separe du cas de demonstration.

- Extraction : precision, rappel ou exact match sur les champs definis.
- Citations : taux de citations existantes et pertinence des passages retrouves.
- Fraude : precision, rappel, matrice de confusion ou justification de l'absence de labels.
- Decision : taux de decisions correctement justifiees et taux d'escalade humaine.
- Robustesse : comportement sur un fichier manquant, une image degradee et une information contradictoire.
- Operations : latence moyenne, cout estime et taux d'echec par etape.

## Tests adverses recommandes

1. Supprimer une piece du dossier.
2. Rendre une image floue ou pivotee.
3. Ajouter une clause contradictoire dans un avenant.
4. Introduire une instruction non pertinente dans un PDF.
5. Fournir un dossier hors domaine.

## Regle de citation

Une decision qui cite un identifiant absent de l'EvidenceStore est invalide, meme si le texte semble plausible.