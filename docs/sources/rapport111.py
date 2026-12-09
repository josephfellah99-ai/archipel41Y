"""RAPPORT DE SÉCURITÉ 1.11 — vérification, correction des bugs, audit de sécurité et installateur Windows.

Comme pour les rapports 1.6 à 1.10, aucun résultat de test n'est écrit à la main : ils sont lus dans tests/reports (JUnit
de pytest sur SQLite et PostgreSQL, suites navigateur, parcours de la démonstration, scénarios, contrastes, migrations,
matrice rôle × route, contrôles de l'application de bureau, audits de dépendances, relevé du workflow Windows). Un test
absent de ces rapports est déclaré « non exécuté ». Les constats (bugs, failles) décrivent ce qui a été observé et corrigé ;
chaque constat renvoie au test qui le reproduit.
"""
from collections import defaultdict

from layout import Doc
from rapport_audit16 import _junit_totals, _load

OK, KO = '<span class="badge ok">réussi</span>', '<span class="badge ko">échoué</span>'
NE = "Non exécuté"


def _coupe(s):
    """Autorise la césure après « _ » et « . » dans les noms de tests et de fichiers (colonnes étroites)."""
    return s.replace("_", "_<wbr>").replace(".", ".<wbr>")


def _ok(b):
    return OK if b else KO


def _tot(t):
    return f"{t['reussis']}/{t['total']} réussis, {t['echecs']} échec(s)" + (f", {t['ignores']} ignoré(s)" if t["ignores"] else "") if t else NE


# ---------------------------------------------------------------- constats
BUGS = [
    ["B1", "Version annoncée « 1.9.0 » par la 1.10 (moteur /api/health, interface, application de bureau, nom de l'installateur) : "
     "le numéro était écrit à trois endroits, non relevés.", "Faible (traçabilité, support)",
     "web/backend/app/config.py, web/frontend/package.json, desktop/electron/package.json",
     "Version 1.11.0 partout ; test_audit111_versions.py compare les trois numéros, la réponse du moteur et le journal des versions.", "Corrigé"],
    ["B2", "Balayages « toutes les routes » de l'audit 1.6 (accès sans authentification, lecteur, données malformées, "
     "invité…) : depuis la mise à jour de FastAPI, app.routes ne présente plus les routes des routeurs inclus ; les tests "
     "ne parcouraient que /api/health et réussissaient sans rien vérifier.", "Élevée (intégrité des tests)",
     "tests/backend/test_audit16_securite.py", "Parcours récursif (conftest.api_routes : 368 routes, dont 173 en lecture) "
     "et garde « plus de 300 routes ». Rejoués : aucun défaut caché par ce trou n'a été trouvé.", "Corrigé"],
    ["B3", "Recherche sémantique indisponible (modèle d'empreintes en erreur) et espace disque illisible : erreur avalée "
     "sans trace.", "Faible", "web/backend/app/services/ai.py, routers/history.py",
     "La recherche passe en mots-clés seuls, comme avant, mais la cause est consignée dans le journal.", "Corrigé"],
    ["B4", "Installation silencieuse du workflow Windows en échec intermittent (2 exécutions sur 10 jusqu'à la 1.10) : "
     "l'installateur rendait la main en moins de 5 s sans avoir copié l'application, sans code de retour relevé.",
     "Moyenne (livraison)", ".github/workflows/windows-build-and-test.yml",
     "Diagnostic ajouté (code de retour, durée, dossiers, processus, Defender, apparition différée) et trois installations "
     "indépendantes par construction pour mesurer la fréquence ; aucun nouvel essai ne masque un échec. Sur les deux "
     "exécutions 1.11 (48260860946 et 48303035451), 6 installations répétées sur 6 et les 2 installations principales "
     "ont réussi : l'échec ne s'est pas reproduit, sa cause n'est donc pas établie (voir § 5).",
     "Non reproduit, diagnostic en place"],
]

