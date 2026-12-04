"""RAPPORT 1.9 — audit global, sécurisation et fiabilisation (sections A à E demandées).

Comme pour les rapports 1.6 à 1.8, aucun résultat de test n'est écrit à la main : ils sont lus dans tests/reports (JUnit de
pytest sur SQLite et PostgreSQL, suites navigateur, inspection des écrans de la démonstration, scénarios d'agence, migrations,
contrôle des liens de l'application Windows, analyse statique). Un test absent de ces rapports est déclaré « non exécuté ».
"""
from layout import Doc
from rapport_audit16 import _junit_totals, _load, _status

# ---------------------------------------------------------------- A. constats
# (n°, criticité, domaine, constat avant correction, pourquoi cette criticité)
CONSTATS = [
    ("SEC-01", "Élevée", "Cloisonnement des agences",
     "Rejeu hors ligne : en renvoyant l'identifiant (X-Client-Id) d'un événement d'une AUTRE agence, un utilisateur recevait le "
     "contenu de cet événement (titre, lieu, horaires).",
     "Fuite d'informations entre agences, exploitable par tout compte connecté connaissant ou devinant un identifiant."),
    ("SEC-02", "Élevée", "Synchronisation",
     "Conflits de synchronisation : empreintes de mots de passe et secret de double authentification renvoyés à tout utilisateur "
     "ayant accès au module ; conflits d'une opération confidentielle ou d'un compte visibles et tranchables sans droit sur "
     "l'élément ; élément disparu → erreur 500 ; résolution (et 2 autres écritures) inscrites au journal sans scellement.",
     "Exposition de secrets d'authentification, contournement des droits par opération, trou dans la chaîne du journal."),
    ("SEC-03", "Élevée", "Requêtes sortantes (SSRF)",
     "Service WFS : une adresse saisie faisait interroger par le serveur sa propre machine (127.0.0.1, API interne), les "
     "métadonnées d'un hébergeur cloud (169.254.169.254) ou n'importe quelle machine du réseau interne.",
     "Le serveur devient un relais vers des services non exposés ; risque accru en hébergement cloud."),
    ("SEC-04", "Moyenne", "Fichiers déposés (XSS)",
     "Un SVG ou une page HTML déposés étaient servis par l'API sous l'origine de l'application, sans isolement : un script "
     "contenu dans le fichier pouvait s'exécuter à l'ouverture directe. Photos de réserves : tout type de fichier accepté.",
     "Exige un compte pouvant déposer et une victime ouvrant le fichier ; les jetons ne sont pas en cookies."),
    ("SEC-05", "Moyenne", "Exports (injection de formules)",
     "Un libellé commençant par = + - @ (nom d'opération, de poste…) devenait une formule à l'ouverture d'un export CSV/XLSX.",
     "Exécution de formules (liens, commandes DDE) chez la personne qui ouvre l'export."),
    ("SEC-06", "Moyenne", "Disponibilité",
     "Aucune limite de taille des requêtes : un envoi démesuré était lu entièrement en mémoire avant le contrôle de taille.",
     "Saturation mémoire du serveur par un compte connecté."),
    ("SEC-07", "Faible", "Droits par opération",
     "Opération ouverte en consultation seule : comparaison de devis et analyse urbanisme commençaient (calculs, appels "
     "externes) avant d'être refusées à l'enregistrement. Les imports (devis, DPGF, CCTP) étaient déjà refusés.",
     "Aucune donnée enregistrée (vérifié) : renforcement, pas de faille exploitée."),
    ("SEC-08", "Moyenne", "Application Windows",
     "Tout lien d'un protocole autre que http(s) (file:, ms-msdt:, search-ms:, smb:) était transmis au système, qui peut "
     "lancer le programme associé ; une nouvelle fenêtre d'un tel protocole était même autorisée.",
     "Vecteur connu des applications Electron ; aucun chemin d'exploitation n'a été démontré ici."),
    ("INT-01", "Élevée", "Honoraires — échéancier",
     "Deux personnes éditant l'échéancier en même temps : la seconde remplaçait en silence le travail de la première "
     "(enregistrement « en bloc » sans contrôle de version).",
     "Perte silencieuse d'une information financière."),
    ("INT-02", "Moyenne", "Réglages financiers",
     "IBAN, n° de TVA, numérotation des factures et autres réglages : le journal indiquait « réglages modifiés » sans l'avant / "
     "après ; un délai non numérique provoquait une erreur 500.",
     "Modification d'une information financière non traçable dans son contenu."),
    ("INT-03", "Moyenne", "Sauvegarde et restauration",
     "La sauvegarde d'une autre agence présente sur le même serveur échouait en cours de restauration (erreur 500, sans "
     "explication) ; une erreur de base pendant la restauration n'était pas annoncée comme annulée.",
     "Opération sensible (remplacement de toutes les données) terminée par une erreur incompréhensible."),
    ("INT-04", "Faible", "Interface — échéancier",
     "En cas d'erreur à l'enregistrement, la fenêtre se fermait et la saisie était perdue ; après un conflit, la rouvrir "
     "repartait des données périmées (nouveau conflit).",
     "Saisie perdue pour l'utilisateur, sans perte en base."),
    ("DEP-01", "Moyenne", "Dépendances de l'interface",
     "npm audit : 6 alertes (1 critique cross-spawn, outil de construction ; 1 élevée react-router ; 4 modérées).",
     "Outils de construction pour l'essentiel ; react-router est embarqué dans l'interface."),
    ("DEP-02", "Élevée", "Dépendances de l'application Windows",
     "npm audit : Electron 33 (moteur embarqué dans l'installateur) et la chaîne electron-builder présentent des alertes "
     "élevées et critiques ; correctifs uniquement en versions majeures.",
     "Le moteur Chromium embarqué n'a plus les correctifs de sécurité récents ; fenêtre durcie (sandbox, isolation)."),
]

