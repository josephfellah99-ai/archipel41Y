"""ÉTAT D'ARCHIPEL41 1.11 — rapport descriptif : ce que fait l'application, comment elle est construite, sa logique de
travail, son schéma directeur et la méthode pour la suite. Texte rédigé à la main (situation au 9 décembre 2026) ;
les chiffres de tests viennent de tests/reports et du workflow Windows (exécution 48303035451)."""
from layout import Doc

# Schémas dessinés en HTML, aux couleurs de la charte (vert #253A33, gris-vert #718578, sable #E8E3D8, ambre #B07A26).
STYLE = """<style>
.plan { border: 1px solid #E2DDD1; border-radius: 2.5mm; padding: 4mm; margin: 3mm 0 2mm; background: #F8F7F2; page-break-inside: avoid; }
.plan .ttl { font-size: 8.6pt; font-weight: 600; color: #718578; text-transform: uppercase; letter-spacing: .06em; margin-bottom: 3mm; }
.arch { display: grid; grid-template-columns: 1fr 9mm 1fr; }
.arch .col { display: flex; flex-direction: column; gap: 1.6mm; }
.arch .zone { font-size: 8.4pt; font-weight: 600; color: #718578; margin-bottom: .5mm; }
.bx { background: #fff; border: 1px solid #E2DDD1; border-left: 3px solid #253A33; border-radius: 1.5mm; padding: 2mm 2.6mm; font-size: 8.8pt; line-height: 1.4; }
.bx b { display: block; font-size: 9.4pt; color: #253A33; }
.bx.soft { border-left-color: #B9C6BC; }
.bx.wait { border-left-color: #B07A26; background: #FBF1E3; }
.dn { text-align: center; color: #718578; font-size: 9pt; line-height: 1; }
.sync { display: flex; align-items: center; justify-content: center; writing-mode: vertical-rl; color: #253A33; font-size: 8.4pt; font-weight: 600; }
.route { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(4, 1fr); gap: 2.4mm; counter-reset: r; }
.route li { background: #fff; border: 1px solid #E2DDD1; border-radius: 1.5mm; padding: 2.4mm; font-size: 8.6pt; line-height: 1.4; margin: 0; }
.route li::before { counter-increment: r; content: counter(r); display: flex; align-items: center; justify-content: center; width: 5.6mm; height: 5.6mm;
  border-radius: 50%; background: #253A33; color: #fff; font-size: 8pt; font-weight: 600; margin-bottom: 1.2mm; }
.route li b { display: block; font-size: 9.2pt; color: #253A33; }
.route li.gate { border-color: #253A33; background: #EEF2EF; }
.rules { display: grid; grid-template-columns: repeat(3, 1fr); gap: 3mm; margin-top: 3.4mm; }
.rules div { border-top: 2px solid #253A33; padding-top: 1.4mm; font-size: 8.6pt; line-height: 1.4; }
.rules b { display: block; color: #253A33; }
.time { display: grid; grid-template-columns: repeat(5, 1fr); }
.st { padding-right: 3mm; }
.st .ln { height: 3mm; border-top: 2.4px solid #253A33; position: relative; margin: 1.6mm 0 2.4mm; }
.st .ln::after { content: ""; position: absolute; left: 0; top: -2mm; width: 3.4mm; height: 3.4mm; border-radius: 50%; background: #253A33; }
.st.wait .ln { border-top-color: #B07A26; } .st.wait .ln::after { background: #B07A26; }
.st.next .ln { border-top-style: dashed; } .st.next .ln::after { background: #fff; border: 2px solid #253A33; width: 2.6mm; height: 2.6mm; }
.st .w { font-size: 8pt; color: #718578; display: block; }
.st h4 { margin: .4mm 0 1mm; font-size: 9.6pt; color: #253A33; }
.st p { font-size: 8.6pt; line-height: 1.4; margin: 0; }
.cap { font-size: 8.6pt; color: #718578; margin: 1.5mm 0 4mm; }
</style>"""

