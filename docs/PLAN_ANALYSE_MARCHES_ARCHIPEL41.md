# Archipel 41 — Analyse des marchés et économie de la construction
## Audit de l'existant et plan d'intervention technique

État examiné le 23/12/2026 : dépôt `archipel41Y`, branche de travail `evolution-environnement`, version **1.12.0**
(commit `a5699f9`, 16/12/2026). Aucun fichier du logiciel n'a été modifié pendant cet audit.

---

## 1. Ce que j'ai examiné

| Source | Rôle constaté | Décision proposée |
|---|---|---|
| `archipel41Y`, branche `evolution-environnement` (1.12.0) | Application en service : gestion d'agence complète, dont le module « Devis et marchés » | **Base de travail** : tout s'y intègre |
| `archipel41Y`, branche `main` | État au 09/12 (fusion de la demande n° 3) : 44 commits de retard sur la branche de travail | Ne pas développer dessus |
| `archipel41Y`, branches `comparateur-optimisation`, `installateur-windows`, `propositions-evolutions` | Branches anciennes (27/11), déjà reprises dans la branche de travail | Ne pas y toucher |
| `archipel41` (version 1.1, 24/11) | Première application, consacrée aux offres seules | Source de **modules à récupérer** (§ 3.2) |
| `archipel411` | Dépôt vide | Sans objet |
| `invoice_champs` | Comparateur par lot et croisé des métrés (livré le 19/12) | Logique à **intégrer** dans Archipel 41 (§ 3.3) |

