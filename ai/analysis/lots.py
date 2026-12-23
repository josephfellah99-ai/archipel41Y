"""Reconnaissance des lots : à quel lot du projet appartient chaque ligne d'un devis, d'une facture ou d'une situation ?

Fonctions pures, sans base de données. Le classement se fait sur le CONTENU de la ligne, à partir d'indices nommés et
pesés, tous rendus avec le résultat :
- famille de prestation reconnue par le lexique (ai/analysis/lexique.py) et catégorie de lot qui en découle ;
- catégorie désignée par l'intitulé du lot, ou par les postes de sa DPGF ;
- ressemblance avec un poste de la DPGF du lot (mots communs) ;
- mots-clés et exclusions saisis par l'agence dans le référentiel du projet ;
- caractéristiques techniques propres à un corps d'état (Uw d'une menuiserie, classe d'un béton…), lues par values.py ;
- intitulé de chapitre de la pièce, lot déclaré à l'import ;
- classements déjà confirmés par une personne pour le même libellé dans le projet.

Confiance : les indices d'un lot se combinent en « ou » probabiliste (1 − Π(1 − poids)) ; la confiance retenue est le
score du meilleur lot diminué de la moitié du score du suivant. Une ligne n'est classée sans intervention humaine que si
sa confiance atteint le seuil du projet ET qu'aucune des situations suivantes ne se présente : description ambiguë
(deux lots proches), prestation commune à plusieurs lots, aucun lot du projet ne correspond, libellé non reconnu.
Dans ces cas la ligne va dans la file « À valider », avec une proposition quand il y en a une. Rien n'est inventé : sans
indice, il n'y a pas de proposition.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ai.document_analysis.comparator import tokens
from ai.document_analysis.values import extract_values

from . import lexique as L

VERSION = "phase2-1"
SEUIL_DEFAUT = 0.80
SEUIL_MIN, SEUIL_MAX = 0.50, 0.99

# Poids des indices (le poids d'une famille est multiplié par son score du lexique, d'un poste par la ressemblance)
POIDS = {
    "famille_lot": (0.55, 0.40),  # 0,55 + 0,40 × score : la famille relève d'une catégorie désignée par l'intitulé du lot
    "famille_poste": 0.35,    # la famille relève d'une catégorie présente seulement parmi les postes de la DPGF du lot
    "mot_cle": 0.50,          # mot de l'intitulé du lot ou mot-clé saisi dans le référentiel
    "poste": 0.90,            # ressemblance avec un poste de la DPGF du lot
    "caracteristique": 0.30,  # caractéristique technique propre à une catégorie
    "section": 0.60,          # intitulé de chapitre de la pièce
    "contexte": 0.35,         # lot déclaré à l'import de la pièce
    "appris": 0.70,           # même libellé déjà confirmé par une personne dans le projet
}
POSTE_MIN = 0.60       # ressemblance minimale avec un poste pour qu'elle compte
POSTE_FORT = 0.80      # ressemblance à partir de laquelle une prestation commune peut être rattachée au lot du poste
AMBIGU = 0.75          # second lot à au moins 75 % du score du premier : description ambiguë
CONCORDANCE = 0.30     # poids gardé par le lot concurrent quand le poste de la DPGF du lot retenu concorde (voir classer_ligne)
SPECIFICITE = 0.05     # seules les familles à 0,05 près du meilleur score sont retenues (la plus précise l'emporte)

STATUTS = {"classee": "Classée", "a_valider": "À valider", "confirmee": "Confirmée", "rejetee": "Sans lot (confirmé)"}
MOTIFS_FILE = {
    "confiance_insuffisante": "Confiance inférieure au seuil du projet",
    "ambigue": "Description ambiguë : plusieurs lots possibles",
    "commune": "Prestation commune à plusieurs lots",
    "sans_lot": "Aucun lot du projet ne correspond",
    "non_reconnue": "Libellé non reconnu",
    "lot_different": "Lot différent de celui déclaré pour la pièce",
}
COMMUNES = {"inst_chantier", "echafaudage", "protection", "nettoyage", "evacuation", "livraison"}
MARQUES_COMMUNES = ["tous corps d etat", "tce", "toutes entreprises", "compte prorata", "prorata", "tous lots"]
# Caractéristiques techniques propres à une catégorie (valeurs lues par ai/document_analysis/values.py)
CARACTERISTIQUES = {"uw": ["menuiserie_ext"], "ug": ["menuiserie_ext"], "classe_beton": ["gros_oeuvre"], "dosage": ["gros_oeuvre"],
                    "classe_upec": ["sols_durs", "sols_souples"]}
_MOTS_VIDES = {"lot", "lots", "travaux", "divers", "generale", "general", "generaux", "ouvrage", "ouvrages", "et", "revetement",
               "revetements", "sols", "murs", "finitions", "equipements", "reseaux", "fourniture", "pose"}


@dataclass
class Poste:
    id: str
    lot_id: str
    code: str | None
    designation: str
    unit: str | None = None
    noeud_id: str | None = None
    categorie: str | None = None
    _tokens: set = field(default_factory=set)


@dataclass
class LotRef:
    id: str
    code: str
    name: str
    categories: list[str]                      # désignées par l'intitulé, ou saisies dans le référentiel
    categories_postes: dict[str, int] = field(default_factory=dict)
    mots_cles: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    postes: list[Poste] = field(default_factory=list)
    noeud_id: str | None = None

    @property
    def label(self) -> str:
        return f"Lot {self.code} – {self.name}"


def referentiel(lots: list[dict], postes: list[dict] | None = None) -> list[LotRef]:
    """lots : [{id, code, name, categories?, mots_cles?, exclusions?, noeud_id?}] ; postes : [{id, lot_id, code, designation, unit?, noeud_id?}].
    Sans catégories saisies, celles du lot se déduisent de son intitulé (lexique)."""
    refs = {}
    for lot in lots:
        cats = [c for c in (lot.get("categories") or []) if c in L.LOT_CATEGORIES] or L.lot_categories(lot.get("name") or "")
        refs[lot["id"]] = LotRef(id=lot["id"], code=str(lot.get("code") or ""), name=lot.get("name") or "", categories=cats,
                                 mots_cles=[k for k in (lot.get("mots_cles") or []) if str(k).strip()],
                                 exclusions=[k for k in (lot.get("exclusions") or []) if str(k).strip()],
                                 noeud_id=lot.get("noeud_id"))
    for p in postes or []:
        ref = refs.get(p.get("lot_id"))
        if ref is None or not (p.get("designation") or "").strip():
            continue
        fam = _families(p["designation"])
        cat = fam[0][2] if fam else None
        if fam and fam[0][0] in L.AMBIGUITES:  # un poste ambigu est tranché par le lot qui le porte
            cat = next((c for c in L.AMBIGUITES[fam[0][0]][0] if c in ref.categories), cat)
        poste = Poste(id=p["id"], lot_id=ref.id, code=p.get("code"), designation=p["designation"], unit=p.get("unit"),
                      noeud_id=p.get("noeud_id"), categorie=cat, _tokens=tokens(p["designation"]))
        ref.postes.append(poste)
        if poste.categorie:
            ref.categories_postes[poste.categorie] = ref.categories_postes.get(poste.categorie, 0) + 1
    return list(refs.values())


def _families(designation: str, details: str = "") -> list[tuple]:
    found = L.families_of(designation, details)
    if not found:
        return []
    top = found[0][3]
    return [f for f in found if f[3] >= top - SPECIFICITE]


def _ressemblance(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return 2 * len(a & b) / (len(a) + len(b))


def _mots_lot(ref: LotRef, refs: list[LotRef]) -> list[str]:
    """Mots de l'intitulé propres à ce lot (absents des intitulés des autres lots du projet) et mots-clés saisis."""
    def words(r):
        return {w for w in re.split(r"[^a-z0-9]+", L.norm(r.name)) if len(w) > 3 and w not in _MOTS_VIDES}
    others = set().union(*(words(r) for r in refs if r.id != ref.id)) if len(refs) > 1 else set()
    return sorted(words(ref) - others) + [L.norm(k) for k in ref.mots_cles]


