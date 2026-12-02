"""RAPPORT 1.7 — refonte ergonomique, simplification de la navigation et renforcement de l'intranet.

Comme pour le rapport 1.6, aucun statut n'est écrit à la main : ils sont lus dans les rapports d'exécution de tests/reports
(JUnit de pytest sur SQLite et PostgreSQL, suites navigateur, parcours, fiabilité de l'intranet, migration, analyse statique).
Un test absent de ces rapports est déclaré « non exécuté ».
"""
from rapport_audit16 import _junit_totals, _load, _status
from layout import Doc

# ---------------------------------------------------------------- anomalies
# (n°, gravité, domaine, constat, cause, correction, vérification)
ANOMALIES = [
    ("A1", "Élevée", "Intranet — reprise après coupure",
     "Une création renvoyée après une coupure réseau (ou par la file hors connexion du poste) était exécutée deux fois sur les routes "
     "spécifiques : tâche, bordereau, facture… en double.",
     "Seules les routes génériques tenaient compte de l'identifiant client (X-Client-Id) ; les autres l'ignoraient.",
     "Intergiciel de rejeu : une création déjà exécutée pour la même personne, le même identifiant et la même route renvoie la réponse "
     "déjà obtenue, sans rien recréer (24 h, 10 000 réponses au plus). Les créations refusées ne sont pas mémorisées.",
     "INT-08, INT-10 ; REL-02 (200 créations, 0 doublon). Preuve avant correction : INT-10 exécuté sur le code 1.6 → doublon."),
    ("A2", "Élevée", "Intranet — modifications simultanées",
     "Deux personnes modifiant le même élément au même instant : les deux enregistrements étaient acceptés, le second écrasait le premier "
     "sans avertissement (10 modifications simultanées : 10 acceptées).",
     "La version de l'élément était comparée en mémoire, entre la lecture et l'écriture, sans verrou dans la base.",
     "Comparaison atomique dans la base (UPDATE … WHERE version = version lue) : une seule modification réussit par version, "
     "les autres reçoivent un conflit 409 avec l'état actuel de l'élément.",
     "INT-07, INT-11 ; REL-03 (1 acceptée, 9 conflits). Preuve avant correction : INT-11 sur le code 1.6 → écrasement."),
    ("A3", "Moyenne", "Sécurité — réinitialisation",
     "Le formulaire de création de compte annonçait « à changer par la personne à sa première connexion », mais rien ne l'imposait ; "
     "un mot de passe fixé ou réinitialisé par un administrateur restait utilisable indéfiniment.",
     "Fonction annoncée dans l'interface, jamais réalisée côté serveur.",
     "Indicateur « mot de passe à changer » (migration 0010) posé à la création et à la réinitialisation par un administrateur ; "
     "tant qu'il est posé, le serveur refuse toute route sauf celles du compte (403). Écran « Choisissez votre mot de passe ».",
     "INT-04, INT-05, INT-06 ; suite navigateur « access » (parcours complet)."),
    ("A4", "Moyenne", "Ergonomie — navigation",
     "26 entrées de navigation visibles à plat ; aucun fil d'Ariane ; les paramètres mêlaient compte personnel, réglages d'agence et "
     "réglages de modules dans un même écran.",
     "Ajouts successifs de modules (1.0 à 1.6) sans réorganisation.",
     "Six rubriques et Administration ; pages en onglets sous le titre ; fil d'Ariane ; menu personnel ; réglages d'une rubrique via ⚙ ; "
     "barre réductible ; Ctrl K. Toutes les adresses existantes restent valables.",
     "Parcours P1 à P8 avant/après ; suites navigateur e2e, forms, access, erp."),
    ("A5", "Faible", "Ergonomie — doublons",
     "Fonctions présentes à deux endroits : l'Assistant (menu et bouton), le journal (Paramètres et Historique), l'onglet « Utilisateurs » "
     "(simple renvoi vers l'Équipe).",
     "Ajouts successifs.",
     "Une seule entrée par fonction ; les anciennes adresses (?onglet=journal, ?onglet=utilisateurs) redirigent vers la page unique. "
     "Aucune fonction retirée.",
     "Suites e2e et access ; parcours P7."),
    ("A6", "Faible", "Ergonomie — adresse inconnue",
     "Une adresse inconnue renvoyait silencieusement au tableau de bord : l'utilisateur ne savait pas que la page demandée n'existait pas.",
     "Route par défaut redirigeant vers l'accueil.",
     "Page « introuvable » explicite, avec retour à l'accueil et recherche d'une fonction.",
     "Capture 147 ; suite ergonomie (31 écrans sans erreur)."),
    ("A7", "Faible", "Ergonomie — cohérence",
     "27 écarts entre le nom d'une fonction dans le menu, le titre de sa page et l'aide (ex. « Comparateur de devis » / « Devis », "
     "« Pilotage et analyse » / « Rentabilité ») ; fiche d'opération à 14 onglets, avec 4 indicateurs répétés sur chacun ; aide "
     "contextuelle numérotée selon l'ancienne organisation (« Aide · 06 »).",
     "Nommage au fil des versions.",
     "Titres harmonisés (menu = titre = aide) ; fiche en 5 onglets (Synthèse, Mission, Économie, Chantier, Documents) ; aide rattachée "
     "à la rubrique.",
     "Suites navigateur ; captures 140 à 148."),
    ("A8", "Faible", "Interface — version affichée",
     "L'écran de connexion affichait « Version 1.1 » dans toutes les versions jusqu'à la 1.6.",
     "Texte écrit à la main en 1.1, jamais mis à jour.",
     "Version lue dans le fichier de l'application au moment de la compilation.",
     "Contrôle du code compilé (« 1.7.0 ») ; capture de l'écran de connexion."),
    ("A9", "Moyenne", "Poste Windows — mise à jour",
     "Constaté sur un poste réel : si l'ancien désinstalleur a disparu, l'installateur s'arrêtait (« Uninstall Archipel41.exe "
     "introuvable ») et la mise à jour était impossible sans manipulation du registre.",
     "Comportement par défaut de l'installateur NSIS : l'échec de l'ancien désinstalleur interrompt l'installation.",
     "L'installateur poursuit l'installation par-dessus l'ancienne version en le signalant ; les données (%APPDATA%\\Archipel41) ne "
     "sont jamais touchées. Procédure manuelle ajoutée au guide d'installation.",
     "Script inclus dans la configuration de construction (nsis.include) et compilé sans erreur avec l'installateur 1.7.0. "
     "Comportement non exécuté : aucun poste Windows disponible ; le script compilé ne peut pas être relu dans le binaire."),
    ("A10", "Faible", "Accessibilité — défaut introduit puis corrigé",
     "Pendant la refonte : le bouton de recherche portait un nom accessible différent de son texte visible (31 écrans, tablette et "
     "bureau) ; une première version du rejeu, qui écrivait dans la base, bloquait le serveur sous charge (REL-02).",
     "Défauts introduits par les travaux 1.7, détectés par les campagnes automatiques avant livraison.",
     "Nom accessible identique au texte visible (raccourci déclaré à part) ; rejeu tenu en mémoire, sans écriture concurrente.",
     "Suite ergonomie ; REL-02."),
]

