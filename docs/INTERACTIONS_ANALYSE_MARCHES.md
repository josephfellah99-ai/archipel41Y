# Archipel 41 — Analyse des marchés
## Spécification des interactions

Complète le plan d'intervention (`PLAN_ANALYSE_MARCHES_ARCHIPEL41.md`). Ce document décrit le **comportement** des écrans du module : ce que l'utilisateur déclenche, les règles appliquées, ce qu'il voit en retour. Il ne décrit pas leur apparence, qui suit la charte actuelle d'Archipel 41.

Base examinée : `pages/Quotes.tsx`, `components/DocViewers.tsx`, `pages/Documents.tsx`, `components/Layout.tsx` et `components/ui.tsx` (version 1.12.0).

---

## 1. Posture et utilisateurs

**Posture souveraine.** L'économiste ou le chef de projet passe des heures sur un même lot : il lit les devis, corrige, compare, puis rédige. L'écran doit donc être **dense**, utilisable **au clavier**, et ne jamais l'interrompre sans raison.

**Utilisateur visé : l'intermédiaire régulier.** Il connaît le métier et le logiciel, mais pas chaque raccourci.
- Chaque action a un bouton visible.
- Les actions fréquentes ont aussi un raccourci clavier, rappelé dans l'infobulle du bouton et dans la palette de commandes (Ctrl K, déjà en place).
- Les réglages avancés (seuils, pondérations, critères de risque) restent repliés tant qu'on ne les ouvre pas.

**Deuxième public : le maître d'ouvrage**, qui lit les rapports sans manipuler l'application. Il est servi par les exports, pas par les écrans.

---

## 2. Le parcours type : « analyser un lot »

| Moment | Ce que vit l'utilisateur | Réponse du produit |
|---|---|---|
| Point de départ | Il ouvre le lot : estimation, DPGF, CCTP | En-tête du lot : offres reçues, offres à vérifier, budget plancher |
| Déclencheur | Les devis arrivent (PDF, scans, Excel, e-mails) | Dépôt groupé ; chaque fichier affiche son propre état d'avancement |
| Montée | Extraction, contrôle des lignes, rattachement à la DPGF | File « À valider » : seules les lignes incertaines demandent une action |
| Point de tension | Lignes non comparables, postes manquants, métré de référence douteux | Chaque difficulté devient une observation sourcée, avec la question à poser |
| **Point culminant** | **Vue de décision du lot** : budget plancher, budget probable, cinq lectures, décision proposée | Chaque chiffre s'ouvre sur sa source en un clic |
| Fin | Rapport généré, courrier de questions prêt, décision validée et figée | Récapitulatif de ce qui est validé et de ce qui reste ouvert |

On retient d'une tâche son moment fort et sa fin (règle pic-fin). L'effort de conception va donc d'abord à la **vue de décision** et à l'**écran de fin**, pas aux étapes intermédiaires.

---

## 3. Audit de l'existant

### À conserver (comportements déjà justes)

| Comportement | Où |
|---|---|
| Une saisie non enregistrée n'est jamais écrasée par un rechargement. Un bandeau propose de charger la version récente | `QuoteReview` |
| Conflit d'enregistrement (409) : message clair et rechargement | `QuoteReview` |
| « Valider » est désactivé tant que les corrections ne sont pas enregistrées ou que la nature de la pièce n'est pas confirmée | `QuoteReview` |
| Lien « remplace l'offre du… » réversible par « Défaire ce lien », sans boîte de confirmation | `QuoteReview` |
| Lignes peu fiables (confiance < 70 %) surlignées tant qu'elles ne sont pas corrigées | `QuoteReview` |
| Le choix « règles / IA » dit ce qui quitte l'agence | `Quotes` |
| États vides qui expliquent quoi faire | `Empty` |
| Animations désactivées si le poste le demande (`motion-reduce`) | `Layout` |
| Palette de commandes Ctrl K | `Layout` |

### À améliorer

| Constat | Effet sur l'utilisateur | Correction |
|---|---|---|
| L'aperçu montre le document entier, sans aller à la page ni à la ligne | L'utilisateur fait défiler pour retrouver la ligne : effort de navigation et de mémoire | Navigation vers la source (§ 4.1) |
| Le texte brut d'une ligne ne s'affiche qu'au survol de la souris (`title`) | Inaccessible au clavier et sur écran tactile | Panneau « Source » de la ligne sélectionnée |
| La raison d'un bouton désactivé n'est donnée qu'en infobulle | Invisible au clavier et au toucher | Raison écrite sous le bouton |
| L'import de plusieurs fichiers est un seul appel, avec un seul message | Pas d'avancement par fichier ni d'annulation ; on ne sait pas lequel échoue | Import par file d'attente (§ 4.3) |
| L'annotation ne se dessine qu'à la souris, et le mode reste actif après usage | Impossible au toucher ou au clavier ; les clics suivants créent des annotations par erreur | Outil à usage unique, Échap pour annuler (§ 4.5) |
| Le busy est global (`setBusy`) | Tout l'écran se bloque pour une seule action | États de chargement par composant |