SCHEMA_STRUCTURE = """<div class="plan"><div class="ttl">Schéma 1 — Comment l'application est construite</div><div class="arch">
<div class="col"><div class="zone">Sur chaque poste Windows</div>
<div class="bx"><b>Fenêtre Archipel41</b>Application de bureau (Electron 45). Elle affiche l'interface, ouvre les documents dans les logiciels du poste et refuse les fichiers dangereux.</div>
<div class="dn">↓</div>
<div class="bx"><b>Interface</b>Les écrans, en six rubriques : Accueil, Projets, Pilotage, Gestion, Équipe, Documents (plus Administration). Elle fonctionne aussi hors connexion.</div>
<div class="dn">↓</div>
<div class="bx"><b>Moteur local</b>Programme Python qui contrôle les droits, applique les règles métier, analyse les documents (lecture du texte par Tesseract) et tient le journal scellé. Il n'est joignable que depuis le poste (127.0.0.1).</div>
<div class="dn">↓</div>
<div class="bx soft"><b>Données du poste</b>Une base SQLite et les fichiers, dans %APPDATA%\\Archipel41. Une mise à jour ou une désinstallation ne les supprime pas.</div></div>
<div class="sync">synchronisation ⇄</div>
<div class="col"><div class="zone">À l'agence (travail à plusieurs)</div>
<div class="bx"><b>Serveur central</b>Le même moteur, en mode serveur, avec PostgreSQL et PostGIS pour la cartographie. Installé avec Docker, derrière un proxy HTTPS (Caddy).</div>
<div class="dn">↓</div>
<div class="bx soft"><b>Base partagée</b>Les postes s'y raccordent et rejouent sans doublon le travail fait hors connexion.</div>
<div class="zone" style="margin-top:2mm">Services extérieurs, facultatifs</div>
<div class="bx soft"><b>Météo, urbanisme, agendas</b>Agendas Outlook et Google. Seul un administrateur peut les régler, et aucun mot de passe de compte externe n'est conservé.</div>
<div class="bx wait"><b>Démonstration</b>Une agence fictive de 20 projets, dans une base séparée qu'on peut remettre à zéro. Elle ne touche jamais aux vraies données.</div></div>
</div></div>
<p class="cap">Le moteur fait tout le travail métier ; l'interface et la fenêtre n'en sont que l'affichage. C'est le moteur qui vérifie les droits, jamais l'écran.</p>"""

SCHEMA_PARCOURS = """<div class="plan"><div class="ttl">Schéma 2 — Le parcours d'un document</div><ol class="route">
<li><b>Arrivée</b>Import par glisser-déposer, courriel avec pièces jointes, dépôt d'un intervenant sur le portail, ou poste hors connexion qui se resynchronise.</li>
<li><b>Lecture</b>Le moteur lit le texte (Tesseract si c'est un scan) et reconnaît la nature du document : devis, facture, avoir, situation, plan, compte rendu…</li>
<li><b>Proposition de classement</b>Il propose un dossier de l'arborescence de l'agence selon les règles du référentiel v7.</li>
<li class="gate"><b>Validation humaine</b>Si le cas est douteux, le document va dans « À classer » au lieu d'être rangé au hasard. Une personne confirme, seule ou par lot.</li>
<li><b>Versions</b>Une nouvelle version s'ajoute sans jamais écraser l'ancienne, et la dernière version validée est repérée. En cas de modifications simultanées, la seconde est refusée et la saisie reste à l'écran.</li>
<li><b>Diffusion</b>Envoi par bordereau de transmission ou partage externe à durée limitée. Chaque téléchargement est noté.</li>
<li><b>Fin de vie</b>Corbeille d'où l'on peut restaurer, archivage. La suppression définitive est réservée et tracée.</li>
<li class="gate"><b>Journal scellé</b>Chaque action y est enregistrée, chaînée à la précédente : une modification faite hors de l'application se voit.</li>
</ol><div class="rules">
<div><b>Le serveur décide</b>Les droits sont contrôlés par le moteur pour chaque demande, même si un bouton est masqué à l'écran.</div>
<div><b>Rien ne s'écrase en silence</b>Un conflit est signalé et rien n'est perdu. Il n'y a pas de rangement arbitraire.</div>
<div><b>Démonstration et production séparées</b>Les données fictives ne vont que dans la démonstration. Toute modification de la base se fait par des migrations réversibles.</div>
</div></div>"""