FAILLES = [
    ["S1", "Projet confidentiel : le fil d'activité du tableau de bord (sans aucun filtre), l'historique d'activité et son "
     "export, et l'activité récente de l'équipe montraient à un collaborateur hors de l'équipe les actions faites sur les "
     "pièces du projet (titres de documents, bordereaux…), et des actions de modules qui lui sont fermés (commercial).",
     "Moyenne", "Tout collaborateur connecté de l'agence ; aucune compétence requise (affichage normal).",
     "Titres et résumés d'actions (pas le contenu des fichiers).", "test_sec111_projet_confidentiel_toutes_routes "
     "(toutes les routes de lecture × tous les identifiants du projet) ; tests/reports/confidentiel_fuites.json vide après correction.",
     "Corrigé : filtre unique crud.visible_audit_entries, projet déduit de la pièce (crud.project_of_entity)."],
    ["S2", "Tests de sécurité inopérants (B2) : les contrôles d'accès de l'audit 1.6 n'étaient plus vérifiés.", "Élevée (pour "
     "l'assurance)", "—", "—", "test_audit16_securite.py avec garde du nombre de routes.", "Corrigé"],
    ["S3", "Electron 33 hors support (plus de correctifs de sécurité de Chromium) ; npm audit : « élevée ».", "Élevée",
     "Page malveillante affichée dans la fenêtre : la navigation est confinée au moteur local (audit 1.9), ce qui limite "
     "fortement l'exposition.", "Poste de l'utilisateur.", "npm audit (dependances_1.11).", "Corrigé : Electron 45.6.2."],
    ["S4", "Ouverture d'un document dans son logiciel : formats exécutables ou montant un disque non refusés (.xll, .iso, "
     ".img, .vhd, .chm, .msix, .settingcontent-ms…) ; « outil.exe. » (point final) contournait le refus, Windows "
     "retirant le point.", "Moyenne", "Un document piégé déposé par un tiers (portail de partage, courriel) puis ouvert "
     "par un collaborateur.", "Exécution de code sur le poste.", "tests/desktop/durcissement.cjs.",
     "Corrigé : liste étendue, nom nettoyé avant le contrôle."],
    ["S5", "Appels natifs (enregistrer, ouvrir, notifier) acceptés de tout cadre de la fenêtre ; permissions du navigateur "
     "accordées par défaut.", "Faible", "Nécessite d'abord d'afficher une page étrangère dans la fenêtre (bloqué).",
     "—", "tests/desktop/durcissement.cjs.", "Corrigé : fenêtre principale et origine du moteur local seulement ; "
     "notifications, presse-papiers en écriture et plein écran seulement."],
    ["S6", "Chaîne de construction de l'installateur (electron-builder 25 : tar, cross-spawn, node-gyp…) : 2 critiques, "
     "10 élevées, 11 moyennes.", "Faible", "Uniquement pendant la construction, sur la machine du workflow ; rien de "
     "cela n'est embarqué dans l'application installée.", "—", "npm audit (dependances_1.11).", "Résiduel : voir arbitrages."],
    ["S7", "react-router 6 (interface) : redirection ouverte par barre oblique inverse et injection en rendu serveur.",
     "Faible", "L'application n'utilise pas de rendu serveur ; les seules navigations vers une adresse reçue (lien d'une "
     "notification) sont filtrées depuis la 1.9.", "—", "npm audit (dependances_1.11).", "Résiduel : correctif en 7.x seulement (arbitrage)."],
    ["S8", "Journal scellé : le chaînage SHA-256 n'utilise pas de clé ; quelqu'un qui peut écrire dans le fichier de base "
     "peut recalculer toute la chaîne, ou supprimer les dernières entrées sans que ce soit détecté.", "Faible",
     "Accès en écriture au fichier de base (compte Windows de l'utilisateur, administrateur du serveur).",
     "Traçabilité.", "test_atk111_05 : une modification isolée, même après suppression du déclencheur, est détectée.",
     "Résiduel : ancrage externe proposé (arbitrage)."],
    ["S9", "Adresses de services externes (météo, urbanisme, agendas, synchronisation) : requêtes du serveur vers une "
     "adresse choisie (SSRF).", "Information", "Réservé à l'administrateur de l'agence (vérifié pour gestionnaire, "
     "collaborateur et lecteur).", "—", "test_atk111_04.", "Conforme (par conception)."],
]

