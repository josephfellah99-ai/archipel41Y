"""RAPPORT ERP 1.5 — fonctionnalités ajoutées et modifiées, matrice de correspondance réalisée, architecture, tests."""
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


MATRIX = [
    # (besoin, existant réutilisé, réalisé, module, état)
    ("Fiche centrale de l'opération", "Fiche projet à onglets (1.3–1.4)", "Onglets Mission et phases, Intervenants, Honoraires, Temps, Économie", "Opérations", "Réalisé"),
    ("Maîtrise d'ouvrage, mandataire, cotraitants, BET, contrôle, SPS", "Clients et entreprises (annuaire)", "Intervenants de l'opération reliés à l'annuaire ; catégorie des organisations ; mandataire unique ; parts d'honoraires", "Opérations", "Réalisé"),
    ("Affectation des collaborateurs", "Équipe du projet (droits)", "Affectation et heures prévues par phase ; l'équipe reste la source unique des affectations", "Opérations", "Réalisé"),
    ("Phases ESQ, DIAG, APS, APD, PRO, ACT, VISA, DET, AOR configurables", "Liste de 10 phases fixes dans le projet", "Catalogue de l'agence dans l'ordre de l'arborescence ARCHIPEL 41 (+ PC, DCE, EXE, OPC, DOE), modifiable ; phases par opération : responsable, collaborateurs, dates, livrables reliés aux documents, temps et budget prévus, avancement, validation tracée", "Phases", "Réalisé"),
    ("Contrats et conventions, missions complémentaires", "Nature « marché / avenant » des pièces de travaux", "Contrat d'honoraires (forfait, pourcentage, régie, mixte), ventilation phase × intervenant, missions de base et complémentaires", "Honoraires", "Réalisé"),
    ("Avenants, prestations supplémentaires, révisions", "Principe des marchés de travaux (initial conservé)", "Avenants signés en variations ; montant initial figé ; actuel calculé", "Honoraires", "Réalisé"),
    ("Prévisions de facturation, facturé, encaissé, reste à facturer, créances", "Côté travaux uniquement", "Échéancier, factures et avoirs numérotés (PDF conservé), encaissements, synthèse", "Facturation", "Réalisé"),
    ("Temps par collaborateur, opération, phase, tâche ; validation", "—", "Saisie manuelle, feuille hebdomadaire, depuis une tâche ; soumission, validation ou refus motivé par le responsable de phase", "Temps", "Réalisé"),
    ("Prévu / consommé, dépassement, coût interne", "—", "Par phase et par personne ; coûts horaires datés et confidentiels", "Temps / Économie", "Réalisé"),
    ("Charge par collaborateur et période, congés et absences", "Nombre de tâches ouvertes", "Capacité hebdomadaire, absences validées, heures prévues au prorata, surcharge signalée", "Collaborateurs", "Réalisé"),
    ("Vision financière consolidée, marge, rentabilité", "Finances travaux, pilotage de coordination", "Tableau économique par opération et pour l'agence ; marge prévisionnelle et sur facturé", "Pilotage", "Réalisé"),
    ("Alertes : temps, déficit, facturation, impayés, honoraires insuffisants, échéances, surcharge", "Alertes des marchés de travaux, notifications", "Sept règles, sources citées, notification quotidienne regroupée", "Pilotage", "Réalisé"),
    ("Prospects, opportunités, propositions, gagné / perdu, transformation", "Annuaire clients", "Statut prospect, opportunités par étape, propositions versionnées, transformation unique en opération + contrat brouillon", "Commercial", "Réalisé"),
    ("Collaborateurs, fonctions, compétences, responsabilités distinctes des permissions", "Rôle = permission, fonction libre", "Niveau de responsabilité, compétences, capacité ; sans effet sur les droits", "Collaborateurs", "Réalisé"),
    ("Données financières sensibles réservées", "Droits par module côté serveur", "Modules Commercial, Honoraires, Temps, Coûts et rentabilité ; économie agrégée visible de l'équipe de l'opération", "Sécurité", "Réalisé"),
    ("IA : analyse des contrats, échéances, incohérences, synthèses", "Nature des pièces, assistant sourcé", "Lecture d'un contrat d'honoraires (proposition sourcée), synthèse économique proposée ; rien n'est validé ni engagé par l'IA", "IA", "Partiel"),
    ("Interface par espaces", "Navigation en 12 entrées", "Tableau de bord, Opérations, Production, Collaborateurs, Commercial, Finances, Documents, Pilotage et analyse (adresses inchangées)", "Interface", "Réalisé"),
]