def _lot_de_section(section: str | None, refs: list[LotRef]) -> LotRef | None:
    if not section:
        return None
    n = L.norm(section)
    m = re.match(r"^(?:lot|chapitre)\s*(?:n[o°]?\s*)?([0-9a-z]{1,3})\b", n)
    if m:
        hit = [r for r in refs if L.norm(r.code).lstrip("0") == m.group(1).lstrip("0")]
        if len(hit) == 1:
            return hit[0]
    cats = L.lot_categories(section)
    hit = [r for r in refs if cats and set(cats) & set(r.categories)]
    return hit[0] if len(hit) == 1 else None


def classer_ligne(designation: str, refs: list[LotRef], *, unit: str | None = None, section: str | None = None,
                  contexte_lot_id: str | None = None, appris: dict | None = None, seuil: float = SEUIL_DEFAUT) -> dict:
    """Classe une ligne. Rend {statut, motif_file, proposition, confiance, candidats, famille, perimetre, explication, …}."""
    seuil = min(SEUIL_MAX, max(SEUIL_MIN, float(seuil)))
    n = L.norm(designation)
    fams = _families(designation)
    toks = tokens(designation)
    values = [v.kind for v in extract_values(designation)]
    indices: dict[str, list[dict]] = {r.id: [] for r in refs}
    best_poste: dict[str, tuple[float, Poste]] = {}

    def add(ref: LotRef, kind: str, weight: float, texte: str, **kw):
        indices[ref.id].append({"type": kind, "poids": round(min(0.99, weight), 3), "texte": texte, **kw})

    # une catégorie désignée par l'intitulé d'un lot n'est pas disputée par un poste isolé de la DPGF d'un autre lot
    par_intitule = {c for r in refs for c in r.categories}

    def couvre(r: LotRef, c: str) -> str | None:
        if c in r.categories:
            return "intitule"
        if c in r.categories_postes and c not in par_intitule:
            return "postes"
        return None

    ambiguite = None
    for fid, label, cat, score in fams:
        cats = [cat]
        if fid in L.AMBIGUITES and not any(L.has(n, w) for w in L.LEVEES_AMBIGUITE.get(fid, [])):
            cats, raison = L.AMBIGUITES[fid]
            ambiguite = raison
        for c in cats:
            for r in refs:
                how = couvre(r, c)
                if how == "intitule":
                    a, b = POIDS["famille_lot"]
                    add(r, "famille_lot", a + b * score,
                        f"« {label} » relève de « {L.LOT_CATEGORIES.get(c, c)} », couvert par l'intitulé du lot", famille=fid)
                elif how == "postes":
                    add(r, "famille_poste", POIDS["famille_poste"] * score,
                        f"« {label} » relève de « {L.LOT_CATEGORIES.get(c, c)} », présent parmi les postes de la DPGF du lot", famille=fid)
    for r in refs:
        mots = [w for w in _mots_lot(r, refs) if w and L.has(n, w)]
        if mots:
            add(r, "mot_cle", POIDS["mot_cle"], f"Mot{'s' if len(mots) > 1 else ''} du lot dans le libellé : {', '.join(mots[:3])}")
        for p in r.postes:
            s = _ressemblance(toks, p._tokens)
            if s >= POSTE_MIN and s > best_poste.get(r.id, (0, None))[0]:
                best_poste[r.id] = (s, p)
        if r.id in best_poste:
            s, p = best_poste[r.id]
            add(r, "poste", POIDS["poste"] * s, f"Proche du poste {p.code or ''} « {p.designation[:80]} » de la DPGF ({round(s * 100)} % de mots communs)"
                + (f" ; unité {unit} au lieu de {p.unit}" if unit and p.unit and L.norm(unit) != L.norm(p.unit) else ""),
                poste_id=p.id, noeud_id=p.noeud_id, ressemblance=round(s, 3))
        for k in values:
            if any(couvre(r, c) for c in CARACTERISTIQUES.get(k, [])):
                add(r, "caracteristique", POIDS["caracteristique"], f"Caractéristique propre à ce corps d'état : {k}")
    contenu = {rid for rid, ev in indices.items() if ev}
    sec = _lot_de_section(section, refs)
    if sec is not None:
        add(sec, "section", POIDS["section"], f"Chapitre de la pièce : « {section[:60]} »")
    if appris and n in appris:
        a = appris[n]
        r = next((x for x in refs if x.id == a.get("lot_id")), None)
        if r is not None:
            add(r, "appris", POIDS["appris"], f"Même libellé confirmé en {r.label} ({a.get('nombre', 1)} fois)")
            contenu.add(r.id)
    ctx = next((r for r in refs if r.id == contexte_lot_id), None)
    if ctx is not None:
        add(ctx, "contexte", POIDS["contexte"], "Lot déclaré à l'import de la pièce")
    # exclusions saisies dans le référentiel : le lot est écarté, et on le dit
    for r in refs:
        ex = [e for e in r.exclusions if L.has(n, e)]
        if ex:
            indices[r.id] = [{"type": "exclusion", "poids": 0, "texte": f"Exclu par le référentiel du lot : « {ex[0]} »"}]
            contenu.discard(r.id)

    scores = {}
    for rid, ev in indices.items():
        p = 1.0
        for e in ev:
            p *= 1 - e["poids"]
        if ev and ev[0]["type"] != "exclusion":
            scores[rid] = 1 - p
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    by_id = {r.id: r for r in refs}
    candidats = [{"lot_id": rid, "code": by_id[rid].code, "name": by_id[rid].name, "score": round(s, 3),
                  "indices": sorted(indices[rid], key=lambda e: -e["poids"])} for rid, s in ranked[:3]]
    best = ranked[0][1] if ranked else 0.0
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    # Concordance : le libellé correspond à un poste de la DPGF du lot retenu (et au lot déclaré, s'il y en a un), et le lot
    # concurrent n'a aucun poste approchant. Le concurrent reste affiché, mais ne compte plus que pour 30 %.
    concordance = bool(len(ranked) > 1 and best_poste.get(ranked[0][0], (0,))[0] >= POSTE_FORT
                       and (contexte_lot_id is None or contexte_lot_id == ranked[0][0]) and ranked[1][0] not in best_poste)
    if concordance:
        second *= CONCORDANCE
    confiance = round(max(0.0, best - 0.5 * second), 3)
    famille = None
    if fams:
        fid, label, cat, score = fams[0]
        famille = {"id": fid, "libelle": label, "categorie": cat, "categorie_libelle": L.LOT_CATEGORIES.get(cat, cat),
                   "score": round(score, 3)}
    commune = (fams and fams[0][0] in COMMUNES) or any(L.has(n, m) for m in MARQUES_COMMUNES)
    top = by_id[ranked[0][0]] if ranked else None
    motif = None
    poste_fort = bool(top and best_poste.get(top.id, (0,))[0] >= POSTE_FORT and (ctx is None or ctx.id == top.id))
    if commune and not poste_fort:
        motif = "commune"
    elif not fams and not contenu:
        motif = "non_reconnue"
    elif not contenu:
        motif = "sans_lot"
    elif second and second >= AMBIGU * best:
        motif = "ambigue"
    elif ctx is not None and top is not None and top.id != ctx.id:
        motif = "lot_different"
    elif confiance < seuil:
        motif = "confiance_insuffisante"
    # sans indice de contenu, la seule proposition possible est le lot déclaré à l'import (prestation commune) ou aucune
    # Prestation commune : proposée au lot déclaré à l'import, ou au lot dont la DPGF porte un poste très proche ; sinon aucune.
    proposition = None
    if motif == "commune":
        cible = top if poste_fort else ctx
        if cible is not None:
            noeud = best_poste[cible.id][1].noeud_id if cible.id in best_poste else None
            proposition = {"lot_id": cible.id, "code": cible.code, "name": cible.name, "noeud_id": noeud or cible.noeud_id}
    elif top is not None and top.id in contenu:
        noeud = best_poste[top.id][1].noeud_id if top.id in best_poste else None
        proposition = {"lot_id": top.id, "code": top.code, "name": top.name, "noeud_id": noeud or top.noeud_id}
    scope = L.detect_scope(designation)
    return {"statut": "classee" if motif is None else "a_valider", "motif_file": motif,
            "motif_libelle": MOTIFS_FILE.get(motif) if motif else None, "proposition": proposition,
            "confiance": confiance if proposition else 0.0, "seuil": seuil, "candidats": candidats, "famille": famille,
            "perimetre": scope, "perimetre_libelle": L.SCOPE_LABEL.get(scope, ""), "ambiguite": ambiguite,
            "concordance_dpgf": concordance,
            "explication": _explication(motif, proposition, candidats, famille, ambiguite, fams, refs),
            "methode": "regles", "version": VERSION}


