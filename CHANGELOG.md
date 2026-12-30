# Journal des versions

## En cours – Audit, débogage et consolidation de l'application (branche `analyse-marches`)
Aucune nouvelle bibliothèque, aucune migration, aucune donnée existante réécrite ni supprimée. Chaque correction
part d'une reproduction : un test qui échoue avant la correction et réussit après (back end) ou un scénario
navigateur qui échoue sur l'interface d'origine (front end). Les décisions de conception ont été prises par le
propriétaire (B30, B39, B41, react-router 6).

### Sécurité et droits d'accès
- Changer son propre mot de passe exige le mot de passe actuel, quel que soit l'écran (B02, S01, A).
- Un module à « Aucun accès » est respecté partout : recherche, tableau de bord, synchronisation hors ligne, rapports
  (403), noms de documents liés à une tâche ou à un livrable de mission (S02, S06, B18, T01).
- Rapports édités : rangés dans les documents du projet comme le prévoit le guide, mais lisibles seulement avec le
  module dont ils reprennent le contenu ; téléchargeables depuis l'écran Rapports sans le module Documents. Le PDF
  d'une facture d'honoraires relève du module Honoraires (B41).
- L'adresse IP du journal d'activité n'est renvoyée qu'aux administrateurs (B30).
- Portail invité : l'invité ne lit plus les commentaires internes ; l'équipe coche « Visible des invités du portail »
  pour lui répondre (B07). Sans droit de téléchargement, plus de fichier source (S05).
- Création de l'espace de démonstration réservée à l'administrateur après l'installation (S03) ; adresse réelle du
  client derrière le proxy et purge des échecs de connexion (S04) ; limite de taille aussi sans Content-Length (S07) ;
  adresses de services de l'administrateur soumises au contrôle des requêtes sortantes (S08) ; pas de rejeu
  anti-doublon pour une session fermée (S09) ; connexion à temps constant pour une adresse inconnue (S10) ; retour
  OAuth sans script en ligne (S11) ; équipe d'un projet limitée aux comptes de l'agence (B15).
- Analyse du règlement d'urbanisme : un document d'un autre projet est refusé (B27) ; restauration d'une sauvegarde :
  empreinte des fichiers et identifiants vérifiés avant toute suppression, fichiers écartés signalés (B29).

### Intégrité des données et des calculs
- NaN, Infinity et montants hors capacité refusés à l'écriture ; une valeur déjà enregistrée ne bloque plus les
  écrans (B01, B28). Taux bornés à 0–100 %, corps mal formés en 422 au lieu de 500 (B08, B09, B14, B32, B31).
- Verrous optimistes : le serveur refuse une modification faite sur une version périmée (B10, B12) et l'interface
  envoie la version lue ; le conflit est affiché, la saisie conservée.
- Numérotation des bordereaux et des réserves sans doublon sous deux requêtes simultanées (B11).
- Devis : comparaison limitée au projet, droit d'écriture vérifié, classement des lignes sous point de sauvegarde
  (B03, B04, B38) ; une comparaison devient périmée quand le lot d'une ligne comparée change (B40).
- Pièce financière : une ligne déclarée « sans lot » par une personne n'empêche plus l'enregistrement ; son montant
  est enregistré à part, hors de tout lot (B39, règle confirmée par le propriétaire).
- Coordination, planning et mission : portail, bordereaux hors projet, transitions, cycle de dépendances, décision
  sur une proposition, phases (B05, B06, B13, B19–B25) ; la météo d'un projet n'écrit plus la fiche lors d'une
  lecture (B26) ; météo simulée stable d'une création à l'autre.
- Rapports, scénarios et annotations d'analyse (B34–B37) ; noms de fichiers assainis et encodés (B33).

### Revue indépendante (cycle 3)
- Fiches client et entreprise, compteurs de la fiche d'opération, liste des chantiers, contrôle des finances et
  commentaires d'un document : les données d'un module fermé ne sont plus renvoyées (R01). Commentaires d'une tâche,
  d'une action, d'un rendez-vous ou d'un bordereau soumis au module de l'élément (R08).
- Archive ZIP dont un fichier est altéré : 422 sans rien enregistrer, au lieu d'une erreur 500 (R02).
- Planning : un cycle de dépendances sans lien avec la tâche décalée ne bloque plus le décalage (R03). Calque
  d'annotations ancien : seuls les éléments nouveaux ou modifiés sont contrôlés (R04). Coordonnées trouvées par la
  météo enregistrées sans changer la version de la fiche projet, donc sans faux conflit (R05). Écran Rapports :
  génération et téléchargement proposés sans le module Documents (R06). Rapport sans type : même règle dans les listes
  et à l'ouverture (R07).
- Commentaires d'une réserve, d'un point de réunion ou d'un projet soumis au module Projets ; fichier chiffré ou
  compression non gérée dans une archive ZIP refusé par une 422 (constats de la phase 2 de la revue, corrigés).

### Performance
- Archives ZIP dépliées fichier par fichier : pic mémoire stable (22–30 Mo) quel que soit le nombre de fichiers (B16).
- Filtres en SQL : fiches client et entreprise de 495–922 ms à 21–32 ms sur 20 000 documents ; la liste filtrée
  par étiquette ou entreprise rend tous les documents, plus seulement ceux des 10 premiers (B17).

### Interface
- Un écran à identifiant ne mélange plus deux projets ; notifications et liens ouvrent le bon projet ; erreurs
  signalées au lieu d'être ignorées (F01–F14).
- L'interface ne propose plus ce que le serveur refuse : blocs et types de rapport d'un module fermé masqués.
- Clavier et lecteur d'écran : lignes ouvrables au clavier, fenêtres et tiroirs qui gèrent le focus, Échap, lien
  « Aller au contenu », erreurs annoncées (U01–U03, U10, U21).
- Petit écran : plus aucun défilement horizontal à 390 px (16 écrans auparavant), projet actif modifiable (U04–U08,
  U22) ; cibles d'au moins 24 px (U09, U16, liens texte) ; contrastes portés à 4,5:1 ; finitions U11–U20.

### Dépendances
- pypdfium2 déclaré et figé, pypdf de test en 7.2.0 (D03, D04).
- Risques acceptés, documentés : react-router-dom reste en 6 (décision du propriétaire ; HashRouter, pas de rendu
  serveur, redirect() non utilisé) ; glob et minimatch, outils de construction uniquement, sans version corrigée
  compatible avec workbox-build 7.4.1 ; Pillow, sans correctif disponible, ImageMath non utilisé.

### Limites connues et questions ouvertes
- Portail invité : la règle « un rapport édité ne se lit qu'avec son module d'origine » (B41) rendait invisibles des
  invités les comptes rendus de réunion, même partagés. Décision du propriétaire (« Rouvrir comptes rendus ») : un
  compte rendu partagé est de nouveau visible de l'invité qui a la fiche du projet (R09) ; il ne nomme que les
  documents non confidentiels du projet de la réunion et compte les autres. Analyses de devis et rapports financiers restent réservés à l'agence, comme
  une synthèse qui reprend les devis ou les finances ; une synthèse sans ces parties relève du module Projets et se
  partage avec la fiche (règle B41, inchangée).
- Budget initial masqué pour les invités (décision du propriétaire « Masquer pour invités », R10) : le rapport de chantier
  et la synthèse l'indiquent, alors que la fiche du portail invité ne l'affiche pas. À l'édition, une version sans ce
  montant est produite pour les seuls invités (fichier, aperçu page par page, nombre de pages, taille, téléchargement) ;
  l'agence garde le rapport complet. La version pour invités suit le document (rapport reclassé dans un autre projet
  compris), la synchronisation poste ↔ serveur (dans les deux sens, empreinte contrôlée), le raccordement d'un poste, la
  sauvegarde et la restauration, et la suppression définitive (effacée avec le document, sauf contenu repris par un autre
  rapport). Ne sont pas montrés aux invités, faute de version sans budget servable : un rapport édité avant cette règle,
  un rapport qui a reçu depuis une nouvelle version (contenu inconnu), un rapport dont la fiche ou le fichier n'est pas
  encore arrivé par synchronisation. Le rééditer le rend partageable. Revue indépendante de R10 : rapport déplacé servi
  complet (majeur), version pour invités absente du serveur pour un rapport édité sur un poste (majeur), suppression
  définitive incomplète, nouvelle version, nombre de pages et test PDF faussement vert : corrigés et testés. Seconde
  revue : un envoi de fichier en échec après l'acceptation d'un lot annulait le lot (faux conflits, fichier jamais
  renvoyé ; défaut antérieur pour les fichiers des documents, étendu aux rapports) — le lot est enregistré d'abord, les
  fichiers passent par une file d'attente durable reprise à chaque cycle, et au tirage les fichiers manquants sont
  redemandés ; un document déjà supprimé définitivement ne protège plus un contenu partagé (le dernier n'était jamais
  effacé) ; empreinte vérifiée en hexadécimal avant tout chemin ; dépôt refusé pour un document supprimé ; la version
  pour invités d'une synthèse ne reprend aucune partie financière.
  Limite : un texte libre (description, incident, compte rendu) peut contenir un montant, que rien ne filtre.
- Bordereaux sans budget (décision du propriétaire, R11) : un rapport de chantier ou une synthèse joint à un bordereau
  part chez un destinataire externe dans sa version sans budget initial (téléchargement par le lien du bordereau ; le
  journal le précise). Un rapport sans version sans budget servable (édité avant la règle, autre version que la
  première) est refusé à la création d'un bordereau externe, avec la marche à suivre (rééditer et joindre la nouvelle
  édition) ; s'il figure dans un bordereau déjà émis, son téléchargement est refusé avec un message au destinataire.
  Les destinataires internes (agence) gardent le rapport complet. Règle commune au portail invité et aux bordereaux
  (services/version_invites.py). Test rouge sur le budget servi au destinataire externe, puis chacun des deux refus vu
  rouge sans sa ligne.
- Coordonnées géocodées (R05) : enregistrées sans changer la version de la fiche (pas de faux conflit), elles
  n'atteignaient pas un poste de bureau déjà synchronisé. Corrigé : à version égale et sans modification locale en
  attente, le poste applique les données du serveur ; une modification locale en attente reste protégée. Une fiche
  restée ouverte n'efface pas les coordonnées (seuls les champs modifiés sont envoyés), désormais vérifié par test.

### Tests
- Suites ajoutées : `integrite`, `ergonomie`, `modules`, `adaptations_serveur` (navigateur) ;
  `test_mission_validation.py`, `test_mission_cycle2.py`, `test_mission_cycle3.py` (back end).
- Avant la mission (a7e000d) : SQLite 428 réussis ; PostgreSQL 427 réussis, 1 ignoré ; navigateur 475/475 (19 suites).
- Revue indépendante, phase 2 (3274446) : build sans erreur ; navigateur 583/583 (22 suites) ; SQLite 533 réussis ;
  PostgreSQL 532 réussis, 1 ignoré.
- Run du code de 6c8a69f : build sans erreur ; SQLite 535 réussis ; PostgreSQL 534 réussis, 1 ignoré ; navigateur
  581/583 (`tracabilite` 23/25, une observation sur 20). Cause établie depuis : le cadre de la ligne citée était dessiné
  avant le chargement de l'image de la page (sonde : 20 fois sur 20) ; corrigée dans l'aperçu (cdc9dc0).
- Campagne finale (3282e84), dans l'ordre du script `tests/non_regression.sh` : build sans erreur ; serveur SQLite 538
  réussis ; serveur PostgreSQL 537 réussis, 1 ignoré ; synchronisation SQLite 1/1 et PostgreSQL 1/1 (cette suite ne
  figurait pas dans les runs précédents de la mission) ; navigateur 587/587 (22 suites, `tracabilite` 29/29).
- Campagne après le masquage du budget pour les invités et ses deux revues (7b8f31c), même ordre : build sans erreur ;
  serveur SQLite 541 réussis ; serveur PostgreSQL 540 réussis, 1 ignoré ; synchronisation SQLite 1/1 et PostgreSQL 1/1
  (test étendu : rapport édité sur le poste avant raccordement, rapport édité sur le serveur) ; navigateur 587/587.
- Campagne après les bordereaux sans budget (5e7beb2, puis a4ec080) : build sans erreur ; serveur SQLite 545 réussis ;
  navigateur 587/587 ; synchronisation SQLite 1/1. Le service PostgreSQL s'est arrêté en cours de campagne (redémarrage
  de la machine) : relancé, PostgreSQL 543 réussis, 1 ignoré, 1 échec du test de suppression définitive R10, qui
  supposait trois éditions identiques à l'octet près alors que le classeur garde son heure de création à la seconde
  (vérifié) ; test corrigé (a4ec080, empreinte partagée imposée), puis PostgreSQL 544 réussis, 1 ignoré,
  synchronisation PostgreSQL 1/1, test_mission_cycle3 27/27 en SQLite.
- Contrôle TDD des corrections des revues de R10 : six comportements écrits avant leur test (tirage qui redemande un
  fichier manquant, synthèse pour invités sans partie financière, document marqué reclassé hors de la liste invité,
  taille servie, dépôt refusé pour un document supprimé, recopie au raccordement) ont reçu un test, vu échouer sur le
  code d'avant la correction (ou sans la ligne en cause) puis réussir. Le contrôle hexadécimal de l'empreinte n'a pas de
  test qui puisse échouer : le stockage refuse déjà tout chemin hors de son dossier (défense en profondeur). Suites :
  SQLite 544 réussis, PostgreSQL 543 réussis et 1 ignoré, synchronisation 1/1 sur chaque base.
- Dépendance d'ordre connue (antérieure) : `test_marches_niveaux.py::test_rapports_remplis_par_la_phase_7` échoue lancé
  seul ; il lit le scénario créé par la recette du même fichier et passe dans son fichier comme dans la campagne.

## En cours – Analyse des marchés, phase 7 : scénarios, raisonnement à trois niveaux, base de connaissances (branche `analyse-marches`)
Aucune nouvelle bibliothèque. Une migration (0021, table `market_scenarios`, réversible, vérifiée sur SQLite et
PostgreSQL). Les comparatifs, offres et décisions existants ne changent pas : les trois niveaux et les scénarios se
calculent à partir d'eux, sans les modifier.

