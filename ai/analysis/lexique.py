"""Lexique métier du bâtiment : catégories de lots, familles de prestations, périmètre (fourniture / pose).

Porté d'Archipel 41 1.1 (backend/app/engine/lexicon.py), sans changer le comportement des entrées reprises. Une famille
est reconnue si TOUS ses groupes de mots-clés sont présents (chaque groupe = « l'un de ») et aucun mot d'exclusion.

Écarts avec la 1.1, tous en fin de fichier (FAMILIES_PHASE2 et EXCLUSIONS_PHASE2) et motivés ligne à ligne :
des familles ajoutées (fenêtres de toit, plinthes bois ou carrelées, réseau de chauffage, évier, calfeutrement des
menuiseries, joints de plaques, interphonie, salle d'eau complète, stratifié) et des exclusions ajoutées à deux familles
de la 1.1 (un réseau de chauffage n'est pas un réseau de plomberie ; une salle d'eau complète n'est pas un lavabo).
Ce lexique est un outil de PROPOSITION : un classement en dessous du seuil de confiance est soumis à une personne.
"""
from __future__ import annotations

import re
import unicodedata


def norm(s: str) -> str:
    """Minuscules, sans accents, ponctuation réduite (repris de la 1.1, textutil.norm).
    Écart : le trait d'union entre deux lettres devient une espace (« contre-cloison » = « contre cloison »)."""
    s = unicodedata.normalize("NFKD", (s or "").replace("œ", "oe").replace("Œ", "oe")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", s)
    s = re.sub(r"[^a-z0-9%/²³.,+\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


LOT_CATEGORIES = {
    "installation": "Installation de chantier",
    "demolition": "Démolition / Curage",
    "vrd": "Terrassement / VRD",
    "gros_oeuvre": "Gros œuvre / Maçonnerie",
    "charpente": "Charpente",
    "couverture": "Couverture / Zinguerie",
    "etancheite": "Étanchéité",
    "facade": "Façades / Ravalement",
    "menuiserie_ext": "Menuiseries extérieures",
    "menuiserie_int": "Menuiseries intérieures",
    "serrurerie": "Serrurerie / Métallerie",
    "platrerie": "Plâtrerie / Isolation / Faux plafonds",
    "sols_durs": "Revêtements de sols durs / Faïence",
    "sols_souples": "Revêtements de sols souples / Parquets",
    "peinture": "Peinture / Revêtements muraux",
    "electricite": "Électricité",
    "plomberie": "Plomberie / Sanitaires",
    "cvc": "Chauffage / Ventilation / Climatisation",
    "paysage": "Espaces verts / Paysage",
    "patrimoine": "Restauration patrimoniale",
    "nettoyage": "Nettoyage",
}

# mots-clés pour rattacher un intitulé de lot à une catégorie
LOT_KEYWORDS = [
    ("installation", ["installation de chantier", "installations de chantier", "base vie", "preparation"]),
    ("demolition", ["demolition", "depose", "curage", "desamiantage"]),
    ("vrd", ["vrd", "terrassement", "voirie", "reseaux", "assainissement", "amenagements exterieurs"]),
    ("gros_oeuvre", ["gros oeuvre", "maconnerie", "beton", "fondation"]),
    ("charpente", ["charpente"]),
    ("couverture", ["couverture", "zinguerie", "toiture"]),
    ("etancheite", ["etancheite"]),
    ("facade", ["facade", "ravalement", "enduit", "ite", "isolation thermique exterieure"]),
    ("menuiserie_ext", ["menuiseries exterieures", "menuiserie exterieure", "fenetres", "occultation"]),
    ("menuiserie_int", ["menuiseries interieures", "menuiserie interieure", "agencement", "portes"]),
    ("serrurerie", ["serrurerie", "metallerie", "ferronnerie"]),
    ("platrerie", ["platrerie", "plaquiste", "cloisons", "doublage", "faux plafond", "isolation", "platre"]),
    ("sols_durs", ["carrelage", "faience", "revetements de sols durs", "revetement de sol", "revetements de sols", "sols durs"]),
    ("sols_souples", ["sols souples", "parquet", "moquette", "sol souple"]),
    ("peinture", ["peinture", "revetements muraux", "finitions", "decoration"]),
    ("electricite", ["electricite", "courants forts", "courants faibles", "eclairage"]),
    ("plomberie", ["plomberie", "sanitaire", "sanitaires"]),
    ("cvc", ["chauffage", "ventilation", "climatisation", "cvc", "genie climatique"]),
    ("paysage", ["espaces verts", "paysage", "plantations", "paysager"]),
    ("patrimoine", ["restauration", "patrimoine", "monument", "taille de pierre", "pierre de taille"]),
    ("nettoyage", ["nettoyage"]),
]

# (id, libellé harmonisé, catégorie de lot, groupes AND-of-OR, exclusions)
FAMILIES = [
    ("inst_chantier", "Installation de chantier", "installation", [["installation de chantier", "amenee et repli", "base vie", "amenee repli"]], []),
    ("echafaudage", "Échafaudage", "installation", [["echafaudage", "echafaudages"]], []),
    ("protection", "Protection des ouvrages existants", "installation", [["protection", "proteger", "bachage"]], ["peinture"]),
    ("demol_cloisons", "Démolition de cloisons", "demolition", [["demolition", "depose", "demolir", "deposer", "abattage"], ["cloison", "cloisons", "carreaux de platre"]], []),
    ("demol_sols", "Dépose de revêtements de sols", "demolition", [["depose", "demolition", "arrachage", "decroutage"], ["carrelage", "revetement de sol", "sols", "parquet", "moquette"]], ["fourniture"]),
    ("demol_generale", "Démolition / curage", "demolition", [["curage", "demolition", "depose"]], ["cloison", "carrelage", "sols"]),
    ("evacuation", "Évacuation des gravats", "demolition", [["evacuation", "enlevement", "benne", "decharge", "gravats"], ["gravats", "decharge", "dechets", "benne", "decombres"]], []),
    ("desamiantage", "Désamiantage", "demolition", [["amiante", "desamiantage"]], ["non compris"]),
    ("decapage_tv", "Décapage de terre végétale", "vrd", [["decapage", "decaper"], ["terre vegetale"]], []),
    ("terrassement", "Terrassement en déblais", "vrd", [["terrassement", "deblai", "deblais", "fouille", "fouilles"]], []),
    ("bordures", "Bordures", "vrd", [["bordure", "bordures", "caniveau"]], []),
    ("enrobe", "Enrobé", "vrd", [["enrobe", "enrobes", "bitumineux", "bbsg"]], []),
    ("pavage", "Pavage / dallage extérieur", "vrd", [["pave", "paves", "pavage", "dallage exterieur"]], []),
    ("reseau_ep", "Réseau eaux pluviales", "vrd", [["reseau", "canalisation", "collecteur", "tuyau"], ["eaux pluviales", "ep", "pluvial"]], []),
    ("reseau_eu", "Réseau eaux usées", "vrd", [["reseau", "canalisation", "collecteur"], ["eaux usees", "eu", "eaux vannes", "assainissement"]], []),
    ("beton_dalle", "Dallage / dalle béton", "gros_oeuvre", [["dalle", "dallage", "plancher beton"]], ["faux", "plafond"]),
    ("chape", "Chape", "gros_oeuvre", [["chape", "ragreage"]], []),
    ("maconnerie_mur", "Maçonnerie de murs", "gros_oeuvre", [["mur", "murs", "maconnerie", "parpaing", "agglos", "brique"], ["parpaing", "agglos", "brique", "maconnerie", "moellon", "blocs beton"]], ["peinture", "faience", "doublage"]),
    ("ouverture_mur", "Création d'ouverture dans mur porteur", "gros_oeuvre", [["ouverture", "percement", "tremie"]], []),
    ("charpente", "Charpente", "charpente", [["charpente", "chevron", "chevrons", "panne", "pannes", "fermette", "fermettes"]], []),
    ("couverture_tuiles", "Couverture en tuiles", "couverture", [["couverture", "tuile", "tuiles"], ["tuile", "tuiles", "ardoise", "ardoises"]], []),
    ("zinguerie", "Zinguerie (gouttières, descentes)", "couverture", [["gouttiere", "gouttieres", "descente", "descentes", "cheneau", "zinguerie"]], []),
    ("etancheite_toit", "Étanchéité de toiture-terrasse", "etancheite", [["etancheite"], ["toiture", "terrasse", "bicouche", "membrane"]], []),
    ("ravalement", "Ravalement / enduit de façade", "facade", [["ravalement", "enduit", "badigeon"], ["facade", "facades", "exterieur", "monocouche", "chaux"]], ["interieur", "platre"]),
    ("ite", "Isolation thermique par l'extérieur", "facade", [["ite", "isolation thermique par l exterieur", "isolation exterieure"]], []),
    ("fenetres", "Fenêtres / portes-fenêtres", "menuiserie_ext", [["fenetre", "fenetres", "porte fenetre", "portes fenetres", "chassis", "baie"]], []),
    ("volets", "Volets / occultations", "menuiserie_ext", [["volet", "volets", "store", "stores", "persienne"]], []),
    ("porte_entree", "Porte d'entrée", "menuiserie_ext", [["porte d entree", "porte entree"]], []),
    ("portes_int", "Portes intérieures", "menuiserie_int", [["porte", "portes", "bloc porte", "blocs portes"]], ["fenetre", "entree", "peinture", "boiserie"]),
    ("placards", "Placards / rangements", "menuiserie_int", [["placard", "placards", "dressing"]], []),
    ("garde_corps", "Garde-corps", "serrurerie", [["garde corps", "garde-corps", "rambarde"]], []),
    ("cloison", "Cloisons en plaques de plâtre", "platrerie", [["cloison", "cloisons"], ["platre", "ba13", "ba 13", "placo", "72/48", "98/48", "plaque"]], ["demolition", "depose", "carreaux de platre", "peinture"]),
    ("doublage", "Doublage isolant des murs", "platrerie", [["doublage", "contre cloison", "complexe isolant", "doublages"]], []),
    ("faux_plafond", "Faux plafond / plafond suspendu", "platrerie", [["faux plafond", "plafond suspendu", "faux plafonds", "plafond plaque", "plafonds suspendus"]], ["peinture"]),
    ("isolation_combles", "Isolation des combles", "platrerie", [["isolation", "isolant", "laine"], ["combles", "comble", "rampants", "soufflage"]], []),
    ("carrelage_sol", "Carrelage de sol", "sols_durs", [["carrelage", "gres cerame", "carreaux", "revetement de sol"]], ["faience", "plinthe", "plinthes", "mural", "murale", "depose", "demolition", "colle", "joint", "parquet"]),
    ("faience", "Faïence murale", "sols_durs", [["faience", "carrelage mural", "revetement mural ceramique"]], ["depose"]),
    ("plinthes", "Plinthes", "sols_durs", [["plinthe", "plinthes"]], ["peinture"]),
    ("colle_joints", "Colle et joints de carrelage", "sols_durs", [["colle", "mortier colle"], ["joint", "joints", "carrelage"]], []),
    ("parquet", "Parquet", "sols_souples", [["parquet"]], ["depose", "vitrification"]),
    ("sol_souple", "Revêtement de sol souple", "sols_souples", [["sol souple", "pvc", "lino", "linoleum", "moquette", "vinyle"]], ["reseau", "canalisation", "fenetre", "menuiserie", "tube"]),
    ("peinture_preparation", "Préparation des supports avant peinture", "peinture", [["lessivage", "rebouchage", "enduit de lissage", "ponçage", "poncage", "preparation des supports", "ratissage"]], []),
    ("peinture_murs", "Peinture des murs", "peinture", [["peinture", "peindre", "mise en peinture"], ["mur", "murs", "parois"]], ["plafond", "boiserie", "facade", "lessivage", "rebouchage", "protection"]),
    ("peinture_plafonds", "Peinture des plafonds", "peinture", [["peinture", "peindre", "mise en peinture"], ["plafond", "plafonds"]], ["mur ", "boiserie"]),
    ("peinture_boiseries", "Peinture des boiseries / menuiseries", "peinture", [["peinture", "laque", "lasure"], ["boiserie", "boiseries", "porte", "portes", "menuiseries", "huisserie"]], ["protection"]),
    ("papier_peint", "Revêtement mural (papier peint, toile)", "peinture", [["papier peint", "toile de verre", "revetement mural"]], []),
    ("tableau_elec", "Tableau électrique", "electricite", [["tableau electrique", "tableau", "coffret", "tgbt"]], []),
    ("prises", "Prises de courant", "electricite", [["prise", "prises", "pc 16a", "pc"]], ["eau", "terre vegetale"]),
    ("eclairage", "Points lumineux / éclairage", "electricite", [["point lumineux", "points lumineux", "luminaire", "luminaires", "spot", "spots", "eclairage", "applique"]], []),
    ("elec_generale", "Électricité (installation générale)", "electricite", [["electricite", "electrique", "cablage", "mise en conformite electrique"]], ["tableau"]),
    ("wc", "WC", "plomberie", [["wc", "cuvette", "bati support"]], []),
    ("lavabo", "Lavabo / vasque", "plomberie", [["lavabo", "vasque", "meuble vasque"]], []),
    ("douche", "Douche / receveur", "plomberie", [["douche", "receveur"]], []),
    ("baignoire", "Baignoire", "plomberie", [["baignoire"]], []),
    ("ballon_ecs", "Production d'eau chaude", "plomberie", [["ballon", "chauffe eau", "cumulus", "thermodynamique"]], []),
    ("plomberie_reseaux", "Réseaux de plomberie", "plomberie", [["alimentation", "evacuation", "reseau", "tuyauterie"], ["per", "cuivre", "multicouche", "pvc", "eau froide", "eau chaude", "ef", "ec"]], ["gravats", "pluviales", "usees"]),
    ("chaudiere", "Chaudière", "cvc", [["chaudiere"]], []),
    ("pac", "Pompe à chaleur", "cvc", [["pompe a chaleur", "pac", "climatisation", "split"]], []),
    ("radiateurs", "Radiateurs / émetteurs", "cvc", [["radiateur", "radiateurs", "emetteur", "seche serviettes"]], []),
    ("vmc", "Ventilation mécanique (VMC)", "cvc", [["vmc", "ventilation", "extracteur"]], []),
    ("engazonnement", "Engazonnement", "paysage", [["engazonnement", "gazon", "semis", "pelouse"]], []),
    ("plantation_arbres", "Plantation d'arbres", "paysage", [["plantation", "fourniture et plantation", "arbre", "arbres"], ["arbre", "arbres", "tige", "cepee"]], []),
    ("plantation_arbustes", "Plantation d'arbustes / massifs", "paysage", [["arbuste", "arbustes", "massif", "vivaces", "haie"]], []),
    ("arrosage", "Arrosage automatique", "paysage", [["arrosage"]], []),
    ("pierre_taille", "Restauration de pierre de taille", "patrimoine", [["pierre de taille", "taille de pierre", "remplacement de pierres", "ragreage pierre", "refouillement"]], []),
    ("rejointoiement", "Rejointoiement", "patrimoine", [["rejointoiement", "rejointoyer", "joints a la chaux"]], []),
    ("nettoyage", "Nettoyage de fin de chantier", "nettoyage", [["nettoyage"]], ["facade", "toiture"]),
    ("livraison", "Livraison / transport", "installation", [["livraison", "transport"]], []),
]


SCOPE_PATTERNS = [
    ("F", [r"fourniture seule", r"fourniture uniquement", r"\buniquement\b.*fourni", r"fourniture .{0,40}\buniquement\b",
           r"hors pose", r"pose non comprise", r"sans pose", r"fourniture sans pose", r"\bfourni seul"]),
    ("P", [r"pose seule", r"pose uniquement", r"main d.?oeuvre seule", r"hors fourniture", r"fourniture non comprise",
           r"fourniture client", r"fourni par (le )?client", r"mise en oeuvre seule"]),
    ("FP", [r"fourniture et pose", r"\bf ?(et|\+|&) ?p\b", r"fourni(e|s)? (et )?pose", r"fourniture et installation",
            r"fourniture et mise en oeuvre", r"y compris pose", r"pose comprise", r"fourniture et fixation",
            r"fourniture, pose", r"fourniture et plantation"]),
]


SCOPE_LABEL = {"FP": "fourniture et pose", "F": "fourniture seule", "P": "pose seule", "": "périmètre non précisé"}


# --------------------------------------------------------------------------- ajouts de la phase 2 (analyse des marchés)
# (id, libellé, catégorie, groupes, exclusions, raison de l'ajout)
FAMILIES_PHASE2 = [
    ("fenetre_toit", "Fenêtre de toit", "couverture",
     [["fenetre de toit", "fenetres de toit", "chassis de toit", "chassis tabatiere", "velux", "chassis de toiture"]], [],
     "Une fenêtre de toit se pose avec la couverture ; la 1.1 la rangeait dans les menuiseries extérieures (mot « châssis »)."),
    ("plinthes_bois", "Plinthes bois", "menuiserie_int",
     [["plinthe", "plinthes"], ["bois", "sapin", "medium", "mdf", "chene", "pin", "a peindre"]], [],
     "La 1.1 rangeait toutes les plinthes avec le carrelage ; les plinthes bois relèvent des menuiseries intérieures."),
    ("plinthes_carrelees", "Plinthes carrelées", "sols_durs",
     [["plinthe", "plinthes"], ["carrelee", "carrelees", "carrelage", "gres", "ceramique", "assorties"]], [],
     "Pendant des plinthes bois : la matière tranche entre les deux lots."),
    ("reseau_chauffage", "Réseau de chauffage", "cvc",
     [["reseau", "reseaux", "distribution", "tuyauterie", "canalisation", "canalisations"], ["chauffage", "radiateur", "radiateurs", "emetteurs"]], [],
     "Distingue le réseau de chauffage du réseau de plomberie."),
    ("evier", "Évier / kitchenette", "plomberie", [["evier", "eviers", "kitchenette"]], [],
     "Absent de la 1.1."),
    ("salle_eau", "Salle d'eau équipée", "plomberie",
     [["salle d eau", "salles d eau", "salle de bain", "salles de bain", "salle de bains"], ["complete", "completes", "equipee", "equipees", "equipement", "equipements"]],
     ["faience", "carrelage", "peinture"], "Absent de la 1.1."),
    ("calfeutrement_menuiseries", "Calfeutrement et habillage des menuiseries", "menuiserie_ext",
     [["calfeutrement", "calfeutrements", "habillage", "habillages", "couvre joint", "couvre joints", "bavette"],
      ["menuiserie", "menuiseries", "fenetre", "fenetres", "chassis", "dormant", "dormants"]], [],
     "Absent de la 1.1 ; prestation souvent oubliée des devis de menuiseries extérieures."),
    ("joints_plaques", "Bandes et joints de plaques de plâtre", "platrerie",
     [["bande", "bandes", "joint", "joints", "jointoiement"], ["plaque", "plaques", "ba13", "ba 13", "placo", "platre"]], [],
     "Absent de la 1.1."),
    ("interphonie", "Interphonie / contrôle d'accès", "electricite",
     [["interphone", "interphonie", "visiophone", "visiophonie", "controle d acces", "digicode"]], [],
     "Absent de la 1.1."),
    ("stratifie", "Sol stratifié", "sols_souples", [["stratifie", "stratifies"]], [],
     "Absent de la 1.1."),
]

# exclusions ajoutées à des familles de la 1.1 : {famille: (mots, raison)}
EXCLUSIONS_PHASE2 = {
    "plomberie_reseaux": (["chauffage", "radiateur", "radiateurs"], "Un réseau de chauffage n'est pas un réseau de plomberie."),
    "lavabo": (["salle d eau complete", "salles d eau completes"], "Une salle d'eau complète comprend le lavabo sans s'y réduire."),
    "fenetres": (["fenetre de toit", "fenetres de toit", "chassis de toit", "velux", "chassis tabatiere"],
                 "Fenêtre de toit : famille propre, avec la couverture."),
    "plinthes": (["bois", "sapin", "medium", "mdf"], "Plinthes bois : famille propre, menuiseries intérieures."),
    "demol_generale": (["repose", "reposer"], "« Dépose et repose » est un remplacement, pas une démolition."),
    "sol_souple": (["evacuation", "evacuations", "alimentation", "alimentations", "eu", "ev"],
                   "Des évacuations en PVC sont de la plomberie, pas un sol souple en PVC."),
}

# mots ajoutés à un groupe d'une famille de la 1.1 : {famille: (indice du groupe, mots, raison)}
SYNONYMES_PHASE2 = {
    "couverture_tuiles": (0, ["ardoise", "ardoises"], "Une couverture en ardoises se dit souvent « ardoises » sans le mot couverture."),
    "fenetres": (0, ["double vitrage", "vantail", "vantaux", "oscillo battant", "oscillo-battant"],
                 "Un devis de fenêtre dit souvent « menuiserie PVC double vitrage 2 vantaux » sans le mot fenêtre."),
}

# Familles dont le libellé seul ne permet pas de trancher entre deux catégories : {famille: (catégories, raison)}
AMBIGUITES = {
    "plinthes": (["sols_durs", "menuiserie_int"], "Des plinthes peuvent être carrelées (sols) ou en bois (menuiseries intérieures) : le libellé ne dit pas la matière."),
    "plomberie_reseaux": (["plomberie", "cvc"], "Un réseau en cuivre ou multicouche peut desservir les sanitaires comme le chauffage : le libellé ne le dit pas."),
}
# … sauf si le libellé contient l'un de ces mots, qui désignent sans doute possible la plomberie sanitaire
LEVEES_AMBIGUITE = {
    "plomberie_reseaux": ["ef", "ec", "eau froide", "eau chaude sanitaire", "ecs", "evacuation", "evacuations", "eu", "ev",
                          "eaux usees", "eaux vannes", "sanitaire", "sanitaires", "alimentation", "alimentations", "nourrice", "nourrices", "pvc"],
}


def _apply_phase2() -> list:
    out = []
    for fid, label, lot, groups, excl in FAMILIES:
        groups = [list(g) for g in groups]
        if fid in SYNONYMES_PHASE2:
            i, words, _ = SYNONYMES_PHASE2[fid]
            groups[i] = groups[i] + words
        if fid in EXCLUSIONS_PHASE2:
            excl = list(excl) + EXCLUSIONS_PHASE2[fid][0]
        out.append((fid, label, lot, groups, excl))
    return [f[:5] for f in FAMILIES_PHASE2] + out


ALL_FAMILIES = _apply_phase2()


def has(n: str, kw: str) -> bool:
    """Mot ou expression `kw` présent dans le texte normalisé `n` (pluriel en s / x accepté)."""
    kw = norm(kw)
    return re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?:s|x)?(?![a-z0-9])", n) is not None


# Mots trop vagues pour désigner à eux seuls une prestation (« tableau » récapitulatif, « porte » de quoi…) : une famille
# reconnue par ces seuls mots reçoit un score réduit (FAIBLE) et ne peut pas être classée sans validation.
MOTS_FAIBLES = {"tableau", "pc", "porte", "portes", "spot", "spots", "applique", "protection", "proteger", "reseau", "depose",
                "deposer", "dalle", "ballon", "store", "stores", "baie", "panne", "pannes", "colle", "ventilation", "coffret",
                "alimentation", "evacuation", "tuyau", "canalisation", "mur", "murs", "enduit", "transport", "livraison"}
FAIBLE = 0.6


def families_detail(designation: str, details: str = "") -> list[dict]:
    """Toutes les familles reconnues, de la plus spécifique à la moins spécifique, avec les mots trouvés.
    Score de la 1.1 : 0,55 + 0,2 par groupe satisfait (plafonné à 1) ; un groupe trouvé seulement dans les détails compte 0,6.
    Phase 2 : score ramené à 0,6 si tous les mots trouvés sont vagues (MOTS_FAIBLES)."""
    n = norm(designation)
    nd = norm(designation + " " + details)
    found = []
    for fid, label, lot, groups, excl in ALL_FAMILIES:
        if any(has(n, e) for e in excl):
            continue
        hits, mots = 0.0, []
        for g in groups:
            k = next((k for k in g if has(n, k)), None)
            if k:
                hits += 1
                mots.append(k)
            elif any(has(nd, k) for k in g):
                hits += 0.6
            else:
                hits = -1
                break
        if hits <= 0:
            continue
        score = min(1.0, 0.55 + 0.2 * len(groups) * (hits / len(groups)))
        faible = bool(mots) and all(norm(m) in MOTS_FAIBLES for m in mots)
        found.append({"id": fid, "libelle": label, "categorie": lot, "score": FAIBLE if faible else score, "mots": mots,
                      "faible": faible})
    found.sort(key=lambda f: -f["score"])
    return found


def families_of(designation: str, details: str = "") -> list[tuple[str, str, str, float]]:
    """(id, libellé, catégorie, score) de chaque famille reconnue, de la plus spécifique à la moins spécifique."""
    return [(f["id"], f["libelle"], f["categorie"], f["score"]) for f in families_detail(designation, details)]


# Intitulés de lot génériques qui couvrent plusieurs catégories (phase 2)
INTITULES_GENERIQUES = {"revetements de sols": ["sols_durs", "sols_souples"], "revetements de sol": ["sols_durs", "sols_souples"],
                        "revetement de sol": ["sols_durs", "sols_souples"], "sols": ["sols_durs", "sols_souples"]}


def lot_categories(label: str) -> list[str]:
    """Catégories désignées par l'intitulé d'un lot (« Charpente – couverture » → charpente et couverture ;
    « Revêtements de sols » → sols durs et sols souples)."""
    n = norm(label)
    n = re.sub(r"^(lot|chapitre)\s*(n[o°]?)?\s*\w{1,3}\s*[-:.]?\s*", "", n)
    cats = [cat for cat, kws in LOT_KEYWORDS if any(has(n, k) for k in kws)]
    for k, extra in INTITULES_GENERIQUES.items():
        if has(n, k):
            cats += [c for c in extra if c not in cats]
    return cats


def detect_scope(designation: str, details: str = "") -> str:
    n = norm(designation + " " + details)
    for code, pats in SCOPE_PATTERNS:
        if any(re.search(p, n) for p in pats):
            return code
    if re.match(r"^(fourniture|livraison)\b", n) and not re.search(r"\b(pose|poser|installation|mise en oeuvre|fixation)\b", n):
        return "F"
    if re.match(r"^(pose|mise en oeuvre)\b", n) and "fourniture" not in n:
        return "P"
    return ""