def build() -> Doc:
    d = Doc("Archipel41 1.5 — ERP d'agence : rapport", "Fonctionnalités ajoutées et modifiées, architecture, migration, tests et limites.", "Rapport ERP")

    d.part("Synthèse")
    d.p("La version 1.5 étend l'application existante à la gestion économique d'une agence d'architecture, sans reconstruire de module : "
        "l'opération reste la fiche projet, l'annuaire reste la référence des organisations, les documents restent la bibliothèque existante. "
        "Les nouveaux registres (phases, intervenants, honoraires, factures d'honoraires, temps, coûts, commercial) se rattachent tous à l'opération.")
    d.table(["Indicateur", "Résultat"], _results(), [50, 50])
    d.tip("Une opération est créée une seule fois. Quatre heures saisies sur la phase PRO alimentent aussitôt le réel de la phase, la charge "
          "du collaborateur et le tableau économique ; un avenant actualise le montant contractuel sans modifier l'initial ; une facture "
          "d'honoraires émise est numérotée, conservée en PDF dans les documents de l'opération et ne se modifie plus.", "En une phrase")

    d.part("Matrice de correspondance réalisée")
    d.table(["Besoin", "Existant réutilisé", "Réalisé", "Module", "État"], [list(r) for r in MATRIX], [22, 18, 38, 11, 11])
    d.p("« Partiel » : l'extraction des contrats repose sur des règles de lecture (phases et montants sur une même ligne) ; elle propose, cite "
        "ses sources et signale ce qu'elle n'a pas trouvé, mais ne remplace pas la lecture du contrat.")

    d.part("Ce qui a été modifié dans l'existant")
    d.table(["Élément", "Modification", "Compatibilité"], [
        ["Phases d'un projet", "Liste JSON → table mission_phases (reprise automatique, identifiants déterministes)", "La liste historique reste tenue à jour ; retour arrière sans perte"],
        ["Nouvelle opération", "Phases issues du catalogue de l'agence (DIAG en premier)", "Les opérations existantes gardent leurs phases"],
        ["Annuaire", "Catégorie des entreprises ; statut client / prospect", "Valeurs par défaut « entreprise » et « client »"],
        ["Utilisateurs", "Niveau de responsabilité, compétences, capacité", "Droits inchangés"],
        ["Tâches", "Phase de mission (tâches de coordination et de planning) ; saisie de temps depuis une tâche", "Champ facultatif"],
        ["Navigation", "Regroupement en 8 espaces", "Toutes les adresses existantes conservées"],
        ["Finances travaux", "Aucune modification", "Les écritures « honoraires » antérieures sont conservées et signalées, jamais converties"],
    ], [20, 48, 32])

    d.part("Architecture et données")
    d.p("Tables ajoutées (toutes synchronisées entre postes et serveur, sauvegardées, historisées) : project_parties, mission_phases, fee_contracts, "
        "fee_contract_lines, fee_amendments, fee_billing_items, fee_invoices (numéro unique par agence), fee_payments, cost_rates, external_costs, "
        "time_entries, absences, opportunities, fee_proposals. Migrations 0007 et 0008 : ajouts uniquement, sauvegarde automatique préalable, réversibles.")
    d.table(["Règle", "Mise en œuvre"], [
        ["Montant initial jamais écrasé", "Contrat figé à la signature (409 sinon) ; actuel = initial + avenants signés, calculé"],
        ["Facture immuable", "Numéro attribué à l'émission (série PREFIX-AAAA-NNNN, chronologique, contrainte d'unicité) ; mentions et PDF figés ; correction par avoir"],
        ["Numérotation sûre", "Émission refusée sur un poste synchronisé : elle se fait sur le serveur de l'agence"],
        ["Pas d'auto-validation", "Temps : jamais par leur auteur ; absences : jamais sur sa propre demande ; tâches : règle 1.4 conservée"],
        ["Confidentialité des coûts", "Coûts horaires : module « Coûts et rentabilité » (fermé par défaut) ; économie d'une opération : équipe et personnes habilitées, coûts agrégés"],
        ["IA", "Propositions sourcées uniquement : aucune signature, émission, validation ou modification de contrat"],
    ], [28, 72])

    d.part("Rapport de tests")
    d.table(["Ensemble", "Contenu", "Résultat"], _tests(), [22, 56, 22])

    d.part("Limites et points à décider")
    d.ul("Aucun envoi de courriel : propositions et factures sont produites et tracées, l'agence les transmet elle-même.",
         "La facture produite comporte les mentions renseignées dans Paramètres › Agence et › Facturation : à compléter (SIRET, forme juridique, TVA "
         "intracommunautaire, IBAN, inscription à l'Ordre) avant la première émission réelle. Le logiciel n'est pas un logiciel de comptabilité.",
         "Les coûts horaires sont saisis par l'agence ; sans eux, le coût interne n'est pas calculé (signalé).",
         "Tâches de planning et tâches de coordination restent deux registres (temps saisissable sur l'un ou l'autre) : une convergence pourra être décidée plus tard.",
         "Installateur Windows construit et contrôlé, non exécuté sur un poste Windows réel pendant le développement.")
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
        out.append(["Restauration dans un environnement distinct", "identique" if json.loads(r.read_text(encoding="utf-8"))["identique"] else "écarts"])
    out.append(["Besoins de la matrice réalisés", f"{sum(1 for m in MATRIX if m[4] == 'Réalisé')} / {len(MATRIX)} (1 partiel)"])
    return out


