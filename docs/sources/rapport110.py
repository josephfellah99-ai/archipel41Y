"""RAPPORT 1.10 — classement en lot, courriels, refonte de l'usage quotidien (étapes 1 à 5 du rapport préalable).

Comme pour les rapports 1.6 à 1.9, aucun résultat de test ni aucune mesure n'est écrit à la main : ils sont lus dans
tests/reports (JUnit de pytest sur SQLite et PostgreSQL, suites navigateur, inspection des écrans de la démonstration,
scénarios d'agence, migrations, inventaires et parcours mesurés, contrastes). Un test absent de ces rapports est déclaré
« non exécuté ». Les tableaux « visible / Plus / justification » décrivent des choix d'interface, pas des mesures.
"""
from layout import Doc
from rapport_audit16 import _junit_totals, _load

OK, KO = '<span class="badge ok">réussi</span>', '<span class="badge ko">échoué</span>'


def _ok(b):
    return OK if b else KO


def _suite(e2e, name):
    s = e2e.get(name)
    return f"{s['ok']}/{s['total']} vérifications" if s else "Non exécuté"


def _verifs(name):
    """(réussies, total) d'un rapport navigateur : format {total, ok} ou {verifications: [{ok}]}."""
    d = _load(name)
    if not d:
        return None
    if "total" in d:
        return d["ok"], d["total"]
    v = d.get("verifications") or d.get("results") or []
    return sum(1 for x in v if x.get("ok")), len(v)


def _txt(r):
    return f"{r[0]}/{r[1]} vérifications" if r else "Non exécuté"


def _ecran(parcours, pid, idx=-1):
    if not parcours:
        return None
    for p in parcours.get("parcours", []):
        if p["id"] == pid:
            return p["ecrans"][idx]
    return None


# ---------------------------------------------------------------- lot 3 : choix par écran (visible / « Plus » / justification)
LOT3 = {
    "fiche_document": ("Fiche d'un document", [
        ["Nouvelle version (action principale), Télécharger, Transmettre ; Annoter dans l'aperçu",
         "Créer une tâche", "Action de pilotage ponctuelle, déjà présente dans Pilotage : elle reste à 2 clics depuis la fiche."],
        ["", "Historique des modifications", "Consultation occasionnelle (contrôle, litige) : l'onglet s'ouvre depuis « Plus » "
         "et reste affiché tant qu'il est consulté."],
        ["", "Documents similaires", "Même logique : utile pour vérifier un doublon, pas à chaque ouverture."],
        ["", "Supprimer (mettre à la corbeille)", "Action rare et destructive : isolée en bas du menu, en rouge, avec "
         "confirmation ; la pièce reste restaurable avec toutes ses versions."]]),
    "documents": ("Liste Documents", [
        ["Importer (action principale), recherche, arborescence ; par ligne : le nom (ouvre la fiche) et Télécharger",
         "—", "Le bouton « Ouvrir » répétait le clic sur la ligne : retiré de chaque ligne, le nom devient un bouton "
         "(accessible au clavier, lu par les lecteurs d'écran). Aucune action déplacée."]]),
    "tache": ("Tâche ouverte", [
        ["L'étape suivante habituelle (ex. « Terminer »), Valider / Refuser si la tâche attend ma validation, Modifier",
         "Autres changements de statut (ex. « Signaler un blocage », motif requis)", "Une seule étape suivante est la "
         "plus fréquente ; les autres restent à 2 clics, avec le même motif obligatoire qu'avant."],
        ["", "Saisir du temps sur cette tâche", "Saisie aussi possible depuis Temps passés ; ne concerne pas chaque ouverture."],
        ["", "Annuler la tâche (motif requis)", "Action destructive pour le suivi : isolée en bas du menu, en rouge."]]),
    "economie": ("Économie du projet (honoraires)", [
        ["« + Contrat » ; par contrat : Enregistrer la signature (brouillon) ou Préparer une facture (signé), Modifier "
         "(brouillon) ; par facture : PDF, Émettre, Encaissement", "Lire un contrat (proposition tirée du document)",
         "Aide à la saisie d'un nouveau contrat : utile une fois par contrat."],
        ["", "Avenant ; Proposer l'échéancier depuis les phases ; Modifier l'échéancier ; Ouvrir le contrat signé",
         "Actions sur la vie du contrat, moins fréquentes que la facturation. « Proposer depuis les phases » reste visible "
         "tant que l'échéancier est vide (c'est alors l'étape suivante)."],
        ["", "Avoir ; Supprimer le brouillon (par facture)", "Avoir : rare, réservé aux corrections ; suppression d'un "
         "brouillon : destructive, isolée en rouge avec confirmation."]]),
}

