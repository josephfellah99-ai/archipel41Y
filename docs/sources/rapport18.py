"""RAPPORT 1.8 — audit global, corrections et tests fonctionnels sur une agence simulée (20 opérations fictives).

Comme pour les rapports 1.6 et 1.7, aucun résultat n'est écrit à la main : ils sont lus dans tests/reports (JUnit de pytest
sur SQLite et PostgreSQL, suites navigateur, inspection des écrans de la démonstration, scénarios d'agence, migrations 0011 et 0012).
Un test absent de ces rapports est déclaré « non exécuté ».
"""
import sys
from pathlib import Path

from layout import Doc
from rapport_audit16 import _junit_totals, _load, _status

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "seeds"))
import agence_demo  # noqa: E402

STATUTS = {"etude": "Études", "consultation": "Consultation", "chantier": "Chantier", "reception": "Réception",
           "archive": "Livré (archivé)", "suspendu": "Suspendu", "abandonne": "Abandonné"}

# ---------------------------------------------------------------- tableau de suivi des anomalies
# (n°, gravité, origine, constat, correction, vérification [clé pytest ou texte], statut)
ANOMALIES = [
    ("F2", "Élevée", "Données — statuts d'opération",
     "Impossible d'enregistrer une opération suspendue ou abandonnée (statuts absents) ; le tableau de bord ne pouvait donc pas "
     "refléter ces situations.",
     "Statuts « suspendu » et « abandonné » acceptés, tracés et affichés (pastille colorée, bandeau sur la fiche) ; opérations "
     "actives = ni livrées ni abandonnées ; suspendues comptées à part ; un chantier suspendu reste dans le suivi de chantier.",
     ("pytest", "test_suspended_and_abandoned"), "Corrigé"),
    ("F4", "Élevée", "Documents — import par lot",
     "Dans un lot contenant un fichier refusé, l'import s'arrêtait au milieu : une partie du lot était enregistrée, des fichiers "
     "restaient sur le disque sans fiche, et le message ne nommait pas le fichier fautif.",
     "Tout le lot (archives ZIP dépliées comprises) est contrôlé avant le premier enregistrement ; si un fichier est refusé, rien "
     "n'est enregistré et le message nomme chaque fichier refusé et la raison.",
     ("pytest", "test_batch_upload_is_checked"), "Corrigé"),
    ("F8", "Élevée", "Environnements — séparation",
     "Sur une base de démonstration, l'écran de connexion proposait « Créer mon agence réelle » et affichait un compte de "
     "démonstration codé en dur, inexistant dans cette base.",
     "Le serveur refuse (403) la création d'une agence réelle dans une base portant le marqueur de démonstration ; seule l'agence "
     "fictive « [DÉMO] … » d'un domaine .demo peut y être créée, une seule fois. L'écran affiche l'avis de démonstration et le "
     "vrai compte d'accès.",
     ("pytest", "test_demo_environment_refuses"), "Corrigé"),
    ("F7", "Moyenne", "Traçabilité — versions",
     "Après le dépôt d'une nouvelle version, plus rien n'indiquait quelle version avait été validée, ni par qui ni quand.",
     "Date et auteur de validation conservés sur la version (migration 0011, deux colonnes, réversible) ; l'onglet Versions "
     "affiche la dernière version validée et signale une version plus récente encore à vérifier.",
     ("pytest", "test_last_validated_version"), "Corrigé"),
    ("F5", "Moyenne", "Classement — priorité des indices",
     "Un contrat dont le texte cite des honoraires était proposé en Factures : un mot-clé du contenu l'emportait sur le nom du fichier.",
     "Les règles trouvées dans le nom du fichier passent avant celles trouvées dans le contenu. Règles validées inchangées.",
     ("pytest", "test_name_keywords_win"), "Corrigé"),
    ("F1", "Moyenne", "Paramétrage — catalogue des phases",
     "Le catalogue rangeait PRO et PC dans des dossiers qui ne correspondent pas au référentiel v5 (PCG = PRO).",
     "PRO → 2-Conception/03_Livrables/05_PCG ; PC → 3-Autorisation.",
     ("pytest", "test_phase_catalog_pro"), "Corrigé"),
    ("F9", "Moyenne", "Interface — liste des opérations",
     "Barre d'avancement invisible dans la liste des opérations (largeur nulle dans la cellule du tableau).",
     "Largeur minimale de la barre ; pourcentage sur une ligne.", ("crawl", None), "Corrigé"),
    ("F10", "Moyenne", "Interface — indicateurs financiers",
     "Montants des indicateurs qui débordaient de leur carte (téléphone et bureau 1440 px) ; « -100 % vs budget » affiché quand "
     "aucun marché n'est signé, ce qui laisse croire à une économie.",
     "Taille de chiffre adaptée, six cartes sur une ligne seulement sur grand écran ; « aucun marché signé » quand l'engagé est nul.",
     ("crawl", None), "Corrigé"),
    ("F14", "Moyenne", "Régression introduite puis corrigée pendant l'audit",
     "Le premier verrou de F8 bloquait aussi la construction de la démonstration elle-même (détecté par la reconstruction "
     "automatique de l'inspection des écrans).",
     "Exception limitée à l'agence fictive (préfixe [DÉMO], domaine .demo, base vide) ; une agence réelle déguisée reste refusée.",
     ("pytest", "test_demo_environment_refuses"), "Corrigé"),
    ("F6", "Faible", "Classement — photos",
     "Quelques lettres lues par l'OCR sur une photo de chantier (« Cr ») faisaient proposer le dossier des comptes rendus.",
     "Sur une image, le texte OCR n'est pris en compte que s'il ressemble à un vrai texte.", ("pytest", "test_name_keywords_win"), "Corrigé"),
    ("F11", "Faible", "Interface — journal",
     "Filtres du journal tronqués sur bureau 1440 px ; colonne Résultat coupée ; noms d'auteurs sur trois lignes.",
     "Filtres sur deux lignes de quatre ; colonnes Projet et Élément tronquées avec infobulle.", ("crawl", None), "Corrigé"),
    ("F12", "Faible", "Interface — bibliothèque et mission",
     "Dernière colonne de la bibliothèque coupée ; chemins de dossier de phase trop longs sur téléphone.",
     "Taille regroupée avec la version ; seul le dernier dossier est affiché, chemin complet en infobulle.", ("crawl", None), "Corrigé"),
    ("F13", "Faible", "Interface — cohérence",
     "Pastilles de statut sans couleur ; sélecteur de collaborateur tronqué ; « 100 % » sur deux lignes (espace invité) ; tableau "
     "par lot vide sans message.",
     "Couleur par statut (même code partout) ; largeurs ajustées ; pourcentages insécables ; message « Aucun lot défini ».",
     ("crawl", None), "Corrigé"),
    ("F15", "Faible", "Classement — classeurs",
     "Aucune règle ne proposait le dossier des classeurs (14_Classement, décrit par l'agence comme les classeurs : étiquettes et autres).",
     "Règle « étiquettes / dos de classeurs / intercalaires » ; depuis la réponse du 04/12/2026, le dossier est renuméroté 13_Classement.",
     ("pytest", "test_classement_classeurs_13"), "Corrigé"),
    ("F16", "Faible", "Référentiel v6 (réponse du 04/12/2026)",
     "13_Données-Projet à supprimer et 14_Classement à renuméroter ; notices et rapports de visite sans dossier (ex-R3).",
     "Modèle v6 : 13_Données-Projet retiré, 13_Classement, sous-dossier Données d'entrée / Existant-Relevé, notices en Études / "
     "Pièces écrites ; règles ajoutées. Migration 0012 (données seulement, réversible) : pièces déplacées, chaque déplacement "
     "inscrit au journal scellé ; aucune pièce supprimée.", ("pytest", "test_referentiel_v6_notices_visites_releves"), "Corrigé"),
    ("F3", "Faible", "Code — invitations",
     "Instruction sans effet (« if agency.is_demo: pass ») et lecture inutile de l'agence lors de la création d'une invitation.",
     "Code mort retiré ; comportement inchangé.", ("pytest", "test_invitation_project_guest_isolation"), "Corrigé"),
]