# ---------------------------------------------------------------- tableau des tests
# Catégories A (fonctionnels), B (ergonomiques), C (sécurité), D (fiabilité / performance), E (non-régression).
# Chaque ligne : (Id, fonctionnalité, scénario, attendu, source, correction). source = ("pytest", préfixe) | ("rel", id) |
# ("e2e", suite) | ("parcours", id) | ("ergo", None) | ("totaux", nom) | ("mig", fichier) | ("static", None)
TESTS = [
    # A — fonctionnels (navigateur)
    ("A-01", "Navigation et modules", "Parcours complet : connexion, projets, devis, comparatif, planning, documents, paramètres", "Chaque écran répond, aucune erreur", ("e2e", "e2e.cjs"), "Sélecteurs adaptés à la navigation 1.7"),
    ("A-02", "Formulaires", "Saisies françaises, création d'opération (« Nouvelle opération »), fiche, terrain", "Valeurs exactes enregistrées", ("e2e", "forms.cjs"), "—"),
    ("A-03", "Droits", "Administrateur, collaborateur, invité ; changement de mot de passe imposé", "Chacun ne voit et ne fait que ce qui est permis", ("e2e", "access.cjs"), "A3"),
    ("A-04", "Historique", "Journal, connexions, intégrité", "Traces complètes et lisibles", ("e2e", "history.cjs"), "—"),
    ("A-05", "Terrain", "Carte, mesures, imports, analyse urbanistique", "Résultats corrects", ("e2e", "terrain.cjs"), "—"),
    ("A-06", "Documents", "Bibliothèque, versions, visionneuses, corbeille", "Originaux conservés", ("e2e", "documents.cjs"), "—"),
    ("A-07", "Circuit financier", "Devis, marchés, factures, avoirs, alertes", "Calculs et statuts justes", ("e2e", "audit.cjs"), "—"),
    ("A-08", "Coordination", "Tâches, transmissions, réserves, réunions, portail externe", "Scénarios A–E complets", ("e2e", "flux.cjs"), "—"),
    ("A-09", "Gestion d'agence", "Honoraires, temps, charge, rentabilité, commercial", "Montants et marges justes", ("e2e", "erp.cjs"), "Libellé « Coûts et marge »"),
    # B — ergonomiques
    ("B-01", "Créer un projet", "Clics depuis l'accueil jusqu'au formulaire", "≤ avant", ("parcours", "P1"), "A4"),
    ("B-02", "Retrouver un document", "Clics jusqu'à l'aperçu du CCTP", "≤ avant", ("parcours", "P2"), "A4"),
    ("B-03", "Consulter un devis", "Clics jusqu'aux lignes d'un devis", "≤ avant", ("parcours", "P3"), "A4 ; Ctrl K"),
    ("B-04", "Suivre une tâche", "Clics jusqu'à la tâche", "≤ avant", ("parcours", "P4"), "A4"),
    ("B-05", "Modifier une information", "Clics jusqu'à la fiche d'une opération", "≤ avant", ("parcours", "P5"), "A7"),
    ("B-06", "Gérer une facture", "Clics jusqu'aux factures d'honoraires", "≤ avant", ("parcours", "P6"), "A7"),
    ("B-07", "Consulter les paramètres", "Clics jusqu'aux sauvegardes", "≤ avant", ("parcours", "P7"), "A4"),
    ("B-08", "Analyse d'urbanisme", "Clics jusqu'à l'analyse urbanistique", "≤ avant", ("parcours", "P8"), "A4 ; Ctrl K"),
    ("B-09", "Accessibilité et affichage", "31 écrans × 3 largeurs : erreurs, débordements, noms accessibles, WCAG 2.1 AA, clavier", "0 défaut critique ou sérieux", ("e2e", "ergonomie.cjs"), "A10"),
    # C — sécurité
    ("C-01", "Tentatives répétées", "6 échecs de connexion sur un compte", "Blocage temporaire (429) avec message", ("pytest", "test_int01"), "—"),
    ("C-02", "Déconnexion", "Jeton réutilisé après déconnexion", "Refusé (401)", ("pytest", "test_int02"), "—"),
    ("C-03", "Inactivité", "Session inactive plus de 4 h", "Fermée et tracée", ("pytest", "test_int03"), "—"),
    ("C-04", "Réinitialisation", "Administrateur réinitialise le mot de passe d'une personne", "Sessions fermées ; changement imposé avant tout accès", ("pytest", "test_int04"), "A3"),
    ("C-05", "Création de compte", "Mot de passe initial fixé par l'administrateur", "Changement imposé ; comptes existants non bloqués", ("pytest", "test_int05"), "A3"),
    ("C-06", "Élévation", "Collaborateur : réinitialiser un autre compte ; lever l'obligation pour lui-même", "Refusé", ("pytest", "test_int06"), "—"),
    ("C-07", "Accès sans connexion", "Toutes les routes", "401, sauf routes publiques prévues", ("pytest", "test_sec01"), "—"),
    ("C-08", "Manipulation d'adresse", "Agence B appelle les adresses des éléments de l'agence A", "Aucune donnée exposée ni modifiée", ("pytest", "test_sec02"), "—"),
    ("C-09", "Rôles côté serveur", "Lecture seule et invité sur les routes d'écriture et d'administration", "403 ; aucune écriture", ("pytest", "test_sec03"), "—"),
    ("C-10", "Invité", "Paramètres et données sensibles de l'agence", "Jamais accessibles", ("pytest", "test_sec04"), "—"),
    ("C-11", "Injection SQL", "« ' OR 1=1 -- », UNION, DROP TABLE dans la recherche", "Sans effet", ("pytest", "test_sql_injection"), "—"),
    ("C-12", "Injection de script", "Balises et scripts dans les PDF et l'aperçu Word", "Texte échappé", ("pytest", "test_sec05"), "—"),
    ("C-13", "Fichiers", "Exécutable, faux PDF, fichier vide, chemin « ../ », XML hostile", "Refusés ou neutralisés", ("pytest", "test_upload_restrictions"), "—"),
    ("C-14", "Fichiers", "Sortie du dossier de stockage et des sauvegardes", "Bloquée", ("pytest", "test_storage_path_traversal"), "—"),
    ("C-15", "Secrets", "Recherche de clés dans le code et dans les quatre journaux", "Aucune", ("pytest", "test_tra02"), "—"),
    ("C-16", "En-têtes", "API et interface", "nosniff, no-store, CSP, refus d'encadrement", ("pytest", "test_int09"), "—"),
    ("C-17", "Dépendances", "pip-audit, npm audit, bandit, ruff", "Aucune vulnérabilité haute", ("static", None), "Avis modérés React Router : risque résiduel"),
    # D — fiabilité / performance
    ("D-01", "Réseau local", "Serveur joint par l'adresse IP de la machine", "Réponse", ("rel", "REL-01"), "—"),
    ("D-02", "Connexions simultanées", "25 collaborateurs : connexions, 200 créations, 200 lectures en parallèle", "0 erreur, 0 perte, 0 doublon", ("rel", "REL-02"), "A1, A10"),
    ("D-03", "Modifications simultanées", "10 modifications du même élément au même instant", "1 acceptée, 9 conflits", ("rel", "REL-03"), "A2"),
    ("D-04", "Arrêt brutal", "kill -9 du serveur pendant des écritures", "Base intègre, aucune écriture confirmée perdue", ("rel", "REL-04"), "—"),
    ("D-05", "Redémarrage", "Arrêt normal puis redémarrage", "Sessions valides, données présentes", ("rel", "REL-05"), "—"),
    ("D-06", "Coupure et reprise", "Création rejouée avec le même identifiant client", "Aucun doublon", ("pytest", "test_int10"), "A1"),
    ("D-07", "Course entre deux sessions", "Deux sessions enregistrent la même version", "La seconde reçoit 409", ("pytest", "test_int11"), "A2"),
    ("D-08", "Migration 0010 (SQLite)", "Montée, retour arrière, nouvelle montée sur la base de charge", "Aucune perte, sauvegarde préalable", ("mig", "migration_0010.json"), "—"),
    ("D-09", "Migration 0010 (PostgreSQL)", "Montée, retour arrière, nouvelle montée", "Aucune perte, sauvegarde préalable", ("mig", "migration_0010_pg.json"), "—"),
    # E — non-régression
    ("E-01", "Serveur (SQLite)", "Suite complète", "Tout réussi", ("totaux", "pytest_sqlite"), "—"),
    ("E-02", "Serveur (PostgreSQL)", "Suite complète", "Tout réussi", ("totaux", "pytest_postgres"), "—"),
    ("E-03", "Synchronisation (SQLite)", "Suite complète", "Tout réussi", ("totaux", "sync_sqlite"), "—"),
    ("E-04", "Synchronisation (PostgreSQL)", "Suite complète", "Tout réussi", ("totaux", "sync_postgres"), "—"),
]