SCHEMA_DIRECTEUR = """<div class="plan"><div class="ttl">Schéma 3 — Du socle à la mise en service</div><div class="time">
<div class="st"><div class="ln"></div><span class="w">1.0 à 1.5 · novembre</span><h4>Socle</h4><p>Moteur, interface, application Windows, devis, documents, coordination de chantier, honoraires, temps passés, commercial.</p></div>
<div class="st"><div class="ln"></div><span class="w">1.6 à 1.9 · fin novembre, début décembre</span><h4>Fiabilité</h4><p>Audits successifs, navigation en six rubriques, démonstration de 20 projets, référentiels v6 et v7, sécurité.</p></div>
<div class="st"><div class="ln"></div><span class="w">1.10 et 1.11 · décembre</span><h4>Usage réel</h4><p>Classement par lot, courriels, hors connexion, accueil synthétique, lisibilité, puis vérification et installateur 1.11.</p></div>
<div class="st wait"><div class="ln"></div><span class="w">Prochaine étape · 1.12</span><h4>Décisions</h4><p>Valider 13_Données-Projet et 14_Classement, choisir la signature, essayer sur un vrai poste de l'agence. Si vous le décidez : react-router 7 et electron-builder 26.</p></div>
<div class="st next"><div class="ln"></div><span class="w">Ensuite</span><h4>Mise en service</h4><p>Pilote avec deux ou trois personnes sur de vrais projets, serveur central et sauvegardes hors site, puis toute l'agence. Mise à jour automatique seulement s'il y a un serveur pour la distribuer.</p></div>
</div></div>
<p class="cap">Les étapes à venir sont des propositions : leur ordre et leur contenu restent à décider.</p>"""


