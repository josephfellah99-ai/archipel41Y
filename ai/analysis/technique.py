"""Comparabilité technique des offres et confrontation au CCTP (phase 3).

Ce module complète ``ai/document_analysis/comparator.py`` sans le remplacer. Le comparateur apparie les lignes des offres
entre elles et avec la DPGF ; ce module vérifie ensuite que les lignes appariées décrivent bien la même prestation.
Deux intitulés semblables ne suffisent pas : épaisseur, matériau, mode de pose, performances et unité sont contrôlés.

Principes, tous vérifiés par les tests :
- seul ce qui est écrit est lu. Aucune conductivité λ, aucune résistance thermique R, aucune norme ni aucun DTU n'est
  supposé ou complété à partir d'une valeur « usuelle » ;
- R = e / λ n'est calculé que si l'épaisseur ET la conductivité sont écrites pour le même produit. Le résultat est marqué
  « calculé », jamais « certifié » ;
- la résistance thermique d'un isolant n'est pas la performance de la paroi : la limite est rappelée à chaque calcul ;
- un écart à une prescription n'est jamais une non-conformité définitive lorsqu'une équivalence de performance reste
  possible. Il devient une demande de clarification rédigée. Seule une solution que le CCTP exclut expressément, ou une
  performance écrite inférieure au minimum prescrit, devient une « non-conformité présumée », toujours à confirmer par
  une personne.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from ai.document_analysis.comparator import similarity, tokens
from ai.document_analysis.numbers import fold, normalize_unit, parse_number
from ai.document_analysis.values import LABELS, by_kind, extract_values

VERSION = "phase3-1"

# --------------------------------------------------------------------------- paramètres (affichés dans l'analyse)
TOLERANCE_COHERENCE_R = 0.05     # écart admis entre R annoncé et e / λ avant de signaler une incohérence apparente
LAMBDA_PLAUSIBLE = (0.01, 1.0)   # garde-fou de lecture (W/m.K) : hors de cette plage, la valeur lue est à vérifier
POIDS_NON_COMPARABLE = 0.10      # part du montant médian du lot au-delà de laquelle le lot entier est « non comparable »
SEUIL_RAPPROCHEMENT_CCTP = 0.30  # similarité minimale entre un article du CCTP et une ligne d'offre
FORFAITS = {"ft", "ens"}
Q_PERFORMANCE = ("Préciser la résistance thermique R (m².K/W) et la conductivité λ (W/m.K) de l'isolant proposé, "
                 "avec la fiche technique du produit.")

PARAMETRES = {
    "tolerance_coherence_r": TOLERANCE_COHERENCE_R,
    "lambda_plausible": list(LAMBDA_PLAUSIBLE),
    "poids_non_comparable": POIDS_NON_COMPARABLE,
    "seuil_rapprochement_cctp": SEUIL_RAPPROCHEMENT_CCTP,
}

# --------------------------------------------------------------------------- lexique technique
# Familles de matériaux : un sous-type (laine de verre) est compatible avec sa famille (laine minérale).
MATERIAUX: list[tuple[str, str, str, str]] = [
    # (identifiant, famille, libellé, motif sur texte replié)
    ("laine_verre", "laine_minerale", "laine de verre", r"\blaine\s+de\s+verre\b|\bldv\b"),
    ("laine_roche", "laine_minerale", "laine de roche", r"\blaine\s+de\s+roche\b|\bldr\b"),
    ("laine_minerale", "laine_minerale", "laine minérale", r"\blaines?\s+minerales?\b|\blm\b"),
    ("laine_soufflee", "laine_minerale", "laine soufflée", r"\blaine\s+souffl[e]e\b"),
    ("fibre_bois", "biosource", "fibre de bois", r"\bfibres?\s+de\s+bois\b|\blaine\s+de\s+bois\b"),
    ("ouate", "biosource", "ouate de cellulose", r"\bouate\b"),
    ("chanvre", "biosource", "chanvre", r"\bchanvre\b"),
    ("lin", "biosource", "lin", r"\blaine\s+de\s+lin\b|\bisolant\s+lin\b"),
    ("coton", "biosource", "coton recyclé", r"\bcoton\b|\bmetisse\b"),
    ("liege", "biosource", "liège", r"\bliege\b"),
    ("biosource", "biosource", "isolant biosourcé", r"\bbio\s*-?\s*sources?\b"),
    ("pse", "polystyrene_expanse", "polystyrène expansé (PSE)", r"\bpse\b|\bpolystyrene\s+expanse\b"),
    ("xps", "polystyrene_extrude", "polystyrène extrudé (XPS)", r"\bxps\b|\bpsx\b|\bpolystyrene\s+extrude\b"),
    ("pu", "polyurethane", "polyuréthane (PU / PIR)", r"\bpolyurethane\b|\bpolyisocyanurate\b|\bpir\b"),
    # menuiseries
    ("pvc", "pvc", "PVC", r"\bpvc\b"),
    ("aluminium", "aluminium", "aluminium", r"\balu(?:minium)?\b"),
    ("bois_menuiserie", "bois", "bois", r"\b(?:menuiserie|fenetre|porte|chassis|bloc)\b[^.;]{0,40}\bbois\b|\bbois\s+(?:massif|lamelle)"),
    ("mixte", "mixte", "mixte bois / aluminium", r"\bmixte\b|\bbois\s*/\s*alu"),
]
FAMILLES_MATERIAUX = {
    "laine_minerale": "laine minérale", "biosource": "isolant biosourcé", "polystyrene_expanse": "polystyrène expansé",
    "polystyrene_extrude": "polystyrène extrudé", "polyurethane": "polyuréthane", "pvc": "PVC", "aluminium": "aluminium",
    "bois": "bois", "mixte": "mixte bois / aluminium",
}
POSES: list[tuple[str, str, str]] = [
    ("ossature", "sur ossature métallique",
     r"\bossatures?\b|\bsur\s+rails?\b|\bmontants?\b|\bfourrures?\b|\bm\s?48\b|\b48\s*/\s*35\b|\bappuis?\s+intermediaires?\b"),
    ("colle", "collé", r"\bcolles?\b|\bplots?\s+de\s+colle\b|\bcomplexe\s+(?:de\s+)?doublage\b"),
]
PAREMENTS: list[tuple[str, str, str]] = [
    ("hydrofuge", "plaque hydrofuge", r"\bhydrofuges?\b|\bba\s?13\s*h\b|\bh1\b"),
    ("haute_durete", "plaque haute dureté", r"\bhaute\s+durete\b|\bthd\b"),
    ("feu", "plaque feu", r"\bplaques?\s+feu\b|\bba\s?13\s*f\b|\bdf\b"),
    ("ba13", "plaque de plâtre BA13", r"\bba\s?13\b|\bplaques?\s+de\s+platre\b|\bplaque\s+12[,.]5\b"),
]
ACCESSOIRES: list[tuple[str, str, str]] = [
    ("pare_vapeur", "pare-vapeur", r"\bpare\s*-?\s*vapeur\b|\bfrein\s*-?\s*vapeur\b|\bmembrane\s+d.etancheite\s+a\s+l.air\b"),
    ("bandes_joints", "bandes et joints", r"\bbandes?\b|\bjoints?\b"),
    ("corniere", "cornières et accessoires", r"\bcornieres?\b|\bsuspentes?\b|\baccessoires?\b"),
]
FEU_RX = re.compile(r"\b(?:a2|b|c)\s*-\s*s\d\s*,?\s*d\d\b|\beuroclasse\s+[a-f]\d?\b|\bclass(?:e|ement)\s+m[0-4]\b")
EXCLUSION_RX = re.compile(r"\b(?:ne\s+sont\s+pas\s+admis|non\s+admis|pas\s+admis|interdits?|proscrits?|ne\s+sont\s+pas\s+autorises?"
                          r"|non\s+autorises?|exclus?)\b")

FAMILLES_OUVRAGE = {
    "isolation_doublage": "Isolation, doublage et cloisonnement",
    "menuiserie": "Menuiseries",
    "generique": "Prestation courante",
}
# Isolation : un terme d'isolation ou un isolant nommé. « Cloison » ou « plafond » seuls ne suffisent pas (une cloison
# de distribution ou une peinture de plafond n'ont pas de résistance thermique à comparer) ; une démolition non plus.
_ISOLATION_RX = re.compile(r"\bdoublages?\b|\bisol(?:ation|ant|antes?)s?\b|\blaines?\b|\bcontre\s*-?\s*cloisons?\b")
_DEMOLITION_RX = re.compile(r"\bdemoli|\bdepos(?:e|er)\b|\bcurage\b|\barrachage\b|\bevacuation\b|\bdesamiant")
_MENUISERIE_RX = re.compile(r"\bfenetres?\b|\bportes?\s*-?\s*fenetres?\b|\bbaies?\b|\bchassis\b|\bmenuiseries?\b|\bvitrages?\b")

# Les 13 points d'examen du cahier des charges (exemple « doublages ») : chacun est renseigné, non renseigné ou différent.
POINTS_ISOLATION = [
    ("cctp", "Prescription du CCTP"),
    ("performance_thermique", "Performance thermique"),
    ("lambda", "Conductivité λ du matériau"),
    ("r_thermique", "Résistance thermique R"),
    ("ossature", "Nature de l'ossature"),
    ("parement", "Plaques de parement"),
    ("accessoires", "Accessoires"),
    ("pose", "Conditions de pose"),
    ("acoustique", "Performances acoustiques"),
    ("feu", "Sécurité incendie"),
    ("surfaces", "Surfaces"),
    ("quantites", "Quantités"),
    ("perimetre", "Prestations incluses et exclues"),
]


def _f(text: str | None) -> str:
    return fold(text or "").replace("²", "2").replace("³", "3")


def _first(rules: list[tuple[str, str, str]], f: str) -> tuple[str, str, str] | None:
    for ident, label, rx in rules:
        m = re.search(rx, f)
        if m:
            return ident, label, m.group(0)
    return None


def famille_ouvrage(*textes: str) -> str:
    f = " ".join(_f(t) for t in textes if t)
    if _DEMOLITION_RX.search(f):
        return "generique"
    # La nature citée la première l'emporte : « doublage …, calfeutrement des menuiseries » reste un doublage ; la
    # menuiserie n'y est qu'une interface (phase 7). Une ligne qui ne cite qu'une seule nature est classée comme avant.
    m_men = _MENUISERIE_RX.search(f)
    pos_iso = [m.start() for m in [_ISOLATION_RX.search(f)] + [re.search(rx, f) for _, fam, _, rx in MATERIAUX
               if fam in ("laine_minerale", "biosource", "polystyrene_expanse", "polystyrene_extrude", "polyurethane")] if m]
    if m_men and (not pos_iso or m_men.start() < min(pos_iso)):
        return "menuiserie"
    if pos_iso:
        return "isolation_doublage"
    return "generique"


# --------------------------------------------------------------------------- caractéristiques d'une désignation
@dataclass
class Caracteristiques:
    texte: str
    valeurs: dict = field(default_factory=dict)       # kind → {valeur, unite, texte, affiche}
    materiau: dict | None = None                       # {id, famille, libelle, texte}
    pose: dict | None = None
    parement: dict | None = None
    accessoires: list = field(default_factory=list)
    feu: str | None = None
    r: dict | None = None                              # {valeur, origine: ecrit|calcule, detail}
    alertes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"texte": self.texte, "valeurs": self.valeurs, "materiau": self.materiau, "pose": self.pose,
                "parement": self.parement, "accessoires": self.accessoires, "feu": self.feu, "r": self.r,
                "alertes": self.alertes}


def resistance_thermique(epaisseur_mm: float, lambda_w_mk: float) -> float:
    """R = e / λ, en m².K/W, l'épaisseur étant donnée en millimètres. Fonction pure, sans arrondi normatif."""
    if epaisseur_mm <= 0 or lambda_w_mk <= 0:
        raise ValueError("Épaisseur et conductivité doivent être strictement positives.")
    return round((epaisseur_mm / 1000.0) / lambda_w_mk, 2)