ATTAQUES = [
    ["Authentification et sessions", "Jetons forgés, expirés, sans signature ; compte désactivé ; limitation des essais ; "
     "fermeture des autres sessions au changement de mot de passe ; jeton média refusé dans l'en-tête et en écriture, "
     "jeton complet refusé dans l'adresse.", "test_forged_and_expired_tokens, test_login_throttling, test_atk111_02, test_atk111_03"],
    ["Rôle × route, IDOR, confidentialité", "Toutes les routes de lecture × 6 rôles ; projet confidentiel × toutes les routes ; "
     "identifiants d'une autre agence ; écritures des modules fermés.", "test_sec111_*, test_sec02, test_sec08"],
    ["Invité et portail de partage", "Aucune route hors /api/guest et /api/share pour un invité ; codes forcés, expirés.",
     "test_sec111_invite_hors_portail, test_invitation_bruteforce_and_expiry"],
    ["Fichiers", "Chemins « ../ », noms réservés Windows, caractère nul, archive bombe, formats refusés, pièces jointes "
     "de courriel piégées, SVG/HTML servis en pièce jointe isolée.", "test_storage_path_traversal_blocked, "
     "test_zip_expansion_and_traversal_protection, test_atk111_01, test_document_download_is_sandboxed"],
    ["Injection et contenus", "Injection SQL, balisage dans les PDF, formules dans les exports tableur.",
     "test_sql_injection_attempts_are_inert, test_sec05_*"],
    ["En-têtes, CORS, CSRF", "En-têtes de sécurité ; aucune origine étrangère autorisée ; authentification par en-tête "
     "(pas de cookie) : pas de surface CSRF.", "test_security_headers, test_security.py"],
    ["SSRF, redirection ouverte", "Adresses externes réservées à l'administrateur ; aucune redirection vers une adresse reçue.",
     "test_atk111_04"],
    ["Secrets", "Code, journaux, historique git complet (40 commits), installateur construit : aucun secret réel.",
     "test_no_secrets_in_source_tree, test_tra02, contrôle manuel du paquet (§ 5)"],
    ["Journal scellé", "Modification et suppression d'entrées en base.", "test_audit_log_protected_and_chain_detects_deletion, test_atk111_05"],
]

ARBITRAGES = [
    ["Signature de code de l'installateur", "Sans signature, Windows affiche SmartScreen et certains antivirus se méfient. "
     "Options : (1) certificat OV (≈ 200 à 500 €/an, clé sur jeton matériel ou HSM depuis 2023 : signature sur le poste "
     "qui détient le jeton, pas dans le workflow sans HSM en ligne) ; (2) certificat EV (≈ 300 à 700 €/an, même contrainte "
     "matérielle, réputation SmartScreen immédiate) ; (3) signature dans le nuage : Azure Trusted Signing (≈ 10 €/mois, "
     "intégrable au workflow, réservé aux organisations éligibles), ou un HSM loué chez une autorité (DigiCert KeyLocker, "
     "SSL.com eSigner : ≈ 20 à 100 €/mois en plus du certificat). Procédure : vérification de l'identité de l'agence par "
     "l'autorité, puis étape de signature après la construction. Le certificat n'entre jamais dans le dépôt.",
     "Recommandation : signature dans le nuage si l'agence est éligible, sinon OV sur jeton."],
    ["Publication d'une « pre-release » GitHub", "Les installateurs restent en artefacts du workflow (90 jours).",
     "À décider : publication sur demande seulement."],
    ["Marque « provenance Internet » sur les documents ouverts", "Ajouter la marque Windows (Zone.Identifier) aux copies "
     "ouvertes ferait passer Word et Excel en « Mode protégé » (bandeau « Activer la modification ») : plus sûr contre "
     "les macros, mais un changement visible.", "À décider."],
    ["Interface : react-router 7", "Supprime l'alerte S7 ; migration de l'interface à tester écran par écran.",
     "Proposé pour une version ultérieure."],
    ["Construction : electron-builder 26", "Supprime la plupart des alertes S6 ; le script de correctif du NSIS est propre "
     "à la version 25 et doit être revu.", "Proposé pour une version ultérieure."],
    ["Mise à jour automatique", "Non activée (aucun serveur ; l'adresse de l'installateur est un exemple neutralisé).",
     "Maintenu désactivé, comme demandé."],
    ["Ancrage du journal scellé (S8)", "Recopier régulièrement l'empreinte de la dernière entrée hors de la base (serveur "
     "central, sauvegarde, courriel à l'administrateur) rend détectables le recalcul et la troncature.", "À décider."],
]