def _explication(motif, proposition, candidats, famille, ambiguite, fams, refs) -> str:
    if motif == "non_reconnue":
        return "Aucune famille de prestation reconnue dans le libellé et aucun mot d'un lot du projet : à rattacher par une personne."
    if motif == "sans_lot":
        cats = ", ".join(sorted({L.LOT_CATEGORIES.get(f[2], f[2]) for f in fams}))
        return f"Prestation reconnue (« {famille['libelle']} », {cats}), mais aucun lot du projet ne couvre cette catégorie."
    head = f"Proposition : Lot {proposition['code']} – {proposition['name']}." if proposition else "Aucune proposition."
    why = "; ".join(e["texte"] for e in (candidats[0]["indices"][:3] if candidats else []))
    if motif == "commune":
        return (f"{head} Prestation commune à plusieurs lots (« {famille['libelle'] if famille else 'tous corps d’état'} ») : "
                "à rattacher au lot qui l'exécute ou à répartir. " + (f"Indices : {why}." if why else ""))
    if motif == "lot_different":
        return f"{head} La pièce est pourtant déclarée à un autre lot : à confirmer par une personne. Indices : {why}."
    if motif == "ambigue":
        alt = ", ".join(f"Lot {c['code']} ({round(c['score'] * 100)} %)" for c in candidats[:3])
        return f"Plusieurs lots possibles : {alt}. " + (ambiguite or "Les indices ne permettent pas de trancher.")
    return f"{head} Indices : {why}."


def classer_lignes(lignes: list[dict], refs: list[LotRef], *, contexte_lot_id: str | None = None, appris: dict | None = None,
                   seuil: float = SEUIL_DEFAUT) -> list[dict]:
    """lignes : [{designation, unit?, section?}] ; rend un classement par ligne, dans le même ordre."""
    return [classer_ligne(ln.get("designation") or "", refs, unit=ln.get("unit"), section=ln.get("section"),
                          contexte_lot_id=contexte_lot_id, appris=appris, seuil=seuil) for ln in lignes]


def cle_libelle(designation: str) -> str:
    """Clé des classements appris : le libellé normalisé."""
    return L.norm(designation)