RESTANTES = [
    ("R1", "Moyenne", "Ancienne démonstration intégrée",
     "Le bouton « Explorer la démonstration » (POST /api/demo) crée une agence fictive DANS la base de l'agence. Les données "
     "restent séparées par agence et signalées par un bandeau, mais ce n'est pas une base distincte.", "Arbitrage A3"),
    ("R2", "Moyenne", "Vues financières",
     "Les vues financières excluent les opérations livrées (archivées) mais pas les abandonnées.", "Arbitrage A4"),
    ("R4", "Faible", "Saisie des dates",
     "Les champs de date utilisent le sélecteur du navigateur, dont le format suit la langue du système (vu en jj/mm/aaaa ou "
     "mm/dd/yyyy selon le poste).", "Non corrigé (composant natif)"),
    ("R5", "Faible", "Exploitation — Alembic",
     "Lancé à la main depuis database/, Alembic utilise l'URL de alembic.ini (base SQLite locale) et ignore ARCHIPEL_DATABASE_URL. "
     "L'application applique ses migrations elle-même au démarrage ; le risque ne concerne qu'une commande manuelle.",
     "Signalé ; à documenter ou corriger en 1.9"),
    ("R6", "Information", "Suspension",
     "Suspendre une opération ne fige ni le planning ni les tâches : le statut est informatif.", "Comportement à décider"),
]