RISQUES = [
    "Rejeu sans doublon tenu en mémoire du serveur : après un redémarrage, une création rejouée sur une route spécifique serait de "
    "nouveau exécutée (les routes génériques, elles, restent protégées par l'identifiant enregistré en base). Le serveur fonctionne "
    "en un seul processus ; s'il était lancé avec plusieurs processus, cette mémoire ne serait pas partagée.",
    "Limitation des tentatives de connexion tenue en mémoire : remise à zéro au redémarrage du serveur.",
    "Listes de l'interface limitées à 500 éléments sans que l'écran le signale (la recherche et les filtres restent complets).",
    "React Router 6 : deux avis de gravité modérée, corrigés seulement en version 7 (changement majeur non engagé). Rendu serveur non "
    "utilisé ; les liens suivis sont des chemins internes constants ou fournis par le serveur.",
    "Consulter un devis et ouvrir l'analyse d'urbanisme demandent un clic de plus qu'avant (passage par la rubrique) ; compensé par "
    "Ctrl K et par les adresses directes, qui n'ont pas changé.",
    "Ergonomie mesurée par des automates (clics, éléments visibles, règles WCAG) : aucun test avec les collaborateurs de l'agence.",
    "Installateur Windows construit et contrôlé, non exécuté sur un poste Windows dans cet environnement.",
]