def caracteristiques(texte: str | None) -> Caracteristiques:
    """Ce qu'une désignation écrit : valeurs techniques, matériau, pose, parement, accessoires. Rien n'est déduit."""
    texte = texte or ""
    f = _f(texte)
    c = Caracteristiques(texte=texte)
    for kind, tv in by_kind(extract_values(texte)).items():
        c.valeurs[kind] = {"valeur": tv.value, "unite": tv.unit, "texte": tv.text, "affiche": tv.display()}
    for ident, fam, label, rx in MATERIAUX:
        m = re.search(rx, f)
        if m:
            c.materiau = {"id": ident, "famille": fam, "libelle": label, "texte": m.group(0)}
            break
    p = _first(POSES, f)
    if p:
        c.pose = {"id": p[0], "libelle": p[1], "texte": p[2]}
    pa = _first(PAREMENTS, f)
    if pa:
        c.parement = {"id": pa[0], "libelle": pa[1], "texte": pa[2]}
    c.accessoires = [{"id": i, "libelle": lab, "texte": m.group(0)} for i, lab, rx in ACCESSOIRES if (m := re.search(rx, f))]
    fm = FEU_RX.search(f)
    if fm:
        c.feu = fm.group(0)
    elif "coupe_feu" in c.valeurs:
        c.feu = c.valeurs["coupe_feu"]["affiche"]
    # Résistance thermique : écrite, sinon calculée si e ET λ sont écrits
    lam = c.valeurs.get("lambda")
    ep = c.valeurs.get("epaisseur")
    if lam and not (LAMBDA_PLAUSIBLE[0] < float(lam["valeur"]) < LAMBDA_PLAUSIBLE[1]):
        c.alertes.append(f"Conductivité lue « {lam['texte']} » hors de la plage de lecture plausible "
                         f"({LAMBDA_PLAUSIBLE[0]} à {LAMBDA_PLAUSIBLE[1]} W/m.K) : valeur à vérifier, non utilisée.")
        lam = None
    calc = None
    if lam and ep:
        calc = resistance_thermique(float(ep["valeur"]), float(lam["valeur"]))
    if "r_thermique" in c.valeurs:
        rv = float(c.valeurs["r_thermique"]["valeur"])
        c.r = {"valeur": rv, "origine": "ecrit", "detail": f"R écrit : {c.valeurs['r_thermique']['texte']}"}
        if calc is not None and abs(calc - rv) / rv > TOLERANCE_COHERENCE_R:
            c.alertes.append(f"R annoncé ({_n(rv)} m².K/W) incohérent avec e / λ = {_n(ep['valeur'])} mm / {_n(lam['valeur'])} "
                             f"= {_n(calc)} m².K/W (écart supérieur à {int(TOLERANCE_COHERENCE_R * 100)} %).")
    elif calc is not None:
        c.r = {"valeur": calc, "origine": "calcule",
               "detail": f"R calculé = e / λ = {_n(ep['valeur'] / 1000)} m / {_n(lam['valeur'])} W/m.K = {_n(calc)} m².K/W"}
    return c