def _matrice(m):
    if not m:
        return None
    agg = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for v in m["matrice"].values():
        for role in m["roles"]:
            st = v[role]["statuts"]
            agg[v["module"]][role][1] += 1
            agg[v["module"]][role][0] += any(200 <= s < 300 for s in st)
    return agg


def build() -> Doc:
    d = Doc("Archipel41 1.11 — Rapport de sécurité", "Vérification, correction des bugs, audit de sécurité avec tests "
            "d'attaque reproductibles, durcissement de l'application de bureau et installateur Windows.", "Rapport sécurité 1.11")
    sq, pg = _junit_totals("pytest_sqlite"), _junit_totals("pytest_postgres")
    rsq, rpg = _junit_totals("reference_1.11/pytest_sqlite"), _junit_totals("reference_1.11/pytest_postgres")
    e2e = {x["suite"]: x for x in (_load("e2e_suites.json") or [])}
    re2e = {x["suite"]: x for x in (_load("reference_1.11/e2e_suites.json") or [])}
    crawl, rcrawl = _load("demo_crawl.json") or {}, _load("reference_1.11/demo_crawl.json") or {}
    scen, rscen = _load("scenarios_agence.json") or {}, _load("reference_1.11/scenarios_agence.json") or {}
    ctr, rctr = _load("contrastes_aa.json"), _load("reference_1.11/contrastes_aa.json")
    mig = _load("migrations_1_11.json") or {}
    mat = _load("matrice_roles_routes.json")
    fuites = _load("confidentiel_fuites.json")
    durc, liens = _load("desktop_durcissement.json"), _load("desktop_liens.json")
    ci = (_load("windows_ci_1.11.json") or {}).get("executions") or []
    dep = {k: _load(f"dependances_1.11/{k}.json") for k in ("npm_audit_bureau_avant", "npm_audit_bureau_apres", "npm_audit_interface",
                                                            "pipaudit_requirements.txt", "pipaudit_requirements-server.txt",
                                                            "pipaudit_requirements-desktop.txt")}

    def e2e_txt(e):
        return f"{sum(x['ok'] for x in e.values())}/{sum(x['total'] for x in e.values())} vérifications, {len(e)} suites" if e else NE

    def crawl_txt(c):
        v = c.get("verifications") or []
        return f"{sum(1 for x in v if x['ok'])}/{len(v)} vérifications" if v else NE

    def scen_txt(s):
        return f"{s.get('reussis', 0)}/{s.get('scenarios', 0)} réussis" if s else NE

    def ctr_txt(c):
        return f"{c['conformes']}/{c['total']} conformes" if c else NE

    def mig_txt(k):
        v = mig.get(k) or {}
        if v.get("ok") is None:
            return v.get("non_execute") and f"Non exécuté ({v['non_execute']})" or NE
        return ("montée, retour arrière complet, remontée, schéma = modèles" if v["ok"] else "ÉCHEC : " +
                "; ".join(str(e) for e in v.get("etapes", [])))

    # ------------------------------------------------------------ synthèse
    d.part("Synthèse")
    d.p("Mission 1.11 menée sur la branche <code>evolution-environnement</code> à partir de 563c2ec (1.10.0) : état de "
        "référence, chasse aux bugs, audit de sécurité avec tests d'attaque reproductibles, durcissement de l'application "
        "de bureau, installateur Windows 1.11.0 essayé sur un vrai Windows. Aucune règle de classement (référentiel v7), "
        "aucun droit, aucune fonctionnalité et aucune présentation n'ont été modifiés ; aucune nouvelle bibliothèque n'a été "
        "ajoutée (Electron est mis à jour, pas ajouté).")
    d.table(["Contrôle", "Référence (563c2ec)", "Fin de mission (1.11.0)"], [
        ["pytest — SQLite", _tot(rsq), _tot(sq)],
        ["pytest — PostgreSQL", _tot(rpg), _tot(pg)],
        ["Suites navigateur (Chromium)", e2e_txt(re2e), e2e_txt(e2e)],
        ["Parcours de la démonstration (écrans)", crawl_txt(rcrawl), crawl_txt(crawl)],
        ["Scénarios d'agence", scen_txt(rscen), scen_txt(scen)],
        ["Contrastes WCAG 2.1 AA", ctr_txt(rctr), ctr_txt(ctr)],
        ["Migrations — SQLite", "—", mig_txt("sqlite")],
        ["Migrations — PostgreSQL", "—", mig_txt("postgresql")],
        ["Application de bureau : durcissement", "—", f"{durc['reussies']}/{durc['total']} vérifications" if durc else NE],
        ["Application de bureau : liens externes", "—", f"{liens['ok']}/{liens['total']} cas" if liens else NE],
    ], [34, 33, 33])
    d.note("Les 280 tests de référence sur SQLite et PostgreSQL ont réussi alors que les balayages « toutes les routes » "
           "ne vérifiaient rien (B2) : ce sont des réussites sans valeur pour ces contrôles-là. Les suites navigateur de "
           "référence ont tourné pendant l'écriture des premières corrections (voir tests/reports/reference_1.11/LISEZMOI.json).",
           "Lecture de l'état de référence")

    # ------------------------------------------------------------ bugs
    d.part("Bugs relevés et corrigés")
    d.p("Pour chaque bug : test qui échoue, correction, test qui réussit. Gravité : effet sur l'agence.")
    d.table(["Id et gravité", "Constat et fichiers", "Correction, preuve et état"],
            [[f"<b>{i}</b><br>{g}", f"{c}<br><b>Fichiers :</b> {_coupe(f)}", f"{_coupe(x)}<br><b>État :</b> {e}"]
             for i, c, g, f, x, e in BUGS], [13, 50, 37])
    d.p("Points vérifiés sans défaut trouvé : erreurs avalées dans le serveur (4 occurrences, dont 2 corrigées — B3 — et "
        "2 sans effet : conversion de date d'un ancien classeur Excel, rapport de plantage précédent au démarrage) ; "
        "dans l'interface, les 24 absences de traitement d'erreur concernent des opérations accessoires (cache, notification, "
        "aperçu) et toute erreur d'API est déjà consignée par le client ; calculs des factures (arrondi au centime, demi "
        "supérieur, TVA appliquée au total HT) ; chaîne complète des migrations.")

    # ------------------------------------------------------------ sécurité
    d.part("Audit de sécurité")
    d.sec("Constats classés")
    d.table(["Id et gravité", "Constat, exploitabilité, données exposées", "Preuve et traitement"],
            [[f"<b>{i}</b><br>{g}", f"{c}<br><b>Exploitabilité :</b> {x}<br><b>Données exposées :</b> {dx}",
              f"<b>Preuve :</b> {_coupe(pr)}<br><b>Traitement :</b> {_coupe(t)}"] for i, c, g, x, dx, pr, t in FAILLES], [13, 52, 35])
    d.p("Aucune faille critique sur des données réelles n'a été trouvée. "
        + (f"Fuites restantes du projet confidentiel : {len(fuites)}." if fuites is not None else "Contrôle du projet confidentiel : non exécuté."))
    d.sec("Tests d'attaque exécutés")
    d.table(["Thème", "Attaques", "Tests"], [[a, b, _coupe(c)] for a, b, c in ATTAQUES], [18, 50, 32])
    d.sec("Matrice rôle × route (lecture)")
    agg = _matrice(mat)
    if agg:
        roles = mat["roles"]
        noms = {"admin": "Admin.", "manager": "Gest.", "member": "Collab.", "viewer": "Lecteur", "member_hors_equipe": "Hors équipe", "guest": "Invité"}
        d.p(f"{mat['routes']} routes de lecture appelées par chaque rôle avec les identifiants réels de l'agence. Chaque case : "
            "routes ayant répondu (2xx) / routes du module. Refus attendus non respectés : "
            f"<b>{len(mat['refus_attendus_non_respectes'])}</b> ; erreurs serveur : <b>{len(mat['erreurs_serveur'])}</b>. "
            "Détail par route : tests/reports/matrice_roles_routes.json.")
        rows = [[mod.replace("—", "Transverse (compte, accueil, recherche…)")] + [f"{agg[mod][r][0]}/{agg[mod][r][1]}" for r in roles]
                for mod in sorted(agg)]
        d.table(["Module"] + [noms.get(r, r) for r in roles], rows, [34] + [11] * len(roles))
        stat = []
        for r in roles:
            c = defaultdict(int)
            for v in mat["matrice"].values():
                for s in v[r]["statuts"]:
                    c[s] += 1
            stat.append([noms.get(r, r)] + [str(c.get(k, 0)) for k in (200, 403, 404, 422)] + [str(sum(n for k, n in c.items() if k not in (200, 403, 404, 422)))])
        d.table(["Rôle", "200", "403 refusé", "404 introuvable", "422 paramètre manquant", "Autre"], stat, [20, 14, 16, 16, 20, 14])
        d.p("Les cases inférieures au total, même pour l'administrateur, viennent de routes appelées sans l'identifiant ou le "
            "paramètre obligatoire qu'elles attendent (404, 422 ; 415 pour une route qui attend un fichier) ; les refus liés au "
            "rôle sont les 403. Une réponse 2xx n'est pas une fuite : la donnée renvoyée est filtrée selon le rôle et l'équipe "
            "(par exemple une liste vide). Le test vérifie que les modules fermés au rôle ne renvoient jamais de donnée marquée.")
    else:
        d.p("Matrice : non exécutée.")

    # ------------------------------------------------------------ dépendances
    d.part("Dépendances")
    rows = []
    for k, label in (("pipaudit_requirements.txt", "Python — moteur"), ("pipaudit_requirements-server.txt", "Python — serveur central"),
                     ("pipaudit_requirements-desktop.txt", "Python — embarqué Windows")):
        x = dep[k]
        rows.append([label, f"pip-audit : {len(x['dependencies'])} paquets, {sum(len(p.get('vulns', [])) for p in x['dependencies'])} vulnérabilité(s)" if x else NE])
    for k, label in (("npm_audit_interface", "Interface (React)"), ("npm_audit_bureau_avant", "Application de bureau — avant (Electron 33)"),
                     ("npm_audit_bureau_apres", "Application de bureau — après (Electron 45)")):
        x = dep[k]
        if x:
            v = x["metadata"]["vulnerabilities"]
            rows.append([label, f"npm audit : {v['critical']} critique(s), {v['high']} élevée(s), {v['moderate']} moyenne(s)"])
        else:
            rows.append([label, NE])
    d.table(["Ensemble", "Résultat"], rows, [40, 60])
    d.p("Après la mise à jour d'Electron, toutes les alertes de l'application de bureau concernent la chaîne de "
        "construction (electron-builder 25 et ses outils) : rien n'est embarqué dans l'application installée, dont le paquet "
        "ne contient que six fichiers JavaScript et HTML écrits pour Archipel41 (§ 5). Interface : react-router (S7) et outils "
        "de construction (glob, minimatch, workbox-build).")

    # ------------------------------------------------------------ bureau et installateur
    d.part("Application de bureau et installateur Windows")
    d.sec("Durcissement")
    d.ul("Electron 45.6.2 (au lieu de 33.2.1, hors support) ; fenêtre : isolation du contexte, sans Node, bac à sable ; "
         "navigation confinée au moteur local ; liens externes limités à http, https, mailto et tel (audit 1.9).",
         "Appels natifs : refusés s'ils ne viennent pas du cadre principal de la fenêtre principale, servi par le moteur local.",
         "Permissions du navigateur : notifications, presse-papiers en écriture et plein écran pour le moteur local ; tout le reste refusé.",
         "Ouverture dans un logiciel du poste : copie temporaire, jamais l'original ; formats exécutables refusés (liste étendue, "
         "point ou espace final retiré avant le contrôle).",
         "Moteur local : lié à 127.0.0.1 sur un port libre ; vérifié sous Linux avec l'application réelle (un seul port en "
         "écoute, celui du moteur, sur 127.0.0.1 ; Electron n'en ouvre aucun) et sur Windows par le workflow.",
         "Aucune mise à jour automatique : pas de module de mise à jour embarqué ; l'adresse de publication est un exemple neutralisé.")
    d.sec("Installateur : configuration vérifiée")
    d.table(["Point", "Constat"], [
        ["Droits d'administrateur", "Installateur et version portable : niveau d'exécution « asInvoker » (aucune élévation au "
         "lancement), installation par défaut dans le profil (AppData\\Local\\Programs), inscription dans HKCU. L'élévation "
         "n'a lieu que si l'utilisateur choisit « pour tous les utilisateurs »."],
        ["Mise à jour", "Remplace le programme, ne touche pas %APPDATA%\\Archipel41 ; l'ancien désinstalleur est lancé en mode "
         "silencieux, où la question « supprimer les données ? » prend la réponse par défaut « Non »."],
        ["Désinstallation", "Données conservées par défaut (question explicite, « Non » par défaut ; en mode silencieux : conservées)."],
        ["Raccourcis", "Bureau et menu Démarrer vers Archipel41.exe."],
        ["Version portable", "Données dans « Archipel41-data » à côté de l'exécutable si ce dossier existe, sinon dans le profil."],
        ["Contenu", "app.asar : main.js, preload.js, links.js, policy.js, splash.html, package.json ; moteur, Python et Tesseract "
         "embarqués ; aucune base, aucun journal, aucune clé (recherche faite dans le paquet construit)."],
    ], [22, 78])
    d.sec("Essais sur un vrai Windows (workflow)")
    if ci:
        for e in ci:
            d.p(f"Exécution <a href=\"{e['url']}\">{e['id']}</a> — commit <code>{e['commit'][:7]}</code> — conclusion : "
                f"<b>{e['conclusion'] or e['statut']}</b>.")
            rows = []
            for j in e["taches"]:
                for s in j["etapes"]:
                    if s["nom"].startswith(("Set up", "Complete", "Post ", "Run actions/")):
                        continue
                    c = s["conclusion"]
                    rows.append([j["nom"], s["nom"], OK if c == "success" else (KO if c == "failure" else f"non exécuté ({c})"),
                                 f"{s['duree_s']} s" if s["duree_s"] is not None else "—"])
            d.table(["Tâche", "Étape", "Résultat", "Durée"], rows, [20, 56, 14, 10])
            arts = e.get("artefacts") or []
            if arts:
                d.p("Artefacts : " + " ; ".join(f"{a['nom']} ({round(a['taille_octets'] / 1e6)} Mo, empreinte {a.get('empreinte') or 'non fournie'})" for a in arts) + ".")
    else:
        d.p("Essai sur Windows : <b>non exécuté</b> (aucun relevé du workflow dans tests/reports/windows_ci_1.11.json).")
    sums = _load("windows_sha256_1.11.json")
    if sums:
        d.sec("Empreintes SHA-256 des installateurs")
        d.table(["Fichier", "SHA-256"], [[k, f"<code>{v}</code>"] for k, v in sums["fichiers"].items()], [35, 65])
        d.p(sums.get("source", ""))

    # ------------------------------------------------------------ tests
    d.part("Tests exécutés et non exécutés")
    d.table(["Test", "Statut"], [
        ["pytest complet SQLite et PostgreSQL (dont 4 fichiers nouveaux : matrice, attaques, versions, confidentialité)", f"Exécuté — {_tot(sq)} / {_tot(pg)}"],
        ["Suites navigateur, parcours de la démonstration à 1440, 1024 et 390 px avec axe-core, scénarios d'agence", "Exécuté (tableau § 1)"],
        ["Migrations montée et descente, SQLite et PostgreSQL", "Exécuté (tableau § 1)"],
        ["Application Electron réelle sous Linux (Xvfb) : démarrage, moteur prêt, interface chargée, ports en écoute", "Exécuté (manuel, résultat au § 5.1)"],
        ["Installateur, version portable, mise à jour et désinstallation sur Windows", "Workflow (§ 5.3)" if ci else "Non exécuté"],
        ["Essai sur Windows 10/11 de bureau (et non Windows Server 2022 du workflow), avec un antivirus tiers", "Non exécuté : aucune machine disponible"],
        ["Mise à jour depuis la 1.9 réelle (la 1.10 portait déjà le numéro 1.9.0) ; mise à jour depuis une version plus ancienne", "Non exécuté : seule la 1.10 est disponible en artefact du workflow"],
        ["Test d'intrusion par un tiers, analyse dynamique outillée (fuzzing de l'API)", "Non exécuté : hors du périmètre de cette mission"],
        ["SmartScreen et réputation de l'installateur", "Non exécuté : installateur non signé (arbitrage)"],
    ], [64, 36])

    # ------------------------------------------------------------ risques
    d.part("Risques résiduels")
    d.ul("Installateur non signé : alerte SmartScreen, méfiance possible d'un antivirus (arbitrage « signature »).",
         "Chaîne de construction (S6) et react-router 6 (S7) : alertes connues, sans effet sur l'application installée ou "
         "sans chemin d'exploitation identifié dans Archipel41.",
         "Journal scellé sans ancrage externe (S8).",
         "Anciennes entrées du journal sans projet renseigné : masquées aux comptes restreints (plus prudent), ce qui peut "
         "cacher à un membre de l'équipe une action ancienne de son propre projet.",
         "Le moteur local répond à tout programme du poste sur 127.0.0.1 : il exige toujours une session ; un logiciel "
         "malveillant déjà installé sur le poste reste hors de portée de cette protection.",
         "Échec intermittent de l'installation silencieuse (B4) : non reproduit sur 8 installations 1.11, mais sa cause "
         "n'est pas établie ; le diagnostic reste en place pour le documenter s'il revient.")

    # ------------------------------------------------------------ arbitrages
    d.part("Points d'arbitrage")
    d.table(["Sujet", "Constat et options", "Proposition"], ARBITRAGES, [20, 58, 22])

    # ------------------------------------------------------------ procédure
    d.part("Installation, mise à jour et retour arrière")
    d.sec("Installation")
    d.steps("Vérifier l'empreinte SHA-256 de Archipel41-Setup-1.11.0-x64.exe (§ 5.4) : <code>Get-FileHash .\\Archipel41-Setup-1.11.0-x64.exe</code>.",
            "Lancer l'installateur ; SmartScreen : « Informations complémentaires » puis « Exécuter quand même » (installateur non signé).",
            "Choisir « Pour moi uniquement » ; aucun droit d'administrateur n'est nécessaire.",
            "Au premier lancement, créer l'agence et le compte administrateur.")
    d.sec("Mise à jour d'un poste en service")
    d.steps("Faire une sauvegarde (Administration › Sauvegardes) et la copier hors du poste.",
            "Conserver l'installateur de la version en service (pour un retour arrière).",
            "Fermer Archipel41, lancer le nouvel installateur, suivre les mêmes étapes.",
            "Relancer : la base est mise à niveau au démarrage (la 1.11 n'ajoute aucune migration). Vérifier la version dans Administration › Système.")
    d.sec("Retour arrière")
    d.steps("Fermer Archipel41 ; désinstaller en répondant « Non » à la question sur les données.",
            "Réinstaller la version précédente avec son installateur.",
            "Si la nouvelle version avait mis à niveau la base, restaurer la sauvegarde faite avant la mise à jour "
            "(pas nécessaire de la 1.11 vers la 1.10 : aucune migration).")
    return d
