# Design de l'interface VeriClaim

Ce document consigne l'audit et la direction de la refonte de l'interface Streamlit. La méthode vient de
**unslop**, de Damir Sokolovsky ([@heydamir](https://x.com/heydamir), <https://github.com/heydamir/unslop>),
publiée sous licence CC BY 4.0. Nous en avons repris la démarche : audit des signes, direction en cinq lignes,
neuf passes dans l'ordre, puis une checklist. Le code de ce dépôt n'en contient aucun fichier.

## Audit de la première version

Chaque ligne donne un signe relevé et l'endroit où il apparaît.

1. Surfaces : la barre latérale est remplie de bleu marine, si bien que le fond se lit comme une couleur.
2. Logo : la marque est une tuile en dégradé bleu, avec une ombre colorée.
3. Typographie :
   - les libellés de section sont en majuscules espacées (« RÉPARTITION DES DÉCISIONS », « À TRAITER EN PRIORITÉ ») ;
   - c'est aussi le cas des colonnes du graphe et des compteurs (« 26 EN ATTENTE »).
4. Typographie : les titres, la bannière et les chiffres sont en graisse 700 à 750.
5. Composants : les cartes de chiffres du tableau de bord contiennent des barres de répartition, une courbe et une pastille de couleur.
6. Composants : deux rangées de quatre cartes identiques forment une grille de modèle.
7. Graphiques :
   - aucun graphique principal ne se détache ;
   - un anneau sert à montrer une part ;
   - un second graphique de même poids se place à côté.
8. Composants : tout est pastille (statut, gravité, clause, légende, moteurs, environnement), donc plus rien ne ressort.
9. Icônes :
   - deux jeux coexistent : Material dans la navigation, des tracés maison dans le contenu ;
   - les icônes prennent la couleur du statut.
10. Surfaces :
    - la bannière de décision a une bordure gauche de 6 px colorée et une ombre ;
    - les notes sont dans des encadrés teintés de bleu.
11. Couleur : l'accent bleu est partout (anneaux, barres, identifiants, notes, boutons), si bien qu'il ne désigne plus rien.
12. Animation :
    - une pulsation en boucle marque l'étape en cours ;
    - les cartes « à traiter » se soulèvent au survol.
13. Nombres : les formats sont mélangés, « 0.99 » à côté de « 1 550 € », « 100/100 » à côté de « 100 ».
14. Textes : les sous-titres et les légendes d'une seule phrase se terminent par un point.
15. Textes : des légendes expliquent l'interface (« Cliquez une ligne… ») là où l'affordance suffit.
16. Mise en page à 1024 px :
    - l'explication de la bannière tombe dans une colonne d'un mot ;
    - le sous-titre passe sur trois lignes ;
    - les identifiants de dossier se coupent lettre par lettre dans la liste prioritaire.
17. Visuels : le fond du graphe est une grille de points, un décor qui ne dit rien.

## Direction

- **Produit.** Un poste de gestion de sinistres auto. Il transforme une déclaration en décision traçable, que le gestionnaire vérifie, corrige et signe.
- **Caractère.** Exact, posé, responsable.
- **Monde.** Le bureau des sinistres : la chemise du dossier, le devis du garage sur papier, le tampon encreur, la cote portée en marge.
- **Moments.** Deux moments :
  - le devis rendu comme une page, la ligne extraite surlignée ;
  - la décision posée comme un tampon sur la fiche du dossier.
  Le graphe des preuves est le troisième, sur sa propre page.
- **Signature.** La cote de preuve en chasse fixe (`ev-estimate-amount`). Partout où un fait est affirmé, sa cote renvoie à la preuve, et un clic l'ouvre.

## Ce que chaque passe a changé

1. **Espacement.**
   - Tout est sur une grille de 4 px.
   - Les rangées de navigation font 36 px, les cartes ont 20 px de marge intérieure, les colonnes 24 px d'écart.
   - Les colonnes passent à la ligne sous 1180 px au lieu d'écraser le contenu.
2. **Couleur.**
   - Les surfaces suivent une rampe graphite claire : fond #FAFAFA, cartes blanches, filets à 8 % du texte.
   - Le texte a trois rôles.
   - Un seul accent, l'encre cobalt #2447C2, réservé à l'action principale, à la sélection et aux cotes de preuve.
   - Les couleurs d'état (vert, ardoise, ambre, rouge, gris) ne portent qu'un sens.
3. **Icônes.**
   - Un seul jeu, Material Symbols, déjà livré avec Streamlit et donc disponible hors ligne.
   - Les icônes font 16 à 18 px et prennent la couleur du texte.
   - Les icônes décoratives sont retirées.
4. **Textes.**
   - Les titres nomment le contexte.
   - Les libellés courts n'ont pas de point final, et il n'y a aucun point d'exclamation.
   - Les comparaisons disent à quoi elles comparent, par exemple « 45 % sur le jeu final ».
5. **Typographie.**
   - La police est celle du système, Segoe UI sous Windows, avec une chasse fixe pour les cotes et les métadonnées.
   - Les graisses sont 400 et 500, 600 rarement.
   - Les libellés sont en casse de phrase.
   - Les chiffres sont tabulaires, dans un seul format : « 1 550 € », « 0,99 », « 245 ms ».
6. **Mise en page.**
   - Le tableau de bord présente quatre chiffres compacts.
   - Dessous, un graphique principal sur deux tiers de la largeur : les décisions par jeu de dossiers.
   - À droite, la liste des dossiers à traiter.
   - Le temps par étape devient une liste classée à barres fines.
7. **Détails.**
   - Rayons imbriqués : contrôles 8 px, cartes 12 px, panneaux 16 px.
   - Statuts et gravités en point de couleur suivi du texte ; compteurs en texte discret.
   - Les lignes de tableau ont des états visibles, et l'anneau de focus est apparent.
8. **Visuels.**
   - La décision devient un tampon encreur, avec cadre double, statut, clause et date, posé sur la fiche.
   - Le devis reste une page.
   - Le graphe perd sa grille de points.
   - Les anneaux de score sont remplacés par des chiffres.
9. **Animation.**
   - Plus de pulsation ni de soulèvement.
   - Les survols changent seulement la couleur, en 150 ms, avec une seule courbe d'accélération.
   - L'étape en cours est marquée par un état fixe.

## Checklist finale

Vérifiée sur les captures à 1440 et 1024 px (`results/ui/screenshots/v2/`) :

- **Fait :**
  - grille de 4 px ;
  - une rampe neutre, trois rôles de texte, un accent ;
  - ni dégradé, ni lueur, ni emoji, ni point d'exclamation ;
  - libellés en casse de phrase, graisses 400 à 600 ;
  - un seul format de montant (les montants du moteur, « 9,800.00 € », sont réécrits en « 9 800 € ») ;
  - rayons imbriqués ;
  - anneau de focus visible ;
  - aucune animation en boucle ;
  - un graphique principal par écran.
- **Restent :**
  - les tableaux Streamlit (`st.dataframe`) affichent les décimales avec un point (0.99), car le composant ne se localise pas ;
  - à 1024 px, la légende du graphique principal passe sur deux lignes ;
  - les libellés du contrat synthétique restent en anglais, ce sont les données.

## Respect de la marque

Pas de logo AXA, ni nom de marque déposée en élément graphique, ni charte d'un assureur réel. L'interface affiche « Prototype · hors production » et « Hackathon AXA HackShield 2026 » comme simple mention de contexte.

---

Méthode : unslop par Damir Sokolovsky ([@heydamir](https://x.com/heydamir)), CC BY 4.0.