**Tests de référence.** Avant tout travail, j'ai relancé les tests serveur de la 1.12 sur SQLite.
- Un seul test a échoué (`test_optimize.py::test_demo_real_cost_and_levers`), parce que Tesseract (l'OCR) n'était pas installé sur ma machine : le devis scanné de la démonstration n'était donc pas lu.
- Une fois Tesseract installé, la suite complète donne **311 tests, 0 échec, 1 test ignoré**. C'est l'état de référence : chaque phase devra le conserver.
- Le rapport enregistré par la 1.12 (`tests/reports/pytest_sqlite.xml`) indique 310 tests, 0 échec.

---

## 2. Diagnostic : ce qui existe déjà

Archipel 41 n'est pas une maquette. C'est une application de gestion d'agence aboutie :
- un moteur FastAPI, 24 routeurs et environ 370 routes ;
- 63 tables et 15 migrations, toutes réversibles ;
- une interface React/TypeScript ;
- une application Windows (Electron) ;
- des droits vérifiés par rôle, par module et par projet ;
- un journal scellé et des sauvegardes testées.

Le module **Devis et marchés** couvre déjà une part importante de votre cahier des charges. Surtout, il applique déjà vos principes de fond : calcul déterministe, aucune donnée inventée, validation humaine, document original jamais modifié.

### 2.1 Correspondance exigence par exigence

Légende : ● en place · ◐ partiel · ○ absent

| Exigence du cahier des charges | État | Existant (fichier) | Ce qui manque |
|---|---|---|---|
| Import PDF, Excel, Word, images, ZIP | ● | `ai/document_analysis/extract.py` | — |
| OCR des documents scannés | ● | `extract.py` (Tesseract, page par page, avertissement systématique) | Position des mots sur la page |
| Nature de la pièce (devis, facture, situation, avenant…) | ● | `doc_kind.py` (indices cités, validation humaine si doute) | — |
| Lecture des lignes de devis | ● | `quote_parser.py` (tableaux puis texte ; trace de lecture « 4 × 890,00 = 3 560,00 ✓ ») | **Coordonnées de la ligne sur la page** |
| Totaux, TVA, arrondis exacts | ● | `calc.py` (arithmétique décimale, aucun montant calculé par l'IA) | — |
| Exclusions, réserves, variantes, délais, paiement | ● | `quote_parser.py` → table `quotes` | Clauses contractuelles détaillées (§ 3.2) |
| DPGF de référence, exigences CCTP | ● | `specs.py`, tables `dpgf_items`, `cctp_requirements` | Rapprochement fin CCTP ↔ ligne de devis |
| Comparaison par lot, 8 statuts de cellule | ● | `comparator.py` (inclus, exclu, non renseigné, compris ailleurs, option, variante, non comparable, à vérifier) | Voir 2.2 |
| Caractéristiques techniques (épaisseur, R, Uw, dB, classe de béton…) | ● | `values.py` | Règles d'équivalence de performance |
| Coût réel probable, coûts cachés, cible de négociation à la médiane | ● | `optimize.py` | — |
| Recommandations argumentées (constat, source, risque, action, confiance) | ◐ | `advice.py` | Modèle d'observation complet, identifiant unique |
| Validation d'un comparatif (figé, versions sources conservées) | ● | table `comparisons` | — |
| Lots du projet | ◐ | table `lots` (liste à plat) | **Nomenclature hiérarchique**, reconnaissance par le contenu |
| Chaîne marché → avenant → situation → facture → paiement | ◐ | table `finance_entries` (rattachement `parent_id`) | **Lignes de facture**, répartition multi-lots |
| Annotations sur l'original, sans le modifier | ◐ | table `document_annotations` (zone, repère, note ; coordonnées relatives à la page) | Types métier, flèches, **lien avec l'analyse** |
| Aperçu PDF avec surlignage | ◐ | rendu des pages côté serveur, calque d'annotations (`DocViewers.tsx`) | Navigation analyse ↔ ligne exacte |
| Exports PDF, Excel, Word | ● | `services/exports.py` (charte commune 1.12) | Rapport d'analyse complet en 17 parties, annexes annotées |
| IA facultative, garde-fou sur les documents confidentiels | ● | `ai/llm/providers.py` (aucun / Anthropic / compatible OpenAI ; refus d'envoyer un document confidentiel vers un service externe) | — |
| Recherche documentaire | ● | `ai/rag/engine.py` (recherche hybride, calculée sur le poste par défaut) | — |
| Historique, traçabilité des modifications | ● | `audit_logs` scellé, `change_log`, versions de documents | — |
| Base de connaissances réglementaire et technique | ○ | — | Tout |
| Prestations implicites (fenêtre : dépose, calfeutrement…) | ○ | — | Tout |
| Matrice des interfaces entre lots | ○ | — | Tout |
| Registre des risques à critères configurables | ○ | — | Tout |
| Scénarios économiques | ○ | — | Tout |
| Croisé des métrés (diagnostic « métré de référence à vérifier ») | ◐ | écart de quantité par offre (`comparator.py`, `optimize.py`) | Diagnostic croisé, recalage à quantités égales |

### 2.2 Points faibles à corriger, au regard de vos exigences

1. **Traçabilité jusqu'à la ligne exacte : impossible aujourd'hui.** Une ligne de devis connaît sa page (`quote_lines.page`) et son texte brut, mais pas sa position sur la page. On peut donc ouvrir la bonne page, pas surligner la bonne ligne. C'est le **verrou principal** de vos phases 5 et 6, et il se lève dès la phase 1.
2. **Rapprochement des prestations par ressemblance des intitulés.** `comparator.py` apparie les lignes par similarité de mots (seuil 0,52). Une ligne validée à la main avec la DPGF reste prioritaire. C'est contraire à votre règle : « deux prestations ne sont jamais identiques parce que leurs intitulés se ressemblent ». Il faut un contrôle de **comparabilité technique** après l'appariement, qui s'appuiera sur `values.py`, sur les unités et sur des règles par ouvrage. Ce contrôle produira trois verdicts : comparable, comparable sous réserve, non comparable.
3. **Un classement unique à pondération fixe** (prix 50 %, complétude 25 %, risques 15 %, délai 10 %). Vous demandez cinq lectures distinctes : moins-disant, plus conforme, plus complet, moins risqué, meilleur équilibre. Le moins-disant et le mieux-disant ne doivent jamais être confondus.
4. **Aucune provenance par valeur.** On ne sait pas distinguer une valeur extraite, calculée, interprétée par l'IA, confirmée, estimée ou non disponible. Aujourd'hui, seuls `confidence` et `corrected` existent.
5. **Les factures ne sont lues qu'en en-tête.** Une `finance_entry` porte un montant global et un lot. Une facture plomberie + chauffage serait donc affectée à un seul lot, ce que vous interdisez.
6. **Les annotations ne sont pas reliées aux analyses.** Il n'y a ni identifiant d'observation, ni type (erreur, omission, prix suspect, question, validé…), ni flèche.
7. **Dépôt public.** `archipel41Y` est public sur GitHub. Le code ne contient aucun secret : l'audit 1.11 l'a vérifié. Mais aucun devis réel d'entreprise ne doit y être déposé, ni comme jeu d'essai, ni dans un rapport de test. Le passage du dépôt en privé est à envisager (décision n° 2).

---

## 3. Composants réutilisables

### 3.1 Dans Archipel 41 1.12 (conservés tels quels, étendus)
`extract.py`, `quote_parser.py`, `calc.py`, `numbers.py`, `values.py`, `doc_kind.py`, `specs.py`, `comparator.py`, `optimize.py`, `advice.py`, `ai/llm`, `ai/rag`, `services/exports.py`, l'aperçu PDF et son calque d'annotations, les droits, le journal et la synchronisation. **Aucun de ces modules n'est remplacé** : ils reçoivent des champs et des fonctions supplémentaires, et leurs tests actuels doivent continuer de réussir.

### 3.2 Dans Archipel 41 1.1 (absents de la 1.12, à porter)
| Module 1.1 | Apport |
|---|---|
| `engine/lexicon.py` | Familles de prestations et 21 catégories de lots reconnues par mots-clés : **point de départ du moteur de reconnaissance des lots** |
| `engine/market.py` | Références de prix à sources typées (marché documenté, bibliothèque importée, historique, estimation indicative), jamais confondues |
| `engine/contract.py` | 12 clauses repérées (validité, retenue de garantie, décennale, révision des prix, pénalités, garanties…) ; « Information non communiquée » sinon |
| `engine/conclusions.py` | Conclusions bâties sur des **faits numérotés** (F1, F2…) : l'IA peut reformuler, jamais ajouter. C'est la bonne base du moteur de raisonnement |
| `engine/technical.py` | Matériaux, marques, normes et garanties cités, en complément de `values.py` |

### 3.3 Dans `invoice_champs`
Le **croisé des métrés** : diagnostic « métré de référence à vérifier », « écart isolé » ou « écarts partagés ». S'y ajoute le **recalage** : chaque offre est recalculée sur les quantités de référence, et une omission est valorisée au PU médian. Ces deux fonctions complètent `optimize.py` ; je les porterai sous forme de fonctions testées.

### 3.4 Dans la page « Analyse des offres » (`analyse-offres.html`)
C'est une page autonome qui produit un rapport d'analyse des offres en 6 sections. Elle stocke ses données dans le navigateur et confie la lecture des devis à Claude.

**À reprendre dans Archipel 41 :**

| Élément | Destination |
|---|---|
| Structure du rapport : vue d'ensemble, du moins-disant au budget probable, comparaison lot par lot, synthèse par entreprise, décisions et prochaines étapes, questions aux entreprises | Phase 6 : socle du rapport de synthèse destiné au maître d'ouvrage, à côté du rapport détaillé en 17 parties |
| **Budget plancher** (cumul des moins-disants) et **budget probable** (offres ramenées au même périmètre) | Phase 3 : à partir de `optimize.py`, qui calcule déjà le coût réel probable par offre |
| Trois décisions par lot : Retenir, Retenir sous réserve, À départager | Phase 3 : statut proposé par des règles explicites, validé par une personne |
| Courrier de questions, un par entreprise, regroupant tous ses lots | Phase 6 : export Word à la charte |
| Graphique en barres empilées par chapitre, avec la part « à ajouter » hachurée | Phase 6 |
| Formats absents de la 1.12 : photos HEIC d'iPhone, e-mails `.eml` avec pièces jointes, RTF, OpenDocument (`.odt`, `.ods`), prise de photo depuis un téléphone | Phase 1 |
| Contrôle arithmétique (ligne, somme, TVA, HT + TVA = TTC) | Déjà couvert par `calc.py` et le module Devis |

**À ne pas reprendre tel quel, car contraire à vos exigences :**
1. **Des montants sont produits par l'IA.** La page demande à Claude de chiffrer les postes manquants, les prestations hors périmètre et la répartition par chapitre. Elle lui fait aussi choisir l'offre de référence et rendre le verdict de conformité. Dans Archipel 41, ces montants seront calculés par des fonctions déterministes (PU médian, PU d'une offre nommée, estimation), chacun avec sa base. L'IA ne fera que les rédiger.
2. **Les scans et les photos sont transcrits par un service externe.** Les pages en image sont envoyées à Claude. Archipel 41 les lit sur le poste avec Tesseract, et respecte son garde-fou : aucun document confidentiel n'est envoyé à l'extérieur.
3. **Le stockage reste dans le navigateur.** Il n'y a ni base partagée, ni droits, ni journal, ni lien avec les lots, les entreprises et les documents du projet.
4. **Les bibliothèques sont chargées depuis Internet** (jsDelivr). Sans connexion, l'import ne fonctionne pas.
5. **Aucune source n'est rattachée aux constats** : ni page ni ligne.

---

## 4. Architecture d'intégration proposée

### 4.1 Principes
- **Une seule application.** Tout entre dans Archipel 41 et partage les mêmes identifiants : projet, lot, entreprise, document, devis, facture. Pas de seconde application.
- **Aucun module existant n'est détruit, déplacé ni renommé.** Le schéma évolue par migrations réversibles (0016 et suivantes), testées sur SQLite et sur PostgreSQL, comme les 15 précédentes.
- **Le calcul est déterministe, l'IA n'assiste que l'interprétation.** Quantités, totaux, TVA et écarts restent dans `calc.py` et dans les nouvelles fonctions de calcul. L'IA, facultative et « aucun » par défaut, peut seulement trois choses :
  - proposer un classement de ligne ;
  - proposer un rapprochement sémantique ;
  - reformuler des faits établis.
  Chaque proposition de l'IA est marquée « interprétée par l'IA » et soumise à validation.
- **Rien n'est conclu sans source.** Une observation sans source ne peut pas être enregistrée : la règle est appliquée dans le code et vérifiée par un test.

### 4.2 Les huit moteurs et leur emplacement

| Moteur demandé | Emplacement | Base existante |
|---|---|---|
| 1. Documentaire | `web/backend/app/services/documents.py` + `ai/document_analysis/extract.py` | existant, ajout des coordonnées |
| 2. OCR | `extract.py` (Tesseract : mots et positions) | existant, ajout des positions |
| 3. Reconnaissance des lots | **nouveau** `ai/analysis/lots.py` + référentiel de lots configurable | lexique 1.1 |
| 4. Comparaison économique | `comparator.py`, `optimize.py`, **nouveau** `ai/analysis/metres.py` | existant + croisé des métrés |
| 5. Analyse technique | `values.py` + **nouveau** `ai/analysis/technique.py` (comparabilité, prestations implicites, interfaces) | existant + règles |
| 6. Réglementaire | **nouveau** `ai/analysis/references.py` + base de références | — |
| 7. Raisonnement (3 niveaux et croisement) | **nouveau** `ai/analysis/raisonnement.py` | faits numérotés de la 1.1, `advice.py` |
| 8. Rapports | `services/exports.py` + **nouveau** `services/rapport_analyse.py` | charte des exports 1.12 |

Les nouveaux moteurs vont dans un dossier `ai/analysis/`, à côté de `ai/document_analysis/` (qui reste intact). Ce sont des fonctions pures, testables sans base de données ni écran, comme les modules actuels.

### 4.3 Données nouvelles (migrations 0016 et suivantes)

| Table ou champ | Contenu |
|---|---|
| `quote_lines` + champs | `bbox` (position relative 0–1 sur la page), `lot_node_id`, `provenance` (extrait / calculé / IA / confirmé / estimé / non disponible), `classification_confidence` |
| `lot_nodes` | Nomenclature Projet → Lot → Sous-lot → Poste → Sous-poste → Prestation, par projet. Rattachée à la table `lots` existante, qui reste la référence des lots |
| `analysis_observations` | Identifiant unique (A41-OBS-…), niveau (1, 2, 3), nature (erreur certaine, incohérence probable, omission possible, différence de présentation, hypothèse, optimisation), observation, contexte, analyses technique et économique, risque, recommandation, question à l'entreprise, confiance, calculs, hypothèses, informations manquantes, **sources** (document, version, page, position, ligne, lot, poste), statut de validation |
| `document_annotations` + champs | `observation_id`, type métier (erreur, omission, prix suspect, question, recommandation, validé, à vérifier), flèche (point de départ et d'arrivée). Le fichier original reste intact |
| `invoice_lines` | Lignes de facture et de situation : lot affecté, ligne de devis ou de marché correspondante, position sur la page |
| `kb_references` | Références (loi, décret, DTU, NF, EN, Eurocode, avis technique…) : intitulé, numéro, version, date, domaine, statut (vérifiée, à vérifier, remplacée…), source vérifiable. **Métadonnées seulement**, aucun texte normatif protégé |
| `kb_rules` | Règles techniques de l'agence : prestations implicites par ouvrage, interfaces, unités attendues, critères de risque. Livrées dans des fichiers JSON versionnés et mises à jour sans reconstruire l'application |
| `risk_register`, `risk_criteria` | Registre des risques ; probabilité × gravité selon une grille **configurable** |
| `scenarios`, `scenario_choices` | Scénarios séparés des données d'origine, qui ne sont jamais modifiées |

### 4.4 Dépendances
**Aucune bibliothèque nouvelle n'est nécessaire pour les phases 1 à 6.**
- `pdfplumber` (déjà présent) donne la position des mots.
- `pytesseract.image_to_data` (déjà présent) donne celle des mots lus par OCR.
- Les extraits annotés des annexes se dessinent avec `pypdfium2` et `Pillow` (déjà présents).
- Les rapports utilisent ReportLab, openpyxl et python-docx (déjà présents).
- Les flèches de l'interface se dessinent en SVG, sans bibliothèque.

Pré-requis inchangé : Tesseract avec la langue française sur le poste ou le serveur, pour les scans.

---

## 5. Plan d'intervention par phase

Chaque phase suit le même cycle : développer, tester, corriger, documenter, relancer **tous** les tests existants (serveur SQLite et PostgreSQL, navigateur), puis consigner les résultats dans `tests/reports`. Une phase n'est close qu'avec zéro régression.

**Avancement** (détail dans `CHANGELOG.md`)

| Phase | État |
|---|---|
| 0 — Socle commun | Livrée sur `analyse-marches` : observations sourcées (migration 0016), jeu fictif et chargeur, 21 tests |
| 1 — Import, OCR et extraction | Livrée : position de chaque ligne (contrôlée sur 242 lignes du jeu), provenance par valeur, pages illisibles, clauses, formats eml / RTF / ODT / ODS / photo (HEIC si `pillow-heif` présent), migration 0017 |
| 2 — Reconnaissance des lots et des prestations | Livrée : classement de chaque ligne par son contenu (0 ligne mal classée sans validation sur le jeu ; devis tous corps d'état : 42 lignes sur 51 classées seules, toutes justes), file « À valider » avec raccourcis et annulation, référentiel des lots par projet, migration 0018 |
| 3 — Comparaison économique et technique | Livrée : comparabilité technique par poste (13 points d'examen pour les doublages), confrontation au CCTP avec pages et R = e / λ, croisé des métrés et recalage, budgets plancher et probable, cinq lectures, décision proposée par règles puis validée par une personne (onglet « Décision ») ; recette « doublages A / B / C » : offres non comparables en l'état, précisions demandées ; pas de migration |
| 4 — Factures, situations et répartition multi-lots | Livrée : lecture ligne par ligne des pièces financières avec mentions et pages (migration 0019), contrôles « à examiner » (calculs, TVA, pièces contractuelles, situations, retenue, acomptes, doublons, chevauchements), répartition par lot et une écriture par lot au suivi financier, chaîne offre → marché → avenants → situations → factures → solde ; recette : facture F-2027-014 répartie 6 940,00 € (lot 07) / 7 310,00 € (lot 08), chevauchements signalés |
| 5 — Annotation visuelle et traçabilité bidirectionnelle | Livrée : observations proposées par l'analyse (devis, comparaisons de lots, pièces financières), chacune avec sa source (version, page, position) ; annotations métier proposées « à valider » ; une annotation porte une ou plusieurs observations ; onglet « Observations » traité au clavier, avec annulation ; panneau source qui ouvre la bonne page et surligne la ligne ; « à revoir » sur une nouvelle version ; migration 0020 ; recette navigateur sur 20 observations dans les deux sens |
| 6 — Rapports PDF, Excel et Word | Livrée : rapport général en 17 parties, rapport par lot, rapport technique par lot en 18 parties, synthèse pour le maître d'ouvrage, courriers de questions (un par entreprise, tous ses lots) ; chaque remarque porte le numéro de son observation et sa source (document, version, page, ligne), cliquable vers l'application ; annexes : extraits annotés des pièces, dessinés sur une copie ; graphique du moins-disant au budget probable ; recette automatique : chaque numéro cité retrouve sa ligne d'origine |
| 7 — Scénarios, trois niveaux et expertise technique | Livrée : base de connaissances second œuvre (prestations implicites, matrice des interfaces et des responsabilités, registre des risques, dépendances de planning, sans norme ni DTU) ; trois niveaux en vues 1 à 4, chaque élément typé (fait, calcul, interprétation, hypothèse, estimation, recommandation, point à valider) et relié à la ligne exacte du devis ; prix annoncé, coût estimé, coût potentiel ; trois scénarios livrés d'office et scénarios personnalisés (migration 0021) ; rapports de la phase 6 complétés ; recette « isolation à 65 / 78 / 85 €/m² » |

### Phase 0 — Socle commun (préalable)
- Jeu de données fictif réaliste :
  - un projet de 11 lots et 4 à 5 entreprises par lot ;
  - des devis en PDF natif, en PDF scanné et en Excel ;
  - des anomalies volontaires : erreurs de calcul, omissions, doublons, unités fausses, métré de référence faux, offre anormalement basse ;
  - une facture plomberie + chauffage et une chaîne marché → avenant → situations.
- Modèle d'observation et de provenance (`analysis_observations`) et règle « pas d'observation sans source », vérifiée par un test.
- **Recette :** jeu chargé par un script ; tests existants inchangés et réussis.

### Phase 1 — Import, OCR et extraction
- Position (bbox) de chaque ligne extraite : texte natif, OCR et tableaux.
- Provenance de chaque valeur. Pages illisibles signalées une à une.
- Lecture de la TVA, du TTC, des observations et des conditions ; clauses contractuelles (module 1.1).
- Formats supplémentaires repris de la page « Analyse des offres » : HEIC, `.eml` avec pièces jointes, RTF, `.odt`, `.ods`, photo prise au téléphone.
- **Recette :** sur le jeu fictif, chaque ligne extraite retrouve sa position (contrôle automatique : le texte lu dans la zone correspond à la ligne) ; aucun montant inventé sur les pages vides.

### Phase 2 — Reconnaissance des lots et des prestations
- Référentiel de lots configurable par projet ; nomenclature hiérarchique.
- Classement de chaque ligne par son **contenu** (lexique, unités, caractéristiques), avec un niveau de confiance. En dessous du seuil, la ligne va dans la file « À valider ».
- Prestations communes à plusieurs lots, prestations sans lot, descriptions ambiguës.
- **Recette :** taux de bon classement mesuré sur le jeu fictif ; aucune ligne incertaine classée sans validation.

### Phase 3 — Comparaison économique et technique
- Contrôle de comparabilité technique après l'appariement (épaisseurs, matériaux, performances, unités, périmètre). Deux intitulés semblables ne suffisent plus.
- Croisé des métrés et recalage (logique `invoice_champs`).
- Les **cinq lectures distinctes** (moins-disant, plus conforme, plus complet, moins risqué, meilleur équilibre), chacune avec son explication et sa confiance.
- Confrontation au CCTP : prescription retrouvée (page), proposition retrouvée (page), écart calculé, R = e / λ quand les données existent, demande de clarification rédigée. Pas de non-conformité définitive si une équivalence de performance reste possible.
- **Recette :** le cas « doublages A / B / C » de votre cahier des charges donne la conclusion attendue : offres non comparables en l'état, précisions demandées.

### Phase 4 — Factures, situations et répartition multi-lots
- Lecture ligne par ligne ; affectation de chaque ligne à son lot ; document original conservé.
- Chaîne devis → offre retenue → marché → avenants → situations → factures → solde, ligne par ligne.
- Contrôles :
  - quantités ;
  - prix unitaires ;
  - TVA ;
  - acomptes ;
  - retenues ;
  - situations antérieures ;
  - doublons ;
  - prestations facturées absentes des pièces contractuelles, toujours formulées « à examiner », jamais « irrégulières ».
- **Recette :** la facture plomberie + chauffage du jeu fictif est répartie entre ses lots ; les chevauchements sont signalés.

### Phase 5 — Annotation visuelle et traçabilité bidirectionnelle
- Types d'annotation métier et flèches ; chaque annotation liée à une observation, chaque observation liée à ses annotations.
- Clic sur une observation → ouverture du document, bonne page, ligne surlignée, commentaire affiché. Clic sur une annotation → analyse correspondante.
- Annotations proposées par l'analyse en « à valider » ; rien n'est posé définitivement sans accord.
- Comportement détaillé des écrans (navigation vers la source, file « À valider », import, annotation, décision, scénarios) : voir `INTERACTIONS_ANALYSE_MARCHES.md`, qui s'applique aussi aux phases 1 à 4 et 7.
- **Recette :** parcours navigateur automatisé, dans les deux sens, sur 20 observations du jeu fictif.

### Phase 6 — Rapports PDF, Excel et Word
- Rapport général en 17 parties, rapport par lot, rapport technique par lot (18 parties).
- Rapport de synthèse pour le maître d'ouvrage, sur le modèle de la page « Analyse des offres » : budget plancher et budget probable, décision par lot, synthèse par entreprise, prochaines étapes, et un courrier de questions par entreprise.
- Annexes : extraits des devis avec surlignages, cadres, flèches et numéros d'observation.
- Chaque remarque renvoie à sa source (document, page, ligne).
- **Recette :** rapport du jeu fictif généré ; chaque numéro d'observation du rapport retrouve sa ligne d'origine (contrôle automatique).

### Phase 7 — Scénarios, raisonnement à trois niveaux et expertise technique approfondie
- Scénarios :
  - changer d'entreprise ;
  - regrouper des lots ;
  - retirer une option ou ajouter un oubli ;
  - modifier une quantité ;
  - comparer des variantes ;
  - simuler une hausse des prix.
  Trois scénarios sont livrés d'office : économique, équilibré, qualitatif. Les données d'origine restent intactes.
- Moteur de croisement des trois niveaux (documentaire, technique, stratégique), avec ses vues 1 à 4.
- Base de connaissances par corps d'état :
  - prestations implicites, classées inclus / exclu / non identifié / à confirmer / sans objet ;
  - matrice des interfaces et des responsabilités ;
  - registre des risques ;
  - dépendances de planning.
- **Recette :** le cas « isolation à 65 / 78 / 85 €/m² » produit le raisonnement en trois niveaux de votre cahier des charges, à partir des seuls faits présents dans les documents.

> Je recommande de livrer la base de connaissances **par corps d'état, au fil des phases 2, 3 et 7** : d'abord le second œuvre (isolation, doublage, cloisons, menuiseries), puis les autres lots.

---

## 6. Limites à connaître dès maintenant

- **Normes et DTU.** Leurs textes sont protégés (AFNOR, CSTB). La base enregistre leurs références : numéro, version, date et source. Elle ne contient pas leur contenu, et chaque référence reste « à vérifier » tant que l'agence ne l'a pas confirmée. Je n'inventerai aucun numéro ni aucune prescription.
- **Textes réglementaires.** Légifrance est accessible par l'API PISTE, déjà utilisée par le module Urbanisme, avec les identifiants de l'agence. Je ne peux pas l'interroger depuis mon environnement de développement.
- **OCR.** La lecture d'un scan dépend de sa qualité. Un montant lu par OCR reste « extrait, à vérifier » tant qu'il n'est pas confirmé.
- **Plans scannés.** Aucune dimension n'en sera tirée automatiquement sans contrôle de l'échelle, comme vous le demandez.
- **Ampleur.** C'est un chantier de plusieurs sessions de travail par phase. Je livrerai phase par phase, chaque fois en état de marche et testée.

---

## 7. Décisions qui vous reviennent avant de commencer

1. **Branche de travail.** Je propose de partir de `evolution-environnement` (1.12.0), sur une nouvelle branche `analyse-marches`. Je ne toucherai ni à `main`, ni aux autres branches.
2. **Visibilité du dépôt.** Je recommande de passer `archipel41Y` en privé avant d'y travailler sur des cas réels. Seul vous pouvez le faire, dans les réglages GitHub du dépôt.
3. **Accès en écriture.** Pour pousser la branche, j'aurai besoin de rattacher `archipel41Y` à cette session avec les droits d'écriture. Je ne l'ai rattaché qu'en lecture.
4. **IA.** Je propose de garder « aucun » par défaut : tout fonctionne sans IA. L'IA (Anthropic, Mistral ou un modèle local) ne sert alors qu'à proposer des classements et à reformuler. Les devis peuvent-ils quitter l'agence vers un service externe, ou faut-il s'en tenir à un modèle local ?
5. **Documents réels.** Pour éprouver les phases 1 à 4, il me faudra quelques devis et factures réels. Ils resteront hors du dépôt.