def build() -> Doc:
    d = Doc("État d'Archipel41 1.11", "Ce que fait l'application, comment elle est construite, sa logique de travail, son "
            "schéma directeur et la méthode pour la suite.", "État de l'application 1.11")
    d.raw(STYLE)

    d.part("En bref")
    d.p("Archipel41 est un logiciel de gestion d'agence d'architecture qui fonctionne sur les postes de l'agence, avec ou "
        "sans serveur central. La version 1.11 est vérifiée et sécurisée. Tous les tests locaux sont réussis, ainsi que "
        "les essais sur un vrai Windows, mise à jour depuis la 1.10 comprise.")
    d.p("Il reste à prendre les décisions listées à la partie 4 et à valider les deux dossiers encore provisoires du "
        "classement (13_Données-Projet et 14_Classement).")
    d.note("Le travail est sur la branche <code>evolution-environnement</code>, non fusionnée dans la branche principale. "
           "Situation au 9 décembre 2026.", "Où se trouve le travail")

    d.part("Ce que fait l'application et comment elle est construite")
    d.sec("Ce que fait l'application")
    d.p("Archipel41 suit l'activité d'une agence d'architecture du premier contact jusqu'à la réception des travaux. Dans "
        "<b>Projets</b>, on gère :")
    d.ul("les opérations, avec leurs phases (ESQ, APS, APD, PRO, DCE, ACT, VISA, DET, AOR) ;",
         "les chantiers, les observations, les réserves et les réunions ;",
         "le planning, avec la météo ;",
         "le terrain et l'urbanisme, sur une carte.")
    d.p("<b>Documents</b> regroupe :")
    d.ul("la bibliothèque, avec ses versions et ses visionneuses ;",
         "le classement selon l'arborescence de l'agence (référentiel v7) et la file « À classer » ;",
         "les courriels et leurs pièces jointes ;",
         "les bordereaux de transmission et le portail de partage pour les intervenants extérieurs.")
    d.p("<b>Pilotage</b> et <b>Gestion</b> couvrent l'économie de l'agence :")
    d.ul("les devis des entreprises et leur comparateur ;",
         "les honoraires, les factures et les encaissements ;",
         "les temps passés ;",
         "le coût et la rentabilité ;",
         "le commercial : prospects et propositions.")
    d.p("<b>Équipe</b> réunit l'agenda, les tâches, les affectations et les notifications. Un assistant répond à partir "
        "des documents de l'agence, en citant ses sources. L'accueil donne une synthèse du jour.")
    d.p("Il y a cinq profils, plus l'invité. L'administrateur règle tout. Le gestionnaire voit en plus l'économie de "
        "l'agence. Le collaborateur et le lecteur travaillent sur les projets dont ils font partie. L'invité, avec un code "
        "temporaire, n'accède qu'à son portail. Un projet peut être marqué confidentiel : seule son équipe le voit, "
        "jusque dans les fils d'activité, ce qu'a corrigé la 1.11.")
    d.sec("Comment elle est construite")
    d.raw(SCHEMA_STRUCTURE)

    d.part("La logique de travail")
    d.p("Tout le logiciel suit le même parcours, montré ici avec un document. Un devis, une facture ou une tâche passent "
        "par les mêmes étapes : ils entrent, sont identifiés, une personne les valide, puis ils circulent, et chaque "
        "action reste tracée.")
    d.raw(SCHEMA_PARCOURS)
    d.p("Ces trois règles valent partout. Elles ont été vérifiées à chaque version par les tests d'attaque, les scénarios "
        "d'agence et les essais de modifications simultanées.")

    d.part("Où en est la version 1.11")
    d.sec("Ce que la 1.11 a changé")
    d.p("La 1.11 n'ajoute pas de fonctionnalité : c'est une version de vérification. Elle part de la 1.10 et apporte "
        "quatre changements :")
    d.ul("Une fuite d'informations est corrigée : un collaborateur extérieur à l'équipe d'un projet confidentiel voyait "
         "passer, dans les fils d'activité, les titres de ses documents.",
         "La fenêtre Windows passe d'Electron 33, qui ne recevait plus de correctifs de sécurité, à Electron 45, avec des "
         "contrôles renforcés.",
         "Une erreur d'affichage est corrigée : l'application annonçait encore « 1.9.0 ».",
         "Des tests de sécurité qui, depuis une mise à jour, ne vérifiaient plus rien sont réparés.")
    d.sec("Ce qui a été vérifié")
    d.p("Ont réussi :")
    d.ul("les 292 tests du moteur, sur SQLite comme sur PostgreSQL (un seul est ignoré sur PostgreSQL, son cas étant "
         "couvert ailleurs) ;",
         "les 392 vérifications dans le navigateur et les 54 du parcours de la démonstration ;",
         "les 100 scénarios d'agence et les 96 contrôles de lisibilité des couleurs ;",
         "les quatorze migrations de la base, appliquées puis annulées sur SQLite et sur PostgreSQL.")
    d.p("Sur un vrai Windows, l'installateur 1.11.0 réussit tous les essais du workflow (exécution 48303035451) :")
    d.ul("il s'installe sans droits d'administrateur ;",
         "l'application n'écoute que sur le poste ;",
         "la version portable fonctionne ;",
         "la désinstallation garde les données ;",
         "trois installations répétées réussissent, deux exécutions de suite ;",
         "la mise à jour depuis la 1.10 garde les données.")
    d.p("Pour cette mise à jour, un projet et un document fictifs ont été créés avec la 1.10, puis la 1.11 a été installée "
        "par-dessus. On retrouve le projet et le document à l'identique (même empreinte SHA-256), et l'application "
        "démarre en 1.11. Un premier passage avait échoué à cause d'une erreur dans le script d'essai, pas dans "
        "l'application.")
    d.sec("Ce qui n'a pas été essayé")
    d.ul("un vrai poste Windows 10 ou 11 de l'agence, avec son antivirus (le workflow utilise Windows Server) ;",
         "une mise à jour depuis une version plus ancienne que la 1.10 ;",
         "un test d'intrusion par un prestataire extérieur.")
    d.sec("Ce qui attend vos décisions")
    d.ul("Le contenu définitif de <code>13_Données-Projet</code> et <code>14_Classement</code>. Leur structure actuelle "
         "est conservée telle quelle, comme provisoire.",
         "La signature de l'installateur, pour supprimer l'alerte SmartScreen : une signature dans le nuage coûte environ "
         "10 € par mois si l'agence y est éligible, sinon un certificat OV sur jeton coûte de 200 à 500 € par an.",
         "La publication de l'installateur en « pre-release » sur GitHub. Pour l'instant, il reste en artefact du "
         "workflow pendant 90 jours.",
         "Le marquage « provenance Internet » des documents ouverts, qui ferait passer Word et Excel en mode protégé.",
         "Un ancrage du journal scellé en dehors de la base.")
    d.p("La mise à jour automatique reste désactivée.")

    d.part("Schéma directeur")
    d.p("Le chemin parcouru et les étapes proposées.")
    d.raw(SCHEMA_DIRECTEUR)
    d.sec("Prochaine étape : les décisions (1.12)")
    d.p("Elle commence par vos choix : le contenu des deux dossiers provisoires, la signature et la publication. Ensuite, "
        "un essai sur un vrai poste de l'agence, avec son antivirus, comble le principal test non exécuté. Les deux mises "
        "à jour techniques proposées (react-router 7 pour l'interface, electron-builder 26 pour l'installateur) "
        "suppriment les dernières alertes connues, mais demandent chacune une vérification écran par écran.")
    d.sec("Ensuite : la mise en service")
    d.p("Un pilote de quelques semaines avec deux ou trois personnes sur de vrais projets montre ce qui manque dans la "
        "pratique. On installe ensuite le serveur central et des sauvegardes copiées hors du poste, puis on ouvre "
        "l'application à toute l'agence. La mise à jour automatique n'a de sens qu'une fois qu'un serveur distribue les "
        "nouvelles versions.")

    d.part("Comment travailler pour la suite")
    d.p("Chaque évolution a suivi la même méthode. Elle protège les données de l'agence, et il vaut mieux la garder.")
    d.sec("1. Une mission à la fois, sur la branche de travail")
    d.p("Rédigez une mission qui dit quoi faire, ce qui ne doit pas changer et à quels moments s'arrêter pour vous "
        "demander. On travaille sur <code>evolution-environnement</code> ; rien ne va dans la branche principale sans "
        "votre accord. Les missions 1.8 à 1.11 sont de bons modèles.")
    d.sec("2. Mesurer avant de changer")
    d.p("Chaque mission commence par un état de référence, en relançant tous les tests sur le code de départ. On compare "
        "ensuite avec la fin, et les résultats sont conservés dans <code>tests/reports</code>.")
    d.sec("3. Avancer par lots, avec une preuve pour chaque correction")
    d.p("Un bug se reproduit d'abord par un test qui échoue, puis se corrige ; on montre ensuite le test qui réussit. "
        "Chaque lot fait l'objet d'un commit, poussé sur la branche. Un test qui n'a pas été exécuté est écrit « non "
        "exécuté », jamais « réussi ».")
    d.sec("4. Les arrêts obligatoires")
    d.p("Il faut s'arrêter et vous demander avant :")
    d.ul("toute règle de classement, de droits ou de métier ;",
         "toute nouvelle bibliothèque ;",
         "tout changement visible pour les utilisateurs ;",
         "toute publication ;",
         "toute dépense, comme un certificat de signature.")
    d.sec("5. Livrer")
    d.p("Avant de livrer, on construit l'installateur, on l'essaie sur Windows par le workflow GitHub, on met à jour le "
        "rapport PDF, le guide et le CHANGELOG, et on fournit les empreintes SHA-256.")
    d.sec("Où trouver quoi")
    d.ul("<code>web/backend</code> : le moteur (routes de l'API, règles, services).",
         "<code>web/frontend</code> : les écrans.",
         "<code>database/migrations</code> : les quatorze étapes de la base.",
         "<code>desktop</code> : l'application Windows et l'installateur.",
         "<code>tests</code> : tous les essais et leurs rapports.",
         "<code>docs</code> : les guides et rapports PDF, avec leurs sources.",
         "<code>COMMENCER_ICI.md</code> : le mode d'emploi de la livraison.")
    d.tip("Le détail des constats, des tests et des procédures d'installation, de mise à jour et de retour arrière est "
          "dans le rapport de sécurité 1.11 (RAPPORT_SECURITE_ARCHIPEL41_1.11.pdf) et le guide d'installation.",
          "Pour aller plus loin")
    return d
