# Checklist de rendu

## A remettre

- [x] depot lisible avec instructions d'installation ; [README](README.md), section « Rendu de l'équipe »
- [x] prototype executable sur au moins un dossier complet ; `vericlaim run`, `vericlaim ui`, `vericlaim web`
- [x] schema ou contrat de l'EvidenceStore ; [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json), vérifié à chaque dossier
- [x] au moins une decision avec citations verifiables ; [results/example-decision.json](results/example-decision.json), 236/236 citations valides sur le jeu final
- [x] score de fraude et explication des signaux ; `src/vericlaim/decision/fraud.py`, onglet Fraude de la fiche dossier
- [x] cas d'erreur ou de revue humaine ; CLM-SYN-002, 21 perturbations, page Revue humaine
- [x] evaluation avec protocole et chiffres ; [results/final-evaluation.json](results/final-evaluation.json), rapport § 7 et § 8
- [x] limites, cout, latence et risques ; rapport § 11
- [ ] presentation de 5 a 8 minutes ; déroulé prêt dans [docs/demo-script.md](docs/demo-script.md), **à répéter et à présenter par l'équipe**
- [x] aucune donnee personnelle ni secret dans le depot. Données synthétiques uniquement ; photos VehiDE hors Git ; aucune clé d'API

## Format de demonstration

1. Presenter le dossier entrant.
2. Montrer les sorties des specialistes.
3. Montrer l'EvidenceStore et les identifiants de preuves.
4. Afficher la decision, les citations et le score de fraude.
5. Executer un cas degrade et expliquer le comportement attendu.

## Questions de soutenance

- Quelle partie est deterministe et quelle partie est probabiliste ?
- Comment empechez-vous l'arbitre d'utiliser une piece brute ?
- Comment detectez-vous une citation inventee ?
- Quels cas doivent obligatoirement etre transmis a un humain ?
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?
## Rendu de l'équipe EL_JARIDA_ALIOUALI

- Branche : `BRANCH_EL_JARIDA_ALIOUALI-frontend` (moteur + back-office Streamlit), issue de `BRANCH_EL_JARIDA_ALIOUALI`.
- Rapport PDF : [docs/rapport/rapport-vericlaim.pdf](docs/rapport/rapport-vericlaim.pdf).
- Démonstration : [docs/demo-script.md](docs/demo-script.md).
- Résultats des 4 cas synthétiques : [results/synthetic-results.json](results/synthetic-results.json) (4/4).
- **À compléter avant l'envoi** : noms et e-mails des membres dans le rapport et le README.