# ---------------------------------------------------------------- étapes 1 et 2 : constats du rapport préalable
CONSTATS_HL = [
    ["C1", "Pages consultées gardées par le navigateur dans un cache commun à tous les comptes de l'appareil, jamais effacé : "
           "lisible hors connexion par la personne suivante, même d'une autre agence.",
     "Cache rattaché à la personne connectée, effacé à sa déconnexion et à la connexion d'une autre personne."],
    ["C2", "Modifications en attente envoyées avec le compte connecté au moment du retour du réseau, quel qu'en soit l'auteur.",
     "Chaque modification porte son auteur et ne part que sous son nom ; auteur inconnu : jamais envoyée seule."],
    ["M2", "Session expirée ou serveur indisponible pendant l'envoi : modification classée « refusée ».",
     "Attente de la reconnexion ; nouvel essai automatique dans le même ordre pour un serveur indisponible (5xx)."],
    ["M3", "Anti-doublon des créations rejouées gardé en mémoire : doublon possible après un redémarrage du serveur.",
     "Conservé en base 24 h (migration 0014, réversible)."],
    ["M4", "Deux onglets ouverts : chacun renvoyait toute la file.", "Un seul onglet envoie à la fois (verrou du navigateur)."],
    ["M1", "Tâches : rien n'était possible sans réseau.", "Création, modification, statut et messages hors connexion, "
           "envoyés une seule fois au retour du réseau, au nom de leur auteur."],
    ["M5", "Ce qui attend l'envoi n'était pas visible.", "Mention « en attente d'envoi » dans les listes, la fiche et les "
           "messages, conservée après fermeture de la page."],
    ["M6", "Conflit (409) : modification perdue ou à ressaisir.", "Comparaison champ par champ ; fusion des champs sans "
           "conflit ; choix obligatoire pour un champ modifié des deux côtés ; rien n'est écrasé sans décision."],
    ["M7", "« Synchronisé » affiché dès la connexion, sans rien vérifier.", "Indicateur unique ; « Synchronisé » seulement "
           "après confirmation du serveur."],
]

NON_EXECUTES = [
    ("Application Windows lancée, installateur reconstruit", "Impossible ici (pas de poste Windows). L'interface embarquée "
     "est la même que celle testée dans Chromium ; aucun changement de l'application Windows elle-même en 1.10."),
    ("Navigateurs autres que Chromium", "Suites navigateur exécutées avec Chromium uniquement."),
    ("Lecteurs d'écran réels (NVDA, VoiceOver)", "Non réalisés : accessibilité contrôlée par axe-core (WCAG 2.1 AA) et par "
     "des tests au clavier (menus « Plus », personnalisation de l'accueil)."),
    ("Extraction des pièces jointes des courriels Outlook (.msg)", "Non disponible : aucune bibliothèque installée sans "
     "votre accord (voir arbitrages). Le .msg est conservé tel quel."),
    ("Charge (nombreux utilisateurs simultanés)", "Non mesurée ; temps de réponse mesurés sur la base de démonstration "
     "(scénarios d'agence)."),
]