def _tests():
    rows = []
    for key, label, what in (("pytest_sqlite", "Serveur — SQLite", "Toutes les API, dont 18 tests ERP (socle, honoraires, temps, pilotage, commercial)"),
                             ("pytest_postgres", "Serveur — PostgreSQL", "Mêmes tests sur PostgreSQL 16 + PostGIS + pgvector"),
                             ("sync_sqlite", "Synchronisation", "Poste ↔ serveur, processus séparés")):
        r = _junit(key)
        rows.append([label, what, f"{r[1]} / {r[0]}" if r else "non exécuté"])
    rows += [
        ["Calculs", "Initial / avenants / actuel ; facturé, encaissé, reste à facturer, créances ; coût interne (heures × coût en vigueur à la date) ; marge ; charge au prorata", "Vérifiés par les tests serveur"],
        ["Droits d'accès", "Modules fermés par défaut, coûts horaires invisibles des collaborateurs, signature et émission réservées, auto-validation refusée", "Vérifiés (serveur et navigateur)"],
        ["Migrations 0007 et 0008", "Base 1.3 / 1.4 avec données : sauvegarde, montée, aucun écart modèle/base, données conservées, descente, remontée — SQLite et PostgreSQL", "Réussies"],
    ]
    s = REPORTS / "e2e_suites.json"
    if s.exists():
        for x in json.loads(s.read_text(encoding="utf-8")):
            rows.append([f"Navigateur — {x['suite']}", x["label"], f"{x['ok']} / {x['total']}"])
    r = REPORTS / "restauration_environnement_distinct.json"
    if r.exists():
        j = json.loads(r.read_text(encoding="utf-8"))
        rows.append(["Restauration distincte", "Serveur A (SQLite) → serveur B (PostgreSQL) : documents, devis, finances, coordination, phases, intervenants, honoraires, factures, temps, opportunités",
                     ("identique" if j["identique"] else "écarts") + f", journal intact ({j['integrite_journal']['entries']} entrées)"])
    return rows