def _n(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace(".", ",")


# --------------------------------------------------------------------------- prescriptions du CCTP
_OPS = {"≥": ">=", ">=": ">=", ">": ">", "=": "=", ":": "=", "≤": "<=", "<=": "<=", "<": "<"}
_N = r"(\d+(?:[.,]\d+)?)"
_PRESCRIPTION_RX = [
    ("r_thermique", re.compile(rf"\b(?:resistance\s+thermique\s*(?:r\s*)?|r)\s*(≥|>=|>|≤|<=|<|=|:)?\s*(?:de\s+|d.au\s+moins\s+|au\s+moins\s+|minimum\s+)?{_N}"
                               r"(?!\s*(?:mm|cm|db|kg))")),
    ("lambda", re.compile(rf"(?:λ|\blambda|\bconductivite(?:\s+thermique)?)\s*(≥|>=|>|≤|<=|<|=|:)?\s*(?:de\s+|au\s+plus\s+|maximum\s+)?{_N}")),
    ("uw", re.compile(rf"\buw\s*(≥|>=|>|≤|<=|<|=|:)?\s*{_N}")),
    ("ug", re.compile(rf"\bug\s*(≥|>=|>|≤|<=|<|=|:)?\s*{_N}")),
    ("up", re.compile(rf"\bup\s*(≥|>=|>|≤|<=|<|=|:)?\s*{_N}")),
    ("acoustique", re.compile(rf"\b(?:rw|dnt,?a|ra)\s*(?:\(c\))?\s*(≥|>=|>|≤|<=|<|=|:)?\s*{_N}\s*db\b")),
]
_BETTER = {"r_thermique": "higher", "lambda": "lower", "uw": "lower", "ug": "lower", "up": "lower", "acoustique": "higher",
           "epaisseur": "higher", "coupe_feu": "higher"}
_UNITES = {"r_thermique": "m².K/W", "lambda": "W/m.K", "uw": "W/m².K", "ug": "W/m².K", "up": "W/m².K", "acoustique": "dB",
           "epaisseur": "mm", "coupe_feu": "min"}
_MOTS_MINI = re.compile(r"\b(?:au\s+moins|minimum|mini(?:mal(?:e)?)?|superieure?\s+ou\s+egale?\s+a)\b")
_MOTS_MAXI = re.compile(r"\b(?:au\s+plus|maximum|maxi(?:mal(?:e)?)?|inferieure?\s+ou\s+egale?\s+a)\b")


def _phrases(texte: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.;])\s+|\n+", texte or "") if p.strip()]