ARBITRAGES = [
    ["Premiers pas — étape « sauvegarde »", "Cochée lorsqu'une sauvegarde a réellement été faite (date de la dernière "
     "sauvegarde ou archive présente). Archipel41 ne programme pas de sauvegarde automatique : faut-il définir une "
     "« sauvegarde configurée » (fréquence, destination) et la vérifier ?"],
    ["Courriels Outlook (.msg)", "Choix d'une bibliothèque de lecture (licence, maintenance, vulnérabilités présentées "
     "avant toute installation) ou maintien de la conservation sans extraction."],
    ["Éléments reportés par décision", "Notes personnelles, chiffrement local des données du navigateur, Kanban/Gantt "
     "par projet : non traités en 1.10, à replanifier."],
    ["Installateur Windows 1.10", "Reconstruction et essai sur un poste Windows, à décider (facultatif)."],
]

RISQUES = [
    ["Moyen", "Données du navigateur", "Le cache des pages consultées est cloisonné par personne et effacé à la "
     "déconnexion, mais il n'est pas chiffré (report décidé) : sur un poste partagé, fermer la session reste nécessaire."],
    ["Faible", "Menus « Plus »", "Des actions moins fréquentes sont à un clic de plus ; aucune n'est supprimée et toutes "
     "sont atteintes en 2 clics (contrôlé par tests/e2e/lot3.cjs). À observer à l'usage."],
    ["Faible", "Accueil personnalisé", "La disposition est mémorisée dans les préférences du compte ; un bloc ajouté dans "
     "une version future n'apparaîtra pas d'office dans une disposition déjà personnalisée (bouton « Disposition par "
     "défaut »)."],
    ["Faible", "Petits textes", "Échelle nommée (10 et 11 px) inchangée en taille ; les numéros de jours du planning "
     "(9 px, week-ends atténués) restent sous les autres tailles : graphique dense, non modifié."],
    ["Moyen (1.9, R1)", "Application Windows", "Electron et electron-builder restent à mettre à niveau (alertes de sécurité "
     "connues, voir rapport 1.9)."],
]