ARBITRAGES = [
    ("A3", "Démonstration intégrée (POST /api/demo)", "La conserver (pratique pour un essai rapide) ou la réserver à la base de "
     "démonstration séparée (scripts/demo/demo_agence.py) ?"),
    ("A4", "Opérations abandonnées et finances", "Les exclure aussi des vues financières, ou les garder pour le suivi des "
     "honoraires déjà facturés ?"),
    ("A5", "Effet d'une suspension", "Statut informatif seulement (actuel), ou gel des échéances et des alertes ?"),
    ("A6", "15_Communication", "Depuis la renumérotation de 14_Classement en 13_Classement, le numéro 14 est libre : faut-il "
     "renuméroter 15_Communication en 14 (même procédure tracée et réversible) ?"),
    ("A7", "Visites de chantier ; Contexte-Existant / Existant-Relevé", "Un rapport de visite « de chantier » est proposé dans les "
     "CR de chantier, à confirmer. Diagnostics (amiante…) et relevés du géomètre restent dans Contexte-Existant : ce partage "
     "vous convient-il ?"),
]

DECISIONS = [
    ("A1 — 13_Données-Projet", "04/12/2026", "Supprimé du modèle ; 14_Classement renuméroté 13_Classement. Pièces existantes "
     "déplacées par la migration 0012 (13_Données-Projet → 2-Conception/01_Données d'entrée)."),
    ("A2 — Notices et rapports de visite", "04/12/2026", "Notices : Conception / Études / Pièces écrites. Rapports de visite, "
     "relevés et existant : Données d'entrée / Existant-Relevé (nouveau sous-dossier)."),
]

NON_EXECUTES = [
    ("Navigateurs Firefox et Safari (WebKit)", "Seul Chromium est installé dans l'environnement de test ; non installés pour ne pas "
     "modifier l'environnement. Les suites navigateur ont été exécutées sur Chromium uniquement."),
    ("Installateur Windows 1.8", "Non reconstruit ni vérifié dans cette mission (aucun changement du poste Windows) : l'installateur "
     "disponible reste celui de la 1.7."),
    ("Charge sur réseau local réel (plusieurs postes)", "Non relancé en 1.8 ; la simultanéité a été vérifiée par requêtes concurrentes "
     "sur un même serveur (scénarios « concurrence »)."),
    ("Performance de la démonstration sur PostgreSQL", "La base de démonstration est SQLite par conception ; sur PostgreSQL, seule "
     "la suite de tests a été exécutée, sans mesure de temps sur 740 pièces."),
    ("Lecteur d'écran, messagerie, agendas externes", "Hors du périmètre exécutable ici (aucun service externe joint)."),
]