def prescriptions(article: dict) -> dict:
    """Prescriptions lisibles d'un article de CCTP : valeurs avec opérateur, matériau, pose, accessoires et solutions
    expressément exclues. Chaque prescription garde le texte exact d'où elle vient."""
    texte = " ".join(x for x in (article.get("title"), article.get("text")) if x)
    out = {"valeurs": [], "materiau": None, "pose": None, "accessoires": [], "parement": None, "exclusions": []}
    for phrase in _phrases(texte):
        f = _f(phrase)
        if EXCLUSION_RX.search(f):
            mat = next(({"id": i, "famille": fam, "libelle": lab} for i, fam, lab, rx in MATERIAUX if re.search(rx, f)), None)
            pose = _first(POSES, f)
            if mat or pose:
                out["exclusions"].append({"materiau": mat, "pose": {"id": pose[0], "libelle": pose[1]} if pose else None,
                                          "texte": phrase})
            continue
        seen = set()
        for kind, rx in _PRESCRIPTION_RX:
            for m in rx.finditer(f):
                v = parse_number(m.group(2))
                if v is None:
                    continue
                op = _OPS.get(m.group(1) or "", None)
                around = f[max(0, m.start() - 30): m.end() + 20]
                if op in (None, "="):
                    op = ">=" if _MOTS_MINI.search(around) else "<=" if _MOTS_MAXI.search(around) else op or "="
                if kind == "r_thermique" and not (0.1 <= float(v) <= 20):
                    continue
                out["valeurs"].append({"critere": kind, "libelle": LABELS.get(kind, kind), "operateur": op,
                                       "valeur": float(v), "unite": _UNITES.get(kind, ""), "texte": phrase})
                seen.add(kind)
        for kind, tv in by_kind(extract_values(phrase)).items():
            if kind in seen or kind in ("r_thermique", "lambda", "uw", "ug", "up", "acoustique") or isinstance(tv.value, str):
                continue
            around = f
            op = ">=" if _MOTS_MINI.search(around) else "<=" if _MOTS_MAXI.search(around) else "="
            out["valeurs"].append({"critere": kind, "libelle": LABELS.get(kind, kind), "operateur": op,
                                   "valeur": float(tv.value), "unite": tv.unit, "texte": phrase})
        if out["materiau"] is None:
            mat = next(({"id": i, "famille": fam, "libelle": lab, "texte": phrase} for i, fam, lab, rx in MATERIAUX if re.search(rx, f)), None)
            out["materiau"] = mat
        if out["pose"] is None and (p := _first(POSES, f)):
            out["pose"] = {"id": p[0], "libelle": p[1], "texte": phrase}
        if out["parement"] is None and (pa := _first(PAREMENTS, f)):
            out["parement"] = {"id": pa[0], "libelle": pa[1], "texte": phrase}
        for i, lab, rx in ACCESSOIRES:
            if i == "pare_vapeur" and re.search(rx, f) and not any(a["id"] == i for a in out["accessoires"]):
                out["accessoires"].append({"id": i, "libelle": lab, "texte": phrase})
    return out


def _satisfait(op: str, offre: float, prescrit: float) -> bool:
    return {">=": offre >= prescrit, ">": offre > prescrit, "<=": offre <= prescrit, "<": offre < prescrit,
            "=": abs(offre - prescrit) < 1e-9}[op]


def _op_txt(op: str) -> str:
    return {">=": "≥", ">": ">", "<=": "≤", "<": "<", "=": "="}[op]


ETATS_CCTP = {
    "conforme_apparent": "Conforme en apparence",
    "equivalence_possible": "Équivalence possible, à justifier",
    "a_clarifier": "À clarifier",
    "non_renseigne": "Non renseigné par l'offre",
    "non_conforme_presume": "Non-conformité présumée, à confirmer",
    "proposition_non_retrouvee": "Proposition non retrouvée dans l'offre",
    "non_evalue": "Non évalué automatiquement : à relire",
}
_GRAVITE = {"non_evalue": 0, "conforme_apparent": 0, "equivalence_possible": 1, "non_renseigne": 2, "a_clarifier": 2,
            "proposition_non_retrouvee": 3, "non_conforme_presume": 4}