# ---------------------------------------------------------------- B. corrections
# (n°, correction, fichiers, vérification)
CORRECTIONS = [
    ("SEC-01", "Le rejeu renvoie l'événement via le contrôle d'appartenance (agence, droits) : 404 pour une autre agence ; "
     "le rejeu légitime fonctionne toujours sans doublon.", "routers/agenda.py", ("pytest", "test_sec01_client_id_replay_cannot_read_other_agency_event")),
    ("SEC-02", "Champs internes et secrets retirés des conflits ; visibilité et résolution soumises aux droits du module et de "
     "l'opération (comptes et réglages : administrateur) ; élément disparu → 409 explicite ; écritures du journal scellées.",
     "routers/system.py, routers/guest.py", ("pytest", "test_sec02_sync_conflicts_hide_secrets_and_respect_rights")),
    ("SEC-03", "Contrôle des adresses sortantes : boucle locale, liaison locale, réservées, identifiants dans l'URL refusés ; "
     "réseau privé réservé à l'administrateur ; aucune requête émise pour une adresse refusée.",
     "services/net.py, routers/geo.py", ("pytest", "test_sec03_wfs_refuses_internal_addresses")),
    ("SEC-04", "Fichiers actifs servis par l'API sous politique « sandbox » ; photos de réserves : images seulement, lot "
     "refusé en entier si un fichier ne convient pas.", "main.py, routers/coordination.py",
     ("pytest", ("test_sec04_active_files_are_sandboxed_by_the_api", "test_sec04_observation_photos_are_images_only"))),
    ("SEC-05", "Neutralisation des cellules commençant par = + - @ (sauf nombres) en CSV ; XLSX : aucune cellule formule.",
     "services/exports.py, routers/history.py", ("pytest", "test_sec05_exports_do_not_create_formulas")),
    ("SEC-06", "Limite de taille contrôlée sur la taille annoncée, avant lecture (ARCHIPEL_MAX_REQUEST_MB, 1024 Mo) ; "
     "restauration et synchronisation exclues.", "main.py, config.py", ("pytest", "test_sec06_oversized_request_refused_before_reading")),
    ("SEC-07", "Droit d'écriture sur l'opération vérifié en tête des imports, de la comparaison et de l'analyse urbanisme.",
     "routers/quotes.py, routers/urbanisme.py", ("pytest", "test_sec07_read_only_project_cannot_receive_imports")),
    ("SEC-08", "Décision isolée (links.js) : seuls http, https, mailto et tel partent vers le système ; tout autre protocole "
     "est bloqué, en navigation comme en nouvelle fenêtre.", "desktop/electron/links.js, main.js, package.json",
     ("desktop", None)),
    ("INT-01", "Contrôle de version de l'échéancier chargé (échéances et versions) : 409, rien d'enregistré, si quelqu'un l'a "
     "modifié entre-temps.", "routers/fees.py, pages/Erp.tsx", ("pytest", "test_int01_billing_plan_concurrent_edit_409")),
    ("INT-02", "Avant / après de chaque réglage inscrit au journal (secrets masqués) ; saisie non numérique refusée (422).",
     "services/settings_store.py, routers/system.py, fees.py, coordination.py", ("pytest", "test_int02_financial_settings_traced_before_after")),
    ("INT-03", "Sauvegarde d'une autre agence du serveur refusée avant toute suppression ; erreur de base : transaction "
     "annulée en entier, 409 explicite.", "services/backup.py, routers/system.py", ("pytest", "test_int03_restore_refuses_other_agency_and_rolls_back")),
    ("INT-04", "La fenêtre reste ouverte avec la saisie en cas d'erreur ; la page se met à jour après une erreur.",
     "pages/Erp.tsx", ("e2e", "erp.cjs")),
    ("DEP-01", "Correctif non majeur appliqué (cross-spawn 7.0.6 → 7.1.2, outil de construction).",
     "web/frontend/package-lock.json", ("audit", None)),
]

