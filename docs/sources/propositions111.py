"""ARCHIPEL41 1.11 — Problèmes, inconvénients, solutions et propositions pour faire d'Archipel41 un outil simple, rapide
et intuitif. Texte rédigé à la main (situation au 9 décembre 2026). Les chiffres cités viennent des relevés de
tests/reports (parcours_1.10.json, perf_apres.json, lot3_inventaire_apres.json, windows_ci_1.11.json) et du dépôt.
Ce document propose ; il ne décide rien : chaque proposition qui change l'application attend l'accord de l'agence."""
from layout import Doc


def probleme(d: Doc, code: str, titre: str, constat: str, gene: str, solution: str):
    d.h3(f"{code} · {titre}")
    d.p(f"<b>Constat.</b> {constat}", f"<b>Ce que ça coûte au quotidien.</b> {gene}", f"<b>Solution.</b> {solution}")


def proposition(d: Doc, titre: str, idee: str, concretement: list[str], mesure: str):
    d.h3(titre)
    d.p(idee)
    d.ul(*concretement)
    d.p(f"<b>Comment on saura que c'est réussi :</b> {mesure}")


def build() -> Doc:
    d = Doc("Archipel41 : problèmes, solutions et propositions",
            "Tout ce qui freine l'application aujourd'hui, comment le corriger, et comment en faire un outil "
            "qu'on ouvre sans y penser, plutôt qu'un logiciel qu'il faut apprendre.", "Propositions 1.11")

    # ------------------------------------------------------------------ 1
    d.part("Le diagnostic en une page",
           "Archipel41 est solide : il ne perd pas de documents, il contrôle les droits, il fonctionne hors connexion et "
           "il est testé. Mais il ressemble encore à un logiciel qu'on apprend, pas à un outil qu'on prend en main.")
    d.p("Les fondations sont bonnes. Les 292 tests du moteur, les 392 vérifications dans le navigateur, les 100 "
        "scénarios d'agence et l'essai sur un vrai Windows réussissent. Aucun écran ne déborde ni ne plante, sur "
        "téléphone, tablette ou ordinateur.")
    d.p("Ce qui manque n'est pas une fonction de plus. C'est la facilité. Cinq signes le montrent, tous mesurés :")
    d.ul("<b>Le mode d'emploi fait 93 pages.</b> Un outil qu'on comprend en le regardant n'a pas besoin d'un livre.",
         "<b>Certains écrans sont chargés.</b> La liste des documents montre 35 boutons, un document ouvert en montre 46 "
         "répartis sur 8 onglets, une tâche ouverte 22 boutons sur 8 onglets, l'économie d'un projet 21 boutons.",
         "<b>Neuf entrées de navigation sont toujours visibles</b>, pour tout le monde, même pour un collaborateur qui "
         "n'utilisera jamais l'économie ou le commercial.",
         "<b>Certaines attentes se sentent.</b> L'application met 5 à 20 secondes à démarrer. Le pilotage économique de "
         "l'agence répond en 2,7 secondes, le tableau de bord en 0,8 seconde.",
         "<b>Le premier contact est méfiant.</b> L'installateur n'est pas signé : Windows affiche « Windows a protégé "
         "votre ordinateur » avant même la première ouverture.")
    d.note("Rendre l'outil plus simple ne veut pas dire retirer des fonctions. Il s'agit de montrer à chacun ce dont il "
           "a besoin maintenant, et de garder le reste à portée de main, sans qu'il encombre.", "L'idée directrice")

    # ------------------------------------------------------------------ 2
    d.part("Problèmes et inconvénients, avec leur solution",
           "Chaque point suit le même ordre : ce qu'on observe, ce que ça coûte à l'agence au quotidien, et la "
           "correction proposée. Les points sont regroupés par moment d'usage.")

    d.sec("Installer et ouvrir l'application")
    probleme(d, "P1", "L'installateur n'est pas signé",
             "Au premier lancement, Windows affiche l'alerte SmartScreen. Il faut cliquer sur « Informations "
             "complémentaires » puis sur « Exécuter quand même ». Un antivirus peut aussi le bloquer.",
             "La première impression est celle d'un logiciel douteux. Un collaborateur prudent s'arrête là, et le "
             "service informatique d'un client ou d'un partenaire refusera de l'installer.",
             "Signer l'installateur. La voie la moins chère est Azure Trusted Signing, autour de 10 € par mois. Un "
             "certificat standard coûte environ 200 à 500 € par an. Le certificat ne doit jamais entrer dans le dépôt : "
             "la signature se fait dans le workflow, à partir d'un secret.")
    probleme(d, "P2", "Le démarrage prend 5 à 20 secondes",
             "À chaque ouverture, la fenêtre attend que le moteur Python démarre (écran « Démarrage du moteur "
             "local… »).",
             "On ouvre un outil pour retrouver un plan en dix secondes. Si l'ouverture en prend autant, on ne l'ouvre "
             "plus spontanément, et on revient à l'Explorateur Windows.",
             "Garder le moteur actif en arrière-plan, avec une icône près de l'horloge, et le lancer à l'ouverture de "
             "la session Windows. Fermer la fenêtre ne quitterait plus l'application. Afficher l'interface "
             "immédiatement, à partir des données déjà présentes sur le poste, puis la compléter dès que le moteur "
             "répond. Objectif : fenêtre utilisable en moins de 2 secondes.")
    probleme(d, "P3", "L'installateur pèse 208 Mo",
             "Python, le moteur, Tesseract (la lecture des scans) et ses langues sont embarqués dans l'installateur.",
             "Le téléchargement est long sur une connexion de chantier ou d'agence modeste, et chaque mise à jour "
             "repasse les 208 Mo.",
             "Faire des mises à jour différentielles, qui ne téléchargent que ce qui a changé. Garder l'installateur "
             "complet pour la première installation : c'est ce qui permet de travailler hors connexion.")
    probleme(d, "P4", "Pas de mise à jour automatique",
             "Pour passer à une nouvelle version, il faut télécharger et relancer l'installateur sur chaque poste.",
             "Dans une agence de dix personnes, les postes finissent par avoir des versions différentes : bugs déjà "
             "corrigés qui réapparaissent, synchronisation fragilisée.",
             "Mise à jour silencieuse au redémarrage, avec retour automatique à la version précédente si le moteur ne "
             "démarre pas, et sauvegarde des données juste avant. Elle demande un serveur de distribution et "
             "l'installateur signé (P1). Elle reste désactivée tant que vous ne l'avez pas décidé.")
    probleme(d, "P5", "Essayé sur Windows Server, pas encore sur un vrai poste de l'agence",
             "L'essai automatique tourne sur Windows Server 2022, sans antivirus tiers. L'échec d'installation "
             "intermittent des versions précédentes (B4) ne s'est pas reproduit, mais sa cause n'est pas connue.",
             "Une surprise reste possible le jour de l'installation chez vous : antivirus, droits restreints, dossier "
             "synchronisé par OneDrive.",
             "Faire un essai encadré sur deux postes réels de l'agence avant le déploiement, avec la liste de "
             "vérification du guide d'installation, et garder le diagnostic d'installation actif.")

    d.sec("Comprendre l'outil la première semaine")
    probleme(d, "P6", "Un mode d'emploi de 93 pages",
             "Le guide utilisateur décrit chaque module en huit rubriques (objectif, utilité, procédure, exemple…).",
             "Personne ne lit 93 pages avant de commencer. Le guide sert alors de preuve que l'outil est compliqué, "
             "pas d'aide.",
             "Mettre l'aide dans l'écran plutôt que dans le livre. Un bouton « ? » sur chaque écran ouvre trois "
             "lignes et un exemple. Les écrans vides expliquent quoi faire (« Aucun document : glissez un fichier "
             "ici »). Le guide devient une prise en main de 15 pages, avec la référence complète à part.")
    probleme(d, "P7", "Le vocabulaire est celui des développeurs",
             "Des termes techniques apparaissent à l'écran ou dans l'aide : OCR, référentiel v7, synchronisation, "
             "journal scellé, moteur local, migration, et opération à côté de projet.",
             "Chaque mot inconnu est une hésitation. Deux mots pour la même chose (projet et opération) font croire "
             "à deux objets différents.",
             "Parler le langage de l'agence : « lecture du texte » plutôt qu'OCR, « plan de classement de l'agence » "
             "plutôt que référentiel v7, « envoyer à l'agence » plutôt que synchroniser, « historique » plutôt que "
             "journal scellé. Choisir un seul mot entre projet et opération et s'y tenir partout.")
    probleme(d, "P8", "Tout le monde voit tout",
             "Les six rubriques plus l'Administration, soit neuf entrées, sont visibles pour chacun. Les droits "
             "bloquent ce qui est interdit, mais l'écran reste le même pour un dessinateur et pour le gérant.",
             "Un collaborateur qui ne fait que des plans et des comptes rendus traverse l'économie, le commercial et "
             "les honoraires pour trouver ses documents.",
             "Adapter l'écran au métier. Le gérant voit tout. Un collaborateur voit Aujourd'hui, Projets, Documents "
             "et Agenda. L'administrateur peut désactiver un module que l'agence n'utilise pas (le commercial, par "
             "exemple) : il disparaît pour tous, sans perte de données.")

    d.sec("Travailler au quotidien")
    probleme(d, "P9", "Des écrans qui montrent toutes leurs actions à la fois",
             "Mesures sur la démonstration : 35 boutons sur la liste des documents, 46 sur un document ouvert "
             "(8 onglets), 22 sur une tâche (8 onglets), 21 sur l'économie d'un projet. L'arborescence de la liste "
             "des documents ajoute un bouton « Déplier » par dossier.",
             "L'œil cherche au lieu de voir. Le risque de clic à côté augmente, surtout sur un portable de chantier.",
             "Une règle par écran : une action principale, deux ou trois secondaires, le reste dans « Plus ». La "
             "version 1.10 l'a déjà fait pour quatre écrans ; il faut l'étendre aux autres. La fiche d'un projet "
             "passe de sept onglets à une seule page qui défile, en sections repliables, avec un sommaire latéral.")
    probleme(d, "P10", "Des formulaires longs",
             "La fenêtre « Nouvelle opération » affiche 14 champs, dont 2 obligatoires (code et nom). Les formulaires "
             "de l'économie (contrats, factures, temps) comptent ensemble environ 70 champs, ceux de la coordination "
             "environ 63.",
             "Même quand peu de champs sont obligatoires, une fenêtre pleine donne l'impression de remplir un dossier "
             "administratif. On repousse, puis on oublie.",
             "Créer avec le minimum : un projet en trois champs visibles (nom, maître d'ouvrage, adresse), avec un code "
             "proposé automatiquement selon la numérotation de l'agence. Le reste se "
             "complète plus tard, directement dans la fiche, avec un enregistrement automatique. Préremplir tout ce "
             "qui peut l'être : phases et honoraires selon le type de projet, adresse depuis le maître d'ouvrage, "
             "dates depuis le planning.")
    probleme(d, "P11", "Confirmer au lieu de pouvoir annuler",
             "Supprimer, déplacer ou reclasser passe par une fenêtre de confirmation. La corbeille permet de "
             "restaurer, mais il faut aller la chercher.",
             "Les confirmations ralentissent les gestes sûrs, et on finit par cliquer « Oui » sans lire.",
             "Agir tout de suite et proposer « Annuler » pendant dix secondes dans le message qui s'affiche. Garder "
             "la confirmation pour les seuls gestes irréversibles : suppression définitive et purge.")
    probleme(d, "P12", "Des écrans de synthèse lents",
             "Temps mesurés sur la démonstration de 20 projets : pilotage économique de l'agence 2,7 s, tableau de "
             "bord 0,8 s, recherche 0,44 s, synthèse de coordination 0,44 s. La liste des projets envoie 540 ko à "
             "chaque ouverture.",
             "Ce sont justement les écrans qu'on ouvre le plus souvent, et l'attente grandira avec le nombre de "
             "projets.",
             "Calculer les synthèses au moment où une donnée change, pas à chaque ouverture. Ne charger que les "
             "projets affichés. Afficher l'écran immédiatement avec les dernières valeurs connues, puis le "
             "rafraîchir. Objectif : tout écran courant en moins de 300 ms.")

    d.sec("Les documents et le classement")
    probleme(d, "P13", "Deux dossiers du plan de classement sont encore provisoires",
             "Le contenu de 13_Données-Projet et de 14_Classement n'est pas validé. L'application les garde tels "
             "quels.",
             "Les documents qui y vont n'ont pas de règle stable, et la file « À classer » risque de gonfler.",
             "Prévoir une séance de travail courte pour décider de leur contenu. Je prépare la liste des documents "
             "de la démonstration qui y tombent aujourd'hui, pour décider sur des cas réels. Cette décision vous "
             "revient : aucune règle n'est changée sans vous.")
    probleme(d, "P14", "Classer reste un geste en plusieurs étapes",
             "Importer, vérifier la proposition, choisir un dossier dans une arborescence à déplier, valider. Le "
             "classement par lot de la 1.10 a beaucoup aidé, mais il faut ouvrir l'écran « À classer ».",
             "Classer est la tâche la plus répétée de l'agence. Chaque étape de trop, multipliée par des centaines "
             "de documents, devient des heures.",
             "Pouvoir glisser un fichier n'importe où dans la fenêtre, ou un courriel depuis Outlook. Une carte "
             "s'affiche avec la proposition (projet, dossier, nature, version), et Entrée valide. En cas de doute, "
             "deux ou trois choix cliquables plutôt qu'une arborescence complète.")
    probleme(d, "P15", "Pas d'aperçu pour les plans DWG",
             "Les PDF, les images et les documents bureautiques ont un aperçu. Les DWG se téléchargent pour être "
             "ouverts dans le logiciel de DAO.",
             "Pour vérifier un indice de plan, il faut ouvrir AutoCAD, ce qui prend du temps et une licence.",
             "Afficher l'aperçu enregistré dans le DWG s'il existe, sinon le PDF de même nom et de même indice. Un "
             "vrai lecteur DWG serait une nouvelle bibliothèque : il vous serait présenté avant (licence, "
             "maintenance, alternatives).")

    d.sec("Travailler à plusieurs et en sécurité")
    probleme(d, "P16", "Le serveur de l'agence demande un informaticien",
             "Le mode à plusieurs demande un serveur Linux, Docker, un nom de domaine et un certificat HTTPS.",
             "Une agence sans service informatique ne le mettra pas en place seule. Elle restera en postes isolés, "
             "ou abandonnera.",
             "Proposer deux voies plus simples. La première : un « poste serveur » Windows, l'application installée "
             "sur un poste de l'agence qui reste allumé, joignable par les autres sur le réseau local. La seconde : "
             "un hébergement géré, en France, pour un coût mensuel. La voie Docker reste pour les prestataires.")
    probleme(d, "P17", "Les sauvegardes du poste sont manuelles",
             "Sur un poste seul, la sauvegarde se fait par « Sauvegarder maintenant ». Le serveur a une procédure "
             "automatique, décrite dans le guide.",
             "Une sauvegarde qu'on doit penser à faire est une sauvegarde qui n'existe pas le jour de la panne.",
             "Sauvegarder automatiquement chaque jour, avec rotation, vers un dossier choisi (disque externe, NAS, "
             "dossier synchronisé). Afficher sur l'accueil la date de la dernière sauvegarde, et une alerte "
             "au-delà de sept jours.")
    probleme(d, "P18", "Le conflit est signalé, mais c'est à vous de refaire",
             "Si deux personnes modifient la même fiche, la seconde reçoit un refus, sans perte : sa saisie reste à "
             "l'écran.",
             "C'est sûr, mais frustrant : on découvre le conflit après coup.",
             "Montrer qui est en train de consulter la fiche (« Claire est sur ce document »). Fusionner "
             "automatiquement quand les deux changements ne touchent pas les mêmes champs. Ne demander l'arbitrage "
             "que pour un même champ modifié deux fois.")
    probleme(d, "P19", "Points techniques en attente",
             "Le journal est scellé sans ancrage extérieur. react-router 6 et electron-builder 25 portent des "
             "alertes connues, sans chemin d'exploitation identifié dans Archipel41.",
             "Aucun effet visible aujourd'hui, mais une dette qui grossit si on attend.",
             "Planifier les deux mises à niveau dans une version technique dédiée, avec les tests complets. Dater "
             "le journal chaque jour auprès d'un tiers horodateur si vous voulez une preuve opposable.")

    d.sec("La documentation et l'impression")
    probleme(d, "P20", "Les captures d'écran consomment l'encre",
             "Depuis la nouvelle présentation, les pages n'ont plus de fond coloré. Mais les captures montrent les "
             "grands panneaux vert foncé de l'écran de connexion et de l'accueil.",
             "Le guide utilisateur imprimé consomme presque autant d'encre qu'avant.",
             "Refaire les captures en thème clair, cadrées sur la zone utile plutôt que sur la fenêtre entière.")

    # ------------------------------------------------------------------ 3
    d.part("Mes propositions : un outil, pas un logiciel",
           "Un logiciel demande qu'on l'apprenne. Un outil se laisse prendre en main : on voit à quoi il sert, il "
           "répond tout de suite, il ne pose pas de question inutile, et il pardonne les erreurs.")
    d.p("Les douze propositions qui suivent appliquent cinq principes :")
    d.ul("<b>Une chose à faire, bien visible.</b> Chaque écran a une action principale.",
         "<b>Zéro attente perçue.</b> L'écran s'affiche tout de suite, le calcul suit.",
         "<b>Zéro question inutile.</b> L'outil propose, et on corrige seulement si c'est faux.",
         "<b>Le droit à l'erreur.</b> « Annuler » plutôt que « Êtes-vous sûr ? ».",
         "<b>Le métier d'abord.</b> Les mots, les étapes et les écrans de l'agence, pas ceux du logiciel.")

    d.sec("Prendre en main sans mode d'emploi")
    proposition(d, "1. L'écran « Aujourd'hui »",
                "Remplacer le tableau d'indicateurs de l'accueil par une liste de ce que la personne doit faire "
                "maintenant, avec l'action à portée de clic.",
                ["« 3 documents à classer » : la carte de classement s'ouvre sur place.",
                 "« Visa à rendre au lot 05 avant jeudi » : le document et le bouton Viser.",
                 "« Réunion de chantier demain à 9 h, Groupe scolaire » : le dernier compte rendu et les réserves "
                 "ouvertes.",
                 "« Facture d'honoraires APD à émettre » : la facture préparée, à vérifier.",
                 "Les indicateurs restent accessibles, mais en dessous et repliés."],
                "un nouveau collaborateur sait quoi faire le matin sans avoir rien lu.")
    proposition(d, "2. Une barre « Que voulez-vous faire ? »",
                "La recherche Ctrl K existe déjà. La placer en haut de chaque écran et lui faire comprendre des "
                "intentions, pas seulement des noms.",
                ["« nouveau projet », « CR chantier Dupont », « devis menuiserie lot 05 », « congés Claire ».",
                 "Le résultat propose l'action (créer, ouvrir, rédiger), pas seulement une page.",
                 "Les raccourcis apparaissent à côté de chaque résultat, pour qu'on les apprenne en passant."],
                "la plupart des actions courantes se lancent au clavier en moins de trois secondes.")
    proposition(d, "3. Une aide dans l'écran, et des écrans vides qui expliquent",
                "Remplacer la lecture du guide par une aide courte, là où on en a besoin.",
                ["Un bouton « ? » par écran : trois lignes, un exemple, un lien vers le détail.",
                 "Un écran vide dit quoi faire et propose le bouton correspondant.",
                 "À la première visite d'un écran, une seule bulle qui montre l'action principale, et pas de visite "
                 "guidée en dix étapes."],
                "le guide de prise en main tient en 15 pages.")
    proposition(d, "4. Un écran par métier",
                "Adapter l'interface au profil, au lieu de montrer la même chose à tous.",
                ["Profils proposés : Gérant, Chef de projet, Architecte, Dessinateur, Assistante administrative.",
                 "Chacun a sa navigation (quatre à six entrées) et son écran « Aujourd'hui ».",
                 "L'administrateur active ou désactive les modules pour toute l'agence.",
                 "Les droits restent contrôlés par le serveur, comme aujourd'hui : c'est l'affichage qui s'adapte."],
                "un dessinateur n'a jamais plus de cinq entrées de navigation.")

    d.sec("Aller vite")
    proposition(d, "5. Ouvrir en deux secondes, répondre en trois dixièmes",
                "Rendre la vitesse imperceptible, car c'est elle qui donne envie de revenir.",
                ["Moteur gardé actif en arrière-plan (P2).",
                 "Synthèses calculées au moment des changements, pas à l'ouverture (P12).",
                 "Affichage immédiat avec les dernières valeurs connues, puis mise à jour.",
                 "Les actions s'appliquent à l'écran tout de suite et s'enregistrent en arrière-plan, comme le "
                 "fait déjà le mode hors connexion."],
                "fenêtre utilisable en moins de 2 s, tout écran courant en moins de 300 ms.")
    proposition(d, "6. Glisser, déposer, c'est classé",
                "Faire du classement un geste unique.",
                ["Déposer des fichiers n'importe où dans la fenêtre, ou un courriel depuis Outlook.",
                 "Une carte par fichier : projet, dossier, nature et version proposés. Entrée valide, Tab corrige.",
                 "Plusieurs fichiers à la fois : une liste de cartes à valider d'un coup.",
                 "Les cas douteux restent dans « À classer », comme aujourd'hui : rien n'est rangé au hasard."],
                "un document courant est classé en un geste et une touche.")
    proposition(d, "7. Créer en trois champs, compléter en tapant",
                "Supprimer la sensation de remplir un formulaire administratif.",
                ["Création d'un projet : nom, maître d'ouvrage, adresse ; code proposé automatiquement. Les 11 autres champs "
                 "viennent plus tard.",
                 "Modèles de projet (logement, équipement public, réhabilitation, aménagement intérieur) qui "
                 "préremplissent phases, honoraires, tâches types et dossiers.",
                 "Modification directe dans la fiche : on clique sur une valeur, on tape, c'est enregistré.",
                 "« Annuler » pendant dix secondes après chaque action (P11)."],
                "créer un projet prend moins de 30 secondes.")

    d.sec("Sur le chantier et en réunion")
    proposition(d, "8. Le mode chantier sur téléphone",
                "Un écran pensé pour une main, un casque et une mauvaise connexion.",
                ["Trois gros boutons : Photo, Réserve, Note.",
                 "Une photo devient une réserve en trois touchers : localisation sur le plan, lot, commentaire.",
                 "Dictée des notes au lieu de les taper, avec la reconnaissance vocale du téléphone.",
                 "Tout fonctionne hors connexion et part au retour du réseau, comme aujourd'hui."],
                "une réserve est saisie en moins de 20 secondes, debout, sur le chantier.")
    proposition(d, "9. Le compte rendu de réunion qui s'écrit presque seul",
                "Préparer le compte rendu à partir de ce que l'outil sait déjà.",
                ["Ordre du jour prérempli avec les réserves ouvertes, les visas en attente et les échéances.",
                 "Pendant la réunion, on coche, on note et on dicte.",
                 "À la fin, le compte rendu est mis en forme, diffusé par bordereau et classé.",
                 "L'assistant peut reformuler les notes si vous l'activez, et rien ne part sans relecture."],
                "le compte rendu est diffusé le jour même.")

    d.sec("Un design qui s'efface")
    proposition(d, "10. Une règle visuelle stricte",
                "Garder l'identité actuelle, mais la discipliner.",
                ["Une seule couleur d'action. Le rouge pour l'alerte, le gris pour le reste.",
                 "Des zones cliquables d'au moins 40 pixels, pour le portable et l'écran tactile.",
                 "Un réglage de densité (confortable ou compact) pour ceux qui travaillent sur grand écran.",
                 "La même place pour la même chose : action principale en haut à droite, « Plus » à côté, retour en "
                 "haut à gauche."],
                "aucun écran n'a plus de trois boutons visibles hors listes.")
    proposition(d, "11. Des notifications qui ne dérangent pas",
                "Regrouper plutôt qu'interrompre.",
                ["Un seul résumé par jour, choisi par la personne, plutôt qu'une notification par événement.",
                 "Une interruption seulement pour l'urgent : visa en retard, réunion dans l'heure, conflit."],
                "moins de cinq notifications par jour et par personne.")

    d.sec("Installer et entretenir sans informaticien")
    proposition(d, "12. Installer une fois, ne plus y penser",
                "Que l'outil s'occupe de lui-même.",
                ["Installateur signé (P1).",
                 "Mise à jour silencieuse avec retour arrière automatique (P4), si vous la décidez.",
                 "Sauvegarde automatique quotidienne, avec sa date visible sur l'accueil (P17).",
                 "« Poste serveur » Windows ou hébergement géré, au lieu de Docker (P16).",
                 "Un écran « Santé » unique : version, dernière sauvegarde, espace disque, état de la "
                 "synchronisation, avec la correction proposée."],
                "une agence de cinq personnes s'équipe sans aide extérieure.")

    # ------------------------------------------------------------------ 4
    d.part("Par où commencer",
           "Un ordre proposé, du plus rentable au plus ambitieux. Chaque lot se livre seul, avec ses mesures avant "
           "et après, sur la branche de travail, sans fusion sans votre accord.")
    d.steps("<b>Lot A, sans friction (environ 2 à 3 semaines).</b> Démarrage en arrière-plan (P2), synthèses "
            "rapides (P12), « Annuler » au lieu des confirmations (P11), création de projet en trois champs, "
            "sauvegarde automatique (P17), vocabulaire unifié (P7). Ce lot ne demande aucune nouvelle bibliothèque.",
            "<b>Lot B, un écran par personne.</b> Écran « Aujourd'hui » (1), profils et modules activables (4), "
            "barre « Que voulez-vous faire ? » (2), allègement des écrans restants (P9), aide dans l'écran (3).",
            "<b>Lot C, le classement en un geste.</b> Glisser-déposer global et depuis Outlook (6), modèles de "
            "projet (7), décision sur 13_Données-Projet et 14_Classement (P13).",
            "<b>Lot D, le chantier.</b> Mode chantier sur téléphone (8) et compte rendu assisté (9).",
            "<b>Lot E, l'entretien.</b> Signature (P1), mise à jour automatique (P4), poste serveur ou hébergement "
            "géré (P16), mises à niveau techniques (P19).")
    d.tip("Avant le lot A, faire tester l'application pendant 30 minutes à deux personnes de l'agence qui ne l'ont "
          "jamais vue, avec cinq tâches courantes (créer un projet, classer un devis, retrouver un plan, saisir une "
          "réserve, préparer une facture). Noter où elles hésitent. Refaire le même test après chaque lot : c'est la "
          "meilleure mesure de la facilité.", "Le test qui dira si c'est réussi")

    # ------------------------------------------------------------------ 5
    d.part("Ce qui demande votre décision")
    d.ul("<b>13_Données-Projet et 14_Classement</b> : leur contenu définitif.",
         "<b>Signature de l'installateur</b> : Azure Trusted Signing (≈10 €/mois) ou certificat (≈200 à 700 €/an).",
         "<b>Mise à jour automatique</b> : l'activer, et avec quel serveur de distribution.",
         "<b>Serveur de l'agence</b> : poste serveur Windows, hébergement géré, ou Docker.",
         "<b>Profils et modules</b> : quels profils, quels modules visibles par défaut.",
         "<b>Un seul mot</b> : « projet » ou « opération ».",
         "<b>Nouvelles bibliothèques</b> éventuelles (lecteur DWG, par exemple) : présentées avant toute installation, "
         "avec licence, maintenance, failles connues et solution sans dépendance.",
         "<b>Ordre des lots</b> : celui proposé au chapitre 4, ou un autre selon vos priorités.")
    d.note("Rien de ce document n'est encore réalisé : ce sont des propositions. Les chiffres cités sont des mesures "
           "faites sur la démonstration de 20 projets. Les durées des lots sont des estimations.", "À retenir")
    return d