def confronter(article: dict, ligne: dict | None, carac: Caracteristiques | None = None) -> dict:
    """Confronte un article du CCTP à la ligne d'une offre. ``ligne`` : {designation, page, line_id, code} ou None."""
    presc = prescriptions(article)
    src_presc = {"article": article.get("article"), "titre": article.get("title"), "page": article.get("page"),
                 "document_id": article.get("document_id")}
    if ligne is None:
        return {"prescription": src_presc, "proposition": None, "etat": "proposition_non_retrouvee",
                "controles": [], "prescriptions": presc,
                "questions": [f"Indiquer la ligne de votre offre qui répond à l'article {article.get('article')} du CCTP "
                              f"(« {article.get('title')} »), ou confirmer que cette prestation n'est pas comprise."]}
    c = carac or caracteristiques(ligne.get("designation"))
    controles: list[dict] = []
    questions: list[str] = []

    def add(critere, etat, prescrit, propose, ecart=None, explication="", question=None):
        controles.append({"critere": critere, "etat": etat, "libelle_etat": ETATS_CCTP[etat], "prescrit": prescrit,
                          "propose": propose, "ecart": ecart, "explication": explication})
        if question and question not in questions:
            questions.append(question)

    r_prescrit = next((v for v in presc["valeurs"] if v["critere"] == "r_thermique"), None)
    for v in presc["valeurs"]:
        k = v["critere"]
        prescrit_txt = f"{v['libelle']} {_op_txt(v['operateur'])} {_n(v['valeur'])} {v['unite']}".strip()
        if k == "r_thermique":
            offre = c.r["valeur"] if c.r else None
            origine = c.r["origine"] if c.r else None
            propose_txt = (f"R = {_n(offre)} m².K/W, {'écrit' if origine == 'ecrit' else 'calculé e / λ'}" if offre is not None else None)
        else:
            ov = c.valeurs.get(k)
            offre = float(ov["valeur"]) if ov and not isinstance(ov["valeur"], str) else None
            origine = "ecrit"
            propose_txt = (f"{v['libelle']} {ov['affiche']} {ov['unite']}".strip() if ov else None)
        if offre is None:
            if k == "r_thermique" and "epaisseur" in c.valeurs:
                add(k, "a_clarifier", prescrit_txt, f"épaisseur {c.valeurs['epaisseur']['affiche']} mm, R et λ non écrits",
                    explication="L'épaisseur seule ne permet pas de connaître la résistance thermique : R dépend de la "
                                "conductivité λ du produit, que l'offre ne donne pas.",
                    question=Q_PERFORMANCE)
            else:
                add(k, "non_renseigne", prescrit_txt, None, explication="L'offre n'écrit pas cette caractéristique.",
                    question=f"Préciser la valeur proposée pour : {v['libelle'].lower()} (prescription : {prescrit_txt}).")
            continue
        ecart = round(offre - v["valeur"], 3)
        ecart_pct = round(ecart / v["valeur"], 3) if v["valeur"] else None
        e = {"valeur": ecart, "unite": v["unite"], "pourcentage": ecart_pct, "calcul": f"{_n(offre)} − {_n(v['valeur'])}"}
        if _satisfait(v["operateur"], offre, v["valeur"]):
            add(k, "conforme_apparent", prescrit_txt, propose_txt, e,
                explication=("Valeur calculée à partir de l'épaisseur et de la conductivité écrites : à confirmer par la "
                             "fiche technique." if origine == "calcule" else "Valeur écrite dans l'offre."))
            continue
        superieur = (offre > v["valeur"]) == (_BETTER.get(k) == "higher")
        if v["operateur"] == "=" and superieur:
            add(k, "conforme_apparent", prescrit_txt, propose_txt, e,
                explication="Valeur supérieure à la prescription : prestation plus performante que demandée. "
                            "Vérifier que ce surcroît est utile et n'a pas d'incidence sur l'encombrement.")
            continue
        if k == "epaisseur" and r_prescrit:
            r_ok = c.r is not None and _satisfait(r_prescrit["operateur"], c.r["valeur"], r_prescrit["valeur"])
            if c.r is not None and c.r["origine"] == "ecrit" and not r_ok:
                add(k, "a_clarifier", prescrit_txt, propose_txt, e,
                    explication="Épaisseur inférieure à la prescription ; la résistance thermique écrite est elle aussi "
                                "inférieure au minimum (voir le contrôle de R).")
            elif r_ok:
                add(k, "equivalence_possible", prescrit_txt, propose_txt, e,
                    explication="Épaisseur différente, mais la résistance thermique prescrite est atteinte : la performance "
                                "thermique paraît équivalente. Vérifier l'encombrement et les autres performances.")
            else:
                add(k, "equivalence_possible", prescrit_txt, propose_txt, e,
                    explication="Épaisseur inférieure à la prescription. Une équivalence de performance reste possible si "
                                "le produit a une conductivité plus faible : elle doit être démontrée.",
                    question="Justifier l'équivalence de performance de l'épaisseur proposée (résistance thermique R, "
                             "conductivité λ, fiche technique).")
            continue
        if k in ("r_thermique", "uw", "ug", "up", "acoustique", "coupe_feu") and v["operateur"] != "=":
            if origine == "calcule":
                add(k, "a_clarifier", prescrit_txt, propose_txt, e,
                    explication="La valeur calculée e / λ est inférieure à la prescription. Le calcul ne remplace pas la "
                                "valeur certifiée du produit : à vérifier avant toute conclusion.",
                    question="Communiquer la valeur certifiée de la résistance thermique du produit proposé.")
            else:
                add(k, "non_conforme_presume", prescrit_txt, propose_txt, e,
                    explication="La performance écrite dans l'offre est inférieure au minimum prescrit. Non-conformité "
                                "présumée, à confirmer par le maître d'œuvre avant toute décision.",
                    question=f"Confirmer la performance proposée ({propose_txt}) et indiquer comment la prescription "
                             f"« {prescrit_txt} » sera respectée.")
            continue
        add(k, "a_clarifier", prescrit_txt, propose_txt, e, explication="Valeur différente de la prescription.",
            question=f"Expliquer l'écart entre la valeur proposée ({propose_txt}) et la prescription ({prescrit_txt}).")

    # matériau
    exclu = None
    for ex in presc["exclusions"]:
        mat_ok = ex["materiau"] is None or (c.materiau and c.materiau["famille"] == ex["materiau"]["famille"])
        pose_ok = ex["pose"] is None or (c.pose and c.pose["id"] == ex["pose"]["id"])
        mat_inconnu = ex["materiau"] is not None and c.materiau is None
        pose_inconnue = ex["pose"] is not None and c.pose is None
        if mat_ok and pose_ok and not mat_inconnu and not pose_inconnue:
            exclu = ex
            add("exclusion", "non_conforme_presume", ex["texte"], c.texte,
                explication="L'offre propose une solution que le CCTP exclut expressément. Non-conformité présumée, "
                            "à confirmer par le maître d'œuvre.",
                question=f"Le CCTP indique : « {ex['texte'].rstrip('.')} ». Proposer une solution conforme ou confirmer la variante "
                         "en la signalant comme telle.")
        elif (ex["materiau"] and c.materiau and c.materiau["famille"] == ex["materiau"]["famille"] and pose_inconnue) or \
                (ex["pose"] and c.pose and c.pose["id"] == ex["pose"]["id"] and mat_inconnu):
            add("exclusion", "a_clarifier", ex["texte"], c.texte,
                explication="L'offre correspond en partie à une solution exclue par le CCTP ; le reste n'est pas précisé.",
                question=f"Le CCTP indique : « {ex['texte'].rstrip('.')} ». Préciser le matériau et le mode de pose proposés.")
    pm = presc["materiau"]
    if pm and not exclu:
        if c.materiau is None:
            add("materiau", "non_renseigne", pm["libelle"], None, explication="L'offre ne précise pas le matériau.",
                question=f"Préciser le matériau proposé (le CCTP prescrit : {pm['libelle']}).")
        elif c.materiau["famille"] == pm["famille"]:
            add("materiau", "conforme_apparent", pm["libelle"], c.materiau["libelle"], explication="Même famille de matériau.")
        else:
            add("materiau", "equivalence_possible", pm["libelle"], c.materiau["libelle"],
                explication="Matériau différent de la prescription. Une équivalence reste possible si les performances "
                            "prescrites (thermique, acoustique, réaction au feu) sont démontrées.",
                question=f"Justifier l'équivalence du matériau proposé ({c.materiau['libelle']}) avec la prescription "
                         f"({pm['libelle']}) : résistance thermique, performances acoustiques, réaction au feu, fiche technique.")
    isolation = famille_ouvrage(article.get("title") or "", article.get("text") or "") == "isolation_doublage"
    pp = presc["pose"] if isolation else None  # le mode de pose ne se compare que pour un doublage ou une isolation
    if pp and not exclu:
        if c.pose is None:
            add("pose", "non_renseigne", pp["libelle"], None, explication="L'offre ne précise pas le mode de pose.",
                question=f"Préciser le mode de pose (le CCTP prescrit : {pp['libelle']}).")
        elif c.pose["id"] == pp["id"]:
            add("pose", "conforme_apparent", pp["libelle"], c.pose["libelle"], explication="Même mode de pose.")
        else:
            add("pose", "a_clarifier", pp["libelle"], c.pose["libelle"], explication="Mode de pose différent de la prescription.",
                question=f"Expliquer le mode de pose proposé ({c.pose['libelle']}) au regard de la prescription ({pp['libelle']}).")
    ppar = presc["parement"]
    if ppar:
        if c.parement is None:
            add("parement", "non_renseigne", ppar["libelle"], None, explication="L'offre ne précise pas la plaque de parement.",
                question=f"Préciser la plaque de parement proposée (le CCTP prescrit : {ppar['libelle']}).")
        elif c.parement["id"] == ppar["id"] or ppar["id"] == "ba13":
            add("parement", "conforme_apparent", ppar["libelle"], c.parement["libelle"], explication="Parement mentionné.")
        else:
            add("parement", "equivalence_possible", ppar["libelle"], c.parement["libelle"],
                explication="Plaque de parement différente de la prescription : vérifier qu'elle convient à l'usage du local.",
                question=f"Justifier la plaque de parement proposée ({c.parement['libelle']}) au regard de la prescription "
                         f"({ppar['libelle']}).")
    for acc in (presc["accessoires"] if isolation else []):
        if any(a["id"] == acc["id"] for a in c.accessoires):
            add("accessoires", "conforme_apparent", acc["libelle"], acc["libelle"], explication="Accessoire mentionné.")
        else:
            add("accessoires", "non_renseigne", acc["libelle"], None, explication="Accessoire prescrit non mentionné dans l'offre.",
                question=f"Confirmer que le {acc['libelle']} prescrit est compris dans le prix.")
    for a in c.alertes:
        add("coherence", "a_clarifier", None, c.texte, explication=a,
            question="Vérifier la cohérence entre l'épaisseur, la conductivité et la résistance thermique annoncées.")
    etat = max((x["etat"] for x in controles), key=lambda s: _GRAVITE[s], default="conforme_apparent")
    if etat == "non_renseigne":
        etat = "a_clarifier"  # au niveau de l'article : une information manque, elle est demandée
    if not controles:
        # Rien de vérifiable n'a été lu : l'article reste à relire par une personne. Aucune question n'est adressée à
        # l'entreprise sur ce seul motif (l'outil ne demande pas ce qu'il n'a pas su lire).
        etat = "non_evalue"
    return {"prescription": src_presc, "proposition": {"line_id": ligne.get("line_id"), "designation": c.texte,
                                                       "page": ligne.get("page"), "code": ligne.get("code")},
            "etat": etat, "controles": controles, "prescriptions": presc, "questions": questions}