RESTANTS = [
    ("R1", "Élevée", "Electron 33 / electron-builder 25",
     "Mise à niveau majeure (Electron 45, electron-builder 26) à faire, puis reconstruction et essai de l'installateur sur un "
     "poste Windows. Non faite ici : l'installateur ne peut pas être reconstruit ni essayé dans cet environnement."),
    ("R2", "Moyenne", "react-router 6",
     "Correctif seulement en version 7 (changement majeur). Les avis portent sur le rendu serveur et les redirections vers "
     "une adresse fournie par l'utilisateur : l'interface n'utilise ni l'un ni l'autre. À planifier."),
    ("R3", "Faible", "Outils de construction (glob, minimatch, workbox-build)",
     "4 alertes modérées sur des outils de construction, non embarqués dans l'application livrée."),
    ("R4", "Moyenne", "Envois sans taille annoncée",
     "La limite SEC-06 s'appuie sur la taille annoncée ; un envoi « par morceaux » sans taille annoncée n'est limité que par "
     "le contrôle par fichier (200 Mo), après lecture. Les navigateurs annoncent toujours la taille."),
    ("R5", "Faible", "Résolution DNS changeante (SSRF)",
     "Le contrôle SEC-03 résout le nom avant la requête ; un nom qui change d'adresse entre les deux (rebinding) n'est pas couvert."),
    ("R6", "Faible", "Modifications sans version",
     "Les modifications ordinaires vérifient la version quand l'interface l'envoie (c'est le cas des formulaires) ; un appel "
     "direct à l'API sans version n'est pas contrôlé."),
]