### Corrections après revue et critique de l'interface (phase 7)
- Scénarios : une prestation ajoutée à un montant saisi remplace la valorisation du recalage au lieu de s'y ajouter ;
  une offre sans recalage reprend son prix annoncé, avec une alerte, au lieu d'un coût estimé de 0 € ; un taux, une
  quantité, un montant ou un délai non numériques, et une référence invalide (type, longueur, scénario inconnu, d'une
  autre agence ou supprimé), donnent une erreur 422 lisible. Le nom d'un scénario de comparaison n'est lu que pour un
  scénario de la même agence et du même projet.
- Base de connaissances : le dossier de l'agence est lu après le dossier livré, quel que soit l'ordre des chemins ; une
  entrée sans identifiant est écartée et la base le signale ; un risque retiré par l'agence est omis, sans erreur.
- Prestations implicites : une négation ne vaut que pour la proposition qui porte le mot (« joints compris, hors lot
  électricité » n'exclut pas les joints) ; une réserve écrite qui nomme la prestation la classe « à confirmer », plus
  « exclue ».
- Appariement par nature d'ouvrage : l'unité et le libellé sont vérifiés pour la ligne de chaque offre ; seules les
  offres qui passent sont rattachées.
- Interface : l'onglet et le lot sont lus dans l'adresse à chaque affichage, et le lot d'un autre projet est retiré au
  changement de projet. Un fait qui constate une absence porte la pastille « Absent de la pièce ». Le coût potentiel
  s'écrit « ≥ » quand des prestations restent non chiffrées, et la carte de chaque scénario dit combien de prestations
  sont non chiffrées et de risques à lever ; l'écart au budget n'est plus coloré en vert.
- Finition des écrans : chaque carte de scénario met en avant le coût estimé, puis prix annoncé, coût potentiel et
  écart au budget en liste alignée, et finit par les points ouverts ; la valeur arrondie est précédée de « ≈ ». Dans
  l'onglet Scénarios, le sélecteur de lot laisse place à « Portée : tout le projet ». Les identifiants internes
  (N3-054…) ne sont plus affichés : un lien dit « Ouvrir dans l'analyse technique ». Une opération s'écrit « simuler
  avec » et non « retenir ». « Comparer à » propose par défaut un autre scénario que le point de départ. La ligne de
  contexte ne répète plus le titre du comparatif.
- Ligne citée par l'analyse : la fiche du devis s'ouvre en lecture, sous un bandeau qui rappelle la ligne (désignation,
  quantité × prix unitaire = montant HT, page), avec « Revenir à l'analyse » et « Modifier le devis ». La zone de la
  ligne est entourée sur la page du document (surlignée 2 s), à partir de la position enregistrée à l'extraction.
- Vue 2 en tableau : pour chaque poste, un critère technique par ligne (épaisseurs, performances thermiques,
  acoustique, pose et fixation, compatibilités) et une entreprise par colonne ; un constat commun à toutes les offres
  s'écrit sous le critère. Chaque case ouvre son élément et ses sources. Les éléments hors tableau restent listés.
- Accessibilité : le bouton des notifications s'appelle « Notifications, 1 non lue » au lieu de « Notifications (1) ».
  Cause confirmée dans axe-core installé : la règle label-content-name-mismatch retire les parenthèses du nom
  accessible avant d'y chercher le texte visible de la pastille ; le « 1 » n'y figurait donc plus. Les trois échecs
  de la suite lot3, présents depuis la base 1.12.0, sont levés (28/28). Au-delà de 99, le nom dit « plus de 99 »,
  comme la pastille.
- Suites navigateur après le correctif des notifications : 474/474.
- Corbeilles : un bouton de suppression réduit à son icône prend la taille des boutons-icônes de l'application
  (32 px, comme la cloche), dans le style commun `.btn-delete` : 11 boutons sur 9 écrans, de 21 à 27 px auparavant.
  Les boutons de suppression avec texte ne changent pas.
- Motif d'un lot de scénario : « lecture « Moins-disant » » prend des espaces insécables dans ses guillemets, le
  guillemet fermant ne part plus seul à la ligne dans la colonne « Entreprise ».
- Non-régression : SQLite 427 réussis ; PostgreSQL 426 réussis, 1 ignoré ; navigateur 464/467 (seuls les 3 contrôles
  de `lot3`, déjà en échec sur la base 1.12.0) ; `niveaux` 22/22 avec les deux contrôles ajoutés.

### Base de connaissances second œuvre (`ai/connaissances/second_oeuvre.json`, `ai/analysis/connaissances.py`)
- Prestations implicites par ouvrage, avec la question à poser et ce qui vaut preuve ; chaque offre est classée
  « incluse », « exclue », « non identifiée », « à confirmer » ou « sans objet », d'après ses seules lignes.
- Matrice des interfaces et des responsabilités entre lots (par exemple doublage et menuiseries : calfeutrement,
  retours en tableaux, continuité du pare-vapeur), lue dans les offres des deux lots : « chiffré des deux côtés »,
  « exclu d'un côté », « non mentionné »… Aucune attribution automatique.
- Registre des risques : catégorie, gravité, prévention ; la probabilité est « constatée » ou « possible » selon le
  fait qui la fonde. Dépendances de planning entre lots, sans durée supposée.
- La base ne cite aucune norme, aucun DTU et ne reproduit aucun contenu normatif ; un test le contrôle.

### Raisonnement à trois niveaux (`ai/analysis/niveaux.py`, onglet « Trois niveaux » de Devis et marchés)
- Vue 1, analyse documentaire : ce que chaque offre écrit, ligne par ligne. Vue 2, analyse technique : épaisseurs,
  performances (R écrit, ou R = e / λ calculé et dit comme tel), acoustique, pose, confrontation au CCTP, prestations
  implicites, interfaces. Vue 3, analyse stratégique : économie et comparabilité, prix annoncé, coût estimé et coût
  potentiel, compléments, risques, planning, recommandation. Vue 4 : synthèse croisée.
- Chaque élément porte son type (fait vérifié dans une pièce, calcul avec sa formule, interprétation, hypothèse,
  estimation, recommandation, point à valider par une personne), ses sources et sa confiance. Une phrase de la
  synthèse montre ses fondements ; un fondement ouvre son niveau ; une source mène à la ligne exacte de l'offre,
  mise en évidence dans la fiche du devis (`#/devis/<id>?ligne=<id>`). L'onglet, le lot, la vue et l'élément sont
  gardés dans l'adresse : le retour arrière retrouve le même contexte.
- Les calculs (écarts, R, coûts) sont faits par des fonctions déterministes ; aucun prix de marché, aucune
  caractéristique produit ni aucune prescription n'est supposée.

### Scénarios (`ai/analysis/scenarios.py`, onglet « Scénarios »)
- Trois scénarios livrés d'office : économique (moins-disant de chaque lot, présenté comme tel), équilibré (meilleur
  équilibre), qualitatif et technique.
- Scénarios personnalisés, enregistrés par projet : changer d'entreprise, regrouper des lots chez une entreprise,
  retirer une option ou ajouter un oubli, modifier une quantité, simuler une hausse (ou baisse) des prix, noter un
  délai. Aperçu calculé sans enregistrement ; incidence par lot, écart au budget, incidence sur les interfaces,
  risques supplémentaires ; comparaison de deux scénarios lot par lot. Aucun scénario ne retient une entreprise.

### Rapports de la phase 6 complétés
- Rapport général : matrice des interfaces (partie 11), registre des risques techniques (12) et économiques (13),
  scénarios simulés avec prix annoncé, coût estimé et coût potentiel (16). Rapport technique d'un lot : interfaces,
  risques, dépendances de planning, synthèse croisée. Rapport d'un lot : registre des risques. Les mentions « prévu en
  phase 7 » disparaissent.

### Corrections justifiées dans l'existant
- `technique.famille_ouvrage` : « Doublage … calfeutrement des menuiseries » était classé « menuiserie » ; c'est
  désormais le premier ouvrage nommé qui l'emporte. Les tests des phases 3 à 7 passent.
- `decision.apparier_par_nature` : une ligne supplémentaire chiffrée par plusieurs offres est rattachée au poste de
  référence, ce qui évite un double comptage au recalage.
- Zone de dépôt des devis (introduite en phase 1) : le bouton « Prendre une photo » était imbriqué dans une zone
  `role="button"` (violation axe « nested-interactive » relevée par la suite `ergonomie` sur `/devis`). La surface
  cliquable est désormais un vrai bouton, à côté de « Prendre une photo » ; même aspect, activation au clavier native.

### Recette « isolation à 65 / 78 / 85 €/m² » (`database/seeds/cas_isolation_65_78_85.py`, données fictives)
- Pièces importées par l'API (PDF et Excel), comparatifs des lots 05 et 06, puis trois niveaux : la synthèse dit
  qu'Isolation Alpha SARL présente le prix initial le plus faible, que son offre ne précise pas suffisamment les
  caractéristiques de l'isolant et certaines interfaces, que les offres ne sont pas techniquement équivalentes en
  l'état, que l'économie est à confirmer, et recommande une fiche technique et une confirmation écrite du périmètre
  de fourniture et de pose. 87 éléments, 71 sources de ligne retrouvées dans les devis importés.
- Scénarios : économique 27 050 € HT (2 950 € sous le budget de 30 000 €), équilibré 30 300 €, qualitatif 31 020 €.
- `tests/backend/test_marches_niveaux.py` (6 tests), `tests/e2e/niveaux.cjs` (20 vérifications dans le navigateur),
  `tests/reports/recette_trois_niveaux.json`.

### Non-régression
- Serveur : SQLite 420 réussis (414 avant la phase + 6) ; PostgreSQL 419 réussis, 1 ignoré comme avant
  (`tests/reports/pytest_sqlite.xml`, `pytest_postgres.xml`). Migration 0021 aller-retour sur les deux bases.
- Navigateur, toutes suites (`tests/reports/e2e_suites.json`) : 17 suites vertes, dont `niveaux.cjs` 20/20 et
  `ergonomie.cjs` 14/14 après correction de la zone de dépôt. Deux suites échouent à l'identique sur le commit de base
  1.12.0 (a5699f9), donc sans lien avec cette branche : `lot3.cjs` 25/28 (axe « label-content-name-mismatch » sur le
  bouton « Notifications (1) », présent quand une notification existe) et `connexion.cjs` 10/11 (reconnexion avec
  « Rester connecté » après déconnexion). Non corrigées ici.
- Vérification visuelle des écrans faite par moi-même sur les captures, sans relecture par un agent indépendant.

## En cours – Analyse des marchés, phase 6 : rapports PDF, Excel et Word (branche `analyse-marches`)
Aucune nouvelle bibliothèque (ReportLab, openpyxl, python-docx, Pillow et pypdfium2 étaient déjà présents). Aucune
migration. Les rapports existants (devis, urbanisme, chantier, compte rendu, financier, synthèse) ne changent pas.

### Cinq rapports nouveaux (`ai/analysis/rapports.py`, fonctions pures ; `services/rapport_analyse.py`)
- **Rapport général d'analyse des offres**, en 17 parties, dans l'ordre du cahier des charges : présentation du
  projet, entreprises consultées, documents analysés, méthodologie, synthèse financière, analyse par lot, comparaison
  des entreprises, prix unitaires, prestations manquantes, incohérences, interfaces, risques techniques et économiques,
  questions, recommandations, scénarios, conclusion.
- **Rapport d'un lot**, en 11 rubriques : description, entreprises, montants comparés, poste par poste, comparaison des
  prestations, écarts de prix, prestations non chiffrées, réserves, risques, observations, recommandation argumentée.
- **Rapport technique d'un lot**, en 18 parties : de la présentation de l'ouvrage à la conclusion technique, avec la
  confrontation au CCTP (prescrit, proposé, écart calculé et sa formule) et la vérification des quantités.
- **Synthèse pour le maître d'ouvrage**, sur le modèle de la page « Analyse des offres » : vue d'ensemble, du
  moins-disant au budget probable, lot par lot, par entreprise, décisions et prochaines étapes, questions.
- **Courriers de questions** : un par entreprise, regroupant ses questions sur tous ses lots, chacune avec la référence
  de son observation et la page de l'offre. En Word, à la charte. Une entreprise peut être choisie seule.
- Formats : PDF, Excel (un onglet par tableau, dont « Observations », « Budgets », « Scénarios », « Prix
  unitaires », « Questions ») et Word ; CSV pour les tableaux.

### Chaque remarque renvoie à sa source
- Chaque constat cité porte son numéro (`A41-OBS-…`), son statut (« Proposée, à valider » tant qu'une personne ne l'a
  pas validé) et sa source : document, version, page, ligne ; « page non lue » ou « position non disponible » quand on
  ne les connaît pas.
- Un registre des observations termine chaque rapport.
- Les numéros sont cliquables, en PDF comme en Excel : le lien ouvre l'application sur l'observation, dans son projet
  (`#/devis?obs=…&projet=…`). La page « Devis et marchés » active ce projet si aucun ne l'est.

### Rien n'est inventé
- Les montants viennent des phases précédentes : recalcul des devis, recalage au même périmètre, budgets plancher et
  probable. Les seules opérations des rapports sont des sommes, médianes et écarts, faites en décimal.
- Une partie sans données le dit, avec la raison. Exemples : un lot sans comparatif ; la matrice des interfaces, le
  registre des risques et les dépendances de planning, prévus en phase 7.
- Les scénarios sont calculés sur les montants établis (plancher, même périmètre, meilleur équilibre, décisions
  validées), avec leur composition par lot. Les scénarios personnalisés viendront en phase 7.
- Aucune norme ni DTU n'est citée. La méthodologie décrit les règles de l'application et leurs limites.
- Le moins-disant n'est jamais présenté comme le mieux-disant. L'analyse ne retient aucune entreprise : les décisions
  proposées sont des aides, validées par une personne.

### Annexes et graphique (`services/exports.py`)
- Nouveau bloc « image » dans les exports communs (PDF, Word, Excel), et liens sur les références d'observation. Les
  autres blocs ne changent pas.
