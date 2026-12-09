"""GUIDE UTILISATEUR – ARCHIPEL41 – GESTION INTELLIGENTE D'UNE AGENCE D'ARCHITECTURE."""
from layout import Doc


def ol(*items):
    return '<ol class="steps">' + "".join(f"<li>{i}</li>" for i in items) + "</ol>"


def ul(*items):
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def build() -> Doc:
    d = Doc("Guide utilisateur – Archipel41", "Gestion intelligente d'une agence d'architecture – manuel pratique, module par module.", "Guide utilisateur")

    # ===================================================================== philosophie
    d.part("Philosophie générale")
    d.p("Archipel41 réunit dans un même outil ce qui, dans une agence, est souvent dispersé entre tableurs, dossiers partagés, agendas et courriels : "
        "les projets et chantiers, les devis des entreprises, les pièces écrites, l'agenda, le planning, l'urbanisme, les finances et les rapports.")
    d.p("Trois principes guident le logiciel :")
    d.ul("<b>L'architecte décide.</b> Archipel41 extrait, calcule, compare et propose ; aucune information extraite n'est validée, aucun planning n'est modifié "
         "et aucune conclusion n'est retenue sans action d'un utilisateur habilité.",
         "<b>Les chiffres sont exacts et traçables.</b> Tous les montants, totaux et taux de TVA sont recalculés par un moteur déterministe (arrondi au centime), "
         "jamais par l'intelligence artificielle. Chaque modification est historisée.",
         "<b>Rien n'est inventé.</b> Une information absente (article de règlement, caractéristique d'un terrain, prestation d'un devis) est signalée comme telle. "
         "L'assistant cite ses sources ; une prestation absente d'un devis n'est jamais confondue avec une prestation expressément exclue.")
    d.p("Archipel41 fonctionne <b>sans intelligence artificielle externe</b> (moteurs de règles et recherche documentaire locale). Lorsqu'un fournisseur d'IA est "
        "configuré, il ajoute la rédaction en langage naturel, dans le respect des règles de confidentialité définies par l'administrateur.")
    d.note("Les captures d'écran de ce manuel sont des captures réelles d'Archipel41. Les exemples utilisent des données fictives : le projet « Maison Martin » "
           "créé pas à pas, et l'espace de démonstration « [DÉMO] Atelier Démo Architectes » (bandeau orange en haut de l'écran).", "Illustrations")

    d.part("Organisation de l'interface")
    d.img("44_tableau_de_bord", "Vue générale : barre latérale des modules, barre supérieure, contenu (espace de démonstration).")
    d.table(["Zone", "Contenu"], [
        ["Barre latérale (gauche)", "Six rubriques — <b>Accueil, Projets, Pilotage, Gestion, Équipe, Documents</b> — puis <b>Administration</b> (administrateurs) et votre nom, qui ouvre le "
         "<b>menu personnel</b> (compte et sécurité, agendas externes, thème clair ou sombre, déconnexion). « Réduire » la ramène à une colonne d'icônes (choix mémorisé). "
         "Sur tablette et smartphone, elle s'ouvre avec le bouton ☰."],
        ["Onglets sous le titre", "Les pages d'une rubrique : par exemple <b>Projets</b> › Opérations, Chantiers, Réserves, Réunions, Planning, Terrain et urbanisme. Au-dessus du titre, "
         "le fil d'Ariane indique où vous êtes ; l'icône ⚙ à droite du titre ouvre les réglages de la rubrique (administrateurs)."],
        ["Sélecteur de projet (haut)", "Choisit le <b>projet actif</b> : les modules Devis, Planning, Finances, Documents, Assistant… s'y rapportent automatiquement."],
        ["Rechercher ou aller à… (haut, <b>Ctrl K</b>)", "Tapez le nom d'une fonction (« factures », « congés », « sauvegardes »…) pour y aller directement, ou un mot pour une recherche "
         "transversale dans les projets, clients, entreprises, devis, tâches, rendez-vous, documents et dans le <b>contenu</b> des documents."],
        ["Badge de connexion", "« En ligne », « Hors ligne » (avec le nombre de modifications en attente) ou « Synchronisé ». Cliquez dessus pour synchroniser."],
        ["Cloche", "Rappels des prochains rendez-vous (une notification Windows s'affiche aussi à l'heure du rappel)."],
        ["Thème clair ou sombre", "Dans le menu personnel (clic sur votre nom en bas de la barre latérale)."],
        ["Bouton Assistant", "Ouvre l'assistant IA dans un panneau latéral, depuis n'importe quel écran, dans le contexte du projet actif."],
    ], [26, 74])
    d.img("49_mode_sombre", "Le même tableau de bord en mode sombre.")
    d.h3("Gestes communs à tous les écrans")
    d.ul("Les boutons verts foncés réalisent l'action principale (Enregistrer, Créer, Valider).",
         "Un clic sur une ligne de tableau ouvre l'élément ; les fenêtres se ferment avec <kbd>Échap</kbd>.",
         "Les montants sont exprimés en euros hors taxes (HT), sauf mention TTC.",
         "Si un collègue a modifié le même élément entre-temps, Archipel41 refuse d'écraser son travail et recharge la version à jour (« Conflit de modification »).")

    # ===================================================================== exemple global
    d.part("Exemple suivi dans ce manuel")
    d.p("Camille Durand, architecte et administratrice de l'« Atelier Exemple Architectes », reçoit M. et Mme Martin pour l'extension de leur maison à Nantes. "
        "Nous allons, dans l'ordre : créer le client et les entreprises, créer le projet et son lot gros œuvre, importer trois devis (dont un scanné), "
        "les corriger, les comparer à la DPGF et au CCTP, obtenir une conclusion, planifier le rendez-vous de présentation, préparer le planning, "
        "consulter la météo, analyser la parcelle, interroger l'assistant, enregistrer le marché et générer les rapports.")

    # ===================================================================== modules
    d.part("Module 01 – Accueil (tableau de bord)")
    d.module(
        "Donner, dès l'ouverture, une vue synthétique de l'activité de l'agence et des points qui demandent une action.",
        "Le matin, en une minute, savoir quelles tâches sont en retard ou arrivent à échéance, qui est chargé, ce qui attend ma validation et quelles alertes traiter.",
        "Aucune saisie spécifique : l'accueil agrège les données des autres modules, sur les seules opérations auxquelles vous avez accès.",
        ol("Ouvrez <b>Accueil</b>.",
           "Lisez les <b>6 indicateurs</b> : projets actifs, chantiers en cours, tâches en retard, échéance sous 7 jours, à valider par moi, alertes. "
           "Un indicateur hors de vos accès affiche « — » (jamais une valeur inventée).",
           "Parcourez les quatre blocs affichés d'emblée : <b>projets actifs</b>, <b>tâches par urgence</b> (en retard, sous 7 jours, plus tard, sans échéance), "
           "<b>charge par collaborateur</b> et <b>activité récente</b> ; un clic sur une tâche l'ouvre.",
           "Ouvrez au besoin une <b>vue détaillée</b> (coordination, économie, Synthèse du jour, alertes, budgets, météo, rendez-vous, devis, planning) : "
           "un clic l'affiche, un second la referme.",
           "<b>Personnaliser</b> : cochez les blocs à afficher d'emblée et réglez leur ordre (flèches, au clavier) ; <b>Disposition par défaut</b> revient au réglage d'origine. "
           "Votre choix est mémorisé pour votre compte, sur tous vos appareils.",
           "Filtrez si besoin par <b>période</b>, par <b>projet</b> et par <b>collaborateur</b>."),
        "Dans l'espace de démonstration filtré sur DEMO-24-07 (capture ci-dessous) : un projet actif, en chantier, sept alertes, une tâche à échéance "
        "plus lointaine ; pour l'administrateur, les premiers pas signalent le n° de TVA et la sauvegarde encore à faire.",
        ul("indicateurs : projets actifs, chantiers en cours, tâches en retard, échéance sous 7 jours, à valider par moi, alertes ;",
           "blocs : projets actifs, tâches par urgence, charge par collaborateur (tâches ouvertes, en retard, sous 7 jours, bloquées), activité récente ; "
           "vues détaillées : alertes, budgets, météo des chantiers, rendez-vous, devis en attente, Synthèse du jour, coordination, économie, planning."),
        ul("Commencez la journée par les tâches en retard et les alertes.", "Gardez d'emblée les blocs que vous consultez chaque jour ; ouvrez les autres à la demande.",
           "Renseignez l'adresse des chantiers pour afficher leur météo."),
        "La météo n'apparaît que pour les projets au statut « Chantier » dont l'adresse a pu être localisée, et nécessite une connexion Internet.")
    d.img("150_accueil_synthese", "Accueil : premiers pas (administrateur), 6 indicateurs, projets actifs et tâches par urgence (espace de démonstration).")
    d.img("152_personnaliser_accueil", "« Personnaliser » : blocs affichés d'emblée et leur ordre.")
    d.sec("Premiers pas (administrateurs)")
    d.p("Pour une nouvelle agence, l'accueil d'un administrateur présente cinq étapes : identité de l'agence (nom, adresse, n° de TVA), au moins un "
        "collaborateur, un premier projet, un premier document, une sauvegarde. Chaque étape se coche seule lorsque l'action est réellement faite et mène "
        "à son écran. <b>Masquer la liste</b> la retire de l'accueil ; elle se réaffiche depuis <b>Personnaliser</b>. Les collaborateurs et les invités ne la voient pas.")
    d.img("151_premiers_pas", "Premiers pas : étapes cochées d'après les données réelles, lien vers chaque écran.", maxh=150)

    d.part("Module 02 – Projets et chantiers")
    d.module(
        "Centraliser toutes les informations d'une opération : maître d'ouvrage, équipe, phases de la mission, terrain, lots, entreprises, échéances, incidents, documents, avancement.",
        "Disposer d'une fiche unique et à jour, partagée par toute l'équipe, de l'esquisse à la réception.",
        ul("code et nom du projet (obligatoires) ;", "maître d'ouvrage (créé au préalable dans le module 09) ;",
           "adresse du chantier, surface, budget travaux, dates, taux d'honoraires ;", "lots et entreprises attributaires ;", "collaborateurs affectés."),
        "<h3>Créer un projet</h3>" + ol(
            "Ouvrez <b>Projets et chantiers</b> puis cliquez sur <b>Nouveau projet</b>.",
            "Saisissez le <b>code</b> (ex. 26-014) et le <b>nom</b>, choisissez le <b>maître d'ouvrage</b>, puis l'adresse, la surface et le budget.",
            "Cochez <b>Projet confidentiel</b> si l'opération ne doit être visible que de son équipe (et jamais transmise à une IA externe sans autorisation).",
            "Cliquez sur <b>Créer le projet</b> : la fiche s'ouvre, avec les dix phases ESQ, APS, APD, PC, PRO, DCE, ACT, EXE/VISA, DET et AOR.") +
        "<h3>Compléter la fiche</h3>" + ol(
            "Onglet <b>Phases</b> : désactivez les phases hors mission, renseignez dates, statut et avancement, cochez la phase en cours, puis <b>Enregistrer</b>.",
            "Onglet <b>Lots</b> : <b>Ajouter un lot</b> (numéro, désignation, budget, entreprise attributaire, montant du marché, avancement).",
            "Onglet <b>Terrain</b> : références cadastrales, zone du PLU, nature du sol, réseaux, accès ; le bouton <b>Analyser la parcelle</b> ouvre le module Urbanisme.",
            "Onglet <b>Équipe</b> : ajoutez les collaborateurs et leur rôle sur le projet.",
            "Onglet <b>Incidents</b> : <b>Signaler</b> un incident (date, gravité, description, statut, résolution).",
            "Onglet <b>Documents</b> : tous les documents rattachés au projet."),
        "Camille crée le projet « 26-014 – Maison Martin – extension et rénovation » (145 m², budget 95 000 € HT), puis le lot 02 « Gros œuvre » avec un budget de 36 000 € HT.",
        "Une fiche projet complète ; le projet apparaît dans le sélecteur de projet, sur le tableau de bord et dans tous les modules.",
        ul("Choisissez des codes courts et uniques (année-numéro).", "Tenez à jour la phase en cours et l'avancement : ils alimentent le tableau de bord.",
           "Signalez les incidents le jour même, avec photos dans Documents."),
        "La suppression d'un projet est réservée aux chefs de projet et administrateurs ; elle est logique (l'historique et les sauvegardes conservent le projet).")
    d.img("09_nouveau_projet", "Création du projet « Maison Martin ».")
    d.img("10_fiche_projet", "Fiche projet : indicateurs, onglets et formulaire.")
    d.img("11_phases_projet", "Phases de la mission, configurables selon le contrat.")
    d.img("12_lots_projet", "Lots du projet et entreprises attributaires.")
    d.img("45_liste_projets", "Liste des projets de l'espace de démonstration (filtres par statut et recherche).")

    d.part("Module 03 – Devis et comparateur intelligent")
    d.p("C'est le cœur d'Archipel41. Le module lit les devis dans tous les formats courants, en extrait les données, contrôle les calculs, les compare "
        "entre eux et à la DPGF et au CCTP, puis produit un tableau comparatif et une conclusion argumentée.")
    d.module(
        "Transformer des devis hétérogènes (PDF, scans, Excel, Word, archives ZIP) en données structurées, fiables et comparables.",
        "Gagner des heures de ressaisie lors de l'analyse des offres (phase ACT), fiabiliser les contrôles et objectiver le choix des entreprises.",
        ul("les devis : PDF natifs, PDF scannés, JPG, PNG, XLS, XLSX, CSV, DOC, DOCX ou une archive ZIP les regroupant ;",
           "le lot concerné ;", "idéalement la <b>DPGF</b> du lot (Excel, CSV ou PDF) et le <b>CCTP</b> (PDF ou Word)."),
        "<h3>Importer des devis</h3>" + ol(
            "Sélectionnez le projet actif, ouvrez <b>Devis et comparateur</b>, onglet <b>Devis</b>.",
            "Choisissez le <b>lot concerné</b> et la <b>méthode d'extraction</b> : <i>Moteur de règles (local)</i>, ou <i>Assistant IA</i> si un fournisseur est configuré.",
            "Déposez un ou plusieurs fichiers dans la zone « Déposer un ou plusieurs devis » (ou cliquez pour les choisir).",
            "Patientez quelques secondes par fichier (un PDF scanné passe par la reconnaissance de caractères – OCR).",
            "Le compte rendu indique, pour chaque fichier, la méthode, le nombre de lignes, le total HT recalculé, l'usage de l'OCR et les anomalies.") +
        "<h3>Importer la DPGF et le CCTP</h3>" + ol(
            "Onglet <b>DPGF et CCTP</b>, avec le lot sélectionné en haut à droite.",
            "Déposez la DPGF : les lignes (n°, désignation, unité, quantité, prix estimé, référence CCTP) sont reconnues.",
            "Déposez le CCTP : les articles et les exigences techniques (classe de béton, classe d'exposition, DTU, normes, épaisseurs…) sont repérés.") +
        "<h3>Consulter et corriger les données extraites</h3>" + ol(
            "Dans la liste, cliquez sur le nom d'une entreprise pour ouvrir l'écran de vérification.",
            "Comparez avec le document source affiché à droite (bouton <b>Masquer / Afficher le document</b>).",
            "Consultez le bloc <b>Totaux et contrôle des calculs</b> (recalculé par le moteur / déclaré par l'entreprise / écart) et la liste des <b>anomalies</b>.",
            "Corrigez directement les cellules (désignation, quantité, unité, prix unitaire, montant, TVA, <b>statut</b>) ; les lignes surlignées ont une fiabilité d'extraction inférieure à 70 % ; survolez une ligne pour voir le texte source.",
            "Corrigez si besoin l'entreprise (ou cliquez sur « créer la fiche »), les délais, la validité, les conditions de paiement, les exclusions, les réserves et les variantes.",
            "Cliquez sur <b>Enregistrer les corrections</b> : les totaux et la TVA sont recalculés.",
            "Un gestionnaire ou un administrateur clique sur <b>Valider</b>.") +
        "<h3>Comparer plusieurs offres</h3>" + ol(
            "Onglet <b>Devis</b> : cochez au moins deux devis du même lot.",
            "Cochez éventuellement <b>Conclusion rédigée par l'IA</b>, puis cliquez sur <b>Comparer</b>.",
            "Le comparatif s'ouvre : classement multicritère, tableau comparatif, conclusion, contrôle CCTP et conditions des offres.",
            "Filtrez le tableau (écarts, postes non renseignés ou exclus, à vérifier) et affichez les prix unitaires si nécessaire.",
            "Exportez en <b>Excel</b>, <b>CSV</b> ou <b>Word</b>, ou générez le <b>Rapport PDF</b> (classé automatiquement dans les documents du projet)."),
        "Camille importe trois devis du lot 02 : Bâti Ouest (PDF avec tableau), Durand & Fils (PDF texte) et Le Goff (PDF <b>scanné</b>). "
        "Archipel41 détecte chez Bâti Ouest une erreur de calcul (42 m² × 81,00 € = 3 402,00 € et non 3 412,00 €) qui fausse les totaux de 10 € HT. "
        "Camille corrige la ligne et valide le devis. Le comparatif montre que Durand & Fils est le moins-disant (28 432 € HT) mais "
        "n'a pas chiffré l'enduit hydrofuge (« non renseigné »), exclut expressément l'évacuation des gravats (« non inclus »), propose un drain en option, "
        "affiche un prix anormalement bas pour le béton de propreté (−57 % par rapport à la médiane) et émet une réserve sur l'étude de sol. "
        "Son montant à périmètre comparable est estimé à 30 992 € HT.",
        ul("lignes structurées : désignation, quantité, unité, prix unitaire, montant HT, TVA, statut ;",
           "totaux recalculés par taux de TVA, comparés aux totaux déclarés ; options et variantes isolées ;",
           "anomalies : erreurs de calcul, totaux incohérents, taux de TVA inhabituels, doublons, montants négatifs, lignes à vérifier ;",
           "comparaison ligne à ligne avec la DPGF : statut de chaque poste, écart à la médiane, prix le plus bas mis en évidence ;",
           "classement transparent (prix 50 %, complétude 25 %, risques 15 %, délai 10 %) et conclusion argumentée ;",
           "contrôle des exigences du CCTP non citées par chaque offre."),
        ul("Importez toujours la DPGF avant de comparer : elle fournit la référence des quantités et des unités.",
           "Vérifiez chaque devis (surtout les scans) avant validation ; la validation est un acte engageant.",
           "Faites préciser par écrit aux entreprises les postes « non renseignés » : inclus sans plus-value, oubli ou exclusion ?",
           "Demandez la justification des prix anormalement bas (risque d'offre sous-évaluée)."),
        ul("La qualité de l'OCR dépend du scan (300 ppp, document droit et net) ; les lignes lues par OCR doivent être relues.",
           "Les mises en page très inhabituelles peuvent nécessiter une saisie manuelle ou l'extraction par IA.",
           "Le contrôle CCTP vérifie la <i>mention</i> des exigences dans les offres, pas la conformité technique réelle des ouvrages.",
           "Le classement est une aide à la décision : il ne tient pas compte des références, de la capacité ou de l'assurance des entreprises."))
    d.h3("Les sept statuts du comparateur")
    d.table(["Statut", "Signification"], [
        ['<span class="badge ok">Inclus</span>', "Le poste est chiffré (ou mentionné « compris ») dans l'offre."],
        ['<span class="badge ko">Non inclus</span>', "L'entreprise <b>exclut expressément</b> le poste (« non compris », « hors lot », « à la charge du maître d'ouvrage », liste d'exclusions)."],
        ['<span class="badge mid">Non renseigné</span>', "Le poste est <b>absent</b> de l'offre, sans mention d'exclusion. À faire préciser : ce n'est pas une exclusion."],
        ['<span class="badge" style="background:#DDE5F0;color:#46678C">Optionnel</span>', "Proposé en option, non compris dans le total."],
        ['<span class="badge" style="background:#E6DDF0;color:#7C5FA8">Variante</span>', "Proposé en variante, non compris dans le total."],
        ['<span class="badge" style="background:#E4E4E4;color:#666">Non comparable</span>', "Unité incompatible avec la référence (ex. m² au lieu de ml)."],
        ['<span class="badge mid">À vérifier</span>', "Correspondance incertaine entre libellés, ou ligne signalée à vérifier (PM, à définir…)."],
    ], [22, 78])
    d.img("13_import_devis", "Import des devis : choix du lot et de la méthode d'extraction.")
    d.img("14_devis_importes", "Compte rendu d'import (dont un PDF scanné lu par OCR) et liste des devis du projet.")
    d.img("15_dpgf_cctp", "DPGF et CCTP importés : référence du comparateur.")
    d.img("16_revue_devis", "Vérification d'un devis : contrôle des calculs, anomalies et document source en regard.")
    d.img("17_correction_ligne", "Correction d'un montant erroné directement dans le tableau des lignes.")
    d.img("18_devis_valide", "Après correction : plus d'erreur de calcul, devis validé.")
    d.img("19_selection_comparaison", "Sélection des devis à comparer.")
    d.img("20_comparatif_tableau", "Comparatif : classement des offres et tableau ligne à ligne avec statuts et écarts.")
    d.img("21_comparatif_filtre", "Filtre « Non renseignés / exclus » : les divergences de périmètre en un coup d'œil.")
    d.img("22_comparatif_conclusion", "Conclusion argumentée produite à partir des faits calculés.", maxh=170)
    d.img("23_comparatif_cctp", "Contrôle des exigences du CCTP dans chaque offre.")

    d.part("Module 04 – Agenda et rendez-vous")
    d.module(
        "Planifier les rendez-vous clients, réunions d'entreprises, visites de chantier et réunions internes, avec participants, rappels, comptes rendus et documents.",
        "Éviter les doubles réservations, ne plus oublier un rendez-vous et retrouver chaque compte rendu dans le projet concerné.",
        ul("objet, type, date et heures, lieu ;", "participants de l'agence et externes ;", "projet concerné, rappel, ordre du jour, documents associés."),
        ol("Ouvrez <b>Agenda</b> ; choisissez la vue <b>jour</b>, <b>semaine</b> ou <b>mois</b> et naviguez avec les flèches ou <b>Aujourd'hui</b>.",
           "Cliquez sur <b>+ Rendez-vous</b> (ou double-cliquez sur un créneau).",
           "Renseignez l'objet, le type, le projet, les horaires, le lieu et le rappel ; sélectionnez les participants de l'agence et ajoutez les participants externes.",
           "Si un participant est déjà pris sur ce créneau, l'encadré <b>Conflit d'agenda détecté</b> l'indique : modifiez l'horaire ou enregistrez en connaissance de cause.",
           "Cliquez sur <b>Enregistrer</b>.",
           "Après la réunion, rouvrez le rendez-vous, rédigez le <b>compte rendu</b>, cliquez sur <b>Résumer le compte rendu</b> (décisions et actions), puis sur <b>Compte rendu PDF</b>."),
        "Camille programme la présentation du comparatif aux Martin le lendemain à 10 h. En ajoutant une visite de chantier à 10 h 30 le même jour, Archipel41 signale le conflit.",
        ul("calendrier jour / semaine / mois, coloré par type ;", "conflits signalés (icône ⚠ sur les rendez-vous concernés) ;",
           "rappels : notification Windows ou du navigateur et cloche de la barre supérieure ;", "compte rendu synthétisé et rapport PDF/Word."),
        ul("Rattachez chaque rendez-vous à son projet : il apparaît dans la fiche projet et alimente l'assistant.", "Rédigez le compte rendu le jour même avec actions, responsables et échéances."),
        ul("Les notifications de rappel s'affichent lorsque l'application (ou l'onglet du navigateur) est ouverte.",
           "Synchronisation avec Outlook ou Google Agenda : menu personnel › Agendas externes (application déclarée chez Microsoft ou Google requise ; votre mot de passe n'est jamais enregistré)."))
    d.img("24_nouveau_rendez_vous", "Création d'un rendez-vous client.")
    d.img("25_conflit_agenda", "Détection d'un conflit d'agenda.")
    d.img("26_agenda_semaine", "Vue semaine.")
    d.img("27_agenda_mois", "Vue mois.")

    d.part("Module 05 – Planning et météo")
    d.module(
        "Planifier le chantier dans un diagramme de Gantt interactif et anticiper les intempéries selon la nature des travaux prévus.",
        "Visualiser l'enchaînement des travaux, repérer les retards et le chemin critique, et décaler à temps les tâches sensibles à la météo (coulage de béton, couverture, enduits…).",
        ul("tâches : nom, date de début, durée en jours (0 = jalon), dépendances, responsable, entreprise, lot, avancement ;",
           "<b>type d'activité</b> de chaque tâche (béton, couverture, façade…) pour l'analyse météo ;", "adresse du chantier (fiche projet) pour la météo."),
        "<h3>Planifier</h3>" + ol(
            "Ouvrez <b>Planning et météo</b> avec le projet actif, puis <b>+ Tâche</b>.",
            "Renseignez la tâche, sa durée, son type d'activité et ses <b>dépendances</b> (fin → début).",
            "Dans le Gantt, <b>glissez</b> une barre pour la déplacer, tirez son <b>bord droit</b> pour changer sa durée ; double-cliquez pour l'ouvrir.",
            "Cliquez sur <b>Figer la référence</b> pour conserver le planning initial (barres grises) et mesurer les glissements.",
            "Si une dépendance n'est pas respectée, cliquez sur <b>Proposer un recalage</b>.") +
        "<h3>Consulter la météo et ajuster</h3>" + ol(
            "Onglet <b>Météo et propositions</b> : prévisions sur 14 jours ; les jours à risque pour une tâche prévue sont surlignés.",
            "Lisez l'<b>analyse des activités prévues</b> : pour chaque tâche exposée, les jours défavorables, les risques et la recommandation.",
            "Cliquez sur <b>Proposer des ajustements</b> : des propositions sont créées.",
            "Un gestionnaire <b>accepte</b> (la tâche et ses successeurs sont décalés) ou <b>refuse</b> chaque proposition. Aucune modification n'est appliquée sans validation."),
        "Dans l'espace de démonstration (météo simulée), le dallage béton est prévu pendant trois jours de pluie supérieure à 5 mm (risque de délavage du béton frais) "
        "et la maçonnerie comporte un jour de gel. Faute de fenêtre favorable dans l'horizon de prévision, Archipel41 recommande de prévoir des protections et de réévaluer à J-2 ; "
        "deux propositions sont soumises à la cheffe de projet. Lorsqu'une fenêtre favorable existe, la proposition consiste à décaler la tâche à cette date : "
        "si elle est acceptée, la tâche et ses successeurs sont recalés automatiquement.",
        ul("Gantt avec jalons, dépendances, chemin critique (contour rouge), retards (orange), date du jour, planning de référence ;",
           "avancement attendu comparé à l'avancement réel ;", "propositions d'ajustement traçables (acceptées ou refusées, par qui, quand)."),
        ul("Mettez à jour l'avancement chaque semaine.", "Renseignez le type d'activité de chaque tâche extérieure.",
           "Confrontez les seuils météo aux prescriptions du CCTP, des fiches techniques et des DTU."),
        ul("Les prévisions sont fiables à quelques jours ; au-delà, elles sont indicatives.", "Les seuils de l'analyse sont génériques et indicatifs.",
           "Les dépendances gérées sont de type fin → début."))
    d.img("28_nouvelle_tache", "Création d'une tâche avec type d'activité.")
    d.img("46_planning_gantt", "Diagramme de Gantt : dépendances, chemin critique, retards et date du jour.")
    d.img("47_meteo_propositions", "Prévisions, analyse des activités sensibles et propositions à valider (météo simulée de la démonstration).", maxh=165)

    d.part("Module 06 – Urbanisme et contraintes de site")
    d.module(
        "Réunir les contraintes réglementaires d'un terrain à partir des sources officielles et analyser le règlement du PLU applicable.",
        "Préparer une étude de faisabilité en quelques minutes, avec références et sources, et identifier tôt les contraintes (patrimoine, risques, servitudes).",
        ul("une <b>adresse</b>, une <b>référence cadastrale</b> (code INSEE + section + numéro, ex. 44109 AB 0123) ou des <b>coordonnées GPS</b> ;",
           "le <b>règlement écrit du PLU</b> (PDF) importé dans Documents, catégorie Urbanisme."),
        "<h3>Analyser une parcelle</h3>" + ol(
            "Ouvrez <b>Urbanisme</b>, choisissez le type de recherche et saisissez le terrain, puis <b>Analyser la parcelle</b>.",
            "Archipel41 interroge la Base Adresse Nationale, le cadastre (API Carto IGN), le Géoportail de l'Urbanisme (document, zonage, prescriptions, servitudes), Géorisques.",
            "Consultez la fiche : parcelle et surface, document d'urbanisme, zone, servitudes, prescriptions, patrimoine, risques, et l'encadré <b>Données indisponibles</b>.") +
        "<h3>Étudier les contraintes du PLU</h3>" + ol(
            "Dans <b>Analyse du règlement écrit du PLU</b>, choisissez le règlement importé et vérifiez la zone (ex. UB).",
            "Cochez éventuellement <b>Synthèse rédigée par l'IA</b>, puis cliquez sur <b>Analyser</b>.",
            "Pour chaque thème (destinations, emprise au sol, hauteur, implantations, aspect, stationnement, espaces verts, réseaux), Archipel41 affiche l'article, l'extrait exact, la page et les valeurs relevées.",
            "Consultez les <b>indicateurs de faisabilité</b> (ex. emprise maximale = surface × pourcentage cité) et les recommandations.",
            "Cliquez sur <b>Rapport de faisabilité</b> pour obtenir le PDF avec sources, dates de consultation et incertitudes."),
        "Sur le terrain de démonstration (2 290 m², zone UB fictive), le règlement fixe une emprise au sol de 40 % : Archipel41 calcule une emprise maximale indicative "
        "de 916 m², relève une hauteur de 9 m au faîtage, 30 % d'espaces verts de pleine terre (687 m²) et signale la servitude AC1 (abords de monument historique : avis de l'ABF).",
        ul("fiche de site avec tracé de la parcelle ;", "extraits réglementaires cités avec article et page ;", "thèmes non trouvés explicitement signalés ;",
           "rapport de faisabilité PDF avec sources et incertitudes."),
        ul("Vérifiez que le règlement importé est la version opposable (modifications, révisions).", "Consultez aussi les OAP et le règlement graphique.",
           "Sécurisez le projet par un certificat d'urbanisme opérationnel."),
        ul("Archipel41 n'invente aucune règle : si un thème n'est pas trouvé dans le document fourni, il l'indique.",
           "Toutes les communes n'ont pas publié leur document sur le Géoportail de l'Urbanisme (RNU, cartes communales, documents non numérisés).",
           "Les indicateurs sont des calculs indicatifs à partir des valeurs citées ; ils ne remplacent pas l'instruction.",
           "Les services publics peuvent être momentanément indisponibles : ils figurent alors dans « Données indisponibles »."))
    d.img("48_urbanisme", "Analyse d'une parcelle (mode démonstration, données fictives) et analyse du règlement avec indicateurs.", maxh=175)

    d.part("Module 07 – Assistant IA intégré")
    d.module(
        "Répondre aux questions de l'équipe à partir des documents et des données des projets, en citant les sources.",
        "Retrouver une information dans les pièces écrites, les comptes rendus et les archives, résumer, identifier des risques et préparer des rapports.",
        ul("une question en langage courant ;", "le contexte : un projet ou toute l'agence."),
        ol("Ouvrez <b>Assistant IA</b> (ou le bouton <b>Assistant</b> en haut de n'importe quel écran).",
           "Choisissez le contexte (projet ou agence).",
           "Posez la question, ou cliquez sur une suggestion.",
           "Lisez la réponse ; dépliez <b>source(s) citée(s)</b> pour voir les extraits et ouvrir les documents.",
           "Reprenez une conversation passée dans la liste des conversations."),
        "« Quelle est l'emprise au sol autorisée en zone UB ? » — l'assistant cite l'article UB 9 du règlement (40 %) avec la référence [S1] vers le document et la page.",
        ul("<b>Avec un fournisseur d'IA</b> : réponse rédigée, structurée, avec renvois [S1], [S2] vers les extraits ;",
           "<b>sans fournisseur</b> (mode extractif) : les passages les plus pertinents de vos documents, avec leurs références ;",
           "conversations conservées par utilisateur."),
        ul("Posez des questions précises et sélectionnez le projet concerné.", "Vérifiez toujours la source d'une information réglementaire ou chiffrée.",
           "Marquez confidentiels les documents sensibles."),
        ul("Les documents et projets confidentiels ne sont jamais transmis à un fournisseur externe sans autorisation explicite de l'administrateur.",
           "L'IA peut se tromper : ses réponses sont une aide à la décision.", "Seuls les documents dont le texte a pu être extrait sont interrogeables."))
    d.img("32_assistant", "Réponse de l'assistant avec ses sources (mode sans IA générative).")
    d.img("50_assistant_panneau", "L'assistant accessible depuis n'importe quel écran.")

    d.part("Module 08 – Documents")
    d.module(
        "Conserver, classer, versionner, prévisualiser et retrouver tous les documents de l'agence et des projets.",
        "Une source unique et à jour pour les plans, pièces écrites, devis, contrats, comptes rendus, photos et maquettes.",
        ul("les fichiers : PDF, DOCX, XLSX, CSV, images, DWG, DXF, IFC, PLN, PLA, ZIP… ;", "projet, catégorie, mots-clés, confidentialité."),
        "<h3>Importer, organiser et retrouver</h3>" + ol(
            "Ouvrez <b>Documents</b> (portée : projet actif ou toute l'agence).",
            "Cochez <b>Confidentiel</b> si nécessaire, puis <b>Importer</b> ou glissez-déposez des fichiers (une archive ZIP est dépliée). "
            "Un lot est contrôlé en entier avant enregistrement : si un fichier est refusé (vide, endommagé, format interdit), "
            "aucun fichier du lot n'est enregistré et le message nomme chaque fichier refusé (1.8).",
            "Le texte est extrait automatiquement (OCR pour les scans) et indexé pour la recherche.",
            "Cliquez sur un document : onglets <b>Aperçu</b>, <b>Classement</b> (nom, catégorie, projet, mots-clés, description), <b>Versions</b>, <b>Historique</b>.",
            "<b>Nouvelle version</b> : déposez la version mise à jour (même format) ; les anciennes restent consultables. L'onglet "
            "<b>Versions</b> indique la <b>dernière version validée</b> (date, auteur) et signale une version plus récente encore à vérifier (1.8).",
            "Recherchez par nom ou contenu, ou utilisez la <b>Recherche dans le contenu des documents</b> (recherche sémantique).",
            "Cochez plusieurs documents puis <b>Exporter</b> pour les obtenir dans une archive ZIP."),
        "Camille importe le règlement du PLU ; la recherche « hauteur maximale zone UB » renvoie l'extrait de l'article UB 10 (9 mètres au faîtage).",
        ul("bibliothèque filtrable ; aperçu page par page des PDF ; versions et historique ;", "recherche plein texte et sémantique ; export groupé."),
        ul("Choisissez la bonne catégorie : elle sert aux filtres et aux modules (Urbanisme, Devis).", "Déposez une nouvelle version plutôt qu'un nouveau document."),
        ul("Les fichiers CAO/BIM (DWG, DXF, IFC, PLN, PLA) sont conservés et versionnés mais ne sont pas visualisés : ouvrez-les avec votre logiciel métier.",
           "Taille maximale par fichier : 200 Mo (paramétrable sur le serveur)."))
    d.img("30_documents", "Bibliothèque documentaire et recherche dans le contenu.", maxh=165)
    d.img("31_document_apercu", "Aperçu d'un document PDF, page par page.")

    d.part("Module 09 – Clients et entreprises")
    d.module(
        "Tenir à jour les fiches des maîtres d'ouvrage et des entreprises : coordonnées, contacts, spécialités, devis, marchés, projets, documents, historique et observations.",
        "Retrouver instantanément un interlocuteur, l'historique des échanges et les références d'une entreprise.",
        ul("nom ou raison sociale, type (particulier, entreprise, collectivité, promoteur) ou spécialités ;", "SIRET (14 chiffres), e-mail, téléphone, adresse ;", "contacts nommés."),
        ol("Ouvrez <b>Clients et entreprises</b>, onglet <b>Clients</b> ou <b>Entreprises</b>.",
           "Cliquez sur <b>Nouveau client</b> ou <b>Nouvelle entreprise</b>, remplissez la fiche, puis <b>Créer</b>.",
           "Sur la fiche, consultez les onglets <b>Projets</b>, <b>Devis</b>, <b>Marchés</b>, <b>Documents</b> et ajoutez des notes dans <b>Historique</b>."),
        "Camille crée le client « M. et Mme Martin » puis les entreprises Bâti Ouest et Durand & Fils ; lors de l'import des devis, Archipel41 rattache automatiquement chaque devis à la fiche entreprise correspondante.",
        ul("fiches complètes et reliées aux projets, devis et marchés ;", "historique daté des échanges."),
        ul("Créez les entreprises avant d'importer leurs devis (rattachement automatique).", "Notez dans l'historique chaque échange important."),
        "Archipel41 ne vérifie pas en ligne la validité des SIRET ni les attestations d'assurance.")
    d.img("06_nouveau_client", "Création d'une fiche client.")
    d.img("07_nouvelle_entreprise", "Création d'une fiche entreprise.")
    d.img("08_annuaire_entreprises", "Annuaire des entreprises.")

    d.part("Module 10 – Finances")
    d.module(
        "Suivre le budget de chaque opération : budget initial et actualisé, marchés, travaux supplémentaires, factures, acomptes, situations, paiements, dépenses, écarts.",
        "Détecter tôt les dérives budgétaires, suivre la facturation des entreprises et les échéances de paiement.",
        ul("budget initial du projet et, si besoin, lignes budgétaires par lot ;", "écritures : nature, libellé, lot, entreprise, montant HT, taux de TVA, dates, statut."),
        ol("Sans projet actif, la <b>vue d'ensemble</b> liste tous les projets ; cliquez sur l'un d'eux.",
           "Onglet <b>Écritures</b> : <b>+ Écriture</b>, choisissez la nature (marché, travaux supplémentaires, facture, acompte, situation, paiement, dépense, honoraires), saisissez le montant HT et la TVA, puis <b>Enregistrer</b> ; le TTC est calculé automatiquement.",
           "Onglet <b>Budget</b> : ajustez les lignes budgétaires (initial / actualisé).",
           "Onglet <b>Synthèse par lot</b> : budget, engagé, facturé, écarts ; alertes de dépassement et d'échéances.",
           "Cliquez sur <b>Rapport financier (Excel)</b> pour l'exporter."),
        "Camille enregistre le marché du lot 02 attribué à Bâti Ouest : 34 783,00 € HT, soit 41 739,60 € TTC calculés par le moteur.",
        ul("indicateurs : budget initial, actualisé, engagé, facturé, payé, reste à payer, échéances dépassées ;", "synthèse et graphique par lot ; alertes."),
        ul("Enregistrez chaque avenant en « travaux supplémentaires ».", "Saisissez les paiements pour suivre le reste à payer.", "Renseignez les échéances des factures et situations."),
        "Archipel41 n'est pas un logiciel de comptabilité : il ne produit ni écritures comptables ni factures d'honoraires.")
    d.img("33_ecriture_financiere", "Saisie d'une écriture (marché).")
    d.img("34_finances_projet", "Synthèse financière du projet.")

    d.part("Module 11 – Rapports")
    d.module(
        "Produire des documents professionnels aux couleurs de l'agence : rapports de devis, urbanistiques, de chantier, comptes rendus, rapports financiers et synthèses de projets.",
        "Communiquer avec les maîtres d'ouvrage et les entreprises sans ressaisie.",
        ul("le type de rapport et le format (PDF, XLSX, DOCX, CSV) ;", "le projet, ou le comparatif / l'analyse / le rendez-vous concerné."),
        ol("Ouvrez <b>Rapports</b> et choisissez le type de rapport.", "Choisissez le projet et, selon le cas, le comparatif, l'analyse urbanistique ou le rendez-vous.",
           "Choisissez le format puis cliquez sur <b>Générer et télécharger</b>.",
           "Le rapport est aussi classé dans les documents du projet (catégorie Rapport) et listé dans « Rapports générés »."),
        "Camille génère la synthèse du projet Maison Martin en PDF pour la réunion avec les clients.",
        ul("documents mis en page (logo, titres, tableaux colorés, pied de page paginé) ;", "versions Excel exploitables (formats numériques) et Word modifiables."),
        ul("Générez le rapport de devis depuis le comparatif validé.", "Relisez et complétez la version Word avant envoi si nécessaire."),
        "Les rapports reflètent les données au moment de leur génération : régénérez-les après toute modification.")
    d.img("35_rapports", "Génération de rapports.")

    # ===================================================================== transversal
    d.part("Travailler hors connexion et synchroniser")
    d.sec("Application Windows")
    d.p("L'application Windows fonctionne entièrement hors connexion : vos données sont sur le poste. Seuls la météo, l'urbanisme, l'IA en ligne et la synchronisation "
        "nécessitent Internet. Lorsque le poste est raccordé à un serveur central, il se synchronise automatiquement ; au retour du réseau, les modifications "
        "en attente sont envoyées et celles des collègues reçues.")
    d.sec("Navigateur (PWA)")
    d.p("Dans un navigateur connecté au serveur central, l'application peut être installée comme une application (menu du navigateur › « Installer Archipel41 »). "
        "Hors connexion, les pages déjà consultées restent disponibles et les créations/modifications sont mises en <b>file d'attente</b> sur l'appareil ; "
        "elles sont envoyées automatiquement au retour du réseau, une seule fois et au nom de la personne qui les a saisies. Depuis la 1.10, les tâches se "
        "créent, se modifient, changent de statut et reçoivent des messages hors connexion ; ce qui attend l'envoi porte la mention « en attente d'envoi ».")
    d.p("L'indicateur d'état dit précisément où en sont vos modifications : « Enregistré sur cet appareil », « En attente d'envoi », « Envoi en cours », "
        "« Échec de l'envoi », « Conflit à résoudre », « Hors ligne », « Synchronisé ». « Synchronisé » ne s'affiche qu'après confirmation du serveur. "
        "Les pages gardées pour la consultation hors connexion sont propres à chaque personne et effacées à la déconnexion : sur un poste partagé, "
        "déconnectez-vous en partant.")
    d.img("43_hors_connexion", "Hors connexion : le badge orange signale les modifications en attente.")
    d.sec("Conflits")
    d.p("Si une modification hors ligne concerne un élément modifié entre-temps par un collègue, elle n'écrase rien : elle apparaît dans "
        "<b>menu personnel › Synchronisation du poste</b>, où vous comparez champ par champ « ma version » et « la version du serveur ». Les champs modifiés "
        "d'un seul côté sont repris d'office ; pour un champ modifié des deux côtés, le choix est obligatoire avant l'envoi.")
    d.warn("Le stockage local seul ne permet pas de partager des données entre appareils : le travail en équipe nécessite le serveur central.")

    d.part("Gérer les utilisateurs et les permissions")
    d.p("L'administrateur gère les comptes dans <b>Équipe › Collaborateurs</b> : création, rôle, désactivation (un compte désactivé ne peut plus se connecter), "
        "réinitialisation du mot de passe. La matrice des permissions est affichée sous la liste.")
    d.img("05_utilisateurs_permissions", "Utilisateurs de l'agence et matrice des permissions.", maxh=160)
    d.ul("Les données de chaque agence sont strictement isolées.",
         "Un projet <b>confidentiel</b> n'est visible que de son équipe, des chefs de projet et des administrateurs.",
         "Le <b>journal d'audit</b> (Administration › Journal et intégrité) trace connexions, créations, modifications, suppressions, validations, sauvegardes et restaurations.",
         "Le dernier administrateur ne peut pas être rétrogradé ni désactivé.")

    d.part("Utilisation sur tablette et smartphone")
    d.p("L'interface s'adapte aux petits écrans : la barre latérale devient un menu ☰, les tableaux défilent horizontalement dans leur cadre.")
    d.raw('<div class="grid2">')
    d.img("51_smartphone_accueil", "Tableau de bord sur smartphone.", phone=True)
    d.img("52_smartphone_menu", "Menu des modules sur smartphone.", phone=True)
    d.raw("</div>")
    d.img("51_tablette_devis", "Module Devis sur tablette.", maxh=150)

    d.part("Nouveautés de la version 1.3")
    d.sec("Devis, factures et autres pièces : chaque pièce à sa place")
    d.p("À l'import, Archipel41 identifie la <b>nature</b> de chaque pièce : devis, devis rectificatif, facture, avoir, situation de travaux, décompte, "
        "bon de commande, marché, avenant, ordre de service. Les indices qui fondent la proposition sont affichés (mention, extrait, page).")
    d.ul("Une <b>facture</b>, un <b>avoir</b> ou une <b>situation</b> déposés dans le comparateur n'y entrent jamais : un bandeau propose de "
         "<b>préparer l'écriture financière</b>, pré-remplie, que vous vérifiez avant de l'enregistrer.",
         "Une pièce dont la nature est <b>incertaine</b> est marquée « À classer » : elle est exclue des comparaisons tant que vous n'avez pas "
         "cliqué sur <b>Confirmer la nature</b> (décision enregistrée dans l'historique).",
         "Un <b>devis rectificatif</b> remplace l'offre précédente de la même entreprise : l'ancienne reste consultable mais n'est plus comparée par défaut ; "
         "le lien peut être défait.")
    d.sec("Comparer les offres et valider l'analyse")
    d.ul("Pour chaque entreprise, le prix <b>annoncé</b> et le prix <b>recalculé</b> sont présentés côte à côte : un écart est signalé, jamais corrigé.",
         "Onglet <b>Points à éclaircir</b> : chaque point indique le constat, sa source (entreprise, poste, page), l'incidence possible, l'action recommandée "
         "et le niveau de confiance. Aucune entreprise n'est désignée : la décision vous appartient.",
         "Onglet <b>Documents analysés</b> : les versions exactes des devis utilisés.",
         "<b>Valider l'analyse</b> (gestionnaires et administrateurs) fige l'analyse relue, avec votre nom et la date. Si un devis change ensuite, "
         "la comparaison est signalée comme périmée.",
         "<b>Signaler une erreur</b> : une extraction ou une analyse incorrecte se signale en deux clics ; le signalement est transmis aux responsables.")
    d.sec("Suivre marchés, avenants et factures")
    d.steps("Dans <b>Gestion › Budget des travaux › Écritures</b>, enregistrez le marché (ou le bon de commande) du lot.",
            "Pour chaque avenant, situation, facture, avoir ou paiement, choisissez le <b>marché de rattachement</b>.",
            "Ouvrez l'onglet <b>Marchés et contrôles</b> : montant initial, avenants, montant actualisé, demandé, avoirs, réglé et reste à payer.")
    d.note("Les alertes (facture en double, montant supérieur au marché, pièce non rattachée, mauvais lot ou mauvaise entreprise, avoir non rapproché, "
           "situation incohérente, TTC incohérent) signalent sans bloquer. Le TTC indiqué sur une pièce est toujours conservé tel quel.", "Alertes")
    d.sec("Corbeille et suppression définitive")
    d.p("Un document supprimé va dans l'onglet <b>Corbeille</b> de la bibliothèque, d'où il se restaure avec toutes ses versions. "
        "Seul un administrateur peut le supprimer définitivement, avec un motif et une confirmation ; pour une pièce contractuelle ou financière, "
        "il confirme en plus que la durée de conservation fixée par l'agence est échue. La fiche et son historique restent dans le journal.")
    d.sec("Sécurité du compte")
    d.ul("<b>menu personnel › Mon compte et sécurité</b> : vos sessions ouvertes et la <b>double authentification</b> (code à 6 chiffres d'une application d'authentification).",
         "Une session se ferme à la déconnexion, après 4 heures d'inactivité, et lorsque vous changez votre mot de passe (sur vos autres appareils).",
         "<b>Équipe</b> : un administrateur peut fermer toutes les sessions d'un collaborateur ou réinitialiser sa double authentification (téléphone perdu).")
    d.sec("Vue d'ensemble d'une opération")
    d.p("La fiche d'un projet s'ouvre sur sa <b>vue d'ensemble</b> : par lot, les offres reçues, la comparaison, le marché, les avenants, le facturé et le réglé ; "
        "les documents récents, les alertes financières et les <b>actions en attente</b> (pièces à classer, devis à vérifier, comparaisons à valider…).")

    d.part("Nouveautés de la version 1.4 — documents, transmissions, tâches et réserves")
    d.p("La version 1.4 relie entre eux les documents, les envois, les tâches, les réserves et les comptes rendus : chaque élément sait d'où il vient "
        "(un document, une transmission, une réserve, un point de réunion) et ce qu'il est devenu. Tout changement d'état est enregistré dans l'historique.")
    d.sec("Transmettre un document : le bordereau")
    d.steps("Ouvrez le document (bibliothèque <b>Documents</b>) puis cliquez <b>Transmettre</b> — ou <b>Documents › Transmissions › Nouvelle transmission</b>.",
            "Saisissez l'objet, la date de réponse attendue et, pour chaque document, le motif : pour information, vérification, correction, validation ou exécution.",
            "Cochez les destinataires de l'agence ; ajoutez les destinataires externes (nom, organisation, entreprise).",
            "Cliquez <b>Émettre</b> : le bordereau reçoit un numéro unique (BT-2026-0001…). La version et l'indice de chaque document sont figés.")
    d.img("100_transmission_creation", "Nouvelle transmission : documents, motif, destinataires internes et externes.")
    d.ul("Les destinataires de l'agence reçoivent une notification et, si une action est attendue, une <b>tâche de traitement</b>.",
         "Chaque destinataire externe reçoit un <b>lien sécurisé</b>, limité à ce bordereau, valable le nombre de jours choisi, révocable. Il s'affiche "
         "<b>une seule fois</b> : copiez-le et transmettez-le vous-même.")
    d.note("Archipel41 n'envoie aucun courriel. Le lien est à communiquer par vos moyens habituels (messagerie, téléphone). S'il est perdu, "
           "« Nouveau lien » en crée un autre et révoque l'ancien.", "Important")
    d.img("101_transmission_lien_externe", "Le lien externe n'est affiché qu'une fois.")
    d.sec("Ce que voit l'intervenant externe")
    d.p("En ouvrant le lien, l'intervenant voit uniquement le bordereau : documents (indice, version), message, date de réponse attendue. Il peut télécharger, "
        "<b>accuser réception</b> et <b>répondre</b> (traitement terminé, version corrigée jointe, demande de précision, refus motivé). Les documents qu'il joint "
        "arrivent dans l'opération avec le statut « à vérifier » : ils ne sont jamais validés automatiquement.")
    d.img("102_portail_externe_bordereau", "Portail externe : sans compte, sans accès au reste de l'application.")
    d.note("L'accusé de réception atteste la réception, pas la validation du contenu. Les commentaires internes de l'agence ne sont jamais visibles : "
           "seuls les messages cochés « Visible des intervenants externes » le sont.")
    d.sec("Suivre une transmission")
    d.p("Ouvrez le bordereau : état de chaque destinataire (envoyé, reçu, en cours, précision demandée, refusé, version corrigée, terminé), réponses, "
        "état du lien (actif, expiré, révoqué, nombre d'accès), échanges et historique. <b>Bordereau PDF</b> produit le document à archiver.")
    d.img("104_transmission_detail", "Détail d'un bordereau : un document a été remplacé depuis l'envoi.")
    d.sec("Versions, indices et circulation d'un document")
    d.ul("<b>Nouvelle version</b> : indiquez l'indice (ou laissez l'indice suivant : A → B, 01 → 02) et la nature de la modification. L'ancienne version reste consultable.",
         "Les destinataires des transmissions précédentes sont prévenus ; les bordereaux concernés signalent que la version transmise a été remplacée.",
         "Onglet <b>Circulation</b> : versions (en vigueur / remplacée), transmissions, tâches et réserves liées ; <b>Comparer</b> deux versions "
         "(texte extrait : à confirmer sur le document lui-même).",
         "Statuts : document de travail, brouillon, en préparation, à vérifier, en attente de validation, transmis, en traitement, à corriger, corrigé, "
         "validé, refusé (motif obligatoire), diffusé, archivé. Valider, refuser, diffuser et archiver sont réservés aux personnes habilitées.")
    d.img("103_document_circulation", "Onglet Circulation : versions, transmission obsolète signalée, comparaison.")
    d.sec("Les tâches")
    d.steps("<b>Tâches › Nouvelle tâche</b>, ou <b>Créer une tâche</b> depuis un document, une réserve, un point de réunion (l'origine est conservée).",
            "Indiquez l'objectif, le <b>responsable</b> (une seule personne), les collaborateurs associés, le <b>validateur</b> (par défaut : vous), l'échéance, la priorité.",
            "Le responsable démarre la tâche, signale une attente ou un blocage (motif obligatoire), puis la <b>déclare terminée</b>.",
            "Le validateur <b>valide et clôture</b>, ou <b>refuse le résultat</b> (motif) : la tâche repart en cours.")
    d.img("106_tache_creation", "Création d'une tâche : responsable, validateur, échéance, priorité.")
    d.ul("Un commentaire ne change jamais le statut ; personne ne valide son propre résultat.",
         "Changer une échéance demande un motif, communiqué au créateur et au validateur.",
         "Vues rapides : mes tâches, à valider par moi, en retard, bloquées, sans responsable ; affichages liste, <b>tableau</b> (glisser-déposer), "
         "calendrier, chronologie ; regroupement par opération, collaborateur ou entreprise.")
    d.raw('<div class="grid2">')
    d.img("107_taches_a_valider", "Vue « À valider par moi ».")
    d.img("108_taches_kanban", "Affichage en tableau par statut.")
    d.raw("</div>")
    d.sec("Observations et réserves")
    d.steps("<b>Chantiers › Observations et réserves › Nouveau constat</b> : description, localisation, lot, entreprise, échéance, photos ; cliquez sur le plan "
            "pour poser un <b>repère</b> (la version du plan est enregistrée).",
            "Le constat est enregistré comme <b>observation</b>. Pour en faire une réserve ou une non-conformité, ouvrez-le et cliquez <b>Requalifier…</b> : "
            "la justification est obligatoire.",
            "Créez l'<b>espace de suivi de l'entreprise</b> (lien sécurisé) : elle y voit les points qui lui sont attribués et <b>déclare ses corrections</b>, photos à l'appui.",
            "Vous vérifiez : <b>Vérifié : lever</b> ou <b>Refuser la levée</b> (la réserve est rouverte, son historique conservé). Puis <b>Clôturer</b>.")
    d.img("109_constat_creation_repere", "Nouveau constat avec repère posé sur le plan.")
    d.img("111_portail_entreprise_reserves", "Espace entreprise : consultation et déclaration de correction — jamais de levée.")
    d.note("Une entreprise ne peut jamais lever une réserve ; une photo documente mais ne vaut pas levée sans vérification par la personne habilitée. "
           "Si le plan est remplacé, le repère est signalé comme posé sur une version antérieure.")
    d.img("112_reserve_historique", "Historique d'une réserve : qualification, déclaration externe, vérification, levée.")
    d.p("Exports : <b>Liste générale</b> (par lot), <b>Non levées par entreprise</b>, <b>Rapport de levée</b> (PDF) et tableau <b>Excel</b>. "
        "Les catégories (observation, anomalie, non-conformité, réserve, réserve de réception, demande de correction, demande de précision, "
        "point de vigilance, désordre) se renomment ou se désactivent dans <b>Administration › Réglages des modules › Coordination</b>.")
    d.img("110_reserves_liste", "Liste des observations et réserves, compteurs et liens des entreprises.")
    d.sec("Réunions et comptes rendus")
    d.ul("Ajoutez les points de la réunion et leur nature (information, décision, action, observation, précision, point à suivre).",
         "<b>Transformer…</b> relie un point à une tâche, une observation, une réserve (justifiée) ou une demande de précision ; le point suit l'état de l'élément créé.",
         "<b>Reporter les points non résolus</b> reprend les points ouverts de la réunion précédente avec le lien vers leur origine, sans jamais les dupliquer.",
         "<b>Proposer des actions depuis le texte</b> suggère des actions : rien n'est créé sans votre clic.")
    d.raw('<div class="grid2">')
    d.img("113_compte_rendu_points", "Points du compte rendu et suites données.")
    d.img("114_compte_rendu_report", "Points non résolus reportés à la réunion suivante.")
    d.raw("</div>")
    d.sec("Pilotage, notifications et réglages")
    d.ul("<b>Tableau de bord</b> et onglet <b>Coordination</b> d'un projet : à faire, en retard, bloqué, en attente de réponse, à valider, échéances à 14 jours.",
         "<b>Tâches › Pilotage de l'agence</b> : par opération et par collaborateur.",
         "Notifications classées <b>urgentes</b>, <b>action requise</b>, <b>informations</b>, <b>système</b>, avec filtre ; un rappel regroupé par jour.",
         "<b>menu personnel › Mon compte et sécurité › Mes notifications</b> : « actions seulement » et types de notification (les urgences restent toujours reçues).",
         "<b>Administration › Réglages des modules › Coordination</b> (administrateur) : libellés des statuts, catégories d'observation, délai des rappels.")
    d.img("115_pilotage_agence", "Pilotage de l'agence : par opération et par collaborateur.")
    d.raw('<div class="grid2">')
    d.img("116_notifications_niveaux", "Notifications filtrées : action requise.")
    d.img("117_reglages_coordination", "Réglages de coordination.")
    d.raw("</div>")

    d.part("Nouveautés de la version 1.10 — classer en lot, courriels, écrans allégés")
    d.sec("Classer plusieurs pièces à la fois")
    d.steps("<b>Documents › Bibliothèque › À classer</b> : les pièces sans dossier de l'opération, avec le dossier proposé, le motif et la certitude.",
            "Seules les propositions « Probable » sont cochées d'office ; changez le dossier d'une ligne si besoin, cochez à la main les autres.",
            "<b>Classer la sélection</b> (option <b>Appliquer aussi le nom proposé</b>) : le compte rendu indique, pièce par pièce, ce qui a été classé et "
            "ce qui ne l'a pas été (modifiée entre-temps, droit insuffisant…) ; les pièces non classées restent dans la liste. Chaque déplacement est inscrit au journal.")
    d.img("157_a_classer", "Vue « À classer » : propositions, certitude et nom conforme (espace de démonstration).", maxh=160)
    d.sec("Courriels et pièces jointes")
    d.p("Un courriel déposé (.eml) est conservé tel quel et décrit par son expéditeur, sa date et son objet. Chaque pièce jointe devient un document "
        "distinct, relié au courriel, avec sa propre proposition de classement dans « À classer ». Une pièce déjà présente dans l'opération n'est pas "
        "copiée : un lien est proposé. Les petites images de signature sont listées et importables à la demande. Un courriel Outlook (.msg) est conservé, "
        "sans extraction des pièces jointes.")
    d.sec("Menus « Plus »")
    d.p("La fiche d'un document, une tâche ouverte et l'économie d'une opération n'affichent plus que les actions courantes. Les autres sont dans le "
        "menu <b>Plus</b>, à deux clics : aucune n'a été retirée. Au clavier : flèches haut et bas, Début et Fin, première lettre d'une action, Entrée "
        "pour la lancer, Échap pour refermer le menu.")
    d.table(["Écran", "Toujours visible", "Dans « Plus »"], [
        ["Fiche d'un document", "Nouvelle version, Télécharger, Transmettre, Annoter", "Créer une tâche, Historique des modifications, Documents similaires, Supprimer (mettre à la corbeille)"],
        ["Liste des documents", "Le nom (ouvre la fiche), Télécharger", "—"],
        ["Tâche ouverte", "L'étape suivante habituelle, Valider / Refuser, Modifier", "Autres statuts (motif requis), Saisir du temps, Annuler la tâche"],
        ["Économie › Honoraires", "+ Contrat, Enregistrer la signature ou Préparer une facture, PDF, Émettre, Encaissement",
         "Lire un contrat ; Avenant, Proposer / Modifier l'échéancier, Ouvrir le contrat signé ; Avoir, Supprimer le brouillon"]], [22, 38, 40])
    d.raw('<div class="grid2">')
    d.img("153_fiche_document_plus", "Fiche d'un document : menu « Plus » ouvert.")
    d.img("154_tache_plus", "Tâche ouverte : autres statuts, temps, annulation.")
    d.raw("</div>")
    d.img("155_economie_plus", "Honoraires : menu « Plus » d'un contrat.", maxh=150)
    d.sec("Lisibilité")
    d.p("Les couleurs d'état (danger, attention, information, validé) et les teintes secondaires ont été légèrement ajustées pour que tous les textes et "
        "pastilles atteignent le contraste recommandé (WCAG 2.1, niveau AA), en thème clair comme en thème sombre. L'apparence générale est inchangée.")
    d.img("156_accueil_sombre", "Accueil en thème sombre.", maxh=150)

    d.part("Nouveautés de la version 1.7 — une navigation plus simple")
    d.p("La barre latérale ne montre plus que six rubriques au lieu de vingt-cinq entrées. Aucune fonction n'a été retirée et toutes les adresses "
        "restent valables : les pages se trouvent un niveau plus bas, en onglets sous le titre de chaque rubrique.")
    d.table(["Rubrique", "Pages (onglets)"], [
        ["Accueil", "Tableau de bord"],
        ["Projets", "Opérations, Chantiers, Réserves, Réunions, Planning, Terrain et urbanisme"],
        ["Pilotage", "Tâches, Coordination, Agenda (et Activité pour les collaborateurs)"],
        ["Gestion", "Honoraires, Commercial, Devis et marchés, Budget des travaux, Rentabilité, Contacts"],
        ["Équipe", "Collaborateurs, Temps, Charge et absences"],
        ["Documents", "Bibliothèque, Transmissions, Rapports"],
        ["Administration", "Agence, Réglages des modules, Intelligence artificielle, Sauvegardes, Journal et intégrité, Système (administrateurs)"],
    ], [22, 78])
    d.ul("<b>Fiche d'une opération</b> : cinq onglets — Synthèse, Mission, Économie, Chantier, Documents — qui regroupent les quatorze onglets précédents.",
         "<b>Ctrl K</b> : aller à n'importe quelle fonction en tapant son nom, ou lancer une recherche.",
         "<b>Réglages</b> : vos réglages personnels sont dans le menu personnel ; ceux de l'agence dans Administration ; ceux d'une rubrique via l'icône ⚙.",
         "<b>Sécurité</b> : un mot de passe fixé par un administrateur (nouveau compte ou réinitialisation) doit être remplacé à la première connexion.")
    d.img("140_navigation_rubriques", "Rubrique Projets : ses pages en onglets sous le titre, fil d'Ariane au-dessus.")
    d.img("142_fiche_operation_cinq_onglets", "Fiche d'une opération : cinq onglets, puis les pages de chaque onglet.")
    d.img("144_palette_ctrl_k", "Ctrl K : taper « congés » mène à Équipe › Charge et absences.")
    d.img("145_menu_personnel", "Le menu personnel : compte et sécurité, agendas, thème, déconnexion.")
    d.img("143_reglages_du_module", "L'icône ⚙ d'une rubrique ouvre ses réglages (ici Gestion : missions et phases, facturation).")
    d.img("146_barre_reduite", "Barre latérale réduite en colonne d'icônes.")
    d.img("148_mot_de_passe_a_changer", "Première connexion avec un mot de passe fixé par l'administrateur : il faut en choisir un nouveau.")

    d.part("Nouveautés de la version 1.5 — gestion de l'agence")
    d.p("Archipel41 gère désormais aussi l'économie de l'agence : mission et phases, intervenants, honoraires, facturation, temps passés, charge, "
        "pilotage et commercial. Tout se rattache à l'opération : rien n'est à ressaisir d'un module à l'autre. Le menu est regroupé en espaces : "
        "Projets, Pilotage, Gestion, Équipe et Documents (organisation de la version 1.7).")
    d.img("136_tableau_de_bord_erp", "Tableau de bord : navigation par espaces et bloc Économie.")
    d.sec("Mission et phases d'une opération")
    d.steps("Ouvrez l'opération, onglet <b>Mission et phases</b> : les phases suivent l'ordre de l'arborescence ARCHIPEL 41 (DIAG, ESQ, APS, APD, PC, PRO, DCE, ACT, VISA, DET, AOR…).",
            "Activez ou désactivez une phase, changez l'ordre (flèches), ajoutez une phase du catalogue ou une phase propre à l'opération.",
            "Dépliez une phase : responsable, collaborateurs et heures prévues, dates, budget d'honoraires, prestations, livrables reliés aux documents.",
            "<b>Valider la phase</b> (personnes habilitées) : décision tracée ; un livrable non remis est signalé avant confirmation ; « Rouvrir » demande un motif.")
    d.img("120_phase_detail", "Détail d'une phase : responsable, collaborateurs, heures prévues, budget, livrables.")
    d.note("Une personne affectée à une phase rejoint l'équipe du projet et reçoit une notification. Le catalogue des phases se modifie dans "
           "Administration › Réglages des modules › Missions et phases (administrateur) ; il ne change jamais une opération existante.")
    d.sec("Intervenants")
    d.p("Onglet <b>Intervenants</b> : mandataire (un seul), cotraitants, BET, contrôleur technique, SPS, OPC… choisis dans l'annuaire (ou hors annuaire), "
        "avec leur interlocuteur, leur mission et leur part d'honoraires. Le maître d'ouvrage de la fiche projet apparaît sans être recopié.")
    d.img("122_intervenants", "Intervenants de l'opération.")
    d.sec("Honoraires et facturation")
    d.steps("Onglet <b>Honoraires</b> › <b>Contrat</b> : intitulé, mode (forfait, pourcentage, régie), ventilation par phase et par intervenant ; ou <b>Plus › Lire un contrat</b> pour une proposition tirée du document (extraits cités).",
            "<b>Enregistrer la signature</b> : le montant initial est figé ; les budgets de phase encore vides reçoivent la part de l'agence.",
            "<b>Plus › Avenant</b> (menu du contrat) : variations positives ou négatives par phase ; une fois signé, il s'ajoute au montant actuel — l'initial ne change jamais.",
            "<b>Proposer depuis les phases</b> crée l'échéancier (visible tant qu'il est vide, sinon dans <b>Plus</b>, avec <b>Modifier l'échéancier</b>) ; "
            "<b>Facturer</b> une échéance prépare une facture (brouillon, aperçu PDF).",
            "<b>Émettre</b> (personnes habilitées) attribue le numéro définitif, fige les mentions, range le PDF dans les documents de l'opération ; puis <b>Encaissement</b>, "
            "ou <b>Plus › Avoir</b> sur la ligne de la facture.")
    d.img("125_contrat_honoraires", "Contrat d'honoraires ventilé par phase et par intervenant.")
    d.img("126_honoraires_operation", "Honoraires d'une opération : actuel, facturé, encaissé, reste à facturer, factures.")
    d.note("Avant la première facture réelle, complétez Administration › Agence (SIRET, adresse) et Administration › Réglages des modules › Facturation (forme juridique, TVA intracommunautaire, "
           "IBAN, mentions). Une facture émise ne se modifie ni ne se supprime : on l'annule par un avoir. Les factures s'émettent sur le serveur de l'agence.", "Important")
    d.sec("Temps passés")
    d.steps("<b>Équipe › Temps › Ma semaine</b> : une ligne par opération et phase (ou activité interne), une case par jour.",
            "<b>Soumettre à validation</b> : le responsable de chaque phase est prévenu ; il valide ou refuse (motif) dans l'onglet <b>À valider</b>.",
            "Depuis une tâche : <b>Saisir du temps sur cette tâche</b> reprend l'opération et la phase.")
    d.raw('<div class="grid2">')
    d.img("127_feuille_de_temps", "Feuille de temps de la semaine.")
    d.img("128_temps_a_valider", "Temps à valider par le responsable de phase.")
    d.raw("</div>")
    d.img("129_temps_operation", "Temps prévus et passés d'une opération, par phase.")
    d.sec("Charge et absences")
    d.p("<b>Équipe › Charge et absences</b> : pour chaque personne, capacité (horaire hebdomadaire moins les absences validées), heures prévues sur les phases "
        "et heures saisies ; une surcharge est signalée. Les congés se demandent dans Temps passés › Absences et se valident par la direction.")
    d.img("132_charge", "Charge des collaborateurs sur quatre semaines.")
    d.sec("Économie et pilotage")
    d.p("Onglet <b>Économie</b> d'une opération (équipe de l'opération et personnes habilitées) : honoraires de l'agence, facturé, encaissé, temps, coût interne "
        "(heures × coût horaire en vigueur), coûts externes, marge prévisionnelle, alertes avec leur source, et une <b>synthèse proposée</b> à relire. "
        "<b>Gestion › Rentabilité</b> rassemble toutes les opérations et les alertes : dépassement de temps, opération déficitaire, retard de facturation, "
        "facture impayée, honoraires insuffisants, échéance contractuelle, surcharge d'équipe.")
    d.img("130_economie_operation", "Tableau économique d'une opération.")
    d.img("131_pilotage_economique", "Gestion › Rentabilité : l'économie de l'agence.")
    d.note("Les coûts horaires individuels (Équipe › ⚙ Coûts horaires) ne sont visibles que des personnes autorisées ; les autres voient des coûts agrégés.")
    d.sec("Commercial")
    d.steps("<b>Commercial › Opportunité</b> : client ou nouveau prospect, origine, honoraires estimés, probabilité.",
            "<b>Proposition d'honoraires</b> par phase ; marquez-la <b>Transmise</b> (l'application n'envoie rien), puis <b>Acceptée</b> ou <b>Refusée</b>.",
            "Affaire gagnée : <b>Créer l'opération</b> reprend le client, les phases de la proposition et un contrat d'honoraires en brouillon.")
    d.img("133_commercial_proposition", "Opportunité et propositions versionnées.")
    d.img("134_operation_issue_du_commercial", "Opération créée depuis l'affaire gagnée : contrat brouillon repris de la proposition.")

    d.part("Questions fréquentes")
    d.table(["Question", "Réponse"], [
        ["Une prestation n'apparaît pas dans un devis : est-elle exclue ?", "Non. Elle est « non renseignée » : demandez à l'entreprise de préciser. Seule une mention expresse rend un poste « non inclus »."],
        ["Les totaux du devis diffèrent de ceux de l'entreprise.", "Le moteur recalcule chaque ligne (quantité × prix unitaire, arrondi au centime) ; l'écart et sa cause sont affichés dans les anomalies."],
        ["Puis-je modifier un devis validé ?", "Oui (selon vos droits) ; la modification est historisée et le devis peut être revalidé."],
        ["L'assistant répond « mode sans IA générative ».", "Aucun fournisseur d'IA n'est configuré ou autorisé pour ce contenu : il cite les passages pertinents de vos documents."],
        ["La météo affiche « simulée ».", "Le mode démonstration de la météo est activé (Administration › Réglages des modules › Météo)."],
        ["Comment retrouver un ancien document ?", "Recherche globale (en haut) ou recherche dans le contenu (module Documents)."],
    ], [38, 62])
    return d