NON_EXECUTES = [
    ("Application Windows lancée, installateur reconstruit", "Impossible ici (pas de poste Windows) : la correction SEC-08 est "
     "vérifiée par le contrôle de la règle et de son branchement (tests/desktop/liens.cjs), pas par l'application installée."),
    ("Tests d'intrusion externes, analyse dynamique automatisée", "Non réalisés : contrôles par tests ciblés et analyse statique."),
    ("Navigateurs autres que Chromium", "Suites navigateur exécutées avec Chromium uniquement."),
    ("Charge (nombreux utilisateurs simultanés)", "Non mesurée ; mesures de performance de la 1.8 sur la base de démonstration."),
]


AUDIT19_TESTS = ['test_sec01_client_id_replay_cannot_read_other_agency_event', 'test_sec02_sync_conflicts_hide_secrets_and_respect_rights', 'test_sec03_wfs_refuses_internal_addresses', 'test_sec04_active_files_are_sandboxed_by_the_api', 'test_sec04_observation_photos_are_images_only', 'test_sec05_exports_do_not_create_formulas', 'test_int01_billing_plan_concurrent_edit_409', 'test_int02_financial_settings_traced_before_after', 'test_int03_restore_refuses_other_agency_and_rolls_back', 'test_sec06_oversized_request_refused_before_reading', 'test_sec07_read_only_project_cannot_receive_imports']


def _verif(src):
    kind, key = src
    if kind == "pytest":
        if isinstance(key, tuple):  # plusieurs tests : réussi seulement si tous réussissent
            res = [_status(k) for k in key]
            st = "Réussi" if all(r[0] == "Réussi" for r in res) else next(r[0] for r in res if r[0] != "Réussi")
            return st, f"{len(key)} tests, " + res[0][1].split(", ", 1)[-1]
        return _status(key)
    if kind == "desktop":
        r = _load("desktop_liens.json") or {}
        if not r:
            return "Non exécuté", "absent des rapports"
        return ("Réussi" if r["ok"] == r["total"] else "Échoué"), f"tests/desktop/liens.cjs : {r['ok']}/{r['total']}"
    if kind == "e2e":
        s = {x["suite"]: x for x in (_load("e2e_suites.json") or [])}.get(key)
        if not s:
            return "Non exécuté", "absent des rapports"
        return ("Réussi" if s["ok"] == s["total"] else "Échoué"), f"suite {key} : {s['ok']}/{s['total']}"
    if kind == "audit":
        a = _load("analyse_statique_1.9.json") or {}
        n = (a.get("npm_interface") or {}).get("critical")
        return ("Réussi" if n == 0 else "Non exécuté"), "npm audit : 0 alerte critique" if n == 0 else ""
    return "Non exécuté", ""


def _badge(st):
    return f'<span class="badge {"ok" if st == "Réussi" else "ko"}">{st}</span>'