- Annexes : un extrait de la page citée, rendu à partir de la version citée, avec le surlignage, le cadre (en
  pointillés s'il est proposé), la flèche et le numéro de l'observation. Le numéro est écrit dans une marge, relié à son
  cadre, pour ne masquer aucun texte. Les observations d'une même ligne partagent un extrait.
  - Les annotations sont dessinées sur une copie de l'image. Le test vérifie que l'empreinte des documents originaux
    ne change pas.
- Graphique en barres par lot : le plancher en plein, la part à ajouter pour le budget probable en hachuré, et un
  repère quand le budget probable est inférieur au plancher (l'offre chiffre plus que les quantités de référence).

### API et interface
- `POST /api/reports` accepte les types `analyse_generale`, `analyse_lot`, `technique_lot` (avec `lot_id`),
  `synthese_moa` et `courriers` (avec `entreprise`, facultatif). La réponse liste les références d'observation citées.
- Page Rapports : les cinq rapports. Un rapport de lot attend le projet puis le lot (bouton inactif, consigne visible) ;
  les courriers proposent les entreprises du projet, toutes par défaut.

### Recette et tests
- `tests/backend/test_marches_rapports.py` (7 tests).
- Recette sur le jeu fictif (`tests/reports/recette_rapports.json`) : rapport général de 48 pages, 38 numéros cités,
  38 liens. 27 numéros retrouvent leur ligne dans le document : le texte lu à la position enregistrée est celui de la
  ligne citée. Pour 6 d'entre eux, le document est scanné et le contrôle porte sur la ligne lue par OCR à cette
  position. Les 11 autres n'ont pas de position connue (totaux d'un document, tableurs), et le rapport le dit.
- Registre Excel conforme à la base : statut, document, version, page, ligne, lien.
- `tests/e2e/rapports.cjs` (14 vérifications) : génération et téléchargement depuis la page Rapports. Un numéro du PDF
  ouvre l'application sur son observation, même sans projet actif. Courriers un par entreprise, ou pour une seule.

## En cours – Analyse des marchés, phase 5 : annotation visuelle et traçabilité bidirectionnelle (branche `analyse-marches`)
Aucune nouvelle bibliothèque. Une migration (0020) complète les annotations existantes et les observations. Le
fichier original n'est jamais modifié : les annotations sont rangées à part, et le test vérifie que l'empreinte
(sha256) du fichier ne change pas.

### Annotations liées aux observations (migration 0020)
- `document_annotations` reçoit : les observations liées (une ou plusieurs), un type métier, une flèche, un statut
  et une origine.
  - Le statut vaut « validée », « proposée » ou « rejetée ».
  - L'origine vaut « utilisateur » ou « règle ».
  - Les annotations déjà présentes restent valides : leur statut par défaut est « validée », leur origine
    « utilisateur ».
- `analysis_observations` reçoit une empreinte (`fingerprint`), qui évite de proposer deux fois le même constat.
- Migration vérifiée sur SQLite et PostgreSQL : montée, descente vers 0019, puis nouvelle montée, sans écart avec les
  modèles.
- Sept types métier, chacun avec sa couleur et sa marque : erreur, omission, prix suspect, question, recommandation,
  validé, à vérifier.
- Formes possibles : zone, repère, note, flèche, surlignage.

### Observations proposées par l'analyse (`ai/analysis/tracabilite.py`, fonctions pures ; `services/tracabilite.py`)
- « Proposer depuis l'analyse » reprend ce que les phases précédentes ont déjà établi. Rien n'est inventé.
  - Les anomalies des devis : les écarts de totaux d'un même devis sont regroupés en un seul constat, au lieu de trois
    observations en cascade.
  - Les précisions à demander issues de la dernière comparaison de chaque lot.
  - Les alertes des pièces financières lues : une observation par ligne citée.
- Chaque observation proposée porte :
  - sa source : document, version, page, position de la ligne et texte lu ;
  - sa nature et son niveau de confiance ;
  - sa règle (`devis.*`, `lot.*`, `piece.*`).
  - Les écarts sont marqués « calculés » avec leur formule ; les autres valeurs, « extraites ».
- Une observation proposée reste « à valider ». Les règles ne la valident jamais, et aucune n'est formulée
  « irrégulière ».
- Quand la position de la ligne est connue, une annotation est proposée à cet endroit, en pointillés, « à valider ».
  - Sans position connue, aucune annotation n'est proposée : la page s'ouvre avec « position non disponible » et le
    texte lu. Le surlignage n'est jamais placé au hasard.
  - Un constat qui porte sur les totaux du document le dit (« aucune ligne à surligner »).
  - Quand deux observations portent sur la même ligne, une seule annotation les porte toutes deux, au lieu de deux
    cadres empilés.
- Relancer « Proposer » ne recrée rien de connu, y compris ce qui a été rejeté ou supprimé.

### Décision et annotations
- Valider ou rejeter une observation emporte les annotations proposées par l'analyse qui lui sont liées.
  - Une annotation liée à une autre observation encore ouverte n'est pas rejetée.
  - Les annotations posées à la main ne changent jamais de statut sans qu'une personne le décide.
- Nouvelle action « annuler la décision » : une observation validée ou rejetée redevient « à valider », et ses
  annotations proposées aussi. C'est l'action derrière Ctrl Z.
- Une annotation se traite aussi seule : accepter, rejeter, rétablir, lier à une autre observation, délier.
  - Délier la dernière observation est refusé : une annotation est toujours rattachée à une observation.
  - Accepter, rejeter et rétablir demandent le rôle de validation (administrateur ou responsable).
- Annoter sans observation existante crée l'observation en même temps. Elle est pré-remplie avec sa source :
  document, version, page.
- Nouvelle version d'un document : les observations établies sur une version antérieure passent « à revoir ».

### API (`/api/analysis`)
- `POST /proposer` : propose les observations et les annotations.
- `GET /observations/{id}/source` : renvoie le document, la version, la page et la position.
  - Il renvoie aussi le fil (lot › entreprise › page › ligne) et l'avertissement de version.
  - Il renvoie enfin les annotations de l'observation.
- `GET /documents/{id}/annotations` : annotations d'un document, avec leurs observations.
- `POST /annoter` et `POST /annotations/{id}/{accepter|rejeter|retablir|lier|delier}`.
- La liste des observations accepte un filtre par document.
- La liste des annotations de la GED masque les annotations rejetées.

### Interface (page Devis et marchés, onglet « Observations »)
- Le compteur de l'onglet donne le nombre d'observations à traiter (à valider ou à revoir).
- La file des observations se traite au clavier :
  - J / K : suivante, précédente ;
  - Entrée : ouvrir la source ;
  - V : valider ;
  - R : rejeter, avec un motif obligatoire ;
  - Ctrl Z : annuler la décision, avec un bandeau d'annulation de 10 s ;
  - N, Z, F : outils d'annotation (note, zone, flèche) ;
  - Échap : abandonner l'outil en cours ;
  - Alt+← : revenir à la liste, à la même place.
- La file garde la liste des observations consultées récemment.
- Le panneau « Document source » ouvre le document à la version et à la page citées.
  - La ligne est surlignée 2 s, puis reste entourée.
  - Le fil indique où l'on est : lot › entreprise › page › ligne.
  - Si le document a changé, un bandeau le dit : « Observation établie sur la version 1 ; une version 2 existe ».
    Il permet de voir la nouvelle version et de revenir à l'ancienne.
- Un clic sur une annotation affiche ses observations liées. Un clic sur l'une d'elles ouvre l'analyse.
- Les outils d'annotation (zone, flèche, note, « annoter la ligne sélectionnée ») ne servent qu'une fois : après
  chaque tracé, l'outil revient à la sélection.
- Dans la GED, chaque annotation renvoie à ses observations (`/devis?obs=…`).
- Les composants existants (`AnnotLayer`, `AnnotList`) sont complétés en place ; la page Documents fonctionne comme
  avant.

### Tests
- test_marches_tracabilite.py (7 tests). Ils couvrent :
  - la position jamais inventée ;
  - les propositions sourcées, sans doublon à la relance ;
  - les deux sens sur 20 observations ;
  - la décision et ses annotations, avec les droits ;
  - l'annotation toujours rattachée à une observation, l'original inchangé et l'isolement entre agences ;
  - le passage « à revoir » sur une nouvelle version.
- Mesure dans tests/reports/recette_tracabilite.json : 38 observations proposées sur le jeu, dont 27 avec une
  position. 20 observations ont été vérifiées dans les deux sens.
- Recette navigateur tests/e2e/tracabilite.cjs : 25 vérifications sur 25 réussies (tests/reports/tracabilite_e2e.json).
  - 20 observations : le document s'ouvre à la bonne version et à la bonne page, et la zone est à la position lue
    (écart inférieur à 1 % de la page).
  - 20 annotations proposées ramènent chacune à leur observation.
  - Le traitement au clavier (V, R, Ctrl Z), Alt+←, l'outil à usage unique et Échap.
  - L'annotation liée à deux observations, la nouvelle version « à revoir » et le lien depuis la GED.
  - Aucune erreur JavaScript.
- Vérification visuelle faite moi-même dans l'application, captures à l'appui.
  - Elle a conduit à quatre corrections :
    - deux cadres empilés sur une même ligne ;
    - un « devis devis » dans le texte ;
    - une question qui répétait le constat ;
    - un bloc « Texte lu » vide.
- Non-régression : toute la suite backend passe sur SQLite (407 passés) et sur PostgreSQL (406 passés, 1 ignoré comme
  avant), sans échec. Il y avait 400 tests avant la phase 5 ; les 7 nouveaux sont ceux de la traçabilité. Les rapports
  sont dans tests/reports/pytest_sqlite.xml et pytest_postgres.xml.

## En cours – Analyse des marchés, phase 4 : factures, situations et répartition multi-lots (branche `analyse-marches`)
Aucune nouvelle bibliothèque. Une migration (0019) ajoute la lecture ligne par ligne des pièces financières. Tous
les montants, la TVA, les écarts et les soldes sont calculés par des fonctions déterministes ; aucune IA
n'intervient. Le document original n'est jamais modifié : la lecture et les décisions sont rangées à part.

### Lecture ligne par ligne (`finance_pieces`, `finance_piece_lines`, migration 0019)
- Une facture, une situation, un acompte, un décompte, un avoir, un marché ou un avenant importé est lu ligne par
  ligne : désignation, quantité, unité, prix unitaire, total HT, taux de TVA, page.
- Les mentions propres à la pièce sont lues avec leur page et le texte d'où elles viennent : montant cumulé, cumul
  antérieur, montant de la situation, retenue de garantie (taux et montant), acompte déduit, net à payer,
  avancement, numéro de situation ou d'avenant, référence du marché, offre de référence.
- Une mention absente reste absente : rien n'est supposé.
- Chaque ligne est rattachée à son lot par le moteur de la phase 2. Une ligne d'avancement global (« avancement
  cumulé 70 % du marché ») reçoit le lot de la pièce : celui de l'import, sinon celui de l'unique marché de
  l'entreprise. Une ligne qui ressemble à un autre lot que celui de la pièce passe en « à valider ».

### Contrôles (`ai/analysis/factures.py`, fonctions pures)
Chaque écart est un point « à examiner », avec son niveau, sa source (page, pièce, lignes), l'action proposée et ses
limites. Aucun message ne conclut qu'une pièce est irrégulière (vérifié par un test sur toutes les pièces du jeu).
- Calculs : quantité × prix unitaire de chaque ligne, total HT, TVA par taux, TTC.
- Pièces contractuelles : chaque ligne est rapprochée du marché et des avenants de l'entreprise (code, puis
  libellé). Sont signalés : prestation absente des pièces contractuelles, prix unitaire supérieur, quantité cumulée
  supérieure à celle du marché.
- Sans marché enregistré, la comparaison se fait avec le devis de l'entreprise, au niveau « info », et c'est écrit.
- Situations : soustraction cumul − antérieur, numéro déjà utilisé, cumul antérieur différent du cumul de la
  situation précédente, situations antérieures non transmises, dépassement du montant actualisé, avancement
  incohérent.
- Retenue de garantie : un taux lu dans le marché, avec sa page, donne le montant à retenir. L'assiette (HT) est
  dite à confirmer dans le marché. Sans taux lu, rien n'est calculé.
- Acomptes déjà enregistrés et non déduits.
- Doublons : même fichier, même émetteur et même référence, ou même émetteur, même date et même TTC.
- Chevauchements : une ligne à la frontière de deux lots (indices de classement à moins de 0,10 l'un de l'autre),
  ou la même prestation déjà facturée par le même émetteur.

### Répartition multi-lots et enregistrement au suivi financier
- Une pièce qui couvre plusieurs lots est répartie lot par lot : HT, TVA au taux de chaque ligne, TTC.
- L'enregistrement crée une écriture par lot dans le suivi financier existant, rattachée au marché du lot quand il
  existe, avec le document original, la référence, le numéro de situation et l'avancement. Une pièce n'est jamais
  enregistrée en entier sur un seul lot.
- L'enregistrement est refusé tant qu'une ligne n'a pas de lot, et tant qu'un doublon probable n'est ni écarté ni
  expliqué par un motif.
- Il exige le droit de modifier les Finances.
- Il se défait avec un motif : les écritures sont retirées (suppression logique), sauf si une écriture a déjà été
  validée ou payée.
- Une pièce peut être écartée (motif obligatoire), puis rétablie.

### Chaîne du lot
- Pour chaque entreprise du lot : offre retenue → marché → avenants → situations → factures → avoirs → solde du
  marché, poste par poste (offre, marché, avenants, facturé, reste).
- L'offre retenue est celle de la décision validée en phase 3. À défaut, c'est le devis que le marché cite comme
  offre de référence, et la page est indiquée.
- Une prestation facturée hors pièces contractuelles est montrée à part et n'est pas déduite du solde du marché.
- Les situations à l'avancement global ne sont pas détaillées par poste, et c'est écrit. Un écart entre la somme des
  situations et le dernier cumul déclaré est signalé.

### API (`/api/analysis`)
- `GET /pieces`, `GET /pieces/{id}`, `POST /pieces/lire`.
- `POST /pieces/lignes/{id}/lot` : accepter, corriger, rejeter, annuler.
- `POST /pieces/{id}/enregistrer`, `/annuler-enregistrement`, `/ecarter`, `/retablir`.
- `GET /chaine?project_id&lot_id`.

### Interface (page Budget des travaux)
- Onglet « Pièces lues » : liste avec la répartition par lot et les points à examiner. La fiche d'une pièce montre
  ses lignes, leur lot (accepter, corriger, annuler), la pièce contractuelle rapprochée, la répartition par lot, les
  points à examiner avec leur source, le lien vers le document original, et les actions Enregistrer, Écarter,
  Rétablir, Annuler l'enregistrement. Chaque action qui défait quelque chose demande un motif.