---

## 4. Microinteractions principales

Chaque fiche suit le même schéma : déclencheur, règles, retour visuel, boucles et modes.

### 4.1 Aller de l'analyse à la source, et de la source à l'analyse

C'est l'interaction qui porte votre exigence de traçabilité.

**Déclencheurs**
- Clic, ou Entrée, sur la référence d'une observation (« Devis Durand, p. 2, l. 14 »).
- Clic sur un chiffre de la vue de décision ou du comparatif.
- Clic sur une annotation dans le document.

**Règles**
- De l'analyse vers le document :
  - le document s'ouvre dans le panneau latéral, **dans la version citée** par l'observation ;
  - il défile jusqu'à la page ;
  - la zone de la ligne est mise en évidence.
- Si la version citée n'est plus la dernière, un bandeau le dit : « Observation établie sur la version 1 ; une version 2 existe ». L'observation passe à « à revoir ». Le document n'est jamais remplacé en silence.
- Du document vers l'analyse : clic sur une annotation → l'observation liée s'ouvre dans la liste. S'il y en a plusieurs, elles s'affichent toutes, sans choix arbitraire.
- Ligne sans position (extraction ancienne, tableur) : la page s'ouvre, avec la mention « position non disponible ; texte lu : … ». La ligne n'est jamais surlignée au hasard.
- Un chiffre calculé ouvre d'abord **sa formule** (« 120 m² × 52,00 € = 6 240,00 € »), puis ses opérandes, chacun avec sa source.

**Retour visuel**
- Surlignage pendant 2 secondes, qui reste ensuite sous forme de contour ; sans animation si le poste le demande.
- Le fil « Lot 05 › Durand › p. 2 › l. 14 » indique où l'on se trouve.
- Alt + ← revient à l'endroit d'où l'on vient : la liste et sa position de défilement sont conservées.

**Boucles et modes**
- Aucun mode.
- Les dernières sources consultées sont mémorisées par lot, pour qu'on puisse y revenir.

### 4.2 Trier la file « À valider »

Ce qui demande un avis humain passe ici :
- lignes rattachées à un lot avec une confiance faible ;
- valeurs lues par OCR ou proposées par l'IA ;
- annotations proposées par l'analyse ;
- décisions de lot proposées.

**Déclencheurs**
- Ouverture de la file : son compteur est affiché dans l'onglet du lot, pour qu'on voie son état sans l'ouvrir.
- Raccourcis : J / K pour l'élément suivant ou précédent ; A pour accepter ; C pour corriger ; R pour rejeter ; S pour passer.

**Règles**
- Chaque élément montre côte à côte :
  - la proposition ;
  - sa provenance (extrait, calculé, IA…) ;
  - sa confiance ;
  - **l'extrait du document source**.
- On ne valide qu'après avoir vu la source : l'extrait s'affiche avec l'élément, sans clic supplémentaire.
- Accepter ou rejeter ne demande **aucune confirmation**. Un bandeau « Accepté — Annuler (Ctrl Z) » reste visible 10 secondes, et l'historique du lot permet d'annuler plus tard.
- Corriger ouvre l'édition sur place. La valeur passe alors à « confirmé », avec l'auteur et la date.
- Validation en lot : seulement pour des éléments de même nature et au-dessus d'un seuil de confiance réglable. Le nombre est annoncé avant : « Accepter les 12 lignes classées en lot 05 (confiance ≥ 90 %) ».
- **Jamais de validation en lot pour une décision d'attribution ni une non-conformité.**

**Retour visuel**
- L'élément traité sort de la file. Le compteur diminue.
- File vide : « Tout est validé pour ce lot », avec un lien vers la vue de décision.

**Boucles et modes**
- La file retient où l'on s'est arrêté.
- Les corrections répétées alimentent les propositions suivantes (même entreprise, même libellé), qui restent des propositions.

### 4.3 Importer et extraire

**Déclencheurs**
- Dépôt de fichiers, sélection, ou photo prise au téléphone.
- E-mail `.eml` ou archive ZIP : chaque pièce jointe devient un élément.

**Règles**
- Chaque fichier entre dans une file et passe par des états propres (§ 5.1).
- Un fichier en erreur n'arrête pas les autres.
- L'extraction peut prendre de 1 à 60 s par fichier. Elle tourne donc en arrière-plan : l'utilisateur peut continuer à travailler, et le bandeau d'avancement reste en haut du lot.
- Chaque fichier peut être annulé tant qu'il n'est pas terminé.
- Page illisible : elle est signalée une à une (« p. 3 : OCR de faible qualité ») et ne produit aucun montant.
- Doublon (même empreinte sha256) : « Ce fichier est déjà importé le 12/12, devis Durand ». On propose de l'ouvrir, pas de le réimporter.