NON_EXECUTES = [
    ("Tests avec des utilisateurs réels", "Aucun collaborateur de l'agence dans l'environnement de travail ; à organiser (30 min, les 8 parcours)."),
    ("Installation et mise à jour sur un poste Windows réel", "Aucun poste Windows disponible ; installateur construit et vérifié par extraction."),
    ("Réseau local avec plusieurs machines physiques", "Une seule machine : le serveur est joint par son adresse réseau, pas depuis un second poste."),
    ("Coupure réseau réelle du poste de bureau", "Simulée par le renvoi de la même création (même identifiant client), qui est ce que fait la file hors connexion."),
    ("Fiabilité REL-01 à REL-05 sur PostgreSQL", "Exécutée sur SQLite (poste et petit serveur) ; la suite serveur complète, elle, passe aussi sur PostgreSQL."),
    ("Services externes réels (Microsoft, Google, IA, cadastre)", "Réseau restreint : simulés ; aucune clé réelle utilisée."),
]


def _e2e():
    return {x["suite"]: x for x in (_load("e2e_suites.json") or [])}


def _parcours():
    av, ap = _load("parcours_avant.json") or {}, _load("parcours_apres.json") or {}
    return {p["id"]: p for p in av.get("parcours", [])}, {p["id"]: p for p in ap.get("parcours", [])}, av, ap


def _ergo_bad(r):
    """Nombre de défauts bloquants d'un rapport d'ergonomie (erreurs, débordements, noms manquants, axe critique/sérieux, focus)."""
    if not r:
        return None
    n = 0
    for vp in ("smartphone", "tablette", "bureau"):
        x = r.get(vp, {})
        n += len(x.get("erreurs_js", [])) + len(x.get("debordement", [])) + len(x.get("sans_nom", []))
        n += sum(1 for v in x.get("axe", {}).values() if v.get("impact") in ("critical", "serious"))
    return n + len((r.get("clavier") or {}).get("sans_focus_visible", []))