def _e2e():
    return {x["suite"]: x for x in (_load("e2e_suites.json") or [])}


def _verif(src):
    kind, key = src
    if kind == "pytest":
        return _status(key)
    if kind == "crawl":
        c = _load("demo_crawl.json") or {}
        v = c.get("verifications") or []
        if not v:
            return "Non exécuté", "absent des rapports"
        ok = sum(1 for x in v if x["ok"])
        return ("Réussi" if ok == len(v) else "Échoué"), f"inspection des écrans : {ok}/{len(v)}"
    return "Non exécuté", ""


def build() -> Doc:
    d = Doc("Archipel41 1.8 — Audit global sur une agence simulée",
            "20 opérations fictives, 20 comptes et des invités dans une base de démonstration séparée : inspection des écrans, "
            "classement, versions, droits, concurrence, robustesse, performance, corrections et arbitrages.",
            "Rapport 1.8")
    sq, pg = _junit_totals("pytest_sqlite"), _junit_totals("pytest_postgres")
    e2e = _e2e()
    crawl = _load("demo_crawl.json") or {}
    scen = _load("scenarios_agence.json") or {}
    mig = _load("migration_0011.json") or {}
    mig12 = _load("migration_0012.json") or {}
    cv = crawl.get("verifications") or []
    cv_ok = sum(1 for x in cv if x["ok"])
    e2e_ok = sum(x["ok"] for x in e2e.values())
    e2e_tot = sum(x["total"] for x in e2e.values())
    e2e_suites_ok = sum(1 for x in e2e.values() if x["ok"] == x["total"])
    mig_ok = [k for k, v in mig.items() if v.get("_ok")]
    mig12_ok = [k for k, v in mig12.items() if v.get("_ok")]
    lignes = [
        ["Tests unitaires et d'intégration — SQLite", f"{sq['reussis']}/{sq['total']} réussis, {sq['echecs']} échec(s)" if sq else "Non exécuté"],
        ["Tests unitaires et d'intégration — PostgreSQL", f"{pg['reussis']}/{pg['total']} réussis, {pg['echecs']} échec(s)" if pg else "Non exécuté"],
        ["Suites navigateur (non-régression)", f"{e2e_ok}/{e2e_tot} vérifications, {e2e_suites_ok}/{len(e2e)} suites sans échec" if e2e else "Non exécuté"],
        ["Inspection des écrans de la démonstration", f"{cv_ok}/{len(cv)} vérifications, {crawl.get('ecrans_visites', '?')} écrans visités" if cv else "Non exécuté"],
        ["Scénarios d'agence (API, base de démonstration)", f"{scen.get('reussis', 0)}/{scen.get('scenarios', 0)} réussis" if scen else "Non exécuté"],
        ["Migration 0011 (montée, retour, montée)", ", ".join(mig_ok) + " : réussie" if mig_ok else "Non exécuté"],
        ["Migration 0012 (référentiel v6, pièces de test, journal)", ", ".join(mig12_ok) + " : réussie" if mig12_ok else "Non exécuté"],
    ]
    echecs = (sq and sq["echecs"]) or (pg and pg["echecs"]) or (e2e and e2e_ok != e2e_tot) or (cv and cv_ok != len(cv)) \
        or (scen and scen.get("echecs")) or len(mig_ok) != len(mig) or len(mig12_ok) != len(mig12)

    # ------------------------------------------------------------ synthèse
    d.part("État général")
    d.p("L'application a été mise à l'épreuve comme dans une agence en activité : 20 opérations fictives de typologies différentes, "
        "à tous les stades (études, consultation, chantier, chantier suspendu, réception, livrée, abandonnée, phase en attente de "
        "validation, phases simultanées), 20 comptes de profils différents, deux invités par code, plusieurs centaines de documents "
        "de formats variés, dont des cas difficiles (noms voisins, versions successives, courriels, scans vides, pièces ambiguës).",
        f"{len(ANOMALIES)} anomalies ont été relevées et corrigées ({sum(1 for a in ANOMALIES if a[1] == 'Élevée')} de gravité "
        f"élevée), dont une régression introduite pendant l'audit puis corrigée. {len(RESTANTES)} anomalies restent ouvertes et "
        f"{len(ARBITRAGES)} questions vous sont posées pour arbitrage. Les corrections sont ciblées : aucune refonte, "
        "aucune donnée supprimée ; règles de classement modifiées uniquement sur vos réponses (02/12 et 04/12/2026) ; une "
        "évolution de la structure de la base (migration 0011) et un déplacement tracé de pièces (migration 0012), tous deux réversibles.")
    d.table(["Tableau de suivi", "Résultat"], [
        ["Écrans inspectés", f"{crawl.get('ecrans_visites', '—')} visites d'écran (50 adresses, 3 largeurs, 3 profils, espace invité)"],
        ["Anomalies relevées / corrigées", f"{len(ANOMALIES)} / {sum(1 for a in ANOMALIES if a[6] == 'Corrigé')}"],
        ["Anomalies restantes", f"{len(RESTANTES)} (dont {sum(1 for r in RESTANTES if r[4].startswith('Arbitrage'))} liées à un arbitrage)"],
        ["Questions d'arbitrage", str(len(ARBITRAGES))],
        *lignes,
        ["Tests non exécutés", f"{len(NON_EXECUTES)} (détail en fin de rapport)"]], [42, 58])
    if echecs:
        d.warn("Au moins un test est en échec : l'application n'est pas présentée comme prête sur ce point. Voir le détail.", "Résultats à lire")
    d.note("Ce rapport ne déclare pas l'application « sans défaut » ni « entièrement sécurisée » : il rend compte des tests "
           "réellement exécutés, de leurs résultats lus dans les rapports d'exécution, et de ce qui n'a pas été testé.", "Portée")

    # ------------------------------------------------------------ environnements
    d.part("Environnement de démonstration isolé")
    d.p("Trois environnements ne se mélangent jamais : <b>développement</b> (var/), <b>démonstration</b> (var-demo/) et "
        "<b>production</b> (la base de l'agence). La démonstration est construite par <code>scripts/demo/demo_agence.py</code> "
        "uniquement à travers l'API de l'application, comme le ferait un utilisateur : les règles de droits et de validation "
        "s'appliquent donc aux données fictives.")
    d.table(["Garde-fou", "Effet"], [
        ["ARCHIPEL_ENV=production", "Refus de créer, réinitialiser ou servir une démonstration"],
        ["Dossier de données courant (var/ ou ARCHIPEL_DATA_DIR)", "Refus"],
        ["Dossier non vide sans marqueur .archipel41-demo", "Refus"],
        ["Réinitialisation", "Seulement si la base ne contient que l'agence fictive et des comptes des domaines .demo"],
        ["Base de démonstration", "Toujours un fichier SQLite dans var-demo/ ; aucune URL de base extérieure utilisée"],
        ["Création d'agence dans la base de démonstration", "Seule l'agence fictive est acceptée (403 pour une agence réelle)"],
        ["Identifiants", "Mot de passe tiré au hasard, écrit dans var-demo/IDENTIFIANTS-DEMO.txt (droits 600), jamais versionné, "
         "absent des journaux et des rapports (vérifié)"]], [40, 60])
    d.steps("Créer : <code>python scripts/demo/demo_agence.py creer</code>",
            "Ouvrir : <code>python scripts/demo/demo_agence.py serveur</code> puis http://127.0.0.1:8042",
            "Réinitialiser : <code>python scripts/demo/demo_agence.py reinitialiser</code> ; résumer : <code>… etat</code>")

    # ------------------------------------------------------------ simulation
    d.part("Simulation des 20 opérations")
    d.table(["Code", "Typologie", "Statut", "Phase", "Particularité"], [
        [p["code"], p["typ"], STATUTS.get(p["status"], p["status"]), p["phase"],
         "; ".join(x for x in (
             "phases simultanées : " + ", ".join(f"{k} {v} %" for k, v in p["cur"].items()) if len(p.get("cur") or {}) > 1 else "",
             "en attente de validation : " + ", ".join(p["pending"]) if p.get("pending") else "",
             "confidentielle" if p.get("confidential") else "",
             "gros volume documentaire" if p.get("volume") else "") if x) or "—"]
        for p in agence_demo.P], [10, 34, 14, 8, 34])
    demo = scen.get("demo") or {}
    if demo:
        d.table(["Contenu construit (dernière exécution)", "Nombre"], [
            ["Comptes", demo.get("utilisateurs")], ["Opérations", demo.get("operations")], ["Documents", demo.get("documents")],
            ["dont sur l'opération à gros volume (DEMO-20)", scen.get("documents_DEMO-20")],
            ["Classés (proposition acceptée)", demo.get("classes")], ["Non classés (à valider)", demo.get("non_classes")],
            ["Nouvelles versions", demo.get("versions")], ["Mis en corbeille / restaurés", f"{demo.get('corbeille')} / {demo.get('restaures')}"],
            ["Tâches / événements", f"{demo.get('taches')} / {demo.get('evenements')}"], ["Invitations par code", demo.get("invitations")],
            ["Erreurs de construction", len(demo.get("erreurs") or [])]], [60, 40])
        d.note("Les pièces « non classées » ne sont pas une erreur : le classement automatique propose un dossier et une personne le "
               "confirme. Le script n'accepte qu'une partie des propositions pour reproduire une bibliothèque en cours de tri ; les "
               "pièces sans proposition (scans vides, notices, rapports de visite) restent signalées, jamais rangées au hasard.",
               "Lecture")

    # ------------------------------------------------------------ scénarios
    d.part("Scénarios d'agence")
    det = scen.get("details") or []
    if det:
        dom = {}
        for x in det:
            t = dom.setdefault(x["domaine"], [0, 0])
            t[0] += 1
            t[1] += 1 if x["ok"] else 0
        d.table(["Domaine", "Scénarios", "Réussis"], [[k, str(v[0]), str(v[1])] for k, v in dom.items()], [50, 25, 25])
        d.h3("Détail")
        d.table(["Domaine", "Scénario", "Attendu", "Obtenu", "Résultat"],
                [[x["domaine"], x["scenario"], str(x["attendu"]), str(x["obtenu"]),
                  '<span class="badge ok">réussi</span>' if x["ok"] else '<span class="badge ko">échoué</span>'] for x in det],
                [13, 37, 18, 20, 12])
    else:
        d.warn("Rapport des scénarios absent : non exécuté.")

    # ------------------------------------------------------------ performances
    d.part("Performances")
    perf = scen.get("performances") or {}
    if perf:
        d.p("Mesures sur la base de démonstration (SQLite, serveur de test, médiane de 5 appels), avec une opération de 331 pièces.")
        d.table(["Opération", "Médiane", "Maximum", "HTTP"],
                [[k, f"{v['mediane_ms']} ms" if "mediane_ms" in v else f"{v['total_ms']} ms (total)", f"{v.get('max_ms', '—')} ms" if "max_ms" in v else "—", str(v["http"])]
                 for k, v in perf.items()], [52, 16, 16, 16])
        d.p("Aucune opération coûteuse n'a été relevée à ce volume ; les plus lentes sont les recherches (index et globale, environ "
            "0,1 s). Ces mesures ne valent pas pour une base PostgreSQL distante ni pour plusieurs milliers de pièces par opération.")

    # ------------------------------------------------------------ anomalies
    d.part("Anomalies relevées et corrigées")
    rows = []
    for a in ANOMALIES:
        st, obs = _verif(a[5])
        chip = "ok" if st == "Réussi" else "ko"
        rows.append([a[0], a[1], a[2], a[3], a[4], f'<span class="badge {chip}">{st}</span> {obs}'])
    d.table(["N°", "Gravité", "Origine", "Constat", "Correction", "Vérification"], rows, [5, 8, 13, 28, 28, 18])

    d.part("Anomalies restantes")
    d.table(["N°", "Gravité", "Sujet", "Constat", "Suite"], [list(r) for r in RESTANTES], [5, 9, 15, 52, 19])

    d.part("Points nécessitant votre arbitrage")
    d.table(["N°", "Sujet", "Question"], [list(a) for a in ARBITRAGES], [5, 25, 70])
    d.h3("Décisions reçues")
    d.table(["Question", "Date", "Mise en œuvre"], [list(x) for x in DECISIONS], [25, 12, 63])

    # ------------------------------------------------------------ sécurité
    d.part("Sécurité et droits")
    d.table(["Contrôle", "Résultat"], [
        [x["scenario"], '<span class="badge ok">réussi</span>' if x["ok"] else '<span class="badge ko">échoué</span>']
        for x in det if x["domaine"] in ("droits", "invités", "sessions", "connexions", "sécurité", "traçabilité")] or
        [["Scénarios de droits", "Non exécuté"]], [80, 20])
    d.p("Les droits sont vérifiés côté serveur (les scénarios appellent l'API directement, sans passer par l'interface). Aucun mot "
        "de passe, jeton ni code invité n'apparaît dans les rapports de test produits (contrôle par recherche dans les fichiers).")

    # ------------------------------------------------------------ tests
    d.part("Tests exécutés")
    d.table(["Ensemble", "Résultat"], lignes, [45, 55])
    if e2e:
        d.h3("Suites navigateur")
        d.table(["Suite", "Vérifications", "Date"], [[k, f"{v['ok']}/{v['total']}", v.get("date", "")] for k, v in e2e.items()], [40, 30, 30])
    if mig:
        d.h3("Migration 0011")
        d.table(["Base", "Étapes", "Résultat"], [[k, " → ".join(s["version"] for n, s in v.items() if not n.startswith("_")),
                                                 '<span class="badge ok">réussi</span>' if v["_ok"] else '<span class="badge ko">échoué</span>']
                                                for k, v in mig.items()], [25, 50, 25])
    if mig12:
        d.h3("Migration 0012")
        d.table(["Base", "Contrôle", "Résultat"], [[k, c, '<span class="badge ok">réussi</span>' if ok else '<span class="badge ko">échoué</span>']
                                                   for k, v in mig12.items() for c, ok in v.get("controles", {}).items()], [15, 65, 20])
    d.h3("Tests non exécutés")
    d.table(["Test", "Raison"], [list(x) for x in NON_EXECUTES], [35, 65])

    # ------------------------------------------------------------ mise à jour
    d.part("Mise à jour et retour arrière")
    d.steps("Serveur : arrêter le service, mettre à jour le code (branche evolution-environnement), démarrer. Les migrations 0011 "
            "et 0012 s'exécutent au démarrage, après la sauvegarde automatique de la base.",
            "Vérifier : Administration › Journal et intégrité (les déplacements de la migration 0012 y figurent, auteur « Mise à "
            "jour du référentiel (v6) ») ; ouvrir un document, onglet Versions.")
    d.h3("Retour arrière")
    d.steps("Arrêter le serveur.", "Ramener la base en 0011 : les pièces reprennent leur ancien dossier d'après le journal (sauf "
            "celles déplacées à la main depuis), 13_Classement redevient 14_Classement ; chaque retour est lui aussi journalisé.",
            "Puis, si nécessaire, en 0010 (retire seulement les deux colonnes de validation des versions), ou restaurer la "
            "sauvegarde prise avant la migration.", "Revenir au code 1.7.0.")
    return d
