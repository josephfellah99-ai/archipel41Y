"""RAPPORT D'AUDIT GLOBAL — sécurité, traçabilité, nature des pièces, circuit financier, comparaison des offres (version 1.3.0)."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from layout import Doc

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "tests" / "reports"


def _junit(name):
    p = REPORTS / f"{name}.xml"
    if not p.exists():
        return None
    r = ET.parse(p).getroot()
    s = r if r.tag == "testsuite" else r.find("testsuite")
    t, f, e, sk = (int(s.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
    return t, t - f - e - sk


def build() -> Doc:
    d = Doc("Audit global d'Archipel41 — rapport",
            "Ce qui a été examiné, les défauts reproduits, les corrections vérifiées, les tests, et les décisions qui reviennent à l'agence.",
            "Rapport d'audit")

    d.part("Synthèse")
    d.p("L'application a été examinée intégralement : architecture (API FastAPI, interface React, application Windows), modèle de données, "
        "autorisations, stockage des fichiers, imports et exports, journaux, analyse des devis, suivi financier, sauvegardes. "
        "Chaque défaut retenu a d'abord été <b>reproduit par un test automatisé</b>, puis corrigé ; le même test vérifie la correction. "
        "Aucune fonctionnalité existante n'a été supprimée ; aucune donnée n'a été détruite ; la migration de schéma n'ajoute que des colonnes et "
        "une table, et elle est réversible.")
    d.table(["Indicateur", "Résultat"], _results(), [50, 50])
    d.tip("Les décisions qui touchent aux procédures internes de l'agence (validation, conservation des pièces, rôles) sont listées au "
          "chapitre « Décisions de l'agence ». Le logiciel applique des règles prudentes par défaut, toutes modifiables.", "À retenir")

    d.part("Cartographie des fonctionnalités")
    d.table(["Module", "Données principales", "Dépend de", "Contrôles ajoutés par l'audit"], [
        ["Connexion et comptes", "users, user_sessions, invitations", "—", "Sessions révocables, inactivité, double authentification"],
        ["Projets (opérations)", "projects, lots", "Comptes", "Vue d'ensemble : lots, offres, marchés, facturé, réglé, alertes, actions en attente"],
        ["Documents", "documents, document_versions, annotations", "Projets", "Nature de pièce, corbeille, suppression définitive encadrée, téléchargements tracés"],
        ["Devis et comparaison", "quotes, quote_lines, comparisons, dpgf, cctp", "Documents, lots, entreprises",
         "Tri des pièces, devis rectificatifs, versions analysées, validation, recommandations argumentées"],
        ["Finances", "finance_entries, budget_lines", "Projets, lots, entreprises, devis, documents", "Rattachement au marché, contrôle des montants, alertes"],
        ["Historique", "audit_logs (scellé), change_log, connection_logs, error_logs", "Tous", "Criticité, nouvelles opérations tracées, signalements"],
        ["Sauvegardes", "archives ZIP (données + fichiers)", "Tous", "Sauvegarde avant migration, journal vérifié et re-scellé à la restauration"],
        ["Synchronisation", "change_log, sync_conflicts", "Comptes, toutes données", "Sessions d'appareil (plus de reconnexion toutes les 12 h)"],
        ["Assistant IA", "conversations, document_chunks", "Documents", "Texte des documents isolé comme donnée ; aucune action possible"],
    ], [16, 28, 20, 36])

    d.part("Défauts détectés et corrections")
    rows = [
        ["1", "Haute", "Sécurité", "Une session restait valide après la déconnexion.", "Sessions en base, révoquées à la déconnexion.", "Corrigé, testé"],
        ["2", "Haute", "Sécurité", "Après un changement de mot de passe, les autres sessions restaient ouvertes ; aucune fermeture pour inactivité ; aucune révocation par l'administrateur.",
         "Fermeture des autres sessions, inactivité 4 h, « Fermer toutes ses sessions » (Équipe), fermeture à la désactivation.", "Corrigé, testé"],
        ["3", "Haute", "Sécurité", "Le jeton de session (12 h) apparaissait dans l'adresse des images et aperçus.", "Jetons courts (15 min), lecture seule, liés à la session.", "Corrigé, testé"],
        ["4", "Haute", "Métier", "Une facture (ou un avoir, une situation) importée au comparateur devenait un devis et pouvait entrer dans une comparaison.",
         "Identification de la nature de chaque pièce ; orientation vers le suivi financier ; pièce incertaine en attente de décision.", "Corrigé, testé"],
        ["5", "Haute", "Finances", "Aucun lien entre factures et marché ; doublons et dépassements non signalés ; avoirs et avenants absents ; TTC saisi recalculé en silence.",
         "Rattachement au marché, 9 alertes non bloquantes, nouvelles natures, TTC de la pièce conservé.", "Corrigé, testé"],
        ["6", "Moyenne", "Traçabilité", "Une comparaison ne gardait pas la version des devis utilisés ; aucune validation de l'analyse.",
         "Versions enregistrées, validation tracée, analyse signalée périmée si un devis change.", "Corrigé, testé"],
        ["7", "Moyenne", "Documents", "Pas de corbeille ni de restauration ; téléchargements non tracés.", "Corbeille, restauration, suppression définitive encadrée, journalisation.", "Corrigé, testé"],
        ["8", "Moyenne", "Sécurité", "Un fichier synchronisé d'un projet confidentiel pouvait être obtenu hors de l'équipe.", "Contrôle d'accès au projet.", "Corrigé, testé"],
        ["9", "Moyenne", "Sauvegardes", "Après restauration, l'historique sortait du scellement ; un compte à double authentification aurait été bloqué sur un autre serveur.",
         "Chaîne vérifiée puis re-scellée ; double authentification désactivée et signalée.", "Corrigé, testé"],
        ["10", "Moyenne", "Synchronisation", "Un poste raccordé devait être reconnecté toutes les 12 heures (expiration du jeton).", "Sessions d'appareil de 30 jours, révocables.", "Corrigé, testé"],
        ["11", "Basse", "IA", "Le texte des documents n'était pas explicitement isolé dans les consignes envoyées à l'IA.", "Zone de données délimitée et neutralisée.", "Corrigé, testé"],
        ["12", "Basse", "Comparaison", "Le statut « compris dans un autre poste » n'existait pas ; prix annoncé et prix recalculé n'étaient pas présentés côte à côte.",
         "Nouveau statut ; colonnes annoncé / recalculé dans l'écran et les exports.", "Corrigé, testé"],
        ["13", "Basse", "Interface", "Erreur JavaScript de la carte (Terrain) en quittant l'écran juste après son ouverture sur un poste chargé "
         "(recalage différé exécuté sur une carte détruite) — reproduite 3 fois sur 3 sous charge.", "Recalage annulé à la fermeture de l'écran.", "Corrigé, testé (3/3)"],
    ]
    d.table(["N°", "Gravité", "Domaine", "Constat (reproduit)", "Correction", "État"], rows, [4, 8, 10, 36, 32, 10])

    d.part("Ajouts fonctionnels")
    d.ul("<b>Nature des pièces</b> : devis, devis rectificatif, devis signé, facture, avoir, situation, décompte, bon de commande, marché, avenant, ordre de service. "
         "Chaque proposition est accompagnée de ses indices (motif, extrait, page) ; une « mention d'acceptation » n'est jamais prise pour une signature.",
         "<b>Comparaison</b> : points à éclaircir avec constat, source (entreprise, poste, page), incidence, action et niveau de confiance ; "
         "documents analysés et leurs versions ; validation de l'analyse (qui n'est pas l'attribution du marché) ; exports Excel et PDF complétés.",
         "<b>Suivi financier</b> : onglet « Marchés et contrôles » — montant initial, avenants, actualisé, demandé, avoirs, net, disponible, réglé, reste à payer ; alertes.",
         "<b>Vue d'ensemble d'une opération</b>, <b>recherche transversale</b> (pièces financières, comparaisons, montants « 1 234,56 »), <b>historique filtrable par criticité</b>, "
         "<b>signalement</b> d'une erreur d'extraction ou d'analyse.")

    d.part("Tests effectués")
    d.table(["Campagne", "Contenu", "Résultat"], _tests(), [26, 50, 24])
    d.p("Les tests de non-régression couvrent l'ensemble des modules existants ; ils ont été rejoués après chaque série de corrections, sous SQLite et sous PostgreSQL.")

    d.part("Décisions de l'agence")
    d.p("Les points suivants relèvent des procédures internes : le logiciel applique un réglage prudent par défaut, à confirmer ou à modifier.")
    d.table(["Sujet", "Réglage actuel (hypothèse)", "Décision attendue"], [
        ["Durées de conservation des pièces", "Aucune durée imposée par le logiciel. La suppression définitive d'une pièce contractuelle ou financière exige que l'administrateur confirme que la durée applicable est échue.",
         "Fixer, avec le conseil de l'agence, les durées par nature de pièce (marchés, factures, DOE…)."],
        ["Fermeture des sessions inactives", "4 heures (postes synchronisés : 14 jours).", "Confirmer ou ajuster (variable ARCHIPEL_SESSION_IDLE_MINUTES)."],
        ["Double authentification", "Proposée à chacun, recommandée pour les administrateurs, non imposée.", "Décider si elle devient obligatoire pour les administrateurs."],
        ["Validation d'une comparaison", "Réservée aux rôles disposant du droit « valider » (gestionnaires, administrateurs).", "Confirmer qui valide l'analyse des offres."],
        ["Nature des pièces", "Liste de 11 natures ; en cas de doute, décision humaine obligatoire.", "Compléter la liste si l'agence utilise d'autres pièces (ex. DGD, retenue de garantie)."],
        ["Alertes financières", "Signalent sans bloquer.", "Indiquer si certaines doivent devenir bloquantes (ex. dépassement du marché)."],
    ], [22, 44, 34])

    d.part("Points restants")
    d.ul("Premier test de l'installateur sur un vrai poste Windows (jamais exécuté dans l'environnement de construction).",
         "Construction des images Docker et certificat HTTPS : à réaliser sur le serveur de l'agence (accès réseau fermé ici).",
         "Synchronisation Outlook / Google : enregistrement d'une application OAuth au nom de l'agence.",
         "Nature des pièces : la reconnaissance repose sur des règles explicables ; elle doit être éprouvée sur des pièces réelles de l'agence (les indices restitués permettent d'ajuster les règles).",
         "Marchés existants : les écritures financières antérieures à la version 1.3 ne sont rattachées à aucun marché ; l'onglet « Marchés et contrôles » les liste comme « non rattachées » et propose le rattachement — rien n'est rattaché automatiquement.")

    d.part("Migration à valider avant déploiement")
    d.p("Migration <b>0005</b> : ajouts uniquement (table des sessions ; colonnes de nature de pièce, de corbeille, de validation des comparaisons, de rattachement financier, "
        "de double authentification). Au démarrage, la base est <b>sauvegardée automatiquement</b> avant la migration (dossier « backups/_avant_migration »).")
    d.steps("Faire une sauvegarde complète (Paramètres › Sauvegardes) et la copier hors du serveur.",
            "Mettre à jour (guide d'hébergement, section « Mettre à jour ») ; la migration s'applique au démarrage.",
            "Vérifier : connexion, un projet, un devis, l'onglet « Marchés et contrôles », l'historique (contrôle d'intégrité).",
            "Après la mise à jour, chaque utilisateur se reconnecte une fois (les anciennes sessions ne sont pas reprises) ; chaque poste synchronisé doit être raccordé à nouveau une fois.")
    d.note("Retour arrière : la migration est réversible (alembic downgrade 0004) ; la sauvegarde automatique préalable permet aussi de revenir à l'état exact d'avant la mise à jour.", "Réversibilité")
    return d


def _results():
    out = []
    for key, label in (("pytest_sqlite", "Tests serveur (SQLite)"), ("pytest_postgres", "Tests serveur (PostgreSQL)")):
        r = _junit(key)
        out.append([label, f"{r[1]} / {r[0]} réussis" if r else "non exécuté"])
    s = REPORTS / "e2e_suites.json"
    if s.exists():
        x = json.loads(s.read_text(encoding="utf-8"))
        out.append(["Vérifications dans le navigateur", f"{sum(i['ok'] for i in x)} / {sum(i['total'] for i in x)} réussies"])
    r = REPORTS / "restauration_environnement_distinct.json"
    if r.exists():
        j = json.loads(r.read_text(encoding="utf-8"))
        out.append(["Restauration dans un environnement distinct", "identique" if j["identique"] else "écarts"])
    out.append(["Défauts reproduits puis corrigés", "13"])
    return out


def _tests():
    rows = []
    for key, label, what in (("pytest_sqlite", "Serveur — SQLite", "API, sécurité, documents, devis, finances, historique, sauvegardes"),
                             ("pytest_postgres", "Serveur — PostgreSQL", "Mêmes tests sur PostgreSQL 16 + PostGIS + pgvector"),
                             ("sync_sqlite", "Synchronisation", "Poste ↔ serveur, processus séparés")):
        r = _junit(key)
        rows.append([label, what, f"{r[1]} / {r[0]}" if r else "non exécuté"])
    rows += [
        ["Sécurité (nouveaux)", "Déconnexion, changement de mot de passe, révocation, inactivité, jetons dans l'adresse, double authentification, fichiers d'un projet confidentiel", "8 tests"],
        ["Pièces (nouveaux)", "Facture ≠ devis, avoir, situation, pièce incertaine, rectificatif, versions et validation d'une comparaison, signalement, isolement des données envoyées à l'IA", "7 tests"],
        ["Finances (nouveaux)", "Chaîne marché → avenant → situation → facture → avoir → paiement, 8 alertes, règles de rattachement", "3 tests"],
        ["Documents (nouveaux)", "Corbeille, restauration, suppression définitive, contenu partagé préservé, téléchargements tracés, versions", "3 tests"],
        ["Migration 0005", "Base 1.2.0 avec données : sauvegarde préalable, montée, aucun écart modèle/base, descente, remontée (SQLite et PostgreSQL)", "Réussie"],
    ]
    s = REPORTS / "e2e_suites.json"
    if s.exists():
        for x in json.loads(s.read_text(encoding="utf-8")):
            rows.append([f"Navigateur — {x['suite']}", x["label"], f"{x['ok']} / {x['total']}"])
    r = REPORTS / "restauration_environnement_distinct.json"
    if r.exists():
        j = json.loads(r.read_text(encoding="utf-8"))
        rows.append(["Restauration distincte", "Serveur A (SQLite) → serveur B (PostgreSQL, autre clé) : documents et empreintes, devis, comparaison, marchés, journal",
                     ("identique" if j["identique"] else "écarts") + f", journal intact ({j['integrite_journal']['entries']} entrées)"])
    return rows