def rapprocher_article(article: dict, lignes: list[dict]) -> tuple[dict | None, float]:
    """Ligne d'une offre qui répond à un article du CCTP : même numéro (code de DPGF repris), sinon libellé le plus proche."""
    num = (article.get("article") or "").strip()
    for ln in lignes:
        if num and (ln.get("code") or "").strip() == num:
            return ln, 1.0
    title = article.get("title") or ""
    head = (article.get("text") or "")[:220]
    best, score = None, 0.0
    tt = tokens(title) | tokens(head)
    for ln in lignes:
        s = max(similarity(title, ln["designation"]), similarity(head, ln["designation"]) * 0.9)
        # indice supplémentaire : le matériau ou la nature d'ouvrage cités par l'article se retrouvent dans la ligne
        if tt & tokens(ln["designation"]) and famille_ouvrage(title, head) == famille_ouvrage(ln["designation"]) != "generique":
            s = max(s, 0.35)
        if s > score:
            best, score = ln, s
    return (best, round(score, 2)) if score >= SEUIL_RAPPROCHEMENT_CCTP else (None, round(score, 2))


# --------------------------------------------------------------------------- comparabilité d'une ligne du comparatif
VERDICTS = {
    "comparable": "Comparable",
    "comparable_sous_reserve": "Comparable sous réserve",
    "non_comparable_en_l_etat": "Non comparable en l'état",
    "non_applicable": "Une seule offre chiffre ce poste",
}