**Retour visuel**
- Délais :
  - **plus d'1 s** : le fichier affiche « Lecture p. 2 / 6 » ;
  - **plus de 10 s** : une estimation du temps restant et une notification à la fin.
- Fin de file : récapitulatif « 4 devis lus, 1 à vérifier (scan p. 3), 1 pièce orientée vers le suivi financier ».

### 4.4 Voir d'où vient une valeur

**Déclencheur.** Toute valeur affichée dans le comparatif, les fiches et les rapports.

**Règles**
- Six provenances, chacune avec une marque fixe, toujours la même :

| Provenance | Marque |
|---|---|
| Extrait | aucune (cas normal) |
| Calculé | ƒ |
| Interprété par l'IA | IA, valeur en italique |
| Confirmé | ✓ |
| Estimé | ≈ |
| Non disponible | « non renseigné », jamais 0 |

- La marque est un texte court, pas seulement une couleur : elle reste lisible à l'impression et pour les daltoniens.
- Une valeur non disponible n'entre dans aucun total. Le total le dit : « 3 postes non chiffrés ».
- Une valeur « IA » ou « estimé » ne peut pas entrer dans un total validé sans avoir été confirmée.

**Retour visuel.** Focus ou survol sur la valeur : un panneau « Source » donne le document, la page, la ligne, l'auteur de la confirmation et la formule.

### 4.5 Annoter un document

**Déclencheurs**
- Barre d'outils de l'aperçu, choix du type d'annotation :
  - zone ;
  - repère ;
  - flèche ;
  - surlignage ;
  - erreur ;
  - omission ;
  - prix suspect ;
  - question ;
  - validé ;
  - à vérifier.
- Raccourcis : N pour une note, Z pour une zone, F pour une flèche.

**Règles**
- **Outil à usage unique** : après une annotation, l'outil revient à la sélection. L'aperçu actuel, lui, reste en mode dessin.
- Échap annule le tracé en cours.
- Une annotation est toujours rattachée à une observation : existante (choisie dans une liste) ou nouvelle (créée en même temps, avec sa source déjà remplie).
- Saisie au toucher par les événements pointeur. Au clavier : « Annoter la ligne sélectionnée » pose la zone sur la position connue de la ligne.
- Les annotations proposées par l'analyse s'affichent **en pointillés**, avec l'état « à valider ». Elles ne deviennent définitives qu'après acceptation dans la file.
- Le fichier original n'est jamais modifié. L'export « avec annotations » est un nouveau fichier.

**Retour visuel**
- Le tracé suit le doigt ou la souris en temps réel.
- Numéro d'observation affiché sur le cadre ; la couleur dépend du type ; l'icône s'ajoute à la couleur.

### 4.6 Valider la décision d'un lot

**Déclencheur.** « Préparer la décision », dans la vue de décision.

**Règles**
- Le moteur propose un statut : Retenir, Retenir sous réserve, ou À départager. Il le justifie par les **règles déclenchées**, lisibles, par exemple : « écart entre les deux premières offres < 5 % » ou « 2 postes manquants valorisés ».
- Les cinq lectures restent séparées :
  - moins-disant ;
  - plus conforme ;
  - plus complet ;
  - moins risqué ;
  - meilleur équilibre.
  Si la même entreprise est en tête de plusieurs lectures, chaque lecture la nomme quand même.
- Valider exige :
  - que la file « À valider » du lot soit vide, **ou** qu'un motif écrit justifie de passer outre ;
  - un nom et une date, enregistrés au journal.
- La décision validée **fige** le comparatif : versions des documents, valeurs, règles. Une nouvelle pièce arrivée ensuite ne la modifie pas : elle signale « nouvelle pièce reçue après la décision ».
- C'est la seule action du module qui demande une confirmation. Elle est engageante et ne s'annule pas en un clic : on la rouvre par « Rouvrir la décision », avec un motif.

**Retour visuel.** Écran de fin du lot :
- décision ;
- budget retenu ;
- réserves à lever ;
- questions prêtes à envoyer ;
- lien vers le rapport.

### 4.7 Travailler un scénario

**Déclencheur.** « Nouveau scénario » depuis la vue de décision. Exemples : changer d'entreprise, retirer une option, modifier une quantité.

**Règles**
- Le scénario est un **mode**, le seul du module. Il doit donc se voir en permanence : bandeau coloré « Scénario : Équilibré — les données d'origine ne sont pas modifiées », et nom du scénario dans le fil.
- Les changements portent sur une copie : la base n'est jamais touchée.
- Chaque chiffre modifié affiche son écart avec la référence (« 22 505 € → 21 380 €, −1 125 € »).
- On sort du mode par « Quitter le scénario » ou Échap. Le scénario est enregistré automatiquement.