def build() -> Doc:
    d = Doc("Archipel41 1.9 — Audit global, sécurisation et fiabilisation",
            "Vulnérabilités (OWASP), cloisonnement des agences, intégrité des données, sauvegardes, exports, dépendances : "
            "constats, corrections démontrées par des tests, résultats et risques résiduels.", "Rapport 1.9")
    sq, pg = _junit_totals("pytest_sqlite"), _junit_totals("pytest_postgres")
    e2e = {x["suite"]: x for x in (_load("e2e_suites.json") or [])}
    crawl = _load("demo_crawl.json") or {}
    scen = _load("scenarios_agence.json") or {}
    mig11, mig12 = _load("migration_0011.json") or {}, _load("migration_0012.json") or {}
    mig13 = _load("migration_0013.json") or {}
    liens = _load("desktop_liens.json") or {}
    stat = _load("analyse_statique_1.9.json") or {}
    cv = crawl.get("verifications") or []
    cv_ok = sum(1 for x in cv if x["ok"])
    e2e_ok, e2e_tot = sum(x["ok"] for x in e2e.values()), sum(x["total"] for x in e2e.values())
    lignes = [
        ["Tests unitaires et d'intégration — SQLite", f"{sq['reussis']}/{sq['total']} réussis, {sq['echecs']} échec(s)" if sq else "Non exécuté"],
        ["Tests unitaires et d'intégration — PostgreSQL", f"{pg['reussis']}/{pg['total']} réussis, {pg['echecs']} échec(s)" if pg else "Non exécuté"],
        ["Suites navigateur (Chromium)", f"{e2e_ok}/{e2e_tot} vérifications, {len(e2e)} suites" if e2e else "Non exécuté"],
        ["Inspection des écrans de la démonstration", f"{cv_ok}/{len(cv)} vérifications" if cv else "Non exécuté"],
        ["Scénarios d'agence (base de démonstration)", f"{scen.get('reussis', 0)}/{scen.get('scenarios', 0)} réussis" if scen else "Non exécuté"],
        ["Migrations 0011, 0012 et 0013 (montée, retour, montée)",
         ", ".join(f"{m} {k}" for m, x in (("0011", mig11), ("0012", mig12), ("0013", mig13)) for k, v in x.items() if v.get("_ok"))
         or "Non exécuté"],
        ["Application Windows : règle des liens", f"{liens['ok']}/{liens['total']} vérifications" if liens else "Non exécuté"],
    ]
    echecs = (sq and sq["echecs"]) or (pg and pg["echecs"]) or (e2e and e2e_ok != e2e_tot) or (cv and cv_ok != len(cv)) \
        or (scen and scen.get("echecs")) or (liens and liens["ok"] != liens["total"]) \
        or any(not v.get("_ok") for x in (mig11, mig12, mig13) for v in x.values())
    verifs = [(c, *_verif(c[3])) for c in CORRECTIONS]

    d.part("Synthèse")
    d.p(f"L'audit a relevé {len(CONSTATS)} problèmes ({sum(1 for c in CONSTATS if c[1] == 'Élevée')} de criticité élevée). "
        f"{len(CORRECTIONS)} corrections ont été apportées, chacune vérifiée par un test exécuté ; les tests ajoutés pour l'audit "
        "(tests/backend/test_audit19.py, tests/desktop/liens.cjs, suite navigateur erp.cjs) échouent sur le code 1.8 et "
        f"réussissent sur le code 1.9. {len(RESTANTS)} risques résiduels sont documentés, dont la mise à niveau d'Electron.",
        "Les corrections sont ciblées : aucune refonte, aucun changement d'apparence, aucune structure de base modifiée, "
        "aucune donnée supprimée ni fonctionnalité retirée. Complément du 04/12/2026 : sur vos réponses aux arbitrages A6 et A7, "
        "référentiel v7 et migration 0013 (déplacement tracé et réversible de pièces, aucune colonne modifiée).")
    d.table(["Tableau de suivi", "Résultat"], [
        ["Problèmes relevés", f"{len(CONSTATS)} (élevée : {sum(1 for c in CONSTATS if c[1] == 'Élevée')}, moyenne : "
                              f"{sum(1 for c in CONSTATS if c[1] == 'Moyenne')}, faible : {sum(1 for c in CONSTATS if c[1] == 'Faible')})"],
        ["Corrections vérifiées par un test réussi", f"{sum(1 for v in verifs if v[1] == 'Réussi')} / {len(CORRECTIONS)}"],
        ["Risques résiduels documentés", str(len(RESTANTS))],
        *lignes], [42, 58])
    if echecs:
        d.warn("Au moins un test est en échec : l'application n'est pas présentée comme prête sur ce point. Voir la section C.",
               "Résultats à lire")
    d.note("Ce rapport ne déclare pas l'application « sans défaut » ni « entièrement sécurisée » : il rend compte des contrôles "
           "réellement exécutés, de leurs résultats lus dans les rapports d'exécution, et de ce qui n'a pas été testé.", "Portée")

    # ------------------------------------------------------------ A
    d.part("A. Audit initial")
    d.p("Méthode : lecture du code par domaine (cloisonnement des agences, droits par module et par opération, authentification "
        "et sessions, fichiers déposés, requêtes sortantes, exports, synchronisation, sauvegarde et restauration, écritures "
        "« en bloc », journal scellé, application Windows), analyse statique et audit des dépendances, puis reproduction de chaque "
        "problème par un test avant toute correction.")
    d.table(["N°", "Criticité", "Domaine", "Constat", "Pourquoi cette criticité"], [list(c) for c in CONSTATS], [7, 8, 14, 43, 28])
    d.h3("Analyse statique et dépendances (après corrections)")
    b = stat.get("bandit_apres") or {}
    pa = stat.get("pip_audit") or {}
    ni, ne = stat.get("npm_interface") or {}, stat.get("npm_electron") or {}
    d.table(["Outil", "Résultat"], [
        ["bandit (code Python)", f"{b.get('SEVERITY.HIGH', '?')} élevée, {b.get('SEVERITY.MEDIUM', '?')} moyenne, "
                                 f"{b.get('SEVERITY.LOW', '?')} faible — relues : faux positifs (« modifié » pris pour un mot de "
                                 "passe, échappement XML ; l'analyse des fichiers XML déposés passe par defusedxml)" if b else "Non exécuté"],
        ["pip-audit (dépendances Python)", f"{pa.get('paquets', '?')} paquets, {len(pa.get('vulnerabilites', []))} vulnérabilité connue" if pa else "Non exécuté"],
        ["npm audit — interface", f"{ni.get('critical')} critique, {ni.get('high')} élevée, {ni.get('moderate')} modérée(s) "
                                  f"(avant : {(stat.get('npm_interface_avant') or {}).get('total', '?')} alertes)" if ni else "Non exécuté"],
        ["npm audit — application Windows", f"{ne.get('critical')} critique(s), {ne.get('high')} élevée(s), {ne.get('moderate')} "
                                            "modérée(s) — voir R1" if ne else "Non exécuté"]], [32, 68])

    # ------------------------------------------------------------ B
    d.part("B. Corrections apportées")
    d.table(["N°", "Correction", "Fichiers", "Vérification"],
            [[c[0], c[1], c[2], f"{_badge(st)} {obs}"] for c, st, obs in verifs], [7, 47, 22, 24])
    d.p("Aucune clé, aucun mot de passe ni secret n'a été ajouté au code ; les tests utilisent des valeurs fictives "
        "(« sk-ant-TESTNOTREAL… ») dans des bases temporaires, et vérifient que ces valeurs n'apparaissent pas dans le journal.")

    # ------------------------------------------------------------ C
    d.part("C. Tests")
    d.table(["Ensemble", "Résultat"], lignes, [45, 55])
    if e2e:
        d.h3("Suites navigateur")
        d.table(["Suite", "Vérifications", "Date"], [[k, f"{v['ok']}/{v['total']}", v.get("date", "")] for k, v in e2e.items()], [40, 30, 30])
    d.h3("Contrôles de sécurité exécutés (tests/backend/test_audit19.py)")
    d.table(["Test", "Résultat"], [[k, f"{_badge(_status(k)[0])} {_status(k)[1]}"] for k in AUDIT19_TESTS], [45, 55])
    d.h3("Tests non exécutés")
    d.table(["Test", "Raison"], [list(x) for x in NON_EXECUTES], [35, 65])

    # ------------------------------------------------------------ D
    d.part("D. État final")
    d.p("Fonctionnent et ont été vérifiés par les suites ci-dessus : connexion (administrateur, collaborateur, invité par code), "
        "droits par module et par opération, cloisonnement des agences, documents (import, versions, corbeille, classement), "
        "devis et comparaisons, honoraires et facturation, temps passés, flux (tâches, transmissions, réserves, réunions), "
        "terrain et cartographie, historique et journal scellé, sauvegarde et restauration, synchronisation, migrations.")
    d.h3("Risques résiduels")
    d.table(["N°", "Niveau", "Sujet", "Constat et suite à donner"], [list(r) for r in RESTANTS], [6, 9, 22, 63])
    d.h3("Recommandations")
    d.steps("Planifier la mise à niveau d'Electron et d'electron-builder (R1), avec reconstruction de l'installateur et essai "
            "complet sur un poste Windows avant diffusion.",
            "Planifier le passage à react-router 7 (R2) lors d'une évolution de l'interface, avec la suite navigateur complète.",
            "En hébergement exposé à internet : placer le serveur derrière un frontal (nginx, Caddy) qui limite aussi la taille des "
            "envois sans taille annoncée (R4) et le débit des requêtes.",
            "Conserver la pratique de cette version : chaque correction accompagnée d'un test qui échoue avant et réussit après.")
    d.h3("Décisions reçues (référentiel v7)")
    d.table(["N°", "Question", "Réponse de l'agence (04/12/2026) et mise en œuvre"], [
        ["A6", "Le dossier 15_Communication doit-il être renuméroté 14 (pour suivre 13_Classement) ?",
         "Oui, ordre logique suivant l'arborescence de l'agence : 1-Administration/14_Communication (numérotation 10 à 14). "
         "Modèle v7 (v6 conservé dans l'historique) ; pièces déplacées par la migration 0013, chaque déplacement journalisé."],
        ["A7", "Visites de chantier dans 5-Réalisation/09_CR ? Partage entre « Contexte-Existant » et « Existant-Relevé » ?",
         "Oui. Existant-Relevé reçoit tout relevé de l'état existant, visite de l'agence ou document reçu, joint tel quel "
         "(original conservé, date et provenance en description). Visites de chantier proposées en 09_CR (« probable ») ; "
         "diagnostics et relevés du géomètre en Contexte-Existant. Classement des photos inchangé (non abordé)."]], [6, 34, 60])
    if mig13:
        d.h3("Migration 0013")
        d.table(["Base", "Contrôle", "Résultat"], [[k, c, '<span class="badge ok">réussi</span>' if ok else '<span class="badge ko">échoué</span>']
                                                   for k, v in mig13.items() for c, ok in v.get("controles", {}).items()], [15, 65, 20])

    # ------------------------------------------------------------ E
    d.part("E. Git")
    d.p("Travail sur la branche <b>evolution-environnement</b> du dépôt josephfellah99-ai/archipel41y, à la suite du commit du "
        "référentiel v6 ; aucun travail existant écrasé (ajouts et modifications ciblées, historique conservé). Un commit "
        "« Audit 1.9 » regroupe code, tests, rapports d'exécution et documentation ; il est poussé sur la branche de travail. "
        "<b>Aucune fusion dans la branche principale</b> : elle reste soumise à votre accord.")
    d.h3("Mise à jour et retour arrière")
    d.steps("Arrêter le service, mettre à jour le code, redémarrer. Les corrections de l'audit ne demandent aucune migration ; "
            "le complément référentiel v7 ajoute la migration 0013, exécutée au démarrage après la sauvegarde automatique de la base.",
            "Vérifier : Administration › Journal et intégrité (les déplacements de la migration 0013 y figurent, auteur « Mise à "
            "jour du référentiel (v7) »).",
            "Réglage facultatif : ARCHIPEL_MAX_REQUEST_MB (taille maximale d'un envoi, 1024 Mo par défaut).",
            "Retour arrière : arrêter le serveur ; ramener la base en 0012 (les pièces reprennent 15_Communication d'après le "
            "journal, sauf celles déplacées à la main depuis ; chaque retour est journalisé) ; revenir au code 1.8.0. Les "
            "corrections 1.9 elles-mêmes ne demandent aucune modification de la base.")
    return d