- Onglet « Chaîne du lot ».
- La puce de lot de la page Devis et marchés est réutilisée (elle est seulement exportée).
- Vérifié avec des captures sur le jeu fictif. Ces captures ont fait corriger quatre défauts :
  - un doublon vide était lu comme un doublon ;
  - les quantités s'affichaient « 2,000 » ;
  - une colonne était tronquée ;
  - une source vide commençait par « · ».
  La vérification a été faite par l'auteur des écrans, sans agent séparé.

### Modules existants complétés (sans rien retirer)
- Import (`routers/quotes.py`) : une pièce financière orientée vers les Finances est aussi lue ligne par ligne. Une
  pièce « à classer » reclassée en situation ou en facture l'est aussi, à partir de ses lignes et du texte de sa
  version. La lecture se fait dans une sous-transaction : si elle échoue, l'import se termine comme avant, et
  l'erreur est rendue dans le compte rendu.
- Contrôle financier (`services/finance_control.py`) : les écritures d'une même pièce multi-lots (même document,
  lots différents) ne sont plus signalées comme doublons entre elles. Sans cette exception, chaque facture répartie
  sur deux lots aurait produit une alerte fausse.

### Tests
- test_marches_factures.py (12 tests). Ils couvrent :
  - les calculs, la TVA, la répartition ;
  - le rapprochement et les écarts ;
  - les situations, la retenue, les acomptes, les doublons et les chevauchements ;
  - les mentions et leur page ;
  - la chaîne et le solde ;
  - la recette sur le jeu ;
  - les droits, les refus et l'isolement entre agences.
- Mesure dans tests/reports/recette_factures_multi_lots.json. La facture F-2027-014 (Thermo Plomb) est répartie en
  lot 07 : 6 940,00 € HT et lot 08 : 7 310,00 € HT, conformément au jeu. Le réseau en cuivre est signalé à la
  frontière des lots 07 et 08, et le second envoi (scan) est signalé comme doublon. L'enregistrement crée deux
  écritures, une par lot, sans alerte de doublon entre elles.
- Non-régression : toute la suite backend passe sur SQLite (400 passés) et sur PostgreSQL (399 passés, 1 ignoré comme
  avant), sans échec. Les rapports sont dans tests/reports/pytest_sqlite.xml et pytest_postgres.xml.

## En cours – Analyse des marchés, phase 3 : comparaison économique et technique (branche `analyse-marches`)
Aucune nouvelle bibliothèque, aucune migration : l'analyse est rangée dans le résultat du comparatif
(`result.analyse_marche`), la décision validée dans `result.decision`. Le comparateur existant
(`ai/document_analysis/comparator.py`) n'est pas modifié : l'analyse lit son résultat sans le changer (vérifié par un
test). Tous les calculs sont des fonctions déterministes ; aucune IA n'intervient.

### Comparabilité technique après l'appariement (`ai/analysis/technique.py`)
- Deux intitulés semblables ne suffisent plus. Pour chaque poste chiffré par au moins deux offres, le moteur lit
  dans chaque libellé l'épaisseur, le matériau (laine minérale, biosourcé, PSE, XPS, PU…), λ, R, le mode de pose,
  le parement, les accessoires, l'acoustique et le feu. Il rend un verdict par poste : comparable, comparable sous
  réserve, non comparable en l'état.
- Bloquent la comparaison :
  - une unité différente ;
  - des matériaux ou des épaisseurs différents quand R n'est pas connu pour toutes les offres ;
  - une performance thermique inconnue alors que les épaisseurs ou les matériaux diffèrent ;
  - des modes de pose différents (collé ou sur ossature).
- Pour un doublage ou une isolation, les 13 points d'examen du cahier des charges sont rendus par offre (écrit ou
  « non renseigné »).
- Un terme d'isolation est exigé : une démolition, une cloison de distribution ou une peinture de plafond ne sont pas
  traitées comme un doublage.
- R = e / λ est calculé seulement si l'épaisseur et λ sont écrits. Un R écrit qui s'écarte de plus de 5 % de e / λ
  est signalé, sans être corrigé. Un λ hors de 0,01–1 W/m.K n'est pas utilisé.
- Le lot est déclaré non comparable en l'état quand les postes non comparables pèsent au moins 10 % du montant
  médian du lot.

### Confrontation au CCTP
- Pour chaque article du lot :
  - prescription retrouvée, avec sa page ;
  - ligne de l'offre retrouvée, avec sa page ;
  - écart calculé ;
  - questions rédigées.
- États : conforme en apparence, équivalence possible, à clarifier, non renseigné, proposition non retrouvée,
  non-conformité présumée, non évalué.
- Une non-conformité n'est que **présumée** : une performance écrite inférieure au minimum, ou une solution que le
  CCTP exclut expressément. Une épaisseur plus faible quand R est prescrit, ou un autre matériau, donne
  « équivalence possible », avec une demande de justification.
- Un R calculé inférieur au minimum donne « à clarifier » : le calcul ne vaut pas la valeur certifiée.
- Un article dont rien n'est lisible est « non évalué » : aucune question n'est envoyée à l'entreprise sur ce seul
  motif.

### Croisé des métrés et recalage (`ai/analysis/metres.py`, logique `invoice_champs`)
- Diagnostic par poste, avec une tolérance de 5 % : quantités concordantes, métré de référence à vérifier (la
  majorité s'écarte), écarts partagés, écart isolé, une seule offre, forfait.
- Recalage : quantité de référence × prix unitaire de l'offre. Un poste omis est valorisé au prix unitaire médian des
  autres offres. Chaque montant dit sa base et sa provenance (calculé, extrait, estimé, non disponible).
- Budget plancher : le moins-disant tel que présenté. Budget probable : le plus bas des montants recalés, avec sa
  fourchette.

### Cinq lectures et décision proposée (`ai/analysis/decision.py`)
- Moins-disant, plus conforme au CCTP, plus complet, moins risqué, meilleur équilibre.
  - Chaque lecture nomme son entreprise, même si c'est la même que pour une autre lecture, ou ses ex aequo.
  - Chaque lecture donne son explication chiffrée, sa confiance et ses limites.
  - Le moins-disant est toujours dit « n'est pas le mieux-disant ».
  - Quand les offres ne sont pas comparables, chaque classement est dit provisoire.
- Décision proposée par des règles lisibles :
  - « À départager » : offres non comparables en l'état, écart de moins de 5 % entre les deux premières offres
    recalées, ou non-conformité présumée ;
  - « Retenir sous réserve » : postes manquants, articles du CCTP à clarifier, réserves, prix anormalement bas,
    rattachement présumé, file « À valider » non vide ;
  - « Retenir » : sinon.
- Une ligne qu'une seule offre chiffre peut être rattachée à un poste de même nature que cette offre ne chiffre pas.
  Ce rattachement est présumé : il est affiché et une confirmation est demandée.
- Demandes de précisions par entreprise. Elles sont dédoublonnées et citent la ligne de l'entreprise et sa page. Un
  courrier est rédigé et prêt à copier.
  - Quand R est connu partout, seule l'offre qui s'écarte de la majorité doit justifier son matériau ou son mode de
    pose.
- Un devis tous corps d'état comparé dans un lot n'est comparé que pour ses lignes de ce lot.

### Validation par une personne (`/api/analysis`)
- `POST /api/analysis/comparatifs/{id}/decision` (droit « valider ») exige :
  - une confirmation explicite ;
  - l'offre retenue, sauf pour « À départager » ;
  - un motif si la décision s'écarte de la proposition ;
  - un motif si la file « À valider » du lot n'est pas vide.
- La validation est refusée si une pièce a changé depuis l'analyse ou si une décision est déjà validée.
- La décision fige les versions des pièces, le nom et la date. Elle est inscrite dans le journal et l'historique.
- `.../decision/rouvrir` exige un motif.
- Une pièce du lot reçue après la décision est signalée (« Nouvelle pièce reçue après la décision ») sans modifier la
  décision.
- `GET /api/analysis/budget?project_id=` : dernier comparatif de chaque lot, budgets plancher, probable et retenu.

### Interface (comparatif, onglet « Décision »)
- En-tête : la conclusion de comparabilité, les budgets plancher et probable, le décompte des postes et la décision
  proposée. Tant que les offres ne sont pas comparables, aucune offre « en tête » n'est affichée.
- Puis :
  - comparabilité des postes, avec les motifs et les 13 points d'examen ;
  - confrontation au CCTP ;
  - croisé des métrés ;
  - offres recalées ;
  - les cinq lectures ;
  - la décision, avec ses règles et ses réserves ;
  - les demandes de précisions, avec « Copier le courrier ».
- La fenêtre de validation réclame les motifs nécessaires et la case de confirmation. « Rouvrir la décision » exige
  un motif.
- Interface vérifiée dans le navigateur, avec des captures sur le cas A / B / C et sur les lots 04 et 05 du jeu. La
  vérification a été faite par l'auteur des écrans, sans agent séparé.

### Correction d'un module existant
- Import : un devis lu dans un tableur qui ne contient qu'une ligne gardait 0 ligne, parce que la règle exigeait 2
  lignes de tableau. Il garde désormais sa ligne quand le texte n'en donne pas davantage
  (`ai/document_analysis/quote_parser.py`).

### Jeu fictif
- Nouveau `database/seeds/cas_doublages_abc.py` : le cas A / B / C du cahier des charges, en pièces importables (2
  PDF, 1 classeur), avec un CCTP fictif.
- Le CCTP du lot 05 écrit « R d'au moins 3,7 » au lieu de « R ≥ 3,7 » : la police standard du générateur n'a pas le
  signe ≥, qui se lisait « ‡ » dans le PDF.

### Tests
- test_marches_comparaison.py (25 tests). Ils couvrent :
  - R = e / λ ;
  - rien n'est inventé ;
  - les prescriptions et chacun des états ;
  - les verdicts, le croisé, le recalage et les budgets ;
  - la recette A / B / C, avec et sans CCTP, puis par l'import réel ;
  - la validation et ses refus, la réouverture, la pièce reçue après la décision, le budget du projet ;
  - les lots 02 et 05 du jeu, et le devis tous corps d'état limité à son lot.
- Mesure dans tests/reports/recette_doublages_abc.json : « Offres non comparables en l'état : précisions
  demandées », décision « À départager », 5 questions par entreprise (dont R et λ), aucune non-conformité présumée.

## En cours – Analyse des marchés, phase 2 : reconnaissance des lots et des prestations (branche `analyse-marches`)
Aucune nouvelle bibliothèque. Le lot d'une ligne est proposé d'après son **contenu** (libellé, unité, valeurs
caractéristiques), avec une confiance et ses indices ; une ligne incertaine n'est jamais rattachée à un lot sans une
personne. Le moteur est fait de règles déterministes et testées ; aucune IA n'intervient dans le classement.

### Moteur de classement (`ai/analysis/lots.py`, fonctions pures)
- Indices pondérés, combinés en « ou » probabiliste. Les poids sont dans `POIDS` :
  - famille de prestation reconnue dans le libellé et couverte par l'intitulé du lot : 0,55 + 0,40 × score ;
  - famille couverte seulement par un poste du lot : 0,35 × score ;
  - mot propre au lot (mot de son intitulé absent des autres lots, ou mot-clé saisi) : 0,50 ;
  - ressemblance avec un poste de la DPGF du lot : 0,90 × ressemblance (Dice sur les mots) ;
  - valeur caractéristique (Uw/Ug, classe de béton, classement UPEC) : 0,30 ;
  - chapitre du devis : 0,60 ; lot déclaré pour la pièce : 0,35 ; classement confirmé auparavant pour le même libellé
    dans le projet : 0,70.
- Confiance = score du premier lot − ½ score du second. Le second compte pour 30 % seulement quand le libellé
  correspond à un poste de la DPGF du premier lot et que le second n'a aucun poste approchant.
- Seuil de confiance réglable par projet (80 % par défaut, de 50 à 99 %).
- La ligne va dans la file « À valider », avec son motif, si elle est :
  - une prestation commune à plusieurs lots (installation de chantier, protections, nettoyage, évacuation des gravats,
    tous corps d'état…) ;
  - un libellé non reconnu ;
  - une prestation sans lot dans le projet ;
  - une description ambiguë (le second lot atteint 75 % du premier) ;
  - une ligne rattachée par son contenu à un autre lot que celui de sa pièce ;
  - une ligne sous le seuil.
- Une famille trouvée par un seul mot vague (« divers », « fourniture »…) ne compte que pour 60 %.
- Une exclusion saisie écarte le lot, et le dit.

### Lexique (`ai/analysis/lexique.py`, repris de la 1.1)
- Les 21 catégories de lots, les familles de prestations et les mots de périmètre de la 1.1 sont repris tels quels.
- Écarts, chacun documenté dans le fichier avec sa raison :
  - 10 familles ajoutées : fenêtre de toit, plinthes bois, plinthes carrelées, réseau de chauffage, évier, salle d'eau,
    calfeutrement des menuiseries, joints de plaques, interphonie, stratifié ;
  - 6 exclusions : « repose » n'est pas une démolition, « évacuations PVC » ne sont pas un sol souple, entre autres ;
  - 2 groupes de synonymes complétés : double vitrage et vantaux pour les fenêtres, ardoise pour la couverture ;
  - 2 ambiguïtés nommées : les plinthes (carrelage ou menuiserie) et le réseau en cuivre (plomberie ou chauffage),
    avec les mots qui les lèvent (EF, EC, évacuation…) ;
  - un trait d'union entre deux lettres est lu comme une espace (« contre-cloison »).

### Référentiel des lots du projet
- Nouvelle table `lot_nodes` (migration 0018), qui suit la nomenclature Projet → Lot → Sous-lot → Poste →
  Sous-poste → Prestation. Chaque nœud de lot est rattaché à la table `lots`, qui reste la référence.
- Pour chaque lot, l'agence règle :
  - les catégories, déduites de l'intitulé puis modifiables ;
  - les mots-clés et les exclusions.
- Le seuil se règle au niveau du projet.
- « Compléter depuis les lots et la DPGF » crée ce qui manque : un nœud par lot, les chapitres et les postes de la
  DPGF. Ne modifie ni ne supprime aucun nœud existant.
- Nouvelles colonnes de `quote_lines` :
  - `lot_id` : rempli seulement pour une ligne classée au-dessus du seuil ou confirmée ;
  - `lot_node_id` ;
  - `lot_classification` : proposition, confiance, indices, explication, validation et historique.

### Classement et validation
- Les lignes sont classées à l'import, à chaque correction des lignes et quand le lot déclaré de la pièce change. Un
  classement confirmé ou rejeté par une personne n'est jamais recalculé. Si le classement échoue, l'import n'est pas
  perdu : la cause s'affiche dans les avertissements.
- Une facture qui contient plusieurs catégories de prestations est répartie ligne par ligne, jamais affectée en bloc
  à un seul lot.
- Routes `/api/analysis` (module « Devis et marchés ») :
  - lecture, complément et modification du référentiel ;
  - reclassement ;
  - file « À valider » et ses compteurs ;
  - décisions « accepter », « corriger », « rejeter » et « annuler », tracées dans l'historique des modifications avec
    l'auteur et la date ;
  - validation en lot, avec le nombre annoncé avant toute modification.
- La validation en lot ne concerne que les lignes de même nature : sous le seuil, même lot proposé, au-dessus d'une
  confiance choisie. Elle ne s'applique jamais à une ligne ambiguë, commune, sans lot ou relevant d'un autre lot que
  celui de sa pièce.
- Une correction alimente la proposition suivante pour le même libellé, qui reste une proposition.

### Interface (page Devis et marchés)
- Onglet « À valider (n) ». Chaque ligne affiche sa proposition, sa provenance, sa confiance, les indices par lot et
  l'extrait du document source (entreprise, page, lien vers le devis), sans clic de plus.
- Raccourcis : J et K (suivante, précédente), A (accepter), C (corriger), R (aucun lot), S (passer).
- Un bandeau « Annuler (Ctrl Z) » reste 10 secondes après une décision.
- Validation en lot : le nombre de lignes est compté avant d'accepter.
- File vide : « Tout est validé pour ce lot ».
- Onglet « Référentiel des lots » : seuil, catégories, mots-clés et exclusions de chaque lot, postes du référentiel,
  « Compléter depuis les lots et la DPGF », « Reclasser les lignes ».
- Fiche d'un devis : colonne « Lot » sur chaque ligne. Elle affiche le lot classé et sa confiance, « confirmé », « À
  valider » avec le lot proposé, ou « Aucun lot ».

### Jeu fictif
- Nouveau devis tous corps d'état (`Devis_TCE_EntrepriseGenerale.pdf`, 51 lignes) rédigé avec les mots de
  l'entreprise et non ceux de la DPGF, chaque ligne avec son lot attendu. Il est importé à part : les pièces des
  phases 0 et 1 sont inchangées.

### Tests
- test_marches_lots.py (14 tests) :
  - recette par le contenu, sur le devis tous corps d'état avec et sans DPGF, sur les devis de lot et sur la facture
    multi-lots ;
  - recette par l'import réel ;
  - file, décisions, annulation, droits, apprentissage, validation en lot, référentiel et reclassement.
- Mesure dans tests/reports/classement_lots_jeu.json :
  - **0 ligne mal classée sans validation** et **aucune ligne sous le seuil rattachée à un lot** ;
  - devis de lot : 241 lignes sur 242 classées seules, toutes justes ;
  - devis tous corps d'état : 42 lignes sur 51 classées seules, toutes justes ; les 9 autres vont en validation,
    dont les 8 cas qui doivent y aller.

## En cours – Analyse des marchés, phase 1 : import, OCR et extraction (branche `analyse-marches`)
Aucune nouvelle bibliothèque obligatoire. Le texte extrait des documents est inchangé (même lecture PDF, même OCR) :
les positions, l'état des pages et la provenance s'y ajoutent.

### Position de chaque ligne extraite
- PDF natif : chaque ligne de texte et chaque ligne de tableau garde sa zone sur la page (fractions 0–1, origine en
  haut à gauche). Les lignes de pdfplumber correspondent une à une au texte déjà lu (vérifié sur les 46 pages du jeu).
- Scans et photos : l'OCR se fait toujours en une seule passe de Tesseract, qui rend désormais aussi la position et la
  confiance de chaque mot (texte identique à la lecture précédente).
- Tableurs (XLSX, XLS, ODS, CSV) : feuille et numéro de ligne.
- Deux lignes identiques (poste répété) reçoivent chacune leur position, dans l'ordre de lecture.
- Nouvelle colonne `quote_lines.location` (migration 0017). Contrôle `ai/analysis/positions.py` : relit le texte
  présent dans la zone (recadrage du PDF, nouvel OCR de la zone découpée, ou ligne du tableur) et le compare à la
  ligne extraite.

### Provenance de chaque valeur
- Nouvelle colonne `quote_lines.provenance` : pour la désignation, la quantité, l'unité, le prix unitaire, le montant
  et la TVA, « extrait » (lu dans le document), « IA » (extraction par l'assistant), « confirmé » (corrigé ou saisi par
  une personne, avec son nom et la date) ou « non disponible ». Une valeur lue par OCR est marquée « à vérifier ».
  Un taux de TVA repris du pied du devis le dit. Aucune valeur n'est complétée par le moteur.
- Correction d'une ligne : seules les valeurs modifiées deviennent « confirmées », les autres gardent leur provenance.

### Pages illisibles et pages vides
- Chaque page a un état : natif, ocr, illisible, vide, tableur ou texte (visible dans `extraction.pages`).
- Une page lue par OCR est déclarée illisible sous 55 % de confiance moyenne ou avec moins de 4 mots (seuils dans
  `extract.py`). Elle est signalée une à une, et aucune valeur n'en est tirée : ni ligne, ni total, ni clause, ni
  indice pour reconnaître la nature de la pièce.

### Clauses contractuelles (module de la 1.1)
- `ai/analysis/clauses.py` : les 12 clauses de la 1.1 (validité, délai d'exécution, paiement, acompte, retenue de
  garantie, décennale, RC, révision des prix, pénalités, garanties, livraison, réception), chacune avec sa page et
  la position de sa ligne, ou « Information non communiquée ». Trois expressions corrigées et documentées
  (« 30 % à la commande », « règlement par situations », « net à payer à réception » qui n'est pas une réception
  des travaux). Repérage textuel, sans valeur d'avis juridique : la carte le dit.
- Nouvelle colonne `quotes.clauses` ; carte « Clauses contractuelles » en lecture seule sur la fiche d'un devis.

### Formats
- Courriels `.eml` déposés dans l'import des devis : lus par le module des courriels de la 1.10 (aucun second
  lecteur). Le message est conservé tel quel dans les documents du projet, chaque pièce jointe devient un document
  lié et est analysée comme un devis déposé ; refus et doublons sont nommés dans le compte rendu d'import.
- RTF (lecteur interne), OpenDocument `.odt` et `.ods` (lecture XML protégée par defusedxml, déjà présent).
- Photos HEIC d'iPhone : lues si le module optionnel `pillow-heif` est installé sur le poste ; sinon, un message
  explique comment enregistrer la photo en JPEG. Il n'est pas ajouté aux dépendances, conformément au plan.
- Photo prise au téléphone : bouton « Prendre une photo » dans l'import des devis ; l'orientation de l'appareil est
  appliquée avant l'OCR.

### Tests
- test_marches_extraction.py (17) : recette des positions sur les 49 devis du jeu (242 lignes, tous formats), témoin
  négatif, provenance, page illisible et page vide, clauses, RTF, ODT, ODS, courriel, HEIC, photo orientée, API.
  Mesure enregistrée dans tests/reports/positions_jeu_analyse_marches.json.

## En cours – Analyse des marchés, phase 0 : socle commun (branche `analyse-marches`, à partir de 1.12.0)
Plan : docs/PLAN_ANALYSE_MARCHES_ARCHIPEL41.md ; comportement des écrans : docs/INTERACTIONS_ANALYSE_MARCHES.md.
Aucun module existant n'est modifié dans son comportement ; aucune nouvelle bibliothèque.

### Observations d'analyse sourcées
- Nouvelle table `analysis_observations` (migration 0016, réversible ; synchronisée comme les autres tables).
  Une observation porte un identifiant A41-OBS-XXXXXXXX, un niveau (1 documentaire et économique, 2 technique,
  3 stratégique), une nature (erreur certaine, incohérence probable, omission possible, différence de présentation,
  hypothèse, optimisation), un niveau de confiance, ses analyses, sa question à l'entreprise, ses hypothèses, ses
  informations manquantes, les valeurs citées avec leur provenance, et ses sources.
- Règle appliquée par le serveur : **pas d'observation sans source**. Chaque source (document, version, page, position
  sur la page, ligne de devis, poste de DPGF, exigence du CCTP) doit exister dans l'agence et dans le projet.
