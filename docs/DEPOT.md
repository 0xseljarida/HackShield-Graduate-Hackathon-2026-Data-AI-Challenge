# Déposer un sinistre dans VeriClaim

Depuis la racine du dépôt, activez l’environnement Python décrit dans le README et exécutez `vericlaim web`. Ouvrez [Mes dossiers](http://127.0.0.1:8000), puis **Déclarer un sinistre**. Le lien **Exemples** donne accès aux quatre dossiers du défi.

1. Saisissez la déclaration ou importez un formulaire PDF, texte ou scanné. Vérifiez les champs reconnus et complétez ceux qui sont vides. Un texte libre ou une mise en page complexe peut nécessiter une saisie manuelle.
2. Recopiez la référence de police, les dates, la garantie et la franchise. L’arbitre applique les clauses du contrat automobile fourni avec le projet.
3. Joignez un devis PDF, texte ou scanné et jusqu’à quatre photos JPEG ou PNG. Chaque fichier peut peser jusqu’à 5 Mio. Vous pouvez enregistrer un dossier incomplet.
4. Choisissez **Enregistrer et analyser**. Consultez la décision, puis l’onglet **Preuves** pour retrouver les faits extraits et télécharger les pièces déposées.
5. Dans **Décision du gestionnaire**, validez, corrigez ou demandez un complément. Les actions humaines restent dans le navigateur utilisé.

Les données de dépôt sont enregistrées sur cet ordinateur dans `data/local-claims/`, exclu de Git. La variable `VERICLAIM_INBOX` permet de choisir un autre répertoire. Le serveur écoute sur la boucle locale. La lecture des scans utilise l’OCR local. L’analyse des dommages sur les photos réelles utilise le modèle optionnel décrit dans [le guide du module de preuves](../src/vericlaim/evidence/README.md). Si le détecteur est indisponible, le module enregistre un signalement.
