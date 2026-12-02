"""RAPPORT D'AUDIT 1.6 — audit technique intégral, tests approfondis, corrections et fiabilisation.

Les statuts des tests ne sont jamais écrits à la main : ils sont lus dans les rapports d'exécution (JUnit XML de pytest,
JSON des suites navigateur, de performance, de restauration et d'ergonomie) déposés dans tests/reports. Un test absent de
ces rapports est déclaré « non exécuté ».
"""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from layout import Doc

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "tests" / "reports"


def _load(name):
    p = REPORTS / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _junit_cases(name):
    """{nom_de_test: 'réussi' | 'échoué' | 'ignoré'} d'un rapport JUnit."""
    p = REPORTS / f"{name}.xml"
    out = {}
    if not p.exists():
        return out
    for tc in ET.parse(p).getroot().iter("testcase"):
        n = tc.get("name")
        st = "réussi"
        for c in tc:
            if c.tag in ("failure", "error"):
                st = "échoué"
            elif c.tag == "skipped":
                st = "ignoré"
        prev = out.get(n)
        out[n] = "échoué" if "échoué" in (st, prev) else st  # tests paramétrés : un seul échec suffit
    return out


def _junit_totals(name):
    p = REPORTS / f"{name}.xml"
    if not p.exists():
        return None
    r = ET.parse(p).getroot()
    s = r if r.tag == "testsuite" else r.find("testsuite")
    t, f, e, sk = (int(s.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
    return {"total": t, "reussis": t - f - e - sk, "echecs": f + e, "ignores": sk, "duree_s": float(s.get("time", 0))}


SQLITE, PG = _junit_cases("pytest_sqlite"), _junit_cases("pytest_postgres")


def _status(prefix):
    """Statut d'un test d'après les deux bases (SQLite du poste, PostgreSQL du serveur)."""
    hits = {k: v for k, v in SQLITE.items() if k.split("[")[0].startswith(prefix)}
    hits_pg = {k: v for k, v in PG.items() if k.split("[")[0].startswith(prefix)}
    if not hits and not hits_pg:
        return "Non exécuté", "absent des rapports d'exécution"
    bad = [k for k, v in {**hits, **{"pg:" + k: v for k, v in hits_pg.items()}}.items() if v == "échoué"]
    where = " + ".join(x for x, h in (("SQLite", hits), ("PostgreSQL", hits_pg)) if h)
    if bad:
        return "Échoué", f"{len(bad)} cas en échec ({where})"
    return "Réussi", f"{len(hits) or len(hits_pg)} cas, {where}"


# (identifiant, module, scénario, résultat attendu, préfixe du test pytest)
CATALOGUE = [
    ("SEC-01", "Sécurité", "Toutes les routes appelées sans être connecté", "401 partout, sauf routes publiques prévues", "test_sec01"),
    ("SEC-02", "Sécurité", "Agence B lit, modifie, supprime les éléments de l'agence A (toutes routes)", "Aucune donnée de A exposée ni modifiée", "test_sec02"),
    ("SEC-03", "Sécurité", "Compte en lecture seule : toutes les routes d'écriture", "403 ; aucune écriture", "test_sec03"),
    ("SEC-04", "Sécurité", "Invité : routes ERP et paramètres", "Refus ; jamais de données sensibles", "test_sec04"),
    ("SEC-05", "Sécurité", "Balises et scripts injectés dans les PDF produits", "Texte échappé, aucune exécution", "test_sec05"),
    ("SEC-06", "Sécurité", "Affectation de masse (rôle, agence, empreinte…)", "Champs protégés ignorés ou refusés", "test_sec06"),
    ("SEC-07", "Sécurité", "Données malformées sur chaque route d'écriture", "422 explicite, jamais 500", "test_sec07"),
    ("SEC-08", "Sécurité", "Références vers une autre agence, une à une", "422 ; contrôle d'intégrité : 0 référence étrangère", "test_sec08"),
    ("SEC-09", "Sécurité", "Synchronisation tirée/poussée par manager, collaborateur, lecteur", "403 ; aucun rôle modifié ; secrets 2FA jamais exportés", "test_sec09_"),
    ("SEC-09b", "Sécurité", "Facture émise, contrat signé et ses lignes modifiés par synchronisation", "Refusé ; transitions prévues seules acceptées", "test_sec09b"),
    ("CAL-01", "Calculs", "HT → TVA → TTC, 10 cas limites (0, 0,005, 2,675…)", "Arrondi comptable au centime", "test_cal01"),
    ("CAL-02", "Calculs", "Avenants signés, brouillon, annulé, négatif", "Seuls les signés comptent ; initial jamais écrasé", "test_cal02"),
    ("CAL-03", "Calculs", "Avoir partiel puis encaissement du net ; avoir au-delà du reste", "Reste dû net, statut « payée », refus du dépassement", "test_cal03"),
    ("CAL-04", "Calculs", "Changement de coût horaire en cours de période", "Coût en vigueur à la date de chaque saisie", "test_cal04"),
    ("CAL-05", "Calculs", "Heures sans coût horaire ; opération sans contrat", "Coût et marge « inconnus », jamais 0", "test_cal05"),
    ("CAL-06", "Calculs", "Saisies « 1 250,50 », « 1.250,50 », « 1250,5 », « 0,01 »", "Lues correctement", "test_cal06_"),
    ("CAL-06b", "Calculs", "Saisies ambiguës « 12,3,4 », « 1.2.3,4,5 », « abc »", "Refusées (422), jamais devinées", "test_cal06b"),
    ("CAL-07", "Calculs", "Charge : prorata, demi-journée d'absence", "Prévu 20 h, absence 0,5 j, capacité 31,5 h", "test_cal07"),
    ("FIC-01", "Fichiers", "PDF natif, PDF scanné, image, DOCX, XLSX, CSV, DXF", "Original identique à l'octet (SHA-256) ; méthode déclarée", "test_fic01"),
    ("FIC-02", "Fichiers", "Nom avec accents, °, tiret long, parenthèses", "Nom conservé ; téléchargement RFC 5987", "test_fic02"),
    ("FIC-03", "Fichiers", "Même contenu déposé deux fois ; autre agence", "Doublon signalé, jamais bloqué ; rien d'une autre agence", "test_fic03"),
    ("FIC-04", "Fichiers", "Fichier vide, exécutable, faux PDF, taille maximale", "Refus explicites (422, 415, 413)", "test_fic04"),
    ("FIC-05", "Fichiers", "Nouvelle version identique", "Signalée (empreinte) ; deux versions conservées", "test_fic05"),
    ("FIC-06", "Fichiers", "KML avec entité externe / « billion laughs »", "422 ; rien n'est lu sur le disque", "test_fic06"),
    ("FIC-07", "Fichiers", "GeoPackage avec guillemet dans un nom de table", "Importé (identifiant échappé)", "test_fic07"),
    ("FIC-08", "Fichiers", "Exports GeoJSON, CSV du journal, PDF de facture ; format inconnu", "Fichiers lisibles ; 422 pour un format inconnu", "test_fic08_"),
    ("FIC-08b", "Fichiers", "Comparatif exporté en XLSX, PDF, CSV, DOCX", "Fichiers valides ; 422 pour « exe »", "test_fic08b"),
    ("FIC-09", "Fichiers", "Import de devis avec extraction automatique", "Original conservé à l'identique", "test_fic09"),
    ("TRA-01", "Traçabilité", "Échec de connexion, mot de passe, rôle, téléchargement, invitation, contrat, avenant, facture, avoir, encaissement, coût, export", "Une entrée datée et attribuée par action", "test_tra01"),
    ("TRA-02", "Traçabilité", "Recherche des secrets dans les quatre journaux", "Ni mot de passe ni jeton", "test_tra02"),
    ("TRA-03", "Traçabilité", "Modifier/supprimer une entrée ; altération directe ; accès collaborateur", "Refusé ; altération détectée par le chaînage", "test_tra03"),
    ("TRA-04", "Traçabilité", "Collaborateur sans droits : journal et export", "Ni coût horaire ni facturation visibles", "test_tra04"),
]


ANOMALIES = [
    # (id, gravité, modules, description, cause, correction, test de vérification)
    ("AN-01", "Critique", "Synchronisation, comptes",
     "Tout compte connecté (collaborateur, lecteur) pouvait tirer l'ensemble des données de l'agence — empreintes de mots de passe comprises — et pousser des modifications arbitraires : un collaborateur s'attribuait le rôle administrateur en une requête ; une facture émise ou un contrat signé pouvait être modifié.",
     "Routes /api/sync/pull et /push protégées par le seul droit « lecture » ; sérialisation complète des lignes (include_internal) sans filtre par opération ni par module ; aucune règle de pièce figée.",
     "Synchronisation réservée aux administrateurs (serveur) ; raccordement d'un poste refusé avec un compte non administrateur ; pièces émises ou signées figées (seules les transitions prévues passent) ; lignes d'un contrat signé non modifiables ni ajoutables.",
     "SEC-09, SEC-09b ; démonstration avant correction : collaborateur → administrateur"),
    ("AN-02", "Critique", "Coordination, toutes les routes d'écriture",
     "Références vers une autre agence acceptées (documents liés et dépendances d'une tâche, lot d'une observation) puis affichées : fuite d'informations entre agences.",
     "Identifiants de listes non vérifiés à l'écriture ; requêtes de lecture sans filtre d'agence.",
     "Contrôle systématique des références (create_obj / update_obj) ; filtres d'agence en lecture ; contrôle d'intégrité /api/system/integrity.",
     "SEC-02, SEC-08"),
    ("AN-03", "Critique", "Journal d'activité, coûts, honoraires",
     "Un collaborateur sans accès « Coûts et rentabilité » lisait le coût horaire individuel d'un collègue (valeurs avant/après) et la facturation de l'agence dans le journal et son export.",
     "Entités ERP absentes de la correspondance entité → module ; le filtre du journal laissait passer les entrées sans module.",
     "Correspondance complétée ; filtrage à la lecture par entité (les entrées scellées ne sont jamais réécrites : le module fait partie de leur empreinte) ; coûts horaires masqués sans accès au module.",
     "TRA-04"),
    ("AN-04", "Critique", "Dépendances",
     "238 signalements pip-audit sur 7 paquets (pypdf, Pillow, PyJWT, Starlette, python-multipart, cryptography, pdfminer) ; npm : 12 vulnérabilités dont 2 critiques et 5 élevées.",
     "Versions figées depuis la 1.0.",
     "Mises à jour (FastAPI 0.165, Starlette 1.10, pypdf 6.21, Pillow 13, PyJWT 2.15, cryptography 50, python-multipart 0.0.34, pdfplumber 0.11.11, defusedxml) ; react-router-dom 6.30.6, Vite 6, postcss 8.5 ; vitest inutilisé retiré. Roues Windows 3.12 vérifiées.",
     "pip-audit : 0 ; npm : 0 critique, 0 élevée ; 5 modérées résiduelles (voir risques)"),
    ("AN-19", "Élevée", "Chaîne de construction (installateur Windows)",
     "Constaté à la vérification de l'installateur 1.6.0 : l'interpréteur Python embarqué contenait encore les ANCIENNES versions des dépendances (FastAPI 0.115.6, Pillow 11.0, pypdf 5.1, PyJWT 2.10…), alors que les sources étaient à jour. Un installateur livré ainsi n'aurait pas contenu les correctifs de sécurité.",
     "Le script de construction réutilisait le dossier Python Windows en cache dès qu'il existait, sans vérifier que les dépendances avaient changé.",
     "Empreinte SHA-256 de requirements-desktop.txt enregistrée avec l'interpréteur ; toute différence force sa reconstruction. Installateur reconstruit.",
     "Contenu de l'installateur inspecté (versions des paquets embarqués) avant livraison"),
    ("AN-05", "Élevée", "Coordination, honoraires, commercial, mission, agenda, système",
     "16 routes répondaient « erreur serveur » (500) à une saisie malformée ; sous PostgreSQL, un texte trop long aurait aussi produit une erreur 500.",
     "Corps de requête libres non validés (types, longueurs, listes).",
     "Module de validation commun (texte, listes, nombres, longueurs déduites des colonnes) ; messages 422 explicites.",
     "SEC-07"),
    ("AN-06", "Élevée", "Facturation d'honoraires",
     "Un avoir partiel n'était pas déduit du reste dû : la facture restait « payée partiellement » indéfiniment, l'alerte d'impayé persistait ; plusieurs avoirs pouvaient dépasser le montant facturé.",
     "Reste dû calculé sur le TTC facturé moins les encaissements, sans les avoirs émis.",
     "Reste dû net = TTC + avoirs émis − encaissements (encaissement, statut, créances, retards) ; avoir limité au reste à créditer.",
     "CAL-03"),
    ("AN-07", "Élevée", "Pilotage économique",
     "Des heures sans coût horaire étaient comptées pour zéro : coût interne sous-estimé et marge surestimée ; les totaux d'agence complétaient les valeurs inconnues par des zéros (serveur et interface).",
     "Valeur par défaut 0 implicite dans les sommes.",
     "Coût interne et marges « inconnus » (null) tant qu'une heure n'est pas valorisée, part valorisée fournie et qualifiée de partielle ; totaux inconnus si une composante l'est, nombre d'opérations incomplètes indiqué.",
     "CAL-05"),
    ("AN-08", "Moyenne", "Coordination",
     "Les compteurs « Mes tâches », « En retard » affichaient la longueur d'une liste tronquée : 100 tâches en retard affichées pour 3 961 réelles sur la base de charge.",
     "Compteur calculé côté interface sur une liste limitée côté serveur.",
     "Totaux exacts fournis par le serveur (« compteurs ») ; listes abrégées à 50 et triées (plus ancien retard d'abord).",
     "Comparaison avant/après sur la base de charge"),
    ("AN-09", "Moyenne", "Calculs, saisie",
     "« 1.250,50 » refusé ; lecture des nombres différente selon les modules ; une probabilité « abc » produisait une erreur serveur.",
     "Remplacements de caractères ad hoc dans chaque module.",
     "Lecteur unique à la française (espaces insécables, point des milliers, virgule décimale) qui refuse l'ambiguïté.",
     "CAL-06, CAL-06b"),
    ("AN-10", "Moyenne", "Exports",
     "Un export demandé dans un format inconnu provoquait une erreur serveur (comparatifs, rapports, coordination).",
     "Exception non traduite.",
     "Exception dédiée traduite en 422 avec la liste des formats.",
     "FIC-08, FIC-08b"),
    ("AN-11", "Moyenne", "Documents",
     "Un fichier identique déposé deux fois n'était pas signalé.",
     "Aucune comparaison d'empreinte au dépôt.",
     "Doublon signalé (empreinte SHA-256, limité aux documents visibles de l'utilisateur), jamais bloqué ni fusionné.",
     "FIC-03"),
    ("AN-12", "Moyenne", "Performance",
     "Synthèse de coordination 4,5 s et 1,6 Mo, tableau de bord 2,2 s, pilotage d'agence 3,0 s sur une agence chargée (200 opérations).",
     "Lecture répétée par ligne, filtrage quadratique, sérialisation complète d'éléments non affichés, listes non bornées.",
     "Mémorisation par requête, regroupement en une passe, colonnes utiles seules, listes bornées avec totaux ; 4 index (migration 0009 réversible).",
     "Mesures avant/après, réponses comparées à l'identique"),
    ("AN-13", "Moyenne", "Interface (accessibilité)",
     "Boutons réduits à une icône et filtres sans nom accessible, barres d'avancement sans nom, tableaux défilants inaccessibles au clavier, contraste insuffisant de certains textes.",
     "Composants sans libellé ; jetons de couleur sauge, alerte et gris au-dessous de 4,5:1 sur fonds clairs.",
     "Libellés accessibles, zones défilantes focalisables, jetons de couleur assombris (teinte conservée).",
     "Suite ergonomie (axe-core WCAG 2.1 AA, 31 routes × 3 largeurs)"),
    ("AN-14", "Moyenne", "Système",
     "Documentation OpenAPI publique ; gestionnaire d'erreurs en échec sur session détachée ; test du service météo en erreur.",
     "Réglages par défaut ; accès d'attributs non protégé.",
     "OpenAPI désactivée par défaut (ARCHIPEL_API_DOCS=1) ; gestionnaire robuste ; test de service corrigé.",
     "SEC-01 ; suite complète"),
    ("AN-15", "Faible", "Documents",
     "Fichier vide accepté ; nouvelle version identique décrite comme « texte identique (mise en page ?) ».",
     "Contrôles absents ou dans le mauvais ordre.",
     "Fichier vide refusé (422) ; version identique signalée par empreinte.",
     "FIC-04, FIC-05"),
    ("AN-16", "Faible", "Import cartographique",
     "Analyse XML non durcie ; noms de tables GeoPackage insérés sans échappement.",
     "ElementTree de la bibliothèque standard ; nom de table lu dans le fichier.",
     "defusedxml ; identifiants échappés.",
     "FIC-06, FIC-07"),
    ("AN-17", "Faible", "Code",
     "18 imports inutilisés ; lien mort vers /api/docs dans Paramètres ; documentation technique obsolète sur ce point.",
     "Résidus d'évolutions.",
     "Supprimés / corrigés.",
     "ruff : 0 erreur F ; compilation de l'interface"),
    ("AN-18", "Faible", "Outillage de test (suites navigateur)",
     "Constaté pendant la campagne de non-régression : 9 suites navigateur échouaient dès le démarrage après 18 h (heure de Paris).",
     "Les suites attendaient le texte « Bonjour … » alors que l'accueil affiche, comme prévu, « Bonsoir … » après 18 h : défaut des tests, pas de l'application.",
     "Les suites acceptent l'une ou l'autre salutation ; campagne relancée en entier. Lors de la relance, une vérification "
     "(« session en cours ») comptait la liste des sessions avant son chargement, sous charge : elle attend désormais la liste.",
     "Suites navigateur (relance complète)"),
]

RISQUES = [
    "React Router 6 : deux avis de gravité modérée corrigés seulement en version 7 (changement majeur non engagé dans cet audit). Le premier concerne le rendu serveur, non utilisé ; le second (redirection ouverte via un lien contrôlé par l'utilisateur) est neutralisé : les liens suivis viennent du serveur et les notifications n'acceptent qu'un chemin interne.",
    "glob et minimatch (modérés) : outils de compilation de l'interface uniquement, absents de l'application livrée.",
    "Poste de bureau (SQLite) : une suppression directe d'entrées du journal dans le fichier de base n'est pas bloquée ; elle est détectée par le chaînage, sauf s'il s'agit de la toute dernière entrée. Sur le serveur (PostgreSQL), modification et suppression sont refusées par la base.",
    "Pilotage économique d'agence : 2,7 s pour 200 opérations et 60 000 temps saisis (SQLite) ; un pré-calcul des temps valorisés est recommandé au-delà.",
    "Charge concurrente (16 utilisateurs, base de charge, SQLite) : latence médiane 849 → 1 042 ms et débit 14,0 → 12,0 requêtes/s "
    "entre les mesures avant et après, sans erreur serveur. L'écart n'est pas expliqué avec certitude : mesurées isolément, les routes du "
    "mélange varient de −10 % à +17 % (honoraires d'une opération : +17 %, recherche des avoirs ajoutée pour l'exactitude du reste dû). "
    "Une mesure répétée sur PostgreSQL et sur le matériel de l'agence est recommandée.",
    "Factures émises hors ligne sur plusieurs postes synchronisés : la continuité de la série de numérotation entre postes n'a pas été testée dans cet audit.",
    "Accessibilité : contrôles automatiques (axe-core) en thème clair ; le thème sombre et les lecteurs d'écran n'ont pas été testés manuellement.",
    "Aucun serveur de messagerie : les documents sont produits et tracés, leur envoi reste à la charge de l'agence.",
    "Aucun audit ne garantit l'absence totale de défaut ou de vulnérabilité : ce rapport décrit ce qui a été testé, avec quel résultat.",
]

NON_EXECUTES = [
    ("Installateur Windows en conditions réelles", "Aucun poste Windows dans l'environnement d'audit : l'installateur est construit et son contenu vérifié, pas exécuté."),
    ("Charge sur PostgreSQL", "Mesures de performance réalisées sur SQLite (poste) ; la suite fonctionnelle complète, elle, est exécutée sur PostgreSQL."),
    ("Appareils mobiles physiques, lecteurs d'écran", "Émulation de largeur et contrôles automatiques uniquement."),
    ("Services externes réels (Microsoft, Google, IA, cadastre)", "Réseau restreint : simulés ou testés hors ligne ; aucune clé réelle utilisée."),
]


def _perf_rows():
    av, ap = _load("perf_avant.json"), _load("perf_apres.json")
    if not av or not ap:
        return []
    rows = []
    for k, v in av.items():
        if k.startswith("_") or k not in ap:
            continue
        a, b = v["p50_ms"], ap[k]["p50_ms"]
        # seuil symétrique de ±10 % : en deçà, variation non significative sur 10 mesures
        gain = f"−{(1 - b / a) * 100:.0f} %" if b <= a * 0.9 else (f"+{(b / a - 1) * 100:.0f} %" if b >= a * 1.1 else "≈")
        rows.append([k, f"{a:,.0f}".replace(",", " "), f"{b:,.0f}".replace(",", " "), gain, f"{v['bytes'] / 1024:,.0f} → {ap[k]['bytes'] / 1024:,.0f} Ko".replace(",", " ")])
    return rows


def build() -> Doc:
    d = Doc("Archipel41 1.6 — Rapport d'audit technique et de fiabilisation",
            "État initial, systèmes audités, tests réalisés, anomalies, corrections, mesures avant/après, risques résiduels.", "Rapport d'audit 1.6")

    d.part("Synthèse")
    st = {"sqlite": _junit_totals("pytest_sqlite"), "pg": _junit_totals("pytest_postgres"), "sync_s": _junit_totals("sync_sqlite"), "sync_p": _junit_totals("sync_postgres")}
    e2e = _load("e2e_suites.json") or []
    ok_e2e, tot_e2e = sum(x["ok"] for x in e2e), sum(x["total"] for x in e2e)
    crit = [a for a in ANOMALIES if a[1] == "Critique"]
    d.p(f"L'audit a porté sur l'ensemble de l'application 1.5 (serveur, base de données, interface, application de bureau). "
        f"{len(ANOMALIES)} anomalies ont été constatées et reproduites, dont {len(crit)} critiques ; toutes ont reçu une correction et un test "
        f"de vérification. Les résultats ci-dessous sont lus dans les rapports d'exécution, jamais saisis à la main.")
    rows = []
    for label, key in (("Tests serveur – SQLite (poste)", "sqlite"), ("Tests serveur – PostgreSQL (serveur)", "pg"),
                       ("Synchronisation – SQLite", "sync_s"), ("Synchronisation – PostgreSQL", "sync_p")):
        v = st[key]
        rows.append([label, f"{v['reussis']}/{v['total']} réussis, {v['echecs']} échec(s), {v['ignores']} ignoré(s)" if v else "non exécuté"])
    rows.append(["Suites navigateur (Playwright)", f"{ok_e2e}/{tot_e2e} vérifications réussies ({len(e2e)} suites)" if e2e else "non exécuté"])
    d.table(["Ensemble", "Résultat"], rows, [45, 55])
    d.warn("Les deux défauts les plus graves — l'élévation de privilège par la synchronisation et la lecture des coûts horaires individuels "
           "dans le journal — existaient dans les versions livrées jusqu'à la 1.5. Mettez à jour le serveur sans attendre ; aucun indice "
           "d'exploitation ne peut être recherché dans l'application elle-même au-delà du journal d'activité.", "Priorité")

    d.part("État initial et méthode")
    d.p("Point de départ : version 1.5.0 (ERP d'agence), 200 tests serveur, 9 suites navigateur. Méthode : inventaire, analyse statique "
        "(ruff, bandit, vulture, pip-audit, npm audit), puis tests écrits pour reproduire chaque défaut AVANT sa correction, correction, "
        "nouvelle exécution, et campagne complète de non-régression. Environnement isolé : bases et dossiers de données temporaires, "
        "données de test fictives (agences « Agence … », domaines de test), aucune donnée réelle, aucune clé réelle.")
    d.table(["Système audité", "Contrôles"], [
        ["Architecture et code", "Analyse statique, code mort, imports, gestion d'erreurs, état et asynchronisme"],
        ["Base de données", "Intégrité référentielle (contrôle par agence), index (plans d'exécution mesurés), migrations réversibles, transactions, sauvegarde et restauration réelle"],
        ["API", "Toutes les routes : non connecté, autre agence, lecture seule, invité, données malformées, affectation de masse"],
        ["Calculs", "TVA, arrondis, avenants, avoirs, encaissements, coûts datés, données manquantes, saisies françaises, charge"],
        ["Fichiers", "Formats, original conservé, doublons, noms, tailles, versions, XML hostile, exports"],
        ["Traçabilité", "Actions sensibles, secrets, protection et chaînage des journaux, cloisonnement"],
        ["Performance", "Base de charge fictive, serveur réel, p50/p95, 16 utilisateurs simultanés"],
        ["Interface", "31 routes × 3 largeurs, erreurs JavaScript, débordements, noms accessibles, axe-core WCAG 2.1 AA, clavier"],
    ], [28, 72])

    d.part("Anomalies constatées et corrections")
    d.table(["N°", "Gravité", "Module", "Constat"], [[a[0], a[1], a[2], a[3]] for a in ANOMALIES], [7, 10, 18, 65])
    for a in ANOMALIES:
        d.h3(f"{a[0]} — {a[1]} — {a[2]}")
        d.table(["", ""], [["Constat", a[3]], ["Cause", a[4]], ["Correction", a[5]], ["Vérification", a[6]]], [16, 84])

    d.part("Catalogue des tests")
    d.p("Statut lu dans les rapports JUnit des deux bases. « Non exécuté » signifie que le test ne figure dans aucun rapport.")
    d.table(["Id", "Module", "Scénario", "Résultat attendu", "Statut", "Observations"],
            [[i, m, sc, att, *_status(pre)] for i, m, sc, att, pre in CATALOGUE], [7, 10, 33, 25, 9, 16])
    if e2e:
        d.h3("Suites navigateur")
        d.table(["Suite", "Contenu", "Résultat", "Date"], [[x["suite"], x["label"], f"{x['ok']}/{x['total']}", x["date"]] for x in e2e], [16, 50, 14, 20])

    d.part("Mesures avant / après")
    pr = _perf_rows()
    ctx = (_load("perf_contexte.json") or {})
    if ctx:
        d.p("Base de charge fictive : " + ", ".join(f"{v:,} {k}".replace(",", " ") for k, v in ctx.items()) + ". Serveur réel (uvicorn), 10 mesures après 2 appels de chauffe ; médiane (p50).")
    if pr:
        d.table(["Route", "Avant p50 (ms)", "Après p50 (ms)", "Écart", "Taille de la réponse"], pr, [34, 14, 14, 12, 26])
    av, ap = _load("perf_avant.json") or {}, _load("perf_apres.json") or {}
    if "_concurrence" in av and "_concurrence" in ap:
        a, b = av["_concurrence"], ap["_concurrence"]
        d.table(["16 utilisateurs simultanés, 160 requêtes", "Avant", "Après"], [
            ["Erreurs serveur (5xx)", str(a["erreurs"]), str(b["erreurs"])], ["Débit (requêtes/s)", str(a["debit_req_s"]), str(b["debit_req_s"])],
            ["Latence p50 / p95 (ms)", f"{a['p50_ms']:.0f} / {a['p95_ms']:.0f}", f"{b['p50_ms']:.0f} / {b['p95_ms']:.0f}"],
            ["Réponses non 200", f"{a['non_200']} (403 attendus : collaborateur sans accès aux honoraires)", f"{b['non_200']} (idem)"]], [40, 30, 30])
    idx = _load("perf_index.json")
    if idx:
        d.table(["Requête", "Sans index", "Avec index (0009)"], [[k, f"{v['sans index (0008)']['ms']} ms — {v['sans index (0008)']['plan']}", f"{v['avec index (0009)']['ms']} ms — {v['avec index (0009)']['plan']}"] for k, v in idx.items()], [26, 37, 37])
    eq = _load("perf_equivalence.json")
    if eq:
        d.note(eq, "Résultats inchangés")
    mig = _load("migration_0009.json")
    if mig:
        d.table(["Étape (base de charge)", "Version", "Index", "Déclencheur du journal", "Entrées du journal", "Documents"], [[k, *v] for k, v in mig.items()], [20, 10, 28, 16, 13, 13])
    res = _load("restauration_environnement_distinct.json")
    if res:
        d.h3("Restauration réelle dans un environnement distinct")
        d.p(f"Serveur A (SQLite) → sauvegarde → serveur B (PostgreSQL, autre dossier, autre clé secrète) → restauration → comparaison point par point : "
            f"{'identique' if res.get('identique') else 'ÉCARTS : ' + json.dumps(res.get('ecarts'), ensure_ascii=False)[:300]} "
            f"({sum(v if isinstance(v, int) else 0 for v in res.get('elements_compares', {}).values())} éléments comparés, dont factures et avoir). "
            f"Chaînage du journal restauré : {'intact' if (res.get('integrite_journal') or {}).get('intact', True) else 'rompu'}.")
    ergo = _load("ergonomie_resume.json")
    if ergo:
        d.h3("Ergonomie et accessibilité")
        d.table(["Contrôle", "Avant correction", "Après correction"], ergo, [40, 30, 30])

    d.part("Risques résiduels")
    d.ul(*RISQUES)
    d.h3("Tests non exécutés")
    d.table(["Test", "Raison"], [list(x) for x in NON_EXECUTES], [35, 65])

    d.part("Recommandations")
    d.ul("Mettre à jour tout serveur en 1.5 ou antérieure, puis vérifier le journal d'activité (actions « update » sur des comptes par la synchronisation).",
         "Raccorder les postes de bureau avec un compte administrateur dédié du serveur.",
         "Planifier la migration vers React Router 7 dans une version distincte, avec sa propre campagne de tests.",
         "Renseigner les coûts horaires de chaque collaborateur : sans eux, coûts et marges restent « inconnus » (comportement voulu).",
         "Lancer le contrôle d'intégrité (Paramètres › Journal) après toute intervention sur la base.",
         "Exécuter la suite de non-régression (pytest SQLite et PostgreSQL, suites navigateur, ergonomie) avant chaque mise en production.")
    return d
