# Déposer un sinistre dans VeriClaim

Depuis la racine du dépôt, utilisez Node.js 22 (22.12 ou plus récent) pour installer et compiler l’interface React et Tailwind CSS.

```sh
npm --prefix src/vericlaim/frontend ci
npm --prefix src/vericlaim/frontend run build
```

Activez ensuite l’environnement Python décrit dans le README et exécutez `vericlaim web`. Relancez la compilation après une modification de l’interface. Ouvrez [Mes dossiers](http://127.0.0.1:8000), puis **Déclarer un sinistre**. Le lien **Exemples** donne accès aux quatre dossiers du défi.

1. Saisissez la déclaration ou importez un formulaire PDF, texte ou scanné. Vérifiez les champs reconnus et complétez ceux qui sont vides. Un texte libre ou une mise en page complexe peut nécessiter une saisie manuelle.
2. Recopiez la référence de police, les dates, la garantie et la franchise. L’arbitre applique les clauses du contrat automobile fourni avec le projet.
3. Joignez un devis PDF, texte ou scanné et jusqu’à quatre photos JPEG ou PNG. Chaque fichier peut peser jusqu’à 5 Mio. Une collision exige au moins une photo des dommages.
4. Choisissez **Enregistrer et analyser**. Consultez la décision, puis l’onglet **Preuves** pour retrouver les faits extraits et télécharger les pièces déposées.
5. Dans **Décision du gestionnaire**, validez, corrigez ou demandez un complément. Les actions humaines restent dans le navigateur utilisé.

Les données de dépôt sont enregistrées sur cet ordinateur dans `data/local-claims/`, exclu de Git. La variable `VERICLAIM_INBOX` permet de choisir un autre répertoire. Le serveur écoute sur la boucle locale. La lecture des scans utilise l’OCR local. L’analyse des dommages sur les photos réelles utilise le modèle YOLO installé avec les dépendances standard et décrit dans [le guide du module de preuves](../src/vericlaim/evidence/README.md). Si le détecteur est indisponible, le module enregistre un signalement.

Pour développer l’interface, gardez le serveur Python sur le port 8000 et lancez `npm --prefix src/vericlaim/frontend run dev`. Vite affiche l’adresse locale et transmet les appels API au serveur Python.