- Provenance de chaque valeur citée : extrait, calculé (formule obligatoire), interprété par l'IA, confirmé, estimé,
  non disponible (jamais de nombre). Une proposition de l'IA ne peut pas contenir de valeur « confirmée ».
- Validation humaine : valider, rejeter (motif obligatoire) et rouvrir sont réservés aux gestionnaires et
  administrateurs ; modifier le contenu d'une observation validée la renvoie en validation ; une observation validée ne
  se supprime pas, elle se résout. Conflits de version (409) et journal comme partout ailleurs.
- Règles pures dans `ai/analysis/observations.py` ; routes `/api/analysis/…` (module de droits « Devis et marchés »).

### Jeu de données fictif et chargeur
- `database/seeds/jeu_analyse_marches.py` : projet fictif de 11 lots, 49 devis (PDF à tableau, PDF texte, Excel,
  scans), 11 DPGF, CCTP du lot 05, marché, avenant, deux situations, factures multi-lots ; 18 anomalies plantées et
  localisées dans `manifeste.json` (vérité terrain des phases suivantes). Déterministe ; chaque pièce porte la mention
  « DOCUMENT FICTIF ».
- `database/seeds/charger_jeu_analyse_marches.py` : chargement par les routes publiques (projet, lots, entreprises,
  DPGF, CCTP, devis, pièces financières), en test ou sur un serveur en marche.
- Mesure de l'import actuel sur ce jeu (tests/reports/jeu_analyse_marches.json) : total HT lu exact pour 49 devis sur
  49, scans compris ; marché, avenant et factures orientés vers le suivi financier ; les deux situations restent « à
  classer » (nature soumise à une personne : point repris en phase 4).

### Tests
- test_marches_observations.py (17) et test_marches_jeu.py (4), nommés pour passer après test_api.py, qui exige une base vide.
- Suite serveur complète : SQLite 332 réussis, 0 échec ; PostgreSQL 16 (PostGIS, pgvector) 331 réussis, 1 ignoré,
  0 échec (tests/reports/pytest_sqlite.xml, pytest_postgres.xml). Migration 0016 vérifiée en montée, retour arrière
  et remontée. Matrice rôle × route : nouvelles routes refusées à l'invité, aucune donnée exposée, aucune erreur.

## 1.12.0 – 16/12/2026 : architecture restaurée, connexion fiabilisée, refonte suisse, charte des exports
Version de travail sur la branche `evolution-environnement` (non fusionnée). Document : docs/ARCHITECTURE_ET_FONCTIONNEMENT_ARCHIPEL41.pdf
(architecture, flux, modules, authentification ; chiffres lus dans tests/reports). Point de sauvegarde avant l'audit : a7325ca.
Aucune nouvelle bibliothèque ; aucune règle de classement validée modifiée ; 13_Classement et 14_Communication restent provisoires.

### Corrections issues de la critique de conception (5 priorités)
- Chiffres fiables : l'Équipe affichait « N tâche(s) » (tâches du planning) quand la Coordination affichait 0 (tâches de
  coordination) ; ce sont deux registres distincts, désormais nommés « N au planning » / « Tâches du planning ». Un écart
  budgétaire sans montant engagé s'affiche « — » au lieu de « −100 % » (accueil, budget des travaux ; calcul serveur inchangé).
- Un seul sélecteur de projet : les sélecteurs locaux de l'accueil, des tâches et des transmissions sont retirés ou reliés
  au sélecteur de la barre du haut.
- Moins de zéros : Coordination en une rangée de compteurs cliquables, listes vides masquées, un seul état vide quand rien
  n'est à suivre ; Honoraires sans totaux à zéro, avec « Créer le contrat » ; compteurs d'alerte en rouge lorsqu'ils sont
  supérieurs à zéro ; « Premiers pas » replié dès 3 étapes sur 5 ; compteurs de l'accueil cliquables.
- Connexion : un seul formulaire, le rôle vient du compte (le serveur vérifie toujours ; mode « admin » explicite refusé à un
  collaborateur, 403) ; bouton afficher / masquer le mot de passe ; accès invité par le lien « J'ai un code d'invitation ».
- Actions destructrices éloignées : suppression d'une opération dans un menu « Plus », confirmation qui nomme le code ;
  suppression d'un compte depuis le panneau du collaborateur seulement (jamais son propre compte).
- Tests : test_auth_parcours.py (+1, connexion sans mode) ; connexion.cjs, access.cjs, accueil.cjs, audit.cjs adaptés.

### Connexion (problème « il me demande à chaque fois l'utilisateur et le mot de passe »)
- Cause trouvée : l'application de bureau ouvrait le moteur local sur un port tiré au hasard à chaque lancement ; l'adresse
  de l'interface changeait, et avec elle le stockage du navigateur intégré (jeton de session, préférences, file hors
  connexion). Le port est désormais fixe (41041), mémorisé dans le profil (port.json), avec repli sur un port libre
  conservé ensuite (desktop/electron/port.js ; tests/desktop/port.cjs). Au premier lancement après la mise à jour,
  une dernière reconnexion est nécessaire.
- Case « Rester connecté sur ce poste (30 jours) », décochée par défaut (remember_session_days = 30) ; la session reste
  révocable (déconnexion, changement de mot de passe, réinitialisation par un administrateur).
- Adresse électronique normalisée par une fonction unique (security.normalize_email) à la création de l'agence, à la
  connexion, à la création d'un compte et dans l'outil de réinitialisation ; adresse protégée par des guillemets dans le .bat.
- Raccourci « Archipel41 – Réinitialiser un mot de passe » dans le menu Démarrer (retiré à la désinstallation) ; aide
  « mot de passe oublié » sur l'écran de connexion.
- Tests : tests/backend/test_auth_parcours.py (10), tests/e2e/connexion.cjs (création → connexion → 30 jours).