def _hors_majorite(valeurs: dict) -> list:
    """Offres dont la valeur s'écarte de celle d'une majorité stricte ; sans majorité stricte, toutes les offres."""
    connues = [v for v in valeurs.values() if v is not None]
    if connues:
        top = max(set(connues), key=connues.count)
        if connues.count(top) * 2 > len(valeurs):
            return [q for q, v in valeurs.items() if v != top]
    return list(valeurs)


def _motif(code, libelle, bloquant, detail, questions=None):
    return {"code": code, "libelle": libelle, "bloquant": bloquant, "detail": detail, "questions": questions or {}}


def comparer_ligne(row: dict, offres: list[dict], noms: dict[str, str]) -> dict:
    """Comparabilité technique d'une ligne appariée. ``offres`` : [{quote_id, designation, unit, page, line_id}] des
    cellules chiffrées. Retourne verdict, motifs, caractéristiques par offre et questions par offre."""
    caracs = {o["quote_id"]: caracteristiques(o.get("designation")) for o in offres}
    fam = famille_ouvrage(row.get("designation") or "", *[o.get("designation") or "" for o in offres])
    motifs: list[dict] = []
    if len(offres) < 2:
        return {"verdict": "non_applicable", "libelle": VERDICTS["non_applicable"], "famille": fam,
                "motifs": [], "caracteristiques": {k: v.to_dict() for k, v in caracs.items()}}

    def vals(get):
        return {qid: get(c) for qid, c in caracs.items()}

    def detail(d):
        return [{"quote_id": q, "entreprise": noms.get(q, q), "valeur": v} for q, v in d.items()]

    # unité
    unites = {o["quote_id"]: normalize_unit(o.get("unit")) for o in offres}
    u_set = {u for u in unites.values() if u and u not in FORFAITS}
    if len(u_set) > 1:
        motifs.append(_motif("unite", "Unités différentes : les quantités et les prix unitaires ne se comparent pas directement",
                             True, detail({q: next((o.get("unit") for o in offres if o["quote_id"] == q), None) for q in unites}),
                             {q: "Exprimer le prix dans l'unité de la référence (ou donner la conversion utilisée)." for q in unites}))
    # résistance thermique / épaisseur / matériau (isolation)
    r = vals(lambda c: c.r["valeur"] if c.r else None)
    r_connus = {q: v for q, v in r.items() if v is not None}
    ep = vals(lambda c: c.valeurs.get("epaisseur", {}).get("valeur"))
    mat = vals(lambda c: c.materiau["famille"] if c.materiau else None)
    mat_lib = vals(lambda c: c.materiau["libelle"] if c.materiau else None)
    pose = vals(lambda c: c.pose["id"] if c.pose else None)
    pose_lib = vals(lambda c: c.pose["libelle"] if c.pose else None)
    tout_r = len(r_connus) == len(caracs)
    q_perf = Q_PERFORMANCE
    if fam == "isolation_doublage":
        ep_set = {v for v in ep.values() if v is not None}
        mat_set = {v for v in mat.values() if v is not None}
        if len(mat_set) > 1:
            motifs.append(_motif("materiau", "Matériaux de familles différentes", not tout_r, detail(mat_lib),
                                 # R connu partout : seule l'offre qui s'écarte de la majorité justifie son matériau ;
                                 # sinon les données manquent pour toutes et la précision est demandée à chacune
                                 ({q: "Justifier les performances du matériau proposé (thermique, acoustique, réaction au feu)."
                                   for q in _hors_majorite(mat)} if tout_r else
                                  {q: "Préciser les performances acoustiques et la réaction au feu du matériau proposé." for q in caracs})))
        elif any(v is None for v in mat.values()):
            motifs.append(_motif("materiau_non_precise", "Matériau non précisé par au moins une offre", not tout_r, detail(mat_lib),
                                 {q: "Préciser la nature de l'isolant proposé." for q, v in mat.items() if v is None}))
        if len(ep_set) > 1:
            motifs.append(_motif("epaisseur", "Épaisseurs différentes" + (" : la comparaison se fait sur la résistance thermique"
                                                                         if tout_r else " et résistance thermique inconnue"),
                                 not tout_r, detail({q: (f"{_n(v)} mm" if v is not None else None) for q, v in ep.items()}),
                                 {} if tout_r else {q: q_perf for q in caracs if r[q] is None}))
        if not tout_r:
            if len(ep_set) > 1 or len(mat_set) > 1 or any(v is None for v in ep.values()):
                motifs.append(_motif("performance", "Performance thermique non renseignée : l'équivalence des offres ne peut "
                                     "pas être établie", True,
                                     detail({q: (f"R {_n(v)} m².K/W" if v is not None else None) for q, v in r.items()}),
                                     {q: q_perf for q in caracs if r[q] is None}))
            else:
                motifs.append(_motif("performance", "Performance thermique non renseignée par au moins une offre", False,
                                     detail({q: (f"R {_n(v)} m².K/W" if v is not None else None) for q, v in r.items()}),
                                     {q: q_perf for q in caracs if r[q] is None}))
        elif len(set(r_connus.values())) > 1:
            motifs.append(_motif("r_different", "Résistances thermiques différentes : prestations de niveaux différents",
                                 False, detail({q: f"R {_n(v)} m².K/W ({caracs[q].r['origine']})" for q, v in r.items()}),
                                 {}))
        pose_set = {v for v in pose.values() if v is not None}
        if len(pose_set) > 1:
            motifs.append(_motif("pose", "Modes de pose différents (systèmes différents)", True, detail(pose_lib),
                                 {q: "Confirmer le mode de pose et détailler le système (ossature, fixations, parement)."
                                  for q in _hors_majorite(pose)}))
        elif pose_set and any(v is None for v in pose.values()):
            motifs.append(_motif("pose_non_precisee", "Mode de pose non précisé par au moins une offre", False, detail(pose_lib),
                                 {q: "Préciser le mode de pose (collé ou sur ossature)." for q, v in pose.items() if v is None}))
        par = vals(lambda c: c.parement["libelle"] if c.parement else None)
        if len({v for v in par.values() if v}) > 1:
            motifs.append(_motif("parement", "Plaques de parement différentes", False, detail(par),
                                 {q: "Préciser le type de plaque de parement (standard, hydrofuge, haute dureté, feu)." for q in caracs}))
        for k, lib, q_txt in (("acoustique", "Performances acoustiques", "Préciser la performance acoustique du système proposé."),):
            av = vals(lambda c: c.valeurs.get(k, {}).get("affiche"))
            if any(av.values()) and not all(av.values()):
                motifs.append(_motif(k, f"{lib} renseignées par une partie des offres seulement", False, detail(av),
                                     {q: q_txt for q, v in av.items() if not v}))
        fv = vals(lambda c: c.feu)
        if any(fv.values()) and not all(fv.values()):
            motifs.append(_motif("feu", "Réaction ou résistance au feu renseignée par une partie des offres seulement", False,
                                 detail(fv), {q: "Préciser le classement de réaction au feu du système proposé." for q, v in fv.items() if not v}))
    else:
        # Autres ouvrages : toute caractéristique de performance écrite différemment empêche la comparaison directe.
        kinds = set().union(*[set(c.valeurs) for c in caracs.values()]) - {"dimensions"}
        for k in sorted(kinds):
            vv = vals(lambda c, k=k: c.valeurs.get(k, {}).get("affiche"))
            distincts = {v for v in vv.values() if v is not None}
            if len(distincts) > 1:
                motifs.append(_motif(k, f"{LABELS.get(k, k)} différente selon les offres", True, detail(vv),
                                     {q: f"Confirmer la caractéristique proposée ({LABELS.get(k, k).lower()}) ou chiffrer celle de la référence."
                                      for q in caracs}))
            elif any(v is None for v in vv.values()):
                motifs.append(_motif(k, f"{LABELS.get(k, k)} non précisée par au moins une offre", False, detail(vv),
                                     {q: f"Préciser la caractéristique proposée : {LABELS.get(k, k).lower()}." for q, v in vv.items() if v is None}))
        mset = {v for v in mat.values() if v}
        if len(mset) > 1:
            motifs.append(_motif("materiau", "Matériaux différents", True, detail(mat_lib),
                                 {q: "Confirmer le matériau proposé et ses performances." for q in caracs}))
    for q, c in caracs.items():
        for a in c.alertes:
            motifs.append(_motif("coherence", a, False, detail({q: c.texte}),
                                 {q: "Vérifier la cohérence entre épaisseur, conductivité et résistance thermique annoncées."}))
    verdict = ("non_comparable_en_l_etat" if any(m["bloquant"] for m in motifs)
               else "comparable_sous_reserve" if motifs else "comparable")
    return {"verdict": verdict, "libelle": VERDICTS[verdict], "famille": fam, "motifs": motifs,
            "caracteristiques": {k: v.to_dict() for k, v in caracs.items()}}