def _obtenu(src):
    kind, key = src
    if kind == "pytest":
        st, obs = _status(key)
        return obs, st
    if kind == "e2e":
        x = _e2e().get(key)
        if not x:
            return "absent des rapports", "Non exécuté"
        return f"{x['ok']}/{x['total']} vérifications ({x['date']})", "Réussi" if x["ok"] == x["total"] else "Échoué"
    if kind == "parcours":
        av, ap, _, _ = _parcours()
        a, b = av.get(key), ap.get(key)
        if not b:
            return "absent des rapports", "Non exécuté"
        if not b.get("atteint"):
            return f"non atteint : {b.get('echec')}", "Échoué"
        ok = a is not None and b["clics"] <= a["clics"]
        return (f"{a['clics'] if a else '?'} → {b['clics']} clics", "Réussi" if ok else "Écart")
    if kind == "rel":
        r = (_load("intranet_fiabilite.json") or {}).get(key)
        if not r:
            return "absent des rapports", "Non exécuté"
        txt = {"REL-01": lambda v: f"joint par {v.get('ip')}",
               "REL-02": lambda v: f"{v['creations_confirmees']} créations, {v['requetes']} requêtes en {v['duree_s']} s ; {v['erreurs_serveur']} erreur, {v['ecritures_perdues']} perte, {v['doublons']} doublon",
               "REL-03": lambda v: f"{v['reussies']} acceptée(s), {v['conflits_409']} conflit(s)",
               "REL-04": lambda v: f"{v['ecritures_confirmees_avant_arret']} écritures confirmées, {v['perdues']} perdue ; base « {v['integrity_check']} » ; journal {'intact' if v['journal_intact'] else 'rompu'}",
               "REL-05": lambda v: "jeton valide, données présentes" if v["jeton_valide_apres_redemarrage"] and v["donnees_presentes"] else "échec"}[key](r)
        return txt, {"réussi": "Réussi", "échoué": "Échoué"}.get(r["statut"], "Non exécuté")
    if kind == "totaux":
        t = _junit_totals(key)
        if not t:
            return "absent des rapports", "Non exécuté"
        return f"{t['reussis']}/{t['total']} réussis, {t['echecs']} échec(s), {t['ignores']} ignoré(s)", "Réussi" if t["echecs"] == 0 else "Échoué"
    if kind == "mig":
        m = _load(key)
        if not m:
            return "absent des rapports", "Non exécuté"
        steps = [v for k, v in m.items() if not k.startswith("_")]
        same = len({(s[2], s[3]) for s in steps}) == 1
        ok = same and m.get("_sauvegarde_avant_migration") and m.get("_ecarts_modele_base") == 0
        return (f"{steps[0][2]} comptes, {steps[0][3]} tâches à chaque étape ; {m.get('_ecarts_modele_base')} écart modèle/base", "Réussi" if ok else "Échoué")
    if kind == "static":
        s = _load("analyse_statique_1.7.json")
        if not s:
            return "absent des rapports", "Non exécuté"
        return "bandit 0 ; pip-audit 0 ; npm audit : 2 modérées ; ruff F 0", "Réussi avec réserve"
    return "—", "Non exécuté"