### Arborescence documentaire (modèles v8, retour au gabarit A41_PROJET)
- 2-Conception/03_Livrables : plus de dossier 06_PRO (le PRO s'appelle PCG) ; 07_DCE → 06_DCE ; 08_DOE → 07_DOE.
- 1-Administration/12_Comptes-rendus : MOA-MOE → MO-MOE. Référentiel v7 conservé dans data/historique.
- Migration 0015 (données seulement, réversible, journalisée) : pièces, phases de mission et catalogue déplacés ;
  retour arrière qui distingue les pièces venues de 06_PRO. Testée sur SQLite et PostgreSQL (tests/reports/migration_0015.json).

### Nettoyage du code
- Code mort et imports inutilisés retirés (8 pages de l'interface, tests, jeu de démonstration, mesure des exports) ;
  contrôle TypeScript --noUnusedLocals --noUnusedParameters sans avertissement.
- Activité récente de l'équipe : requête inutile supprimée (le filtre unique des projets confidentiels s'applique déjà).
- pypdf retiré des dépendances livrées (utilisé seulement par les tests et la mesure des exports).

### Interface et exports (refonte suisse)
- Jetons de design (rayons, ombres, titres), cartes et tableaux sans effets, badges harmonisés.
- Confirmations et saisies dans l'application à la place des fenêtres du navigateur.
- Charte commune des exports PDF, Excel et Word (polices intégrées, pagination, en-têtes, A4/A3).

## 1.11.0 – 09/12/2026 : vérification, correction des bugs, audit de sécurité, installateur Windows
Version de travail sur la branche `evolution-environnement` (non fusionnée). Rapport : docs/RAPPORT_SECURITE_ARCHIPEL41_1.11.pdf
(chiffres lus dans tests/reports ; ce qui n'a pas été exécuté y est déclaré « non exécuté »). État de référence avant
travaux : tests/reports/reference_1.11 (code de 563c2ec). Aucune règle de classement, aucun droit, aucune fonctionnalité
modifiés ; aucune nouvelle bibliothèque.

### Sécurité
- Projets confidentiels : le fil d'activité du tableau de bord, l'historique d'activité (et son export) et l'activité
  récente de l'équipe montraient à un collaborateur hors de l'équipe les actions faites sur des pièces d'un projet
  confidentiel (titres de documents, bordereaux…), ainsi que des actions de modules qui lui sont fermés (commercial…).
  Un filtre unique (crud.visible_audit_entries) s'applique désormais aux trois fils ; le projet d'une entrée du journal
  est déduit de la pièce concernée quand il n'est pas renseigné (crud.project_of_entity). Les entrées anciennes, scellées,
  ne sont pas réécrites : sans projet connu, une entrée d'une table rattachée à un projet reste masquée aux comptes restreints.
- Intégrité des tests : les balayages « toutes les routes » de l'audit 1.6 ne parcouraient qu'une route depuis la mise
  à jour de FastAPI (routeurs inclus non exposés à plat). Parcours récursif (conftest.api_routes, 368 routes) et garde
  « plus de 300 routes » : les tests ne peuvent plus réussir sans rien vérifier.
- Nouveaux tests d'attaque (tests/backend/test_audit111_securite.py et test_audit111_attaques.py) : matrice rôle × route
  sur toutes les routes de lecture (tests/reports/matrice_roles_routes.json), projet confidentiel sur toutes les routes,
  invité hors portail, écritures des modules fermés, pièce jointe de courriel au nom piégé, sessions fermées au changement
  de mot de passe, jeton média, adresses de services externes réservées à l'administrateur (SSRF), journal modifié hors
  application.
- Historique git parcouru (40 commits) : aucun secret réel, seulement des valeurs de test fictives.

### Application de bureau et installateur
- Electron 33.2.1 (hors support) → 45.6.2 ; la vulnérabilité « élevée » d'Electron disparaît de npm audit.
- Appels natifs acceptés de la seule fenêtre principale servie par le moteur local ; permissions du navigateur limitées
  aux notifications, au presse-papiers en écriture et au plein écran ; formats refusés à l'ouverture étendus (.xll, .iso,
  .img, .vhd(x), .chm, .msix/.appx, .settingcontent-ms…) et contournement par point ou espace final fermé
  (desktop/electron/policy.js ; tests/desktop/durcissement.cjs).
- Version unique 1.11.0 (moteur, interface, application de bureau, installateur) : la 1.10 annonçait « 1.9.0 » partout
  (test_audit111_versions.py).
- Workflow Windows : diagnostic de l'installation silencieuse, trois installations indépendantes pour mesurer l'échec
  intermittent, application réelle (écoute 127.0.0.1 uniquement), raccourcis, inscription par utilisateur, version
  portable, mise à jour depuis l'installateur 1.10 avec données conservées, désinstallation qui conserve les données.

### Fiabilité
- Chaîne complète des 14 migrations montée, comparée aux modèles, descendue puis remontée sur SQLite et PostgreSQL
  (tests/scenarios/migrations_1_11.py).
- Recherche sémantique indisponible et espace disque illisible : la dégradation est consignée au lieu d'être silencieuse.

### Résultats
- Tests locaux : pytest complet sur SQLite et PostgreSQL, suites navigateur, parcours de la démonstration à trois tailles
  d'écran, scénarios d'agence, contrastes, migrations montée/descente (chiffres : rapport sécurité 1.11, § 1).
- Windows (GitHub Actions, Windows Server 2022) :
  - exécution 48260860946 : construction, installation, application réelle, portable, installations répétées et
    désinstallation réussies ; essai de mise à jour en échec à cause du script d'essai lui-même (adresse
    `admin@maj.test` refusée par la validation des courriels, domaine réservé). Corrigé dans le script
    (scripts/install/test_windows_update.ps1), sans toucher à l'application ;
  - exécution 48303035451 (commit 43ed593) : toutes les tâches réussies, y compris la mise à jour depuis la 1.10 avec
    données conservées.
- Échec intermittent de l'installation silencieuse (B4) : non reproduit (6 installations répétées sur 6 et
  2 installations principales sur 2) ; cause non établie, diagnostic conservé.