def points_examen(row: dict, offres: list[dict], comp: dict, cctp: list[dict], quotes: dict[str, dict]) -> dict:
    """Les 13 points d'examen pour une ligne d'isolation ou de doublage : pour chaque offre, ce qui est écrit, avec la source."""
    out = {}
    for o in offres:
        q = o["quote_id"]
        c = comp["caracteristiques"].get(q) or caracteristiques(o.get("designation")).to_dict()
        qd = quotes.get(q, {})
        conf = next((x for x in cctp if (x.get("proposition") or {}).get("line_id") == o.get("line_id")), None)
        pts = {
            "cctp": (f"Article {conf['prescription']['article']} (p. {conf['prescription']['page'] or 'n.c.'}) : "
                     f"{ETATS_CCTP[conf['etat']].lower()}" if conf else None),
            "performance_thermique": (f"R {_n(c['r']['valeur'])} m².K/W" if c["r"] else None),
            "lambda": (f"λ {c['valeurs']['lambda']['affiche']} W/m.K" if "lambda" in c["valeurs"] else None),
            "r_thermique": (c["r"]["detail"] if c["r"] else None),
            "ossature": (c["pose"]["texte"] if c["pose"] and c["pose"]["id"] == "ossature" else None),
            "parement": (c["parement"]["libelle"] if c["parement"] else None),
            "accessoires": (", ".join(a["libelle"] for a in c["accessoires"]) or None),
            "pose": (c["pose"]["libelle"] if c["pose"] else None),
            "acoustique": (c["valeurs"]["acoustique"]["affiche"] + " dB" if "acoustique" in c["valeurs"] else None),
            "feu": c["feu"],
            "surfaces": (f"{_n(o['quantity'])} {o.get('unit') or ''}".strip() if o.get("quantity") is not None and normalize_unit(o.get("unit")) == "m2" else None),
            "quantites": (f"{_n(o['quantity'])} {o.get('unit') or ''}".strip() if o.get("quantity") is not None else None),
            "perimetre": ("; ".join(qd.get("exclusions") or []) or None) if (qd.get("exclusions") or qd.get("reserves")) else None,
        }
        out[q] = [{"point": k, "libelle": lab, "valeur": pts[k], "renseigne": pts[k] is not None,
                   "source": {"line_id": o.get("line_id"), "page": o.get("page")}} for k, lab in POINTS_ISOLATION]
    return out


def poids_lignes(rows: list[dict]) -> dict[str, float]:
    """Poids de chaque ligne dans le montant médian du lot (pour juger si un écart est marginal ou déterminant)."""
    med = {r["key"]: (r.get("median") or (statistics.median([c["amount"] for c in r["cells"].values() if c.get("amount")])
                                           if any(c.get("amount") for c in r["cells"].values()) else 0)) for r in rows}
    total = sum(v or 0 for v in med.values())
    return {k: (float(v or 0) / total if total else 0.0) for k, v in med.items()}