def build() -> Doc:
    d = Doc("Archipel41 1.10 — Classement en lot, courriels et usage quotidien",
            "Classement en lot, courriels et pièces jointes, données locales et travail hors connexion, accueil "
            "synthétique et premiers pas, palette conforme AA, écrans allégés : réalisations, tests et mesures avant/après.",
            "Rapport 1.10")
    sq, pg = _junit_totals("pytest_sqlite"), _junit_totals("pytest_postgres")
    e2e = {x["suite"]: x for x in (_load("e2e_suites.json") or [])}
    crawl = _load("demo_crawl.json") or {}
    scen = _load("scenarios_agence.json") or {}
    mig14 = _load("migration_0014.json") or {}
    ref = {"sq": _junit_totals("reference_1.10/pytest_sqlite"), "pg": _junit_totals("reference_1.10/pytest_postgres"),
           "e2e": _load("reference_1.10/e2e_suites.json") or [], "scen": _load("reference_1.10/scenarios_agence.json") or {}}
    lot110 = _load("lot110_e2e.json") or {}
    acc, hl, hlt, l3 = _verifs("accueil_e2e.json"), _verifs("horsligne_e2e.json"), _verifs("horsligne_travail_e2e.json"), _verifs("lot3_e2e.json")
    ctr, ctr_av = _load("contrastes_aa.json"), _load("contrastes_aa_avant.json")
    inv_av, inv_ap = _load("lot3_inventaire_avant.json") or {}, _load("lot3_inventaire_apres.json") or {}
    par_av, par_ap = _load("parcours_1.10_avant_lot3.json"), _load("parcours_1.10.json")
    cv = crawl.get("verifications") or []
    cv_ok = sum(1 for x in cv if x["ok"])
    e2e_ok, e2e_tot = sum(x["ok"] for x in e2e.values()), sum(x["total"] for x in e2e.values())
    mig_ok = bool(mig14) and all(all(e.get("projet_conserve") for e in v.get("etapes", [])) for v in mig14.values())

    lignes = [
        ["Tests unitaires et d'intégration — SQLite", f"{sq['reussis']}/{sq['total']} réussis, {sq['echecs']} échec(s)" if sq else "Non exécuté"],
        ["Tests unitaires et d'intégration — PostgreSQL", f"{pg['reussis']}/{pg['total']} réussis, {pg['echecs']} échec(s)" if pg else "Non exécuté"],
        ["Suites navigateur (Chromium)", f"{e2e_ok}/{e2e_tot} vérifications, {len(e2e)} suites" if e2e else "Non exécuté"],
        ["Inspection des écrans de la démonstration", f"{cv_ok}/{len(cv)} vérifications" if cv else "Non exécuté"],
        ["Scénarios d'agence (base de démonstration)", f"{scen.get('reussis', 0)}/{scen.get('scenarios', 0)} réussis" if scen else "Non exécuté"],
        ["Migration 0014 (montée et retour, SQLite et PostgreSQL)",
         ("réussie : " + ", ".join(mig14)) if mig_ok else ("échouée" if mig14 else "Non exécuté")],
        ["Contrastes de la palette (WCAG 2.1 AA)", f"{ctr['conformes']}/{ctr['total']} combinaisons conformes" if ctr else "Non exécuté"],
    ]
    echecs = (sq and sq["echecs"]) or (pg and pg["echecs"]) or (e2e and e2e_ok != e2e_tot) or (cv and cv_ok != len(cv)) \
        or (scen and scen.get("echecs")) or (mig14 and not mig_ok) or (ctr and ctr["conformes"] != ctr["total"])

    # ------------------------------------------------------------ synthèse
    d.part("Synthèse")
    d.p("La version 1.10 comprend les lots 1 et 2 (classement en lot, courriels et pièces jointes), puis la refonte de "
        "l'usage quotidien convenue dans le rapport préalable du 08/12/2026 : sécurité des données locales (étape 1), "
        "travail réel hors connexion (étape 2), accueil synthétique et premiers pas guidés — lot 4 (étape 3), palette "
        "conforme AA (étape 4) et allègement de quatre écrans par un menu « Plus » — lot 3 (étape 5).",
        "Décisions respectées : aucun écran redessiné, identité visuelle conservée, navigation 1.7 conservée, 10 statuts de "
        "tâche conservés, aucune fonctionnalité supprimée, règles de classement validées (référentiel v7) inchangées, "
        "aucune nouvelle dépendance.")
    d.table(["Lot / étape", "Réalisation", "Contrôles exécutés"], [
        ["Lot 1 — classement en lot", "Vue « À classer », résultat par pièce, rien d'écrasé, journal scellé avant/après",
         _txt(_verifs("lot110_e2e.json")) + " (lot110.cjs, avec le lot 2)"],
        ["Lot 2 — courriels", "Courriel .eml conservé, pièces jointes en documents liés, doublons proposés en lien", "idem"],
        ["Étape 1 — données locales", "C1, C2, M2, M3, M4", _txt(hl) + " (horsligne.cjs) ; migration 0014"],
        ["Étape 2 — hors connexion", "M1, M5, M6, M7", _txt(hlt) + " (horsligne_travail.cjs)"],
        ["Étape 3 — accueil et lot 4", "6 indicateurs réels, 4 blocs, disposition personnelle, premiers pas (admin)",
         _txt(acc) + " (accueil.cjs)"],
        ["Étape 4 — palette AA", "8 jetons de couleur ajustés au plus près, échelle typographique nommée",
         (f"{ctr_av['conformes']}/{ctr_av['total']} → {ctr['conformes']}/{ctr['total']}" if ctr and ctr_av else "Non exécuté")],
        ["Étape 5 — lot 3", "Menu « Plus » réutilisable ; fiche document, liste Documents, tâche, Économie allégées",
         _txt(l3) + " (lot3.cjs)"],
    ], [22, 48, 30])
    d.table(["Ensemble de tests", "Résultat"], lignes, [45, 55])
    if echecs:
        d.warn("Au moins un contrôle est en échec : il n'est pas présenté comme réussi. Voir la partie « Tests ».", "Résultats à lire")
    d.note("Ce rapport rend compte des contrôles réellement exécutés et de leurs résultats lus dans les rapports "
           "d'exécution ; ce qui n'a pas été testé est listé comme tel.", "Portée")

    # ------------------------------------------------------------ référence
    d.part("État de référence")
    rsq, rpg = ref["sq"], ref["pg"]
    re2e = ref["e2e"]
    d.p("Avant toute modification 1.10, les tests ont été exécutés sur le commit 2beef22 (04/12/2026) et conservés dans "
        "tests/reports/reference_1.10.")
    d.table(["Ensemble", "Référence 2beef22", "1.10"], [
        ["pytest SQLite", f"{rsq['reussis']}/{rsq['total']}" if rsq else "Non exécuté", f"{sq['reussis']}/{sq['total']}" if sq else "Non exécuté"],
        ["pytest PostgreSQL", f"{rpg['reussis']}/{rpg['total']}" if rpg else "Non exécuté", f"{pg['reussis']}/{pg['total']}" if pg else "Non exécuté"],
        ["Suites navigateur", f"{sum(x['ok'] for x in re2e)}/{sum(x['total'] for x in re2e)} ({len(re2e)} suites)" if re2e else "Non exécuté",
         f"{e2e_ok}/{e2e_tot} ({len(e2e)} suites)" if e2e else "Non exécuté"],
        ["Scénarios d'agence", f"{ref['scen'].get('reussis')}/{ref['scen'].get('scenarios')}" if ref["scen"] else "Non exécuté",
         f"{scen.get('reussis')}/{scen.get('scenarios')}" if scen else "Non exécuté"]], [40, 30, 30])

    # ------------------------------------------------------------ lots 1 et 2
    d.part("Lots 1 et 2 — classement en lot, courriels et pièces jointes")
    d.h3("Constat")
    d.p("Les pièces déposées sans dossier se classaient une à une depuis leur fiche. Un courriel déposé restait un fichier "
        "opaque : ses pièces jointes n'étaient ni extraites ni proposées au classement.")
    d.h3("Réalisation")
    d.ul("Vue « À classer » : pièces sans dossier d'un projet, avec la proposition, son motif, sa source et sa certitude ; "
         "seules les propositions « Probable » sont présélectionnées ; dossier modifiable avant validation.",
         "Classement en lot : résultat par pièce (classée, conflit 409, droit refusé, introuvable, invalide), chaque pièce "
         "dans sa propre transaction ; rien n'est écrasé ; déplacements et renommages au journal scellé avec avant/après.",
         "Courriels .eml : original conservé intact ; chaque pièce jointe devient un document distinct, lié au courriel dans "
         "les deux sens, avec sa propre proposition ; doublon (même empreinte) : lien proposé, pas de copie ; images de "
         "signature listées et importables à la demande ; courriel endommagé conservé avec la cause affichée.",
         "Lecture des courriels par la bibliothèque standard de Python, sans nouvelle dépendance ; .msg conservé tel quel.")
    d.h3("Tests et mesures")
    m = (lot110.get("mesures") or {}).get("classement_20")
    d.table(["Contrôle", "Résultat"], [
        ["Suite navigateur lot110.cjs", _suite(e2e, "lot110.cjs")],
        ["Tests serveur", "tests/backend/test_lot110_classement.py, test_lot110_courriel.py (dans les totaux pytest)"],
        ["Classement de 20 pièces (mesure)", f"{m['pieces']} pièces classées en {m['clics_apres_depot']} clics après le "
                                             f"dépôt, {m['duree_ms']} ms" if m else "Non exécuté"],
        ["Avant", "une fiche à ouvrir par pièce ; non chronométré avant le lot 1"]], [40, 60])

    # ------------------------------------------------------------ étapes 1 et 2
    d.part("Étapes 1 et 2 — données locales et travail hors connexion")
    d.h3("Constats et réalisations")
    d.table(["N°", "Constat (avant)", "Réalisation (après)"], CONSTATS_HL, [6, 47, 47])
    d.h3("Tests")
    d.table(["Contrôle", "Résultat"], [
        ["horsligne.cjs (cache par personne, auteur, session expirée, deux onglets)", _txt(hl)],
        ["horsligne_travail.cjs (tâches, statuts, messages, reprise, conflits et fusion, indicateur)", _txt(hlt)],
        ["Tests serveur", "test_lot110_hors_connexion.py (étapes 1 et 2, dans les totaux pytest)"],
        ["Migration 0014 (table anti-doublon)", ("montée et retour réussis, projet conservé à chaque étape : " + ", ".join(mig14))
         if mig_ok else ("échouée" if mig14 else "Non exécuté")]], [55, 45])

    # ------------------------------------------------------------ étape 3
    d.part("Étape 3 — accueil synthétique et premiers pas (lot 4)")
    d.h3("Constat")
    d.p("L'accueil empilait tous les blocs (coordination, économie, synthèse du jour, alertes, budgets, météo, rendez-vous, "
        "devis, planning…) sans hiérarchie ni chiffres de synthèse ; une nouvelle agence n'avait aucun repère pour démarrer.")
    d.h3("Réalisation")
    d.ul("6 indicateurs réels (projets actifs, chantiers en cours, tâches en retard, échéance sous 7 jours, à valider par "
         "moi, alertes) calculés sur les opérations auxquelles la personne a accès ; hors de ses accès : « — », expliqué.",
         "4 blocs d'emblée : projets actifs, tâches par urgence, charge par collaborateur, activité récente. Les autres "
         "blocs passent en « Vues détaillées », ouvertes en un clic ; aucun n'est supprimé.",
         "« Personnaliser » : choix et ordre des blocs, au clavier ; mémorisé dans les préférences du compte.",
         "Premiers pas (administrateurs seulement) : 5 étapes cochées d'après les données réelles, chacune menant à son "
         "écran ; liste masquable, choix mémorisé ; serveur : 403 pour toute autre personne et pour les invités.")
    a0, a1 = (_load("parcours_apres.json") or {}).get("accueil"), (par_ap or par_av or {}).get("accueil")
    d.h3("Tests et mesures")
    d.table(["Contrôle", "Résultat"], [
        ["accueil.cjs (indicateurs, urgences, charge, disposition, premiers pas, droits, 3 tailles d'écran)", _txt(acc)],
        ["Tests serveur", "test_lot110_accueil.py (dans les totaux pytest)"],
        ["Accueil 1.7 (parcours mesuré)", f"{a0['boutons']} bouton(s), aucun indicateur de synthèse" if a0 else "Non exécuté"],
        ["Accueil 1.10 (parcours mesuré)", f"{a1['boutons']} boutons : « Personnaliser » et les vues détaillées à ouvrir "
                                           "(blocs repliés au lieu d'être tous affichés)" if a1 else "Non exécuté"]], [55, 45])

    d.img("150_accueil_synthese", "Accueil 1.10 : premiers pas, 6 indicateurs, projets actifs, tâches par urgence (démonstration).", maxh=170)

    # ------------------------------------------------------------ étape 4
    d.part("Étape 4 — palette et typographie conformes AA")
    d.h3("Constat")
    d.p("Contrôle de chaque couleur de texte sur chaque fond où l'interface la pose (textes, pastilles à 10, 15 et 20 %, "
        "bouton principal, éléments non textuels), en thème clair et sombre, par tests/scenarios/contrastes_aa.py.")
    if ctr_av:
        d.table(["Thème", "Couleur", "Sur", "Contraste avant", "Seuil"],
                [[r["theme"], r["fg"], r["bg"], f"{r['ratio']}:1", f"{r['seuil']}:1"] for r in ctr_av.get("sous_le_seuil", [])],
                [12, 14, 34, 20, 20])
    d.h3("Réalisation")
    d.p("Chaque jeton concerné est ajusté au plus près de sa valeur (même teinte, assombrie en thème clair, éclaircie en "
        "thème sombre) jusqu'au seuil : danger, warn, info, ok (clair) ; danger, info, sage, muted (sombre). L'ancienne "
        "valeur est notée en commentaire dans index.css. Typographie : les tailles 10 et 11 px sont nommées (text-micro, "
        "text-mini) au lieu de valeurs libres, sans changement de taille.")
    d.h3("Mesure")
    d.table(["", "Avant", "Après"], [["Combinaisons conformes",
             f"{ctr_av['conformes']}/{ctr_av['total']}" if ctr_av else "Non exécuté",
             f"{ctr['conformes']}/{ctr['total']}" if ctr else "Non exécuté"]], [40, 30, 30])

    # ------------------------------------------------------------ étape 5 — lot 3
    d.part("Étape 5 — écrans allégés (lot 3)")
    d.h3("Constat")
    d.p("Mesures de la 1.7 sur la base de démonstration : fiche du CCTP 48 boutons et 9 onglets, liste Documents 34 "
        "boutons, tâche ouverte 23 boutons et 8 onglets, Économie du projet 22 boutons et 8 onglets.")
    d.h3("Réalisation")
    d.ul("Un composant unique « Plus » (web/frontend/src/components/MenuPlus.tsx), réutilisé sur les quatre écrans : "
         "flèches haut/bas (en boucle), Début/Fin, saisie de la première lettre, Échap (referme et rend le focus au bouton, "
         "sans fermer la fenêtre), Tab, focus visible ; rôle « menu » pour les lecteurs d'écran.",
         "Aucune action supprimée, aucun raccourci retiré ; chaque action déplacée reste atteignable en 2 clics.")
    for key, (titre, rows) in LOT3.items():
        d.h3(titre)
        d.table(["Visible (3 à 4 actions)", "Déplacé dans « Plus »", "Justification"], rows, [34, 26, 40])
    d.img("153_fiche_document_plus", "Fiche d'un document après le lot 3 : trois actions visibles, menu « Plus » ouvert.", maxh=170)
    d.h3("Mesures avant / après")
    rows = []
    for key, (titre, _) in LOT3.items():
        a, b = inv_av.get(key), inv_ap.get(key)
        if a or b:
            rows.append([titre,
                         f"{a['boutons_hors_onglets']} actions, {a['onglets']} onglets" if a else "Non exécuté",
                         f"{b['boutons_hors_onglets']} actions, {b['onglets']} onglets, {b['menus_plus']} menu(s) « Plus »" if b else "Non exécuté"])
    if rows:
        d.p("Inventaire des boutons visibles hors onglets (tests/e2e/lot3_inventaire.cjs, base de démonstration, même état "
            "des données avant et après) :")
        d.table(["Écran", "Avant lot 3", "Après lot 3"], rows, [30, 30, 40])
    prow = []
    for pid, lab in (("P2", "Liste Documents"), ("P2", "Fiche du CCTP"), ("P4", "Tâche ouverte"), ("P6", "Économie du projet")):
        idx = 0 if lab == "Liste Documents" else -1
        a, b = _ecran(par_av, pid, idx), _ecran(par_ap, pid, idx)
        if a or b:
            prow.append([lab, f"{a['boutons']} boutons, {a['onglets']} onglets" if a else "Non exécuté",
                         f"{b['boutons']} boutons, {b['onglets']} onglets" if b else "Non exécuté"])
    if prow:
        d.p("Parcours mesurés (tests/e2e/parcours.cjs : tous les boutons visibles de l'écran, y compris ceux des tableaux) :")
        d.table(["Écran", "Avant lot 3", "Après lot 3"], prow, [30, 35, 35])
    d.table(["Contrôle", "Résultat"], [
        ["lot3.cjs : actions visibles ≤ 4, contenu des menus, clavier, 2 clics par action déplacée, 3 tailles d'écran "
         "(débordement, axe-core, erreurs JavaScript)", _txt(l3)],
        ["ergonomie.cjs (31 routes × 3 largeurs, axe-core WCAG 2.1 AA, clavier)", _suite(e2e, "ergonomie.cjs")]], [60, 40])
    d.h3("Points relevés pendant le lot 3")
    d.ul("Actions de l'en-tête de l'opération (Réglages du module, Devis, Planning, Supprimer l'opération) : communes aux "
         "14 onglets de la fiche opération, elles ne sont pas propres à l'Économie ; l'en-tête est marqué (data-zone) et "
         "exclu du décompte de lot3.cjs. Aucune n'a été déplacée.",
         "Défaut antérieur révélé par axe-core : l'aperçu PDF défilant de la fiche document n'était pas atteignable au "
         "clavier (scrollable-region-focusable). Corrigé : région focalisable et nommée.",
         "Tests existants adaptés aux actions déplacées (sans changer ce qu'ils vérifient) : audit.cjs, documents.cjs, "
         "history.cjs, erp.cjs. Lors de la non-régression, erp.cjs a d'abord échoué (12/13 : le bouton « Avenant » attendu "
         "à l'écran est dans « Plus ») ; le test a été corrigé puis toute la suite navigateur relancée — résultat ci-dessous.")

    # ------------------------------------------------------------ tests
    d.part("Tests")
    d.table(["Ensemble", "Résultat"], lignes, [45, 55])
    if e2e:
        d.h3("Suites navigateur")
        d.table(["Suite", "Objet", "Vérifications", "Date"],
                [[k, v.get("label", ""), f"{v['ok']}/{v['total']}", v.get("date", "")] for k, v in e2e.items()], [20, 50, 15, 15])
    if scen.get("performances"):
        d.h3("Temps de réponse (base de démonstration)")
        rperf = (ref["scen"] or {}).get("performances") or {}
        ms = lambda x: f"{x['mediane_ms']} ms" if "mediane_ms" in x else f"{x.get('total_ms', '?')} ms (total)"  # noqa: E731
        d.table(["Requête", "Référence 2beef22 (médiane)", "1.10 (médiane)"],
                [[k, ms(rperf[k]) if k in rperf else "—", ms(v)] for k, v in scen["performances"].items()], [50, 25, 25])
    d.h3("Tests non exécutés")
    d.table(["Test", "Raison"], [list(x) for x in NON_EXECUTES], [35, 65])

    # ------------------------------------------------------------ arbitrages, risques
    d.part("Arbitrages en attente et risques résiduels")
    d.table(["Sujet", "Question posée à l'agence"], ARBITRAGES, [30, 70])
    d.h3("Risques résiduels")
    d.table(["Niveau", "Sujet", "Constat et suite à donner"], RISQUES, [12, 20, 68])

    # ------------------------------------------------------------ mise à jour
    d.part("Mise à jour et retour arrière")
    d.steps("Arrêter le service ; mettre à jour le code (branche evolution-environnement) ; redémarrer. La seule migration "
            "de la 1.10 est la 0014 (table anti-doublon des créations rejouées) ; elle s'exécute au démarrage, après la "
            "sauvegarde automatique de la base.",
            "Au premier chargement, chaque navigateur efface l'ancien cache commun des pages (étape 1) ; les modifications en "
            "attente sont conservées. Une modification saisie avant la mise à jour (auteur inconnu) attend « C'est moi : "
            "envoyer à mon nom ».",
            "Vérifier : Accueil (indicateurs, premiers pas pour un administrateur) ; Administration › Journal et intégrité.",
            "Retour arrière : arrêter le serveur ; ramener la base en 0013 (la table anti-doublon est supprimée : seules les "
            "empreintes de moins de 24 h sont perdues, aucune donnée métier) ; revenir au code 1.9 (commit 2beef22). Les "
            "préférences ajoutées (disposition de l'accueil, premiers pas masqués) sont ignorées par la 1.9.")
    d.p("Git : travail sur la branche <b>evolution-environnement</b>, un commit par lot ou étape, poussé sur la branche de "
        "travail. <b>Aucune fusion dans la branche principale</b> : elle reste soumise à votre accord.")
    return d