**Retour visuel.** Le tableau de comparaison des scénarios montre côte à côte la référence et 1 à 3 scénarios.

---

## 5. Machines à états

### 5.1 Fichier importé
```
[En file] → [Lecture] → [OCR p. n/N] → [Extraction] → [À vérifier] → [Vérifié]
     │          │            │              │
     └─annuler──┴────────────┴──────────────┴──→ [Annulé]
[Lecture | OCR | Extraction] --échec--> [Erreur] --relancer--> [En file]
[Lecture] --même sha256--> [Doublon] --ouvrir l'existant-->
```
Interdit : valider un fichier « En file » ou « Erreur ».

### 5.2 Observation
```
[Proposée] --accepter--> [Validée] --résoudre (réponse de l'entreprise)--> [Résolue]
     │                       │
     └--rejeter--> [Rejetée] └--nouvelle version du document source--> [À revoir] --revoir--> [Validée | Rejetée]
```
Une observation sans source ne peut pas atteindre « Proposée » : c'est la règle du serveur, et l'écran n'offre pas de bouton pour la contourner.

### 5.3 Décision de lot
```
[Brouillon] --préparer--> [Proposée] --valider (nom, date)--> [Validée, figée]
                                                         --rouvrir (motif)--> [Brouillon]
```

---

## 6. Inventaire des états à dessiner

| Composant | Défaut | Survol / focus | Chargement | Vide | Erreur | Particuliers |
|---|---|---|---|---|---|---|
| Ligne du comparatif | ✓ | ✓, focus visible 2 px | squelette | « non renseigné » | ligne en rouge + motif | sélectionnée ; source ouverte ; non comparable |
| Carte d'observation | ✓ | ✓ | — | « Aucune observation pour ce lot » + action | source introuvable | proposée (pointillés) ; à revoir ; résolue (atténuée) |
| Annotation | ✓ | ✓ | — | — | position perdue | proposée ; mise en évidence ; résolue |
| File « À valider » | ✓ | ✓ | squelette | « Tout est validé » | — | traitement en lot |
| Fichier importé | voir § 5.1 | | | | | doublon ; annulé |
| Bouton désactivé | — | — | — | — | — | **raison écrite sous le bouton** |

---

## 7. Raccourcis clavier

| Raccourci | Action | Portée |
|---|---|---|
| Ctrl K | Palette de commandes (existante) | partout |
| J / K | Élément suivant / précédent | listes, file |
| Entrée | Ouvrir la source | ligne, observation |
| Alt + ← | Revenir d'où l'on vient | après navigation vers la source |
| A / C / R / S | Accepter, corriger, rejeter, passer | file « À valider » |
| Ctrl Z | Annuler la dernière validation | file |
| N / Z / F | Note, zone, flèche | aperçu du document |
| Échap | Annuler le tracé, quitter le scénario, fermer le panneau | contextuel |

Les raccourcis d'une seule lettre sont inactifs quand le curseur est dans un champ de saisie.

---

## 8. Vérifications (recette navigateur)

Ajoutées à la suite `tests/e2e` existante, à la phase 5 :
1. Observation → document : la bonne version, la bonne page et le contour de la ligne sont affichés. Alt + ← revient à la liste, au même endroit.
2. Annotation → observation, y compris quand l'annotation porte plusieurs observations.
3. La file se traite entièrement au clavier. Ctrl Z restaure le dernier élément.
4. Un fichier en erreur n'interrompt pas l'import des autres ; l'annulation d'un fichier est effective.
5. Après une annotation, l'outil revient à la sélection ; Échap annule un tracé.
6. Une valeur « IA » non confirmée ne peut pas entrer dans une décision validée.
7. En scénario, aucune écriture n'atteint les tables d'origine (contrôle côté serveur).
8. Une nouvelle version d'un document fait passer ses observations à « à revoir ».

Ajoutées à la phase 7 (`tests/e2e/niveaux.cjs`, cas « isolation à 65 / 78 / 85 €/m² ») :
9. « Trois niveaux » s'ouvre sur la vue 4 ; une phrase montre ses fondements ; un fondement ouvre son niveau sans perdre le lot.
10. Une source mène à la ligne exacte de l'offre, mise en évidence et amenée à l'écran ; le retour arrière retrouve l'onglet, le lot, la vue et l'élément (gardés dans l'adresse).
11. Les trois scénarios livrés d'office sont présents ; un scénario personnalisé se calcule en aperçu sans enregistrement, s'enregistre, se compare à un autre lot par lot. Les comparatifs d'origine restent inchangés (contrôle côté serveur, `test_marches_niveaux.py`).