- Empreintes SHA-256 des installateurs testés : tests/reports/windows_sha256_1.11.json (recalculées après
  téléchargement, identiques à l'artefact du workflow).
- Non exécuté : essai sur un Windows 10/11 de bureau avec antivirus tiers, mise à jour depuis une version antérieure à
  la 1.10, test d'intrusion par un tiers, réputation SmartScreen (installateur non signé).

## 1.10.0 – 09/12/2026 : classement en lot, courriels, hors connexion réel, accueil synthétique, lisibilité AA, écrans allégés
Version de travail sur la branche `evolution-environnement` (non fusionnée). Rapport : docs/RAPPORT_ARCHIPEL41_1.10.pdf
(tous les chiffres y sont lus dans tests/reports ; ce qui n'a pas été exécuté y est déclaré « non exécuté »).
Aucune règle de classement du référentiel v7 n'est modifiée ; aucune fonctionnalité n'est retirée.

### Refonte, étape 5 — écrans allégés (lot 3)
- Menu « Plus » unique et réutilisable (components/MenuPlus.tsx) : flèches haut/bas en boucle, Début/Fin, première lettre,
  Échap (referme et rend le focus au bouton sans fermer la fenêtre), Tab, focus visible, rôle « menu ».
- Fiche document : visibles Nouvelle version, Télécharger, Transmettre (Annoter dans l'aperçu) ; dans « Plus » : Créer une
  tâche, Historique des modifications, Documents similaires, Supprimer (mettre à la corbeille, confirmation conservée).
  Les onglets Historique et Similaires s'affichent quand on les ouvre (7 onglets → 5 au repos).
- Liste Documents : le nom du document ouvre la fiche (bouton accessible au clavier) ; le bouton « Ouvrir » répété sur
  chaque ligne est retiré.
- Tâche ouverte : l'étape suivante habituelle, Valider/Refuser si besoin, Modifier ; dans « Plus » : les autres
  changements de statut (motif toujours requis), Saisir du temps, Annuler la tâche.
- Économie (honoraires) : « + Contrat », Enregistrer la signature ou Préparer une facture, Modifier (brouillon) ; dans
  « Plus » : Lire un contrat ; par contrat : Avenant, Proposer l'échéancier depuis les phases, Modifier l'échéancier,
  Ouvrir le contrat signé ; par facture : Avoir, Supprimer le brouillon. « Proposer depuis les phases » reste visible
  tant que l'échéancier est vide.
- Aucune action supprimée ; chaque action déplacée est atteinte en 2 clics.
- Accessibilité : l'aperçu PDF défilant de la fiche document devient une région focalisable et nommée (défilement au
  clavier) ; défaut antérieur, révélé par le nouveau contrôle axe-core.
- Contrôles : tests/e2e/lot3.cjs (28 : actions visibles, contenu des menus, clavier, 2 clics par action déplacée, 3
  tailles d'écran sans débordement, sans violation axe critique ou sérieuse, sans erreur JavaScript). Mesures avant/après :
  tests/e2e/lot3_inventaire.cjs et tests/e2e/parcours.cjs (--version 1.10). Tests adaptés : audit.cjs, documents.cjs,
  history.cjs, erp.cjs (actions déplacées dans « Plus »).

### Refonte, étape 4 — palette et typographie conformes AA
- Contrôle automatique des contrastes (tests/scenarios/contrastes_aa.py, thèmes clair et sombre : textes, pastilles à
  10/15/20 %, bouton principal, éléments non textuels) : 85/96 combinaisons conformes avant, 96/96 après.
- Jetons ajustés au plus près, même teinte (ancienne valeur notée dans index.css) : danger, warn, info, ok (thème clair) ;
  danger, info, sage, muted (thème sombre).
- Échelle typographique nommée sous text-xs : text-mini (11 px) et text-micro (10 px) remplacent les valeurs libres,
  sans changement de taille.

### Refonte, étape 3 — accueil synthétique et premier démarrage guidé (lot 4)
- Accueil : 6 indicateurs réels (projets actifs, chantiers en cours, tâches en retard, échéance sous 7 jours, à valider
  par moi, alertes), calculés sur les opérations auxquelles la personne a accès ; un indicateur hors de ses accès affiche
  « — » et le dit, sans valeur inventée. Quatre blocs d'emblée : projets actifs, tâches par urgence (en retard, sous
  7 jours, plus tard, sans échéance), charge par collaborateur (tâches ouvertes dont la personne est responsable, en
  retard, sous 7 jours, bloquées), activité récente. Nouvelle route GET /api/dashboard/synthese.
- Les autres blocs (coordination, économie, synthèse du jour, alertes, budgets, météo, rendez-vous, devis, tâches du
  planning) passent en « Vues détaillées », ouvertes en un clic depuis l'accueil. Aucun bloc supprimé.
- « Personnaliser » : chaque personne choisit et ordonne les blocs affichés d'emblée (clavier : monter / descendre).
  Disposition mémorisée dans les préférences du compte (GET/PUT /api/me/accueil ; blocs inconnus ou en double refusés ;
  aucune autre préférence n'est exposée).
- Lot 4, « Premiers pas » (administrateurs seulement) : identité de l'agence (nom, adresse, n° de TVA), au moins un
  collaborateur en plus de l'administrateur, un premier projet, un premier document, une sauvegarde. Chaque étape est
  cochée d'après les données réelles (jamais à la main) et mène directement à son écran. La liste peut être masquée ;
  ce choix est mémorisé dans les préférences du compte (aucune migration) et réversible depuis « Personnaliser ».
  GET/PUT /api/demarrage refusés (403) à toute personne non administratrice et aux invités ; masquage inscrit au journal.
- Fiche agence : champ « N° de TVA intracommunautaire » (enregistré avec les réglages de facturation, repris sur les
  factures d'honoraires).
- Arbitrage signalé : l'étape « sauvegarde » est cochée lorsqu'une sauvegarde a réellement été faite (date de la
  dernière sauvegarde ou archive présente). Archipel41 ne programme pas encore de sauvegarde automatique ; la notion de
  « sauvegarde configurée » est donc à préciser par l'agence.
- Contrôles : tests/backend/test_lot110_accueil.py (5), tests/e2e/accueil.cjs (36, dont 3 tailles d'écran : 0 erreur,
  0 débordement, 0 violation axe critique ou sérieuse) ; tests/e2e/flux.cjs adapté (coordination en vue détaillée).

### Refonte, étape 2 — travail réel hors connexion
- M1 Tâches : création, modification, changement de statut et messages possibles sans réseau. Chaque saisie est gardée
  sur l'appareil, au nom de son auteur, et envoyée une seule fois au retour du réseau. La tâche créée hors connexion garde
  son identifiant (le serveur l'adopte, X-Client-Id), si bien qu'un message écrit dessus avant l'envoi lui reste rattaché.
  Un message rejoué ne peut être relu que par son auteur ; il n'est jamais visible d'une autre agence.
- M5 Ce qui attend l'envoi reste visible dans les listes, la fiche de la tâche et ses messages, avec la mention « en
  attente d'envoi », y compris après fermeture et réouverture de la page. Une tâche créée hors connexion s'ouvre en
  lecture seule jusqu'à son envoi.
- M6 Modification refusée parce que l'élément a changé entre-temps (409, rien n'est enregistré) : comparaison champ par
  champ (identique, modifié par moi seul, modifié sur le serveur seul, modifié des deux côtés). Les champs sans conflit
  sont fusionnés d'office ; pour un champ modifié des deux côtés, le choix est obligatoire avant l'envoi. « Garder la
  version du serveur » abandonne ma modification après confirmation. Rien n'est jamais écrasé sans décision.
- M7 Indicateur d'état unique : « Enregistré sur cet appareil », « En attente d'envoi », « Envoi en cours », « Échec de
  l'envoi », « Conflit à résoudre », « Hors ligne », « Synchronisé ». « Synchronisé » ne s'affiche qu'après confirmation
  du serveur pour une modification réellement envoyée (avant : affiché dès la connexion, sans rien vérifier).
- Tableau des tâches : les 10 statuts métier sont conservés, regroupés en 6 colonnes de lecture. Déposer une carte dans
  une colonne à plusieurs statuts demande le statut exact et son motif (fenêtre accessible au clavier, à la place de la
  boîte de saisie du navigateur).
- Contrôles : tests/backend/test_lot110_hors_connexion.py (6), tests/e2e/horsligne_travail.cjs (31).

### Refonte, étape 1 — sécurité des données locales du navigateur
Corrections issues du rapport préalable du 08/12/2026 (accord de l'agence du même jour). Aucun écran redessiné.
- C1 Données gardées par le navigateur (pages consultées) : rattachées à la personne connectée, lisibles par elle seule,
  effacées à sa déconnexion et à la connexion d'une autre personne sur le même appareil. Avant : un cache commun à tous
  les comptes de l'appareil, jamais effacé (lisible hors connexion par la personne suivante, même d'une autre agence).
- C2 Modifications en attente : chacune porte son auteur et ne part que sous son nom. Avant : envoyées avec le compte
  connecté au moment du retour du réseau. Une autre personne de l'appareil n'en voit que le nombre. Les modifications
  saisies avant la mise à jour (auteur inconnu) ne partent jamais seules : « C'est moi : envoyer à mon nom ».
- M2 Session expirée pendant l'envoi : la modification attend la reconnexion (avant : classée « refusée »). Serveur
  indisponible (5xx) : nouvel essai automatique dans le même ordre (avant : classée « refusée »).
- M3 Anti-doublon des créations rejouées conservé en base 24 h (migration 0014, table idempotency_keys, réversible) :
  plus de doublon si le serveur redémarre entre l'envoi et le rejeu. Écriture après la création, en transaction courte.
- M4 Deux onglets ouverts : un seul envoie la file à la fois (verrou du navigateur). Avant : chaque onglet renvoyait tout.
- Modification rejouée déjà appliquée (réponse perdue) : reconnue au lieu d'être présentée en conflit ; un vrai conflit
  reste conservé pour décision, rien n'est écrasé.
- Déconnexion avec des modifications non envoyées : la personne est prévenue qu'elles restent sur l'appareil.
- Écran de connexion : nouvel essai automatique au retour du réseau et bouton « Réessayer » (avant : bloqué sur
  « Impossible de joindre le serveur » jusqu'au rechargement de la page).
- Base locale du navigateur v2 : l'ancien cache commun est effacé à la mise à jour ; modifications en attente conservées.
- Blocage trouvé pendant la vérification et corrigé : la première version de M3 prenait une seconde connexion à la base
  pendant que la requête gardait la sienne ; à 25 personnes simultanées (REL-02) toutes les connexions étaient prises et
  les créations restaient bloquées plus d'une minute. Les écritures anti-doublon ont désormais leurs propres connexions,
  hors de la réserve partagée. Mesuré après correction : 25 personnes × 8 créations, 200 créations, 0 doublon, 0 erreur,
  1,1 s au plus (SQLite) et 1,0 s au plus (PostgreSQL) par création.
- Contrôles : tests/backend/test_lot110_hors_connexion.py (3), tests/e2e/horsligne.cjs (22, dont la contre-épreuve sans
  verrou), tests/scenarios/migration_0014.py (chaîne 0010 → 0014 et retour, SQLite et PostgreSQL),
  tests/integration/intranet_fiabilite.py (REL-01 à REL-05).

### Lot 1 — classement en lot (vue « À classer »)
- GET /api/documents/a-classer : pièces sans dossier d'un projet, avec proposition, motif, source, certitude et nom
  conforme ; seules les propositions « Probable » sont présélectionnées.
- POST /api/documents/classer : un résultat par pièce (classé, conflit 409, droit refusé, introuvable, invalide), chaque
  pièce dans sa propre transaction, rien d'écrasé ; déplacements et renommages au journal scellé (avant/après).
- Documents : onglet « À classer » (cases, dossier modifiable, « appliquer aussi le nom proposé », compte rendu nommant
  les échecs, qui restent dans la liste). L'échec du classement au dépôt dans un dossier n'est plus avalé en silence.

### Lot 2 — courriels (.eml) et pièces jointes
- Lecture des .eml par la bibliothèque standard, sans nouvelle dépendance ; courriel original conservé intact, décrit
  par l'expéditeur, la date et l'objet (jamais dans le journal technique).
- Chaque pièce jointe devient un document distinct, lié au courriel dans les deux sens, avec sa propre proposition dans
  « À classer » ; mêmes contrôles qu'un dépôt ; doublon (même empreinte) : lien proposé, pas de copie.
- Images de signature listées, importables à la demande ; courriel endommagé conservé avec sa cause ; .msg conservé tel
  quel, extraction signalée non disponible (aucune bibliothèque installée sans accord).

## 1.9.0 – complément du 04/12/2026 : référentiel v7
Sur la réponse de l'agence du 04/12/2026 (arbitrages A6 et A7 du rapport 1.9) :
- Modèle d'arborescence v7 (le modèle v6 est conservé dans app/data/historique) : 15_Communication renuméroté
  14_Communication, pour une numérotation continue de 1-Administration (10 à 14). Les autres numéros sont inchangés (la
  numérotation par dizaines des sujets spécifiques de 2-Conception est voulue).
- Existant-Relevé : tout relevé de l'état existant, qu'il vienne d'une visite de l'agence ou d'un document reçu (maître
  d'ouvrage, ancien architecte, gestionnaire, diagnostiqueur…). La pièce est jointe telle quelle (original conservé), avec
  sa date et sa provenance dans la description.
- Règles de classement : visites de chantier → 5-Réalisation/09_CR, désormais « probable » (et non plus « à confirmer ») ;
  plans, documents et dossiers de l'existant reçus → Existant-Relevé ; diagnostics → Contexte-Existant (confirmé) ; relevés
  du géomètre inchangés. Le classement des photos n'est pas modifié.
- Migration 0013 (données seulement, aucune colonne modifiée, réversible) : pièces et dossiers de phase de 15_Communication
  passés en 14_Communication, chaque déplacement inscrit au journal scellé ; le retour arrière s'appuie sur ce journal et
  respecte une pièce déplacée à la main entre-temps. Contrôle : tests/scenarios/migration_0013.py (SQLite et PostgreSQL).

## 1.9.0 – 04/12/2026 : audit global, sécurisation et fiabilisation
Corrections ciblées, sans refonte ni changement de la structure de la base (aucune migration). Chaque correction est
démontrée par un test qui échoue sur le code 1.8 et réussit sur le code 1.9. Rapport : docs/RAPPORT_AUDIT_ARCHIPEL41_1.9.pdf.
- Sécurité :
  - SEC-01 rejeu hors ligne (en-tête X-Client-Id) : l'identifiant d'un événement d'une autre agence ne renvoie plus son contenu.
  - SEC-02 conflits de synchronisation : les empreintes de mots de passe et secrets 2FA ne sont plus renvoyés ; un conflit
    n'est visible et tranchable que par qui a les droits sur l'élément ; élément disparu → refus explicite (au lieu d'une
    erreur 500) ; la résolution est inscrite au journal scellé (entrées de synchronisation et consultations invités aussi).
  - SEC-03 service WFS : le serveur refuse d'interroger sa propre machine, les adresses réservées et les métadonnées des
    hébergeurs cloud ; une adresse du réseau interne est réservée à l'administrateur.
  - SEC-04 fichiers SVG / HTML servis par l'API : isolés par une politique de sécurité (sandbox) ; photos de réserves :
    images uniquement, lot contrôlé en entier.
  - SEC-05 exports CSV / XLSX : un libellé commençant par = + - @ ne devient plus une formule.
  - SEC-06 envoi démesuré refusé avant lecture (ARCHIPEL_MAX_REQUEST_MB, 1024 Mo par défaut ; restauration exclue).
  - SEC-07 opération en consultation seule : import, comparaison et analyse urbanisme refusés dès le début (renforcement).
  - Application Windows : seuls les liens http, https, mailto et tel sont transmis au système ; tout autre protocole
    (file:, ms-msdt:, search-ms:…) est bloqué (desktop/electron/links.js, contrôle tests/desktop/liens.cjs).
- Intégrité des données :
  - INT-01 échéancier d'honoraires : deux personnes qui l'éditent en même temps ne s'écrasent plus (409 explicite, rien
    d'enregistré) ; la fenêtre garde la saisie en cas d'erreur et la page se met à jour.
  - INT-02 réglages (IBAN, n° de TVA, numérotation, paramètres) : chaque changement est inscrit au journal avec l'avant /
    après, les clés d'API jamais ; saisie non numérique refusée (422) au lieu d'une erreur 500.
  - INT-03 restauration : la sauvegarde d'une autre agence du même serveur est refusée avant toute suppression (avant :
    erreur 500 en cours de route) ; un échec de base pendant la restauration annule tout, avec un message explicite.
- Dépendances : outil de construction de l'interface mis à jour sans changement majeur (cross-spawn). Restent signalées et
  documentées : react-router (correctif en version majeure) et Electron 33 / electron-builder (mise à niveau majeure à faire
  avec reconstruction et essai de l'installateur sur Windows).

## 1.8.0 – complément du 04/12/2026 : référentiel v6
Sur la réponse de l'agence du 04/12/2026 (arbitrages A1 et A2 du rapport 1.8) :
- Modèle d'arborescence v6 (l'ancien modèle v5 est conservé dans app/data/historique) : 13_Données-Projet supprimé ;
  14_Classement renuméroté 13_Classement ; nouveau sous-dossier 2-Conception/01_Données d'entrée/Existant-Relevé
  (rapports de visite, relevés et plans de l'existant, états des lieux) ; notices rangées en 02_Etudes/01_Pièces écrites.
- Règles de classement : notices → Pièces écrites (une notice de sécurité incendie ou acoustique reste dans son dossier
  thématique, une notice de permis reste en 3-Autorisation) ; rapports de visite, relevés, plans de l'existant, états des lieux
  → Existant-Relevé ; une visite « de chantier » est proposée dans les CR de chantier, à confirmer ; relevés du géomètre et
  diagnostics inchangés (Contexte-Existant).
- Migration 0012 (données seulement, aucune colonne modifiée, réversible) : pièces et dossiers de phase de 14_Classement
  passés en 13_Classement, ceux de 13_Données-Projet déplacés en 01_Données d'entrée. Chaque déplacement est inscrit au journal
  d'activité scellé (avant / après) sans modifier les entrées existantes ; le retour arrière s'appuie sur ce journal et
  respecte une pièce déplacée à la main entre-temps. Contrôle : tests/scenarios/migration_0012.py (SQLite et PostgreSQL).
- En attente de l'agence : renumérotation éventuelle de 15_Communication en 14 (tranché le 04/12/2026 : voir le complément
  1.9.0, référentiel v7).

## 1.8.0 – 02/12/2026
Audit global sur une agence simulée (20 opérations fictives, 20 comptes, invités) : corrections ciblées, aucune donnée supprimée,
aucune règle de classement validée modifiée. Rapport : docs/RAPPORT_AUDIT_ARCHIPEL41_1.8.pdf (tableau de suivi, tests, arbitrages).
- Environnement de démonstration séparé : scripts/demo/demo_agence.py (creer, reinitialiser, etat, serveur) construit dans
  var-demo/ une base SQLite distincte (marqueur .archipel41-demo) ; refus en production, sur le dossier de données courant ou
  sur une base contenant des données non fictives ; mot de passe aléatoire dans IDENTIFIANTS-DEMO.txt (jamais versionné).
  Dans une base de démonstration, le serveur refuse la création d'une agence réelle (403) et l'écran de connexion n'en propose plus.
- Statuts « suspendu » et « abandonné » : enregistrés, tracés, affichés (bandeau sur la fiche) ; le tableau de bord exclut les
  opérations abandonnées des actives et compte les suspendues à part ; un chantier suspendu reste visible dans Chantiers.
- Documents : un lot importé est contrôlé en entier avant tout enregistrement (avant : arrêt au milieu, fichiers orphelins,
  fichier fautif non nommé) ; la dernière version validée est conservée et affichée (date, auteur) — migration 0011
  (deux colonnes, réversible).
- Classement : un mot-clé du nom du fichier l'emporte sur un mot-clé du contenu (un contrat citant des honoraires n'est plus
  proposé en Factures) ; le bruit d'OCR d'une photo n'est plus lu comme un compte rendu ; étiquettes et dos de classeurs
  proposés en 14_Classement. 13_Données-Projet conservé, marqué « suppression probable », en attente de votre arbitrage.
- Catalogue des phases : PRO rangé en 2-Conception/03_Livrables/05_PCG, PC en 3-Autorisation.
- Interface (vérifiée sur 50 écrans × 3 largeurs) : barre d'avancement invisible dans la liste des opérations, montants des
  indicateurs qui débordaient, « -100 % vs budget » trompeur sans marché signé, filtres et colonnes du journal coupés,
  colonne de la bibliothèque coupée, chemins de phase trop longs sur téléphone, « 100 % » sur deux lignes, statuts sans couleur,
  tableau par lot vide sans message.
- Tests : test_audit18.py, scénarios d'agence (tests/scenarios/agence_scenarios.py, 88 vérifications), parcours de tous les
  écrans sur la démonstration (tests/e2e/demo_crawl.cjs, 54 vérifications). Installateur Windows non reconstruit pour la 1.8.

## 1.7.0 – 01/12/2026
Refonte ergonomique de la navigation et renforcement de l'intranet (aucune fonction retirée, aucune adresse modifiée, aucune donnée supprimée).
Rapport complet : docs/RAPPORT_ARCHIPEL41_1.7.pdf (audit avant/après, sécurité et fiabilité, tableau des tests, risques résiduels).
- Navigation : six rubriques (Accueil, Projets, Pilotage, Gestion, Équipe, Documents) et Administration, au lieu de 26 entrées ;
  pages en onglets sous le titre ; fil d'Ariane ; barre réductible en colonne d'icônes ; Ctrl K pour aller à une fonction par
  son nom ; page « introuvable » au lieu d'un renvoi silencieux à l'accueil ; titres harmonisés (menu = titre = aide).
- Paramètres répartis : menu personnel (compte et sécurité, agendas, thème, déconnexion), Administration (agence, réglages des
  modules, IA, sauvegardes, journal, système), icône ⚙ pour les réglages de chaque rubrique. Doublons supprimés (Assistant,
  journal, onglet Utilisateurs) ; anciennes adresses redirigées.
- Fiche d'une opération : cinq onglets (Synthèse, Mission, Économie, Chantier, Documents) au lieu de quatorze.
- Intranet (élevé) : une création renvoyée après une coupure réseau n'est plus exécutée deux fois, sur toutes les routes.
- Intranet (élevé) : deux modifications simultanées du même élément ne s'écrasent plus ; la seconde reçoit un conflit (409).
- Sécurité : un mot de passe fixé ou réinitialisé par un administrateur doit être remplacé à la première connexion ; le serveur
  refuse tout le reste tant que ce n'est pas fait. Migration 0010 (une colonne, réversible) ; comptes existants non concernés.
- Poste Windows : la mise à jour n'est plus bloquée si l'ancien désinstalleur a disparu ; données conservées.
- Écran de connexion : affiche la vraie version (restait « 1.1 »).
- Tests : test_intranet17.py (INT-01 à 11), intranet_fiabilite.py sur serveur réel (réseau local, 25 utilisateurs, arrêt
  brutal, redémarrage), mesure des parcours avant/après (parcours.cjs), captures vérifiées (captures17.cjs).

## 1.6.0 – 30/11/2026
Audit technique intégral, tests approfondis, corrections et fiabilisation (aucune fonctionnalité retirée, aucune donnée modifiée).
Rapport complet : docs/RAPPORT_AUDIT_ARCHIPEL41_1.6.pdf (anomalies, causes, corrections, tests, mesures, risques résiduels).
- Sécurité (critique) : la synchronisation poste ↔ serveur est réservée aux administrateurs ; avant correction, tout compte
  connecté pouvait tirer les données de l'agence (empreintes de mots de passe comprises) et s'attribuer le rôle administrateur.
  Pièces émises ou signées figées face à la synchronisation. Mettez à jour tout serveur sans attendre.
- Sécurité (critique) : le journal d'activité ne montre plus les coûts horaires individuels ni la facturation aux personnes
  sans accès ; références vers une autre agence refusées partout ; contrôle d'intégrité /api/system/integrity.
- Dépendances : 238 signalements pip-audit → 0 ; npm : plus aucune vulnérabilité critique ou élevée (FastAPI 0.165,
  Starlette 1.10, pypdf 6.21, Pillow 13, PyJWT 2.15, cryptography 50, defusedxml ; react-router 6.30.6, Vite 6).
- Calculs : avoir partiel déduit du reste dû (statut, créances, retards) et plafonné au reste à créditer ; une heure sans
  coût horaire rend coût interne et marge « inconnus » au lieu de zéro ; saisie « 1.250,50 » acceptée, saisies ambiguës refusées.
- Fiabilité : plus aucune erreur serveur sur une saisie malformée (422 explicite) ni sur un format d'export inconnu ;
  doublons signalés au dépôt ; fichier vide refusé ; XML durci ; OpenAPI désactivée par défaut (ARCHIPEL_API_DOCS=1).
- Performance (agence fictive de 200 opérations, 60 000 temps saisis) : synthèse de coordination 4,5 s → 0,44 s
  (1,6 Mo → 61 Ko), tableau de bord 2,2 s → 0,8 s, pilotage d'agence 3,0 s → 2,7 s ; résultats vérifiés identiques ;
  compteurs exacts (« En retard » affichait au plus 100) ; 4 index (migration 0009, réversible).
- Accessibilité (WCAG 2.1 AA) : noms accessibles des boutons à icône et des filtres, tableaux défilants accessibles au
  clavier, contraste des textes (jetons sauge, alerte, gris légèrement assombris).
- Construction : l'installateur reconstruit l'interpréteur Python embarqué dès que les dépendances changent (le cache
  pouvait sinon embarquer d'anciennes versions) ; contenu de l'installateur vérifié avant livraison.
- Tests : 4 nouvelles familles (sécurité, calculs, fichiers, traçabilité), suite ergonomie (31 routes × 3 largeurs, axe-core),
  mesures de charge reproductibles (tests/perf), restauration réelle vérifiée dans un environnement distinct.

## 1.5.0 – 30/11/2026
ERP d'agence : mission, honoraires, facturation, temps, charge, pilotage économique, commercial — intégrés à l'existant.
- Opération : phases de mission en table (catalogue de l'agence dans l'ordre de l'arborescence ARCHIPEL 41, modifiable ;
  responsable, collaborateurs et heures prévues, dates, livrables reliés aux documents, budget, avancement, validation tracée) ;
  intervenants reliés à l'annuaire (mandataire, cotraitants, BET, contrôle, SPS…) ; catégorie des organisations.
- Honoraires : contrat (forfait, pourcentage, régie, mixte) ventilé par phase et intervenant, figé à la signature ; avenants
  sans écrasement de l'initial ; échéancier ; factures et avoirs d'honoraires numérotés (série continue), PDF conservé,
  encaissements ; coûts externes ; lecture d'un contrat en proposition sourcée.
- Temps : saisie manuelle, feuille hebdomadaire ou depuis une tâche ; validation par le responsable de phase (jamais par
  l'auteur) ; prévu / réel par phase ; charge par collaborateur avec capacité et absences validées.
- Pilotage : tableau économique par opération et pour l'agence (honoraires, facturé, encaissé, coûts interne et externe,
  marge), sept alertes sourcées, notification quotidienne regroupée ; synthèse économique proposée.
- Commercial : prospects, opportunités, propositions d'honoraires versionnées, transformation unique en opération et contrat.
- Collaborateurs : niveau de responsabilité, compétences, capacité (sans effet sur les droits) ; modules de droits Commercial,
  Honoraires, Temps, Coûts et rentabilité ; coûts horaires datés et confidentiels.
- Navigation par espaces (Opérations, Production, Collaborateurs, Commercial, Finances, Documents, Pilotage), adresses inchangées.
- Migrations 0007 et 0008 (ajouts, sauvegarde préalable, réversibles), vérifiées sous SQLite et PostgreSQL.

## 1.4.0 – 30/11/2026
Flux documentaires, transmissions, tâches et suivi des réserves : un système relié, du document à la levée de réserve.
- Circuit documentaire : 13 statuts (travail → archivé) distincts des statuts de tâche ; décisions (validé, refusé, diffusé,
  archivé) réservées aux personnes habilitées, refus motivé ; chaque changement historisé.
- Versions et indices : indice incrémenté à chaque nouvelle version (A → B, 01 → 02 ; jamais inventé), nature de la modification,
  auteur, date, comparaison du texte de deux versions ; mentions « en vigueur », « remplacée », « à mettre à jour », « obsolète » ;
  destinataires précédents prévenus ; onglet « Circulation » (versions, transmissions, tâches, réserves liées).
- Bordereaux de transmission : numéro unique (BT-AAAA-NNNN), version et indice figés à l'envoi, motif par document, réponse
  attendue, destinataires internes et externes, accusé de réception distinct de la validation, états de traitement, PDF.
- Accès externe sans compte : lien sécurisé limité à un bordereau ou aux réserves d'une entreprise, permissions, expiration,
  révocation et renouvellement, accès journalisés ; commentaires internes jamais visibles. Aucun courriel n'est envoyé :
  l'agence transmet le lien elle-même.
- Tâches : responsable unique, collaborateurs, validateur, destinataire, origine (document, transmission, réserve, point de
  réunion) ; statuts personnalisables ; blocage et attente motivés ; échéance modifiée avec motif ; sous-tâches, dépendances ;
  un commentaire ne termine jamais une tâche ; personne ne valide son propre résultat ; vues liste, tableau, calendrier,
  chronologie, regroupements et filtres.
- Observations et réserves : 9 catégories configurables, qualification en réserve ou non-conformité explicite et justifiée,
  repère sur plan avec version du plan (repère périmé signalé), photos avec date de prise de vue, cycle de vie complet,
  vérification et levée réservées à la maîtrise d'œuvre, réouverture avec historique, espace de suivi des entreprises,
  exports PDF/Excel (liste générale, non levées par entreprise, rapport de levée).
- Comptes rendus : points transformés en tâche, observation, réserve, demande de précision ou décision ; report des points non
  résolus sans doublon ; propositions d'actions extraites du texte, jamais créées sans validation.
- Notifications par niveau (information, action requise, urgent, système), filtre, préférences individuelles (« actions
  seulement », types) ; rappel quotidien regroupé ; tableau de bord de coordination et page « Pilotage » de l'agence.
- Migration 0006 : ajouts uniquement, sauvegarde automatique préalable, retour arrière vérifié (SQLite et PostgreSQL).

## 1.3.0 – 30/11/2026
Audit global : sécurité, traçabilité, nature des pièces, circuit financier, comparaison des offres.
- Sessions révocables : déconnexion effective, fermeture après inactivité (4 h), fermeture des autres sessions au changement de
  mot de passe, fermeture par l'administrateur, à la désactivation ; postes synchronisés en sessions d'appareil (30 jours).
- Double authentification (code à 6 chiffres) sur le serveur, recommandée pour les administrateurs ; réinitialisation tracée.
- Liens directs (images, aperçus) par jeton court en lecture seule : le jeton de session n'apparaît plus dans les adresses.
- Nature des pièces : devis, devis rectificatif, facture, avoir, situation, décompte, bon de commande, marché, avenant, ordre de
  service — identifiée avec ses indices, confirmée par un utilisateur ; une facture n'entre jamais dans une comparaison d'offres.
- Devis rectificatifs : l'offre remplacée n'est plus comparée par défaut ; comparaisons limitées aux offres confirmées.
- Comparaison : prix annoncé et prix recalculé côte à côte, « compris dans un autre poste », points à éclaircir argumentés
  (constat, source, incidence, action, confiance), versions des devis analysés, validation de l'analyse tracée, analyse périmée signalée.
- Circuit financier : marchés, bons de commande, avenants, situations, factures, avoirs, décomptes, paiements rattachés ;
  montants initial / actualisé / demandé / réglé / reste à payer ; alertes (doublon, dépassement, sans marché, mauvais lot ou
  entreprise, avoir non rapproché, situation incohérente, TTC incohérent) qui signalent sans bloquer ; TTC de la pièce conservé.
- Documents : corbeille et restauration ; suppression définitive réservée aux administrateurs, motivée, confirmée, tracée (contenu
  effacé, fiche et historique conservés ; pièces contractuelles protégées) ; téléchargements et exports journalisés.
- Historique filtrable par criticité ; recherche transversale étendue (pièces financières, comparaisons, montants) ; vue
  d'ensemble de l'opération (lots, offres, marchés, facturé, réglé, alertes, actions en attente).
- Sauvegarde automatique de la base avant toute migration ; restauration vérifiée dans un environnement distinct (journal
  vérifié puis re-scellé).
- Correctifs : fichiers synchronisés d'un projet confidentiel servis hors équipe ; restauration d'un journal re-scellée.

## 1.2.0 – 27/11/2026
Environnement collaboratif, terrain, bibliothèque documentaire de l'agence, aide et guides.
- Formulaires fiables : nombres à la française validés par le serveur, modifications protégées des rechargements, double envoi impossible.
- Connexion en trois modes, rôles (administrateur, gestionnaire, collaborateur, lecteur), autorisations par module et par projet
  vérifiées côté serveur, invitations par code et espace invité.
- Collaboration : équipe, affectations, commentaires, notifications.
- Historique d'activité (avant / après), connexions, erreurs référencées, journal scellé avec contrôle d'intégrité.
- Synchronisation Outlook / Google Agenda (OAuth 2 + PKCE, jetons chiffrés, règles de conflit) et flux ICS.
- Terrain et cartographie : carte, mesures, repères annotés, imports (GeoJSON, KML/KMZ, GPX, Shapefile, GeoPackage, DXF,
  GeoTIFF, image calée, MNT), conversions Lambert-93 / CC42-50 / Lambert II étendu / UTM, fiche terrain, exports.
- Bibliothèque documentaire : arborescence ARCHIPEL 41 (modèles validés par l'agence), suggestion de classement expliquée
  (jamais appliquée sans accord), contrôle de nommage (« - », AAAA-MM-JJ, MOA), visionneuses tableur / Word / DXF / IFC,
  annotations sur PDF et images (original jamais modifié), statut, documents liés et similaires, ouverture dans le logiciel métier.
- Aide contextuelle sur chaque écran ; guides PDF embarqués et mis à jour (état des fonctionnalités).
- Correctifs : arrêt du moteur à l'aperçu d'un PDF (rendu sérialisé, redémarrage automatique) ; superficies du terrain
  enregistrées comme nombres ; accents des noms de fichiers conservés ; noms des archives ZIP Windows restitués ;
  libellés de formats géographiques trop longs pour PostgreSQL ; messages réseau compréhensibles.

## 1.1.0 – 27/11/2026
Comparateur de devis : lecture plus sûre des nombres, remarques techniques, optimisation économique à qualité constante.
- Lecture des lignes : les nombres techniques de la désignation (Uw 1,3, Ø 90, EI 30, année…) ne sont plus pris pour une
  quantité ; colonne TVA sans « % » reconnue ; découpage retenu en priorité si quantité × PU = montant, sinon ligne signalée.
- Caractéristiques techniques lues dans les libellés (épaisseur, classe de béton, R, Uw/Ug/Up, λ, diamètre, coupe-feu,
  acoustique, dosage, dimensions, UPEC) et comparées à la DPGF et entre offres.
- Remarques techniques classées (gravité, thème, impact en euros, action recommandée).
- Coût réel probable par offre (coûts cachés), leviers de négociation ciblant la médiane des offres conformes, plancher
  réaliste du lot ; prix anormalement bas et prestations inférieures exclus des cibles.
- Exports Excel, Word, PDF : feuilles « Optimisation », « Leviers de négociation », « Remarques techniques ».
- 13 tests supplémentaires (78 au total, SQLite et PostgreSQL) ; 28 vérifications de bout en bout.

## 1.0.0 – 25/11/2026
Première version.
- 11 modules : tableau de bord, projets et chantiers (phases ESQ→AOR), devis et comparateur, agenda, planning Gantt et météo,
  urbanisme, assistant IA (RAG), documents, clients et entreprises, finances, rapports (PDF, XLSX, DOCX, CSV).
- Extraction des devis : PDF natifs et scannés (OCR), images, XLS/XLSX, CSV, DOC/DOCX, ZIP ; moteur de calcul déterministe ;
  comparateur à 7 statuts avec DPGF et CCTP ; conclusion argumentée (règles, IA facultative).
- Local-first : application Windows (SQLite) synchronisée avec un serveur central (PostgreSQL/PostGIS/pgvector), PWA hors connexion,
  gestion des conflits.
- Sécurité : rôles, isolation par agence, projets confidentiels, chiffrement des secrets, journal d'audit, sauvegardes vérifiées.
- Installateur Windows NSIS (français) et version portable, avec Python et Tesseract OCR embarqués.