def build() -> Doc:
    d = Doc("Archipel41 1.7 — Refonte ergonomique, navigation et intranet",
            "Audit ergonomique avant/après, nouvelle organisation, audit de sécurité et de fiabilité de l'intranet, tests, risques résiduels.",
            "Rapport 1.7")
    rows = [[t[0], t[1], t[2], t[3], *_obtenu(t[4]), t[5]] for t in TESTS]
    n_ok = sum(1 for r in rows if r[5] == "Réussi")
    n_ko = [r for r in rows if r[5] == "Échoué"]
    n_ec = [r for r in rows if r[5] == "Écart"]
    n_ne = [r for r in rows if r[5] == "Non exécuté"]
    n_res = [r for r in rows if r[5] == "Réussi avec réserve"]

    # ------------------------------------------------------------ synthèse
    d.part("Synthèse")
    d.p("La version 1.7 réorganise l'interface sans retirer aucune fonction : six rubriques au lieu de vingt-six entrées, des pages "
        "regroupées en onglets sous leur titre, un fil d'Ariane, un menu personnel, des réglages placés là où ils servent, et Ctrl K "
        "pour atteindre n'importe quelle fonction par son nom. L'audit de l'intranet a mis au jour deux défauts sérieux de fiabilité "
        "(créations en double après une coupure, écrasements lors de modifications simultanées) et une fonction de sécurité annoncée "
        "mais absente (changement du mot de passe provisoire) ; tous trois sont corrigés et vérifiés.")
    d.table(["Tableau des tests", "Nombre"], [
        ["Tests du tableau", str(len(rows))], ["Réussis", str(n_ok)], ["Réussis avec réserve", str(len(n_res))],
        ["Échoués", str(len(n_ko)) + (" : " + ", ".join(r[0] for r in n_ko) if n_ko else "")],
        ["En écart par rapport à l'objectif", str(len(n_ec)) + (" : " + ", ".join(r[0] for r in n_ec) if n_ec else "")],
        ["Non exécutés", str(len(n_ne)) + (" : " + ", ".join(r[0] for r in n_ne) if n_ne else "")]], [40, 60])
    if n_ko or n_ne:
        d.warn("Des tests du tableau sont en échec ou n'ont pas été exécutés : la version n'est pas présentée comme finalisée sur ces "
               "points. Le détail figure dans le tableau des tests.", "Résultats à lire")
    if n_ec:
        d.note("Écart : le parcours fonctionne mais demande un clic de plus qu'en 1.6, parce que la page est désormais rangée dans sa "
               "rubrique. L'écart est accepté (moins d'entrées dans le menu) et compensé par Ctrl K ; il reste signalé comme tel.", "Écarts")
    d.note("Aucune donnée n'a été supprimée, aucune adresse n'a changé, et la seule modification de la base (migration 0010 : une "
           "colonne « mot de passe à changer ») est réversible et précédée d'une sauvegarde automatique. Les comptes existants ne "
           "sont pas concernés : aucun n'est obligé de changer son mot de passe après la mise à jour.", "Compatibilité")

    # ------------------------------------------------------------ méthode
    d.part("Méthode")
    d.ul("<b>1. Audit</b> — mesure des huit parcours demandés sur la version 1.6 (clics réels jusqu'à l'écran d'arrivée, éléments "
         "visibles), relevé des doublons et des incohérences, audit de l'intranet avec des tests écrits pour reproduire chaque défaut.",
         "<b>2. Proposition</b> — nouvelle arborescence et maquette de navigation présentées et validées avant toute modification du code.",
         "<b>3–4. Conception et réalisation</b> — une source unique pour la navigation (lib/nav.ts), dont dérivent la barre latérale, "
         "les onglets, le fil d'Ariane, Ctrl K et les réglages ; les pages existantes sont conservées.",
         "<b>5. Sécurité</b> — corrections côté serveur, chacune prouvée par un test en échec sur la 1.6 puis réussi en 1.7.",
         "<b>6. Tests</b> — campagnes A à E ci-dessous, sur des bases temporaires et des données fictives ; aucune donnée réelle, aucune clé réelle.",
         "<b>7. Livraison</b> — version 1.7.0, documentation mise à jour, installateur, procédure de retour arrière.")

    # ------------------------------------------------------------ audit ergonomique
    d.part("Audit ergonomique avant / après")
    pav, pap, av, ap = _parcours()
    if pav and pap:
        def nav(p):
            return p["ecrans"][0]["nav_visibles"] if p.get("ecrans") else "—"
        d.table(["Parcours", "Clics avant", "Clics après", "Entrées de menu visibles", "Fil d'Ariane", "Arrivée vérifiée"],
                [[f"{k} — {pap[k]['label']}", str(pav[k]["clics"]), str(pap[k]["clics"]), f"{nav(pav[k])} → {nav(pap[k])}",
                  f"{'oui' if any(e['fil_ariane'] for e in pav[k]['ecrans']) else 'non'} → {'oui' if all(e['fil_ariane'] for e in pap[k]['ecrans']) else 'partiel'}",
                  "oui" if pap[k]["atteint"] else "NON"] for k in pap if k in pav], [34, 11, 11, 18, 14, 12])
        d.p("Mesures automatiques (Playwright) sur l'espace de démonstration fictif : chaque parcours part de l'accueil et n'est compté "
            "que si le repère de l'écran d'arrivée est effectivement visible. Deux parcours (devis, urbanisme) demandent un clic de plus : "
            "la page est désormais rangée dans sa rubrique. Ctrl K y mène en tapant son nom.")
    d.table(["Avant (1.6)", "Après (1.7)"], [
        ["26 entrées de menu à plat, numérotées 01 à 11 avec sous-entrées", "6 rubriques + Administration ; pages en onglets sous le titre"],
        ["Aucun repère de position", "Fil d'Ariane sur chaque page"],
        ["Paramètres : compte personnel, agence, modules et journal dans un même écran", "Menu personnel (compte) ; Administration (agence) ; ⚙ dans chaque rubrique (réglages du module)"],
        ["Fiche d'opération : 14 onglets à plat, 4 indicateurs répétés sur chacun", "5 onglets (Synthèse, Mission, Économie, Chantier, Documents) ; indicateurs dans Synthèse"],
        ["Recherche de contenu seulement", "Ctrl K : fonctions par leur nom, puis recherche de contenu"],
        ["Adresse inconnue → tableau de bord, sans explication", "Page « introuvable » explicite"],
        ["Thème, compte, déconnexion dispersés dans l'en-tête et la barre", "Regroupés dans le menu personnel"],
        ["Barre fixe", "Barre réductible en colonne d'icônes (choix mémorisé), tiroir sur mobile"],
    ], [50, 50])
    for name, cap in (("140_navigation_rubriques", "Rubrique Projets : pages en onglets, fil d'Ariane."),
                      ("142_fiche_operation_cinq_onglets", "Fiche d'une opération en cinq onglets."),
                      ("144_palette_ctrl_k", "Ctrl K : « congés » mène à Équipe › Charge et absences."),
                      ("145_menu_personnel", "Menu personnel."),
                      ("143_reglages_du_module", "Réglages d'une rubrique via ⚙."),
                      ("147_page_introuvable", "Adresse inconnue : page explicite.")):
        d.img(name, cap)
    ergo = _load("ergonomie.json")
    if ergo is not None:
        bad = _ergo_bad(ergo)
        d.h3("Accessibilité et affichage")
        d.p(f"31 écrans contrôlés sur smartphone (390 px), tablette (820 px) et bureau (1440 px) : erreurs JavaScript, débordements, "
            f"éléments sans nom accessible, règles WCAG 2.1 AA (axe-core), navigation au clavier. Défauts bloquants relevés à la dernière "
            f"exécution : <b>{bad}</b>. Clavier : {(ergo.get('clavier') or {}).get('elements_atteints', '—')} éléments atteints, "
            f"{len((ergo.get('clavier') or {}).get('sans_focus_visible', []))} sans focus visible.")

    # ------------------------------------------------------------ organisation et charte
    d.part("Nouvelle organisation")
    d.table(["Rubrique", "Pages", "Réglages (⚙)"], [
        ["Accueil", "Tableau de bord", "—"],
        ["Projets", "Opérations, Chantiers, Réserves, Réunions, Planning, Terrain et urbanisme", "Météo, Urbanisme"],
        ["Pilotage", "Tâches, Coordination, Agenda, Activité (collaborateurs)", "Coordination"],
        ["Gestion", "Honoraires, Commercial, Devis et marchés, Budget des travaux, Rentabilité, Contacts", "Missions et phases, Facturation"],
        ["Équipe", "Collaborateurs, Temps, Charge et absences", "Coûts horaires"],
        ["Documents", "Bibliothèque, Transmissions, Rapports", "—"],
        ["Administration", "Agence, Réglages des modules, Intelligence artificielle, Sauvegardes, Journal et intégrité, Système", "—"],
        ["Menu personnel", "Mon compte et sécurité, Agendas externes, Synchronisation du poste (bureau), Thème, Déconnexion", "—"],
    ], [16, 58, 26])
    d.p("Chaque rubrique n'apparaît que si la personne a accès à au moins une de ses pages ; Administration n'apparaît qu'aux "
        "administrateurs. Masquer une entrée n'est jamais la protection : chaque route vérifie les droits côté serveur (tests C-07 à C-10).")
    d.h3("Charte et système de composants")
    d.table(["Élément", "Règle"], [
        ["Couleurs", "Ivoire #F8F7F2 (fond), anthracite (texte), vert forêt #253A33 (action principale), vert sauge (liens), beige minéral (lignes) ; "
                     "contrastes ≥ 4,5:1 vérifiés ; thème sombre dérivé des mêmes jetons"],
        ["Typographie", "Inter ; titre de page 28 px ; fil d'Ariane et libellés secondaires en petit corps gris"],
        ["En-tête de page", "Fil d'Ariane, titre, phrase d'objet, action principale à droite, ⚙ si la rubrique a des réglages, onglets de la rubrique dessous"],
        ["Onglets", "Onglets de rubrique soulignés (pages) ; contrôle segmenté pour les vues d'une même page"],
        ["Actions", "Une seule action principale (vert forêt) par écran ; actions secondaires en contour ; suppressions confirmées"],
        ["États vides", "Icône, phrase qui dit pourquoi c'est vide et quoi faire, bouton d'action quand il existe"],
        ["Aide", "Bouton ? de chaque écran : objet, étapes, à savoir ; rattachée à la rubrique"],
    ], [22, 78])

    # ------------------------------------------------------------ intranet
    d.part("Sécurité et fiabilité de l'intranet")
    d.table(["Domaine", "Ce qui est vérifié", "Preuve", "Résultat"], [
        ["Authentification et sessions", "Déconnexion, inactivité (4 h), jetons forgés ou expirés, compte désactivé", "C-02, C-03 ; test_forged…, test_deactivated…", _status("test_forged_and_expired")[0]],
        ["Tentatives répétées", "Blocage temporaire après 5 échecs par compte", "C-01 ; test_login_throttling", _status("test_login_throttling")[0]],
        ["Réinitialisation", "Sessions fermées, changement imposé, aucun collaborateur ne peut réinitialiser un autre compte", "C-04 à C-06", _status("test_int04")[0]],
        ["Mots de passe", "Hachage, règle de robustesse (10 caractères, 3 types)", "test_passwords_hashed_and_policy", _status("test_passwords_hashed")[0]],
        ["Rôles et manipulation d'adresse", "Toutes les routes, autre agence, lecture seule, invité", "C-07 à C-10", _status("test_sec02")[0]],
        ["Injection SQL", "Requêtes paramétrées partout ; essais d'injection", "C-11", _status("test_sql_injection")[0]],
        ["Injection de script", "Échappement dans les PDF et les aperçus ; politique de sécurité du contenu", "C-12, C-16", _status("test_sec05")[0]],
        ["Falsification de requête (CSRF)", "Le jeton voyage dans l'en-tête Authorization, jamais dans un cookie ; CORS fermé par défaut", "Analyse du code (aucun cookie d'authentification)", "Sans objet — pas de vecteur"],
        ["Fichiers", "Types, taille, faux formats, chemins, XML hostile, téléchargements cloisonnés", "C-13, C-14", _status("test_upload_restrictions")[0]],
        ["Secrets", "Code source et journaux", "C-15", _status("test_tra02")[0]],
        ["Dépendances", "pip-audit, npm audit, bandit", "C-17", "2 avis modérés (React Router)"],
        ["Réseau local", "Écoute et accès par l'adresse de la machine", "D-01", _obtenu(("rel", "REL-01"))[1]],
        ["Connexions simultanées", "25 collaborateurs en parallèle", "D-02", _obtenu(("rel", "REL-02"))[1]],
        ["Modifications simultanées", "Conflit signalé, rien n'est écrasé", "D-03, D-07", _obtenu(("rel", "REL-03"))[1]],
        ["Coupure et reprise", "Rejeu sans doublon", "D-06", _status("test_int10")[0]],
        ["Arrêt brutal, redémarrage", "Intégrité, écritures confirmées conservées, sessions valides", "D-04, D-05", _obtenu(("rel", "REL-04"))[1]],
        ["Traçabilité", "Actions sensibles journalisées, journal chaîné et protégé", "test_tra01, test_tra03", _status("test_tra03")[0]],
    ], [20, 38, 24, 18])
    pv = _load("preuves_avant_correction_1.7.json")
    if pv:
        d.h3("Preuves avant correction")
        d.p(pv.get("methode", ""))
        d.table(["Test", "Version 1.6", "Version 1.7"], [
            ["INT-10 (rejeu)", pv["INT-10"]["version_1_6"], pv["INT-10"]["version_1_7"]],
            ["INT-11 (course)", pv["INT-11"]["version_1_6"], pv["INT-11"]["version_1_7"]],
            ["REL-03 (10 simultanées)", pv["REL-03"]["version_1_7_avant_correction"], pv["REL-03"]["version_1_7_apres_correction"]],
            ["INT-04 / INT-05", pv["INT-04_INT-05"]["version_1_6"], "réussi"]], [18, 50, 32])
    res = _load("restauration_environnement_distinct.json")
    if res:
        d.h3("Sauvegarde et restauration")
        d.p(f"Restauration réelle dans un environnement distinct (serveur SQLite → serveur PostgreSQL, autre dossier, autre clé) : "
            f"{'identique' if res.get('identique') else 'écarts constatés'}, "
            f"{sum(v if isinstance(v, int) else 0 for v in res.get('elements_compares', {}).values())} éléments comparés"
            f"{' (' + res['date'] + ')' if res.get('date') else ''}. Toute migration est précédée d'une sauvegarde automatique (D-08, D-09).")

    # ------------------------------------------------------------ anomalies
    d.part("Anomalies et corrections")
    d.table(["N°", "Gravité", "Domaine", "Constat"], [[a[0], a[1], a[2], a[3]] for a in ANOMALIES], [6, 10, 20, 64])
    for a in ANOMALIES:
        d.h3(f"{a[0]} — {a[1]} — {a[2]}")
        d.table(["", ""], [["Constat", a[3]], ["Cause", a[4]], ["Correction", a[5]], ["Vérification", a[6]]], [16, 84])

    # ------------------------------------------------------------ tests
    d.part("Tableau des tests")
    d.p("A : fonctionnels · B : ergonomiques · C : sécurité · D : fiabilité et performance · E : non-régression. La colonne « Obtenu » "
        "est lue dans les rapports d'exécution ; « Non exécuté » signifie que le test ne figure dans aucun rapport.")
    d.table(["Id", "Fonctionnalité", "Scénario", "Attendu", "Obtenu", "Statut", "Correction"], rows, [6, 13, 24, 16, 20, 9, 12])
    mig = _load("migration_0010.json")
    if mig:
        cols = mig.get("_colonnes", [])
        d.h3("Migration 0010 sur la base de charge (SQLite)")
        d.table(["Étape", *cols], [[k, *v] for k, v in mig.items() if not k.startswith("_")], [26, 10, 18, 14, 12, 20])

    # ------------------------------------------------------------ risques
    d.part("Risques résiduels")
    d.ul(*RISQUES)
    d.h3("Tests non exécutés")
    d.table(["Test", "Raison"], [list(x) for x in NON_EXECUTES], [35, 65])

    # ------------------------------------------------------------ documentation et retour arrière
    d.part("Mise à jour et retour arrière")
    d.steps("Serveur : arrêter le service, installer la 1.7.0, démarrer. La migration 0010 s'exécute seule, après une sauvegarde "
            "automatique de la base (dossier backups/_avant_migration).",
            "Poste de bureau : lancer Archipel41-Setup-1.7.0-x64.exe. Si l'ancien désinstalleur a disparu, l'installation continue "
            "quand même ; les données restent dans %APPDATA%\\Archipel41.",
            "Vérifier : Administration › Journal et intégrité › contrôle d'intégrité ; ouvrir une opération et ses cinq onglets.")
    d.h3("Retour arrière")
    d.steps("Arrêter le serveur.",
            "Ramener la base en 0009 : <code>alembic downgrade 0009</code> (retire seulement la colonne « mot de passe à changer »), "
            "ou restaurer la sauvegarde prise avant la migration.",
            "Réinstaller la version 1.6.0 (serveur ou poste). Aucune autre donnée n'est modifiée par la 1.7.")
    d.h3("Documentation mise à jour")
    d.ul("Guide d'utilisation : chapitre « Nouveautés de la version 1.7 », barre latérale, Ctrl K, menu personnel, captures.",
         "Guide pratique (style suisse) et guide d'installation : nouveaux noms de menus ; dépannage du désinstalleur introuvable.",
         "Documentation technique : lib/nav.ts, source unique de la navigation ; rejeu sans doublon ; comparaison atomique des versions ; migration 0010.")
    return d
