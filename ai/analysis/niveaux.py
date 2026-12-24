"""Moteur de croisement des trois niveaux (phase 7) : documentaire, technique, stratégique, puis synthèse croisée.

Entrée : la vue de décision d'un lot (``decision.analyser``, phase 3) et les résumés du comparatif, plus le contexte
des autres lots du projet (pour les interfaces et le planning) et la base de connaissances (``connaissances``).

Sortie : quatre vues qui partagent un même registre d'éléments. Chaque élément dit :
- son niveau (1 documentaire, 2 technique, 3 stratégique, 4 synthèse) ;
- sa nature : fait (lu dans une pièce), calcul (avec sa formule), interprétation (règle appliquée à des faits),
  hypothèse, estimation, recommandation ou point à valider par une personne ;
- ses sources : offre, ligne et page, article du CCTP, ou résultat d'analyse d'où il vient ;
- sa confiance et, s'il y a lieu, ce qui manque pour conclure.

Les phrases de la synthèse citent les éléments qui les fondent : on remonte de la conclusion à la ligne du devis.
Rien n'est supposé : une valeur absente des pièces est dite absente, et transformée en question. Aucune norme, aucun
DTU, aucun prix de marché n'est utilisé. Les montants sont ceux des phases précédentes ; les seules opérations faites ici
sont des différences et des sommes en décimal.
"""
from __future__ import annotations

from decimal import Decimal

from ai.document_analysis.comparator import similarity
from ai.document_analysis.numbers import normalize_unit

from . import connaissances as K
from . import technique as T
from .technique import ETATS_CCTP

VERSION = "phase7-1"
TYPES = {
    "fait": "Fait vérifié dans une pièce", "calcul": "Calcul", "interpretation": "Interprétation",
    "hypothese": "Hypothèse", "estimation": "Estimation", "recommandation": "Recommandation",
    "validation": "À valider par une personne",
}
NIVEAUX = {1: "Analyse documentaire", 2: "Analyse technique", 3: "Analyse stratégique", 4: "Synthèse croisée"}
CENT = Decimal("0.01")
ARTICLES = {"ossature": "l'ossature", "pare_vapeur": "le pare-vapeur", "joints": "le traitement des joints",
            "jonctions_menuiseries": "le traitement des jonctions avec les menuiseries", "points_singuliers": "les points singuliers",
            "reservations_elec": "les réservations pour l'électricité", "nettoyage": "le nettoyage et l'évacuation des déchets",
            "isolant_acoustique": "l'isolant acoustique", "renforts": "les renforts", "suspentes": "les suspentes",
            "trappes": "les trappes de visite", "calfeutrement": "le calfeutrement", "appuis": "les appuis", "depose": "la dépose"}


def D(v) -> Decimal:
    return Decimal(str(v)) if v not in (None, "") else Decimal("0")


def eur(v) -> str:
    q = D(v).quantize(CENT)
    s = f"{abs(q):,.2f}".replace(",", " ").replace(".", ",")
    return ("−" if q < 0 else "") + s + " €"


def nombre(v) -> str:
    q = D(v)
    s = f"{q.normalize():f}" if q == q.to_integral() else f"{q.quantize(CENT):f}"
    return s.replace(".", ",")


def pct(v) -> str:
    return f"{float(v) * 100:.1f} %".replace(".", ",")


def _min(s: str) -> str:
    """Première lettre en minuscule, sauf pour un sigle (CCTP, DPGF, BA13…)."""
    if not s:
        return s
    mot = s.split()[0]
    return s if (len(mot) > 1 and mot[:2].isupper()) else s[0].lower() + s[1:]


def _liste(xs: list[str]) -> str:
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else (", ".join(xs[:-1]) + " et " + xs[-1]) if xs else ""


class Registre:
    """Registre des éléments, partagé par les quatre vues."""

    def __init__(self):
        self.items: list[dict] = []

    def add(self, niveau: int, type_: str, texte: str, *, rubrique: str, sources=None, calcul=None, confiance="haute",
            poste=None, quote_id=None, manque=None) -> str:
        eid = f"N{niveau}-{len(self.items) + 1:03d}"
        self.items.append({"id": eid, "niveau": niveau, "type": type_, "libelle_type": TYPES[type_], "rubrique": rubrique,
                           "texte": texte, "sources": [s for s in (sources or []) if s], "calcul": calcul,
                           "confiance": confiance, "poste": poste, "quote_id": quote_id, "manque": manque})
        return eid


def _src_offre(o: dict, noms: dict) -> dict:
    return {"type": "ligne", "quote_id": o.get("quote_id"), "entreprise": noms.get(o.get("quote_id")),
            "line_id": o.get("line_id"), "page": o.get("page"), "texte": o.get("designation")}


def _src_cctp(p: dict | None) -> dict | None:
    if not p:
        return None
    return {"type": "cctp", "article": p.get("article"), "titre": p.get("titre"), "page": p.get("page"),
            "document_id": p.get("document_id")}


def _src_analyse(ref: str, libelle: str) -> dict:
    return {"type": "analyse", "ref": ref, "texte": libelle}


def _carac(poste: dict, qid: str) -> dict:
    return (poste.get("caracteristiques") or {}).get(qid) or {}


def _val(c: dict, kind: str):
    v = (c.get("valeurs") or {}).get(kind)
    return v.get("affiche") or nombre(v.get("valeur")) if v else None


def analyser(lot: dict, analyse: dict, summaries: list[dict], lots_projet: list[dict] | None = None,
             base: dict | None = None) -> dict:
    base = base or K.charger()
    R = Registre()
    noms = {s["quote_id"]: s["company"] for s in summaries}
    sumq = {s["quote_id"]: s for s in summaries}
    ind = {x["quote_id"]: x for x in analyse.get("indicateurs", [])}
    comp = analyse.get("comparabilite") or {}
    postes = comp.get("postes") or []
    metres = {p["key"]: p for p in (analyse.get("metres") or {}).get("postes", [])}
    cctp = analyse.get("cctp") or []
    cctp_art = [{"article": a.get("article"), "page": a.get("page"), "texte": a.get("texte"), "document_id": a.get("document_id"),
                 "titre": a.get("titre")} for a in cctp]
    cats = lot.get("categories") or []
    contexte = " ".join([lot.get("libelle") or ""] + [a["texte"] or "" for a in cctp_art])
    manquants: dict[str, list[str]] = {q: [] for q in noms}

    def manque(qid, txt):
        lst = manquants.setdefault(qid, [])
        if txt and not any(txt == x or similarity(txt, x) >= 0.5 for x in lst):
            lst.append(txt)

    # ================================================================ NIVEAU 1 — documentaire
    v1 = {"postes": [], "offres": []}
    for qid, nom in noms.items():
        s = sumq[qid]
        it = ind.get(qid, {})
        e_tot = R.add(1, "calcul", f"{nom} : montant HT recalculé {eur(it.get('montant_calcule_ht') or s.get('computed_ht') or 0)}"
                      + (f" (montant déclaré {eur(it['declared_ht'])})" if it.get("declared_ht") else "") + ".",
                      rubrique="montants", quote_id=qid, sources=[_src_analyse("recalcul", "somme des lignes recalculées (quantité × PU)")],
                      calcul={"formule": "Σ quantité × prix unitaire des lignes", "resultat": it.get("montant_calcule_ht")})
        ex = [R.add(1, "fait", f"{nom} exclut : « {e} ».", rubrique="inclus_exclus", quote_id=qid,
                    sources=[{"type": "offre", "quote_id": qid, "entreprise": nom, "texte": e}]) for e in s.get("exclusions") or []]
        rs = [R.add(1, "fait", f"{nom} émet la réserve : « {e} ».", rubrique="inclus_exclus", quote_id=qid,
                    sources=[{"type": "offre", "quote_id": qid, "entreprise": nom, "texte": e}]) for e in s.get("reserves") or []]
        if it.get("totaux_incoherents"):
            R.add(1, "fait", f"{nom} : les totaux écrits ne correspondent pas au recalcul des lignes.", rubrique="montants", quote_id=qid,
                  sources=[_src_analyse("recalcul", "contrôle arithmétique")])
        v1["offres"].append({"quote_id": qid, "entreprise": nom, "elements": [e_tot] + ex + rs})

    for p in postes:
        offres = p.get("offres") or []
        if not offres:
            continue
        el = {"key": p["key"], "designation": p["designation"], "famille": p.get("famille"), "poids": p.get("poids"),
              "prestation": [], "unite": [], "quantite": [], "descriptions": [], "materiaux": []}
        for o in offres:
            nom = noms.get(o["quote_id"])
            el["prestation"].append(R.add(1, "fait", f"{nom} : « {o.get('designation')} » — {nombre(o['quantity']) if o.get('quantity') is not None else 'quantité non écrite'}"
                                         f" {o.get('unit') or ''} × {eur(o['unit_price']) if o.get('unit_price') is not None else 'PU non écrit'}"
                                         f" = {eur(o['amount']) if o.get('amount') is not None else 'montant non écrit'} HT.",
                                         rubrique="prestation", poste=p["key"], quote_id=o["quote_id"], sources=[_src_offre(o, noms)]))
            mat = (_carac(p, o["quote_id"]).get("materiau") or {})
            if mat:
                el["materiaux"].append(R.add(1, "fait", f"{nom} : matériau écrit « {mat.get('texte') or mat.get('libelle')} » ({mat.get('libelle')}).",
                                             rubrique="materiaux", poste=p["key"], quote_id=o["quote_id"], sources=[_src_offre(o, noms)]))
            else:
                el["materiaux"].append(R.add(1, "fait", f"{nom} : aucun matériau nommé dans la ligne.", rubrique="materiaux", poste=p["key"],
                                             quote_id=o["quote_id"], sources=[_src_offre(o, noms)], confiance="haute",
                                             manque="matériau proposé"))
        unites = {normalize_unit(o.get("unit")) or "?" for o in offres}
        el["unite"].append(R.add(1, "interpretation" if len(unites) == 1 else "fait",
                                 ("Même unité dans toutes les offres : " + next(iter(unites)) + ".") if len(unites) == 1
                                 else f"Unités différentes selon les offres ({', '.join(sorted(unites))}) : les prix unitaires ne se comparent pas directement.",
                                 rubrique="unite", poste=p["key"], sources=[_src_offre(o, noms) for o in offres]))
        mt = metres.get(p["key"])
        if mt:
            el["quantite"].append(R.add(1, "calcul", f"Quantité de référence {nombre(mt['quantite_reference']) if mt.get('quantite_reference') is not None else 'non déterminée'}"
                                        f" ({mt.get('base_reference') or 'médiane des offres'}) : {mt.get('libelle') or mt.get('diagnostic')}.",
                                        rubrique="quantite", poste=p["key"], sources=[_src_analyse("metres", "croisé des métrés (phase 3)")],
                                        calcul={"formule": "écart = quantité de l'offre / quantité de référence − 1", "resultat": mt.get("ecart_mediane")}))
        el["descriptions"].append(R.add(1, "interpretation", f"Descriptions comparées : {p.get('libelle') or p.get('verdict')}."
                                        + (" Motifs : " + "; ".join(str(m.get("libelle")) for m in p.get("motifs", [])[:4] if m.get("libelle")) + "." if p.get("motifs") else ""),
                                        rubrique="descriptions", poste=p["key"], confiance="moyenne",
                                        sources=[_src_offre(o, noms) for o in offres]))
        v1["postes"].append(el)

    # ================================================================ NIVEAU 2 — technique
    v2 = {"postes": [], "implicites": [], "interfaces": [], "cctp": []}
    lignes_par_offre: dict[str, list[dict]] = {q: [] for q in noms}
    for p in postes:
        for o in p.get("offres") or []:
            lignes_par_offre.setdefault(o["quote_id"], []).append({"line_id": o.get("line_id"), "page": o.get("page"),
                                                                    "designation": o.get("designation"), "poste": p["key"]})
    for p in postes:
        offres = p.get("offres") or []
        ouv = K.ouvrage_de(p["designation"] + " " + " ".join(o.get("designation") or "" for o in offres), cats, base)
        if not offres or (not ouv and p.get("famille") == "generique"):
            continue
        el = {"key": p["key"], "designation": p["designation"], "ouvrage": ouv and {"id": ouv["id"], "libelle": ouv["libelle"],
              "fonction": ouv.get("fonction")}, "epaisseurs": [], "performances": [], "acoustique": [], "fixation": [],
              "compatibilites": [], "caracteristiques_a_obtenir": (ouv or {}).get("caracteristiques_a_obtenir", [])}
        ep = {}
        for o in offres:
            q, nom = o["quote_id"], noms.get(o["quote_id"])
            c = _carac(p, q)
            src = [_src_offre(o, noms)]
            e = (c.get("valeurs") or {}).get("epaisseur")
            if e:
                ep[q] = D(e.get("valeur"))
            el["epaisseurs"].append(R.add(2, "fait", f"{nom} : épaisseur {e['affiche'] if e else 'non écrite'}" + (f" {e.get('unite') or 'mm'}" if e and e.get('unite') and e['unite'] not in (e.get('affiche') or '') else "") + ".",
                                          rubrique="epaisseurs", poste=p["key"], quote_id=q, sources=src,
                                          manque=None if e else "épaisseur"))
            r, lam = c.get("r"), _val(c, "lambda")
            if r and r.get("origine") == "calcule":
                el["performances"].append(R.add(2, "calcul", f"{nom} : {r['detail']} (calculé à partir de l'épaisseur et du λ écrits).",
                                                rubrique="performances", poste=p["key"], quote_id=q, sources=src,
                                                calcul={"formule": "R = e / λ", "resultat": r.get("valeur")}))
            elif r:
                el["performances"].append(R.add(2, "fait", f"{nom} : R {nombre(r['valeur'])} m².K/W écrit" + (f", λ {lam}" + ("" if "W" in lam else " W/m.K") if lam else "") + ".",
                                                rubrique="performances", poste=p["key"], quote_id=q, sources=src))
            elif ouv and ouv["id"] in ("isolation_doublage",):
                el["performances"].append(R.add(2, "fait", f"{nom} : ni la résistance thermique R ni la conductivité λ ne sont écrites"
                                                + (f" (λ {lam} écrit, épaisseur absente)" if lam else "") + ".",
                                                rubrique="performances", poste=p["key"], quote_id=q, sources=src, manque="R et λ de l'isolant"))
                manque(q, "la résistance thermique R et la conductivité λ de l'isolant, avec la fiche technique du produit")
            ac = _val(c, "acoustique")
            if ouv and ouv["id"] in ("isolation_doublage", "cloison", "faux_plafond", "menuiserie_ext"):
                el["acoustique"].append(R.add(2, "fait", f"{nom} : performance acoustique {ac + ' dB' if ac else 'non indiquée'}.",
                                              rubrique="acoustique", poste=p["key"], quote_id=q, sources=src,
                                              manque=None if ac else "performance acoustique"))
            pose = c.get("pose")
            if ouv and ouv["id"] in ("isolation_doublage", "cloison", "faux_plafond"):
                el["fixation"].append(R.add(2, "fait", f"{nom} : mode de pose {pose['libelle'] if pose else 'non précisé'}"
                                            + (f", parement {c['parement']['libelle']}" if c.get("parement") else ", parement non précisé") + ".",
                                            rubrique="fixation", poste=p["key"], quote_id=q, sources=src,
                                            manque=None if pose else "mode de pose et ossature"))
        if len(ep) >= 2:
            lo, hi = min(ep.values()), max(ep.values())
            if lo != hi:
                el["epaisseurs"].append(R.add(2, "calcul", f"Épaisseurs différentes : de {nombre(lo)} à {nombre(hi)} mm (écart {nombre(hi - lo)} mm). "
                                              "À épaisseur différente, la performance n'est pas la même : les prix ne portent pas sur le même ouvrage.",
                                              rubrique="epaisseurs", poste=p["key"], calcul={"formule": "max − min", "resultat": float(hi - lo)},
                                              sources=[_src_offre(o, noms) for o in offres if o["quote_id"] in ep]))
        v2["postes"].append(el)

    for a in cctp:
        art = {"article": a.get("article"), "titre": a.get("titre"), "page": a.get("page"), "offres": []}
        for qid, c in (a.get("offres") or {}).items():
            nom = noms.get(qid)
            etat = c.get("etat")
            src = [_src_cctp(c.get("prescription") or {"article": a.get("article"), "page": a.get("page"), "document_id": a.get("document_id")})]
            if c.get("proposition"):
                src.append({"type": "ligne", "quote_id": qid, "entreprise": nom, "line_id": c["proposition"].get("line_id"),
                            "page": c["proposition"].get("page"), "texte": c["proposition"].get("designation")})
            bad = [x for x in c.get("controles") or [] if x.get("etat") not in ("conforme_apparent",)]
            txt = (f"{nom}, article {a.get('article')} du CCTP : {ETATS_CCTP.get(etat, (etat or '').replace('_', ' ')).lower()}"
                   + (" — " + "; ".join(f"{x['critere']} : prescrit {x.get('prescrit') or '?'}, proposé {x.get('propose') or 'non écrit'}" for x in bad[:4]) if bad else "") + ".")
            eid = R.add(2, "interpretation", txt, rubrique="compatibilites", quote_id=qid, sources=src,
                        confiance="moyenne" if etat in ("equivalence_possible", "a_clarifier", "non_renseigne") else "haute")
            for qq in c.get("questions") or []:
                manque(qid, _min(qq.rstrip(".")) if qq else qq)
            art["offres"].append({"quote_id": qid, "entreprise": nom, "etat": etat, "element": eid})
        v2["cctp"].append(art)

    ouvrages_lot = {}
    for el in v2["postes"]:
        if el["ouvrage"]:
            ouvrages_lot.setdefault(el["ouvrage"]["id"], el["key"])
    for oid, pkey in ouvrages_lot.items():
        ouv = next(o for o in base["ouvrages"] if o["id"] == oid)
        for qid, nom in noms.items():
            lignes = [ln for ln in lignes_par_offre.get(qid, [])]
            cl = K.classer_implicites(ouv, lignes, exclusions=sumq[qid].get("exclusions") or [], reserves=sumq[qid].get("reserves") or [],
                                      cctp=cctp_art, contexte=contexte)
            for x in cl:
                pr = x.get("preuve") or {}
                src = []
                if pr.get("type") == "ligne":
                    src.append({"type": "ligne", "quote_id": qid, "entreprise": nom, "line_id": pr.get("line_id"), "page": pr.get("page"), "texte": pr.get("texte")})
                elif pr.get("type") == "cctp":
                    src.append({"type": "cctp", "article": pr.get("article"), "page": pr.get("page"), "document_id": pr.get("document_id"), "texte": pr.get("texte")})
                    src += [{"type": "ligne", "quote_id": qid, "entreprise": nom, "line_id": ln.get("line_id"), "page": ln.get("page"),
                             "texte": ln.get("designation")} for ln in lignes[:2]]
                elif pr.get("type") == "exclusion":
                    src.append({"type": "offre", "quote_id": qid, "entreprise": nom, "texte": pr.get("texte")})
                typ = "fait" if x["statut"] in ("inclus", "exclu") else "interpretation"
                x["element"] = R.add(2, typ, f"{nom} — {x['libelle']} : {K.STATUTS_IMPLICITE[x['statut']].lower()}. {x['motif']}",
                                     rubrique="implicites", quote_id=qid, poste=pkey, sources=src + [{"type": "base", "ref": ouv.get("base"), "texte": ouv["libelle"]}],
                                     confiance="moyenne" if x["statut"] == "inclus" else "haute",
                                     manque=x["libelle"] if x["statut"] in ("a_confirmer", "non_identifie") else None)
                if x["statut"] in ("a_confirmer", "exclu") and x.get("question"):
                    manque(qid, _min(x["question"].rstrip(".")))
            v2["implicites"].append({"ouvrage": oid, "libelle": ouv["libelle"], "quote_id": qid, "entreprise": nom, "prestations": cl})

    matrice = K.matrice_interfaces(lots_projet or [], base=base) if lots_projet else []
    for itf in matrice:
        if lot["id"] not in [x["lot_id"] for x in itf["lots"]]:
            continue
        for pt in itf["points"]:
            cote = next((c for c in pt["cotes"] if c["lot_id"] == lot["id"]), None)
            autres = [c for c in pt["cotes"] if c["lot_id"] != lot["id"]]
            src = [{"type": "ligne", "quote_id": x["quote_id"], "entreprise": x["entreprise"], "line_id": x.get("line_id"),
                    "page": x.get("page"), "texte": x.get("texte")} for c in pt["cotes"] for x in c["portent"]]
            ce_lot = ", ".join(x["entreprise"] for x in (cote or {}).get("portent", [])) or "aucune offre de ce lot"
            autre = "; ".join(f"{c['lot']} : " + (", ".join(x["entreprise"] for x in c["portent"]) or "aucune offre") for c in autres)
            pt["element"] = R.add(2, "interpretation" if pt["statut"] != "a_organiser" else "validation",
                                  f"Interface {itf['libelle']} — {pt['libelle']} : {pt['libelle_statut'].lower()}. Mentionné par {ce_lot} ; {autre}.",
                                  rubrique="interfaces", sources=src + [{"type": "base", "ref": itf.get("base"), "texte": itf["libelle"]}],
                                  confiance="moyenne")
            if pt["statut"] in ("non_attribue", "exclu") and pt.get("question"):
                for c in pt["cotes"]:
                    if c["lot_id"] == lot["id"]:
                        for q in noms:
                            if not any(x["quote_id"] == q for x in c["portent"]):
                                manque(q, _min(pt["question"].rstrip(" ?")) + " (interface " + itf["libelle"].lower() + ")")
        v2["interfaces"].append(itf)

    # ================================================================ NIVEAU 3 — stratégique
    v3 = {"economie": [], "comparabilite": [], "complements": [], "risques": [], "planning": [], "conformite": [],
          "recommandation": [], "montants": []}
    md = next((x for x in analyse.get("lectures", []) if x["code"] == "moins_disant"), None)
    classement = sorted([x for x in ind.values() if x.get("montant_calcule_ht")], key=lambda x: x["montant_calcule_ht"])
    eco = None
    if len(classement) >= 2:
        a, b = classement[0], classement[1]
        diff = D(b["montant_calcule_ht"]) - D(a["montant_calcule_ht"])
        part = diff / D(b["montant_calcule_ht"]) if b["montant_calcule_ht"] else Decimal(0)
        detail = ""
        pa = _poste_principal(postes, a["quote_id"], b["quote_id"])
        if pa:
            oa, ob = pa
            if normalize_unit(oa.get("unit")) == normalize_unit(ob.get("unit")) and oa.get("unit_price") is not None and ob.get("unit_price") is not None:
                du = D(ob["unit_price"]) - D(oa["unit_price"])
                detail = f" Sur le poste principal : {eur(ob['unit_price'])} − {eur(oa['unit_price'])} = {eur(du)} par {oa.get('unit') or 'unité'}."
        eco = R.add(3, "calcul", f"Économie initiale de {noms[a['quote_id']]} par rapport à {noms[b['quote_id']]} : {eur(b['montant_calcule_ht'])} − "
                    f"{eur(a['montant_calcule_ht'])} = {eur(diff)} HT, soit {pct(part)} du montant de {noms[b['quote_id']]}.{detail}",
                    rubrique="economie", quote_id=a["quote_id"], calcul={"formule": "montant de la 2ᵉ offre − montant de la 1ʳᵉ", "resultat": float(diff)},
                    sources=[_src_analyse("recalcul", "montants recalculés")] + ([_src_offre(pa[0], noms), _src_offre(pa[1], noms)] if pa else []))
        v3["economie"].append(eco)
        for c in classement[2:]:
            d2 = D(c["montant_calcule_ht"]) - D(a["montant_calcule_ht"])
            v3["economie"].append(R.add(3, "calcul", f"Écart avec {noms[c['quote_id']]} : {eur(c['montant_calcule_ht'])} − {eur(a['montant_calcule_ht'])} = {eur(d2)} HT.",
                                        rubrique="economie", quote_id=c["quote_id"], calcul={"formule": "différence des montants", "resultat": float(d2)},
                                        sources=[_src_analyse("recalcul", "montants recalculés")]))
    concl = comp.get("conclusion")
    e_comp = R.add(3, "interpretation", f"{comp.get('libelle') or 'Comparabilité non évaluée'}. {comp.get('explication') or ''}".strip(),
                   rubrique="comparabilite", sources=[_src_analyse("comparabilite", "comparabilité technique (phase 3)")] +
                   [_src_offre(o, noms) for p in postes if p.get("verdict") == "non_comparable" for o in (p.get("offres") or [])][:6],
                   confiance="moyenne")
    v3["comparabilite"].append(e_comp)

    # prix annoncé, coût estimé, coût potentiel — et compléments chiffrables à partir des pièces seulement
    recal = {x["quote_id"]: x for x in (analyse.get("recalage") or {}).get("offres", [])}
    non_chiffrables: dict[str, list[str]] = {}
    for qid, nom in noms.items():
        it, rc = ind.get(qid, {}), recal.get(qid, {})
        annonce = D(it.get("montant_calcule_ht"))
        recale = rc.get("montant_recale_ht") if rc.get("montant_recale_ht") is not None else it.get("montant_recale_ht")
        estime = D(recale) if recale is not None else annonce  # sans recalage : prix annoncé repris, et dit
        compl = Decimal(0)
        comp_src = []
        for bloc in v2["implicites"]:
            if bloc["quote_id"] != qid:
                continue
            for x in bloc["prestations"]:
                if x["statut"] not in ("a_confirmer", "non_identifie", "exclu"):
                    continue
                prix = _prix_separe(postes, x, qid, noms)
                if prix:
                    compl += prix["montant"]
                    comp_src.append(prix)
                    R.add(3, "estimation", f"{nom} — {x['libelle']} : estimé {eur(prix['montant'])} HT d'après la ligne séparée de {prix['entreprise']} "
                          f"({prix['texte']}).", rubrique="complements", quote_id=qid,
                          sources=[{"type": "ligne", "quote_id": prix["quote_id"], "entreprise": prix["entreprise"], "line_id": prix["line_id"],
                                    "page": prix["page"], "texte": prix["texte"]}], confiance="faible",
                          calcul={"formule": "montant de la ligne correspondante d'une autre offre", "resultat": float(prix["montant"])})
                elif x["statut"] in ("a_confirmer", "exclu"):
                    non_chiffrables.setdefault(qid, []).append(x["libelle"])
        if non_chiffrables.get(qid):
            v3["complements"].append(R.add(3, "estimation", f"{nom} : {len(non_chiffrables[qid])} prestation(s) à confirmer ou exclue(s) sans prix dans les pièces "
                                           f"({_liste([_min(x) for x in non_chiffrables[qid]][:4])}) : coût non chiffrable en l'état, à faire préciser par l'entreprise.",
                                           rubrique="complements", quote_id=qid, confiance="faible",
                                           sources=[_src_analyse("implicites", "prestations implicites (niveau 2)")]))
        potentiel = estime + compl
        v3["montants"].append({"quote_id": qid, "entreprise": nom, "prix_annonce_ht": float(annonce), "cout_estime_ht": float(estime),
                               "complements_chiffres_ht": float(compl), "cout_potentiel_ht": float(potentiel),
                               "non_chiffrables": non_chiffrables.get(qid, []),
                               "element": R.add(3, "calcul", f"{nom} : prix annoncé {eur(annonce)} HT ; coût estimé à périmètre égal {eur(estime)} HT"
                                                f" ({'recalage' if recale is not None else 'non disponible sans recalage : prix annoncé repris'}) ; coût potentiel {eur(potentiel)} HT"
                                                + (f", hors {len(non_chiffrables[qid])} prestation(s) non chiffrable(s)" if non_chiffrables.get(qid) else "") + ".",
                                                rubrique="montants", quote_id=qid, sources=[_src_analyse("recalage", "recalage au même périmètre (phase 3)")] + comp_src[:2],
                                                calcul={"formule": "coût potentiel = coût estimé + compléments chiffrés à partir des pièces", "resultat": float(potentiel)})})

    # registre des risques
    for qid, nom in noms.items():
        for el in v2["postes"]:
            perf = [x for x in R.items if x["id"] in el["performances"] and x["quote_id"] == qid and x.get("manque")]
            if perf:
                _risque(v3, R, "isolant_non_caracterise", qid, nom, "possible", perf[0], f"poste « {el['designation'][:70]} », ni R ni λ écrits")
        for a in v2["cctp"]:
            for o in a["offres"]:
                if o["quote_id"] == qid and o["etat"] == "non_conforme_presume":
                    _risque(v3, R, "performance_sous_cctp", qid, nom, "constatée", R.items[_ix(o["element"])], f"article {a['article']}")
                elif o["quote_id"] == qid and _cctp_exige_acoustique_feu(cctp, a["article"]) \
                        and not _offre_justifie_acoustique_feu(cctp, a["article"], qid):
                    _risque(v3, R, "exigence_non_justifiee", qid, nom, "possible", R.items[_ix(o["element"])], f"article {a['article']}")
                    manque(qid, f"justifier la performance acoustique et la réaction au feu du système proposé (article {a['article']} du CCTP)")
        for bloc in v2["implicites"]:
            if bloc["quote_id"] != qid:
                continue
            for x in bloc["prestations"]:
                if x["statut"] == "a_confirmer":
                    _risque(v3, R, "implicite_absent", qid, nom, "possible", R.items[_ix(x["element"])], x["libelle"])
                elif x["statut"] == "exclu":
                    _risque(v3, R, "prestation_exclue", qid, nom, "constatée", R.items[_ix(x["element"])], x["libelle"])
        if not sumq[qid].get("delay_days") and not sumq[qid].get("delay_text"):
            _risque(v3, R, "delai_non_renseigne", qid, nom, "constatée", None, "délai d'exécution non indiqué")
            manque(qid, "le délai d'exécution et, le cas échéant, d'approvisionnement")
        if any("anormalement" in str(d).lower() for d in ind.get(qid, {}).get("risque_detail") or []):
            _risque(v3, R, "prix_anormalement_bas", qid, nom, "possible", None, "écart de prix important avec les autres offres")
    for itf in v2["interfaces"]:
        for pt in itf["points"]:
            if pt["statut"] in ("non_attribue", "exclu"):
                _risque(v3, R, "interface_non_attribuee", None, None, "possible", R.items[_ix(pt["element"])], f"{itf['libelle']} — {pt['libelle']}")
            elif pt["statut"] == "doublon":
                _risque(v3, R, "interface_doublon", None, None, "possible", R.items[_ix(pt["element"])], f"{itf['libelle']} — {pt['libelle']}")
    if concl == "non_comparables_en_l_etat":
        _risque(v3, R, "offres_non_comparables", None, None, "constatée", R.items[_ix(e_comp)], "comparabilité du lot")

    # planning
    if lots_projet:
        cpl = {x["id"]: x.get("categories") or [] for x in lots_projet}
        libs = {x["id"]: x.get("libelle") for x in lots_projet}
        for dep in K.dependances_planning(cpl, libs, base):
            if lot["id"] not in [x["lot_id"] for x in dep["avant"] + dep["apres"]]:
                continue
            av = _liste([x["lot"] or "?" for x in dep["avant"]])
            ap = _liste([x["lot"] or "?" for x in dep["apres"]])
            txt = (f"{av} : {dep['motif']}" if dep["type"] == "approvisionnement"
                   else f"{av} avant {ap} : {dep['motif']}")
            dep["element"] = R.add(3, "interpretation", txt + f" Durée : {dep['duree']}.", rubrique="planning",
                                   sources=[{"type": "base", "ref": dep.get("base"), "texte": "dépendances de planning"}], confiance="moyenne")
            v3["planning"].append(dep)
    for qid, nom in noms.items():
        s = sumq[qid]
        d = s.get("delay_text") or (f"{s['delay_days']} jours" if s.get("delay_days") else None)
        v3["planning"].append({"id": f"delai-{qid}", "type": "delai", "quote_id": qid, "entreprise": nom,
                               "element": R.add(3, "fait" if d else "fait", f"{nom} : délai d'exécution {('« ' + d + ' »') if d else 'non indiqué dans l’offre'}.",
                                                rubrique="planning", quote_id=qid, sources=[{"type": "offre", "quote_id": qid, "entreprise": nom, "texte": d}] if d else [],
                                                manque=None if d else "délai d'exécution")})

    # conformité (synthèse des états CCTP)
    for qid, nom in noms.items():
        it = ind.get(qid, {})
        det = it.get("conformite_detail") or {}
        if det:
            v3["conformite"].append(R.add(3, "calcul", f"{nom} : conformité au CCTP {pct(it.get('conformite') or 0)} — "
                                          + ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in det.items()) + ".",
                                          rubrique="conformite", quote_id=qid, sources=[_src_analyse("cctp", "confrontation au CCTP (phase 3)")],
                                          calcul={"formule": "moyenne des scores des articles", "resultat": it.get("conformite")}))

    hyp = []
    if (analyse.get("metres") or {}).get("limite"):
        hyp.append(R.add(3, "hypothese", analyse["metres"]["limite"], rubrique="hypotheses", sources=[_src_analyse("metres", "croisé des métrés")]))
    hyp.append(R.add(3, "hypothese", "Une prestation « incluse » est une prestation mentionnée dans l'offre : la mention ne prouve ni la quantité ni la qualité. "
                     "Les règles de prestations implicites, d'interfaces, de risques et de planning sont celles de la base de connaissances de l'agence "
                     f"({', '.join(b['id'] + ' v' + str(b['version']) for b in base['bases'])}), au statut « {base['bases'][0]['statut'] if base['bases'] else '?'} ».",
                     rubrique="hypotheses", sources=[{"type": "base", "ref": b["id"], "texte": b["titre"]} for b in base["bases"]]))

    # recommandation
    dec = analyse.get("decision_proposee") or {}
    md_q = md and md.get("quote_id")
    md_nom = md and md.get("entreprise")
    reco = []
    if concl == "non_comparables_en_l_etat" and md_q:
        reco.append(R.add(3, "recommandation", f"Avant toute décision, demander à {md_nom} une fiche technique détaillée et une confirmation écrite du "
                          "périmètre de fourniture et de pose ; demander aux autres entreprises les précisions listées ; puis relancer la comparaison.",
                          rubrique="recommandation", quote_id=md_q, sources=[_src_analyse("demandes", "demandes de précisions")], confiance="moyenne"))
    elif dec.get("libelle"):
        reco.append(R.add(3, "recommandation", f"Décision proposée par les règles : {dec['libelle']}"
                          + (f" — {dec['entreprise']}" if dec.get("entreprise") else "") + ".", rubrique="recommandation",
                          sources=[_src_analyse("decision", "décision proposée (phase 3)")], confiance="moyenne"))
    reco.append(R.add(3, "validation", "La décision appartient à une personne habilitée : cette analyse n'attribue pas le marché et ne vaut ni validation "
                      "technique ni avis juridique.", rubrique="recommandation"))
    v3["recommandation"] = reco
    v3["hypotheses"] = hyp

    # ================================================================ NIVEAU 4 — synthèse croisée
    phrases = _synthese(R, noms, md, classement, concl, eco, e_comp, v2, v3, manquants, reco)
    v4 = {"phrases": phrases, "manquants": [{"quote_id": q, "entreprise": noms.get(q), "informations": xs} for q, xs in manquants.items() if xs]}
    return {"version": VERSION, "lot": {k: lot.get(k) for k in ("id", "code", "libelle", "categories")},
            "vues": {"1": v1, "2": v2, "3": v3, "4": v4}, "niveaux": NIVEAUX, "types": TYPES,
            "elements": R.items, "bases": base["bases"],
            "limites": ["Seul ce qui est écrit dans les pièces est lu : aucune caractéristique produit, norme, DTU ou prix de marché n'est supposé.",
                        "Les règles de la base de connaissances disent ce qu'il faut vérifier, pas ce qui est exigé : la référence est le CCTP.",
                        "Les probabilités des risques sont qualitatives : « constatée » quand le fait est écrit, « possible » quand une information manque."]}


def _ix(eid: str) -> int:
    return int(eid.split("-")[1]) - 1


def _poste_principal(postes: list[dict], qa: str, qb: str):
    best = None
    for p in sorted(postes, key=lambda p: -(p.get("poids") or 0)):
        oa = next((o for o in p.get("offres") or [] if o["quote_id"] == qa), None)
        ob = next((o for o in p.get("offres") or [] if o["quote_id"] == qb), None)
        if oa and ob:
            best = (oa, ob)
            break
    return best


def _prix_separe(postes, implicite, qid, noms):
    """Une autre offre chiffre-t-elle cette prestation sur une ligne à part ? Alors son montant sert d'estimation."""
    ouv_mots = None
    for p in postes:
        for o in p.get("offres") or []:
            if o["quote_id"] == qid or o.get("amount") in (None, 0):
                continue
            des = o.get("designation") or ""
            if not ouv_mots:
                ouv_mots = [m for imp in K.charger()["ouvrages"] for i2 in imp.get("implicites", []) if i2["id"] == implicite["id"] for m in i2["mots"]]
            principal = len(des) > 0 and any(w in K._f(des) for w in (" doublage ", " isolation ", " cloison ", " fenetre "))
            if not principal and K.mots_trouves(des, ouv_mots or []):
                return {"quote_id": o["quote_id"], "entreprise": noms.get(o["quote_id"]), "line_id": o.get("line_id"), "page": o.get("page"),
                        "texte": des[:120], "montant": D(o["amount"])}
    return None


def _cctp_exige_acoustique_feu(cctp, article) -> bool:
    a = next((x for x in cctp if x.get("article") == article), None)
    t = K._f((a or {}).get("texte"))
    return any(m in t for m in (" acoustique", " feu ", " reaction au feu", " incendie"))


def _offre_justifie_acoustique_feu(cctp, article, qid) -> bool:
    """L'offre écrit-elle une performance acoustique ou un classement au feu pour cet article ? (lecture de la ligne)"""
    a = next((x for x in cctp if x.get("article") == article), None)
    prop = (((a or {}).get("offres") or {}).get(qid) or {}).get("proposition") or {}
    c = T.caracteristiques(prop.get("designation"))
    return bool(c.valeurs.get("acoustique") or c.feu)


def _risque(v3, R, rid, qid, nom, probabilite, element, objet):
    k = (rid, qid, objet)
    if any((x["id"], x.get("quote_id"), x.get("objet")) == k for x in v3["risques"]):
        return
    try:
        r = K.risque(rid, quote_id=qid, entreprise=nom, objet=objet, probabilite=probabilite)
    except KeyError:  # risque retiré ou renommé dans la base de l'agence : il n'est pas inventé, il est omis
        return
    r["element"] = R.add(3, "interpretation", f"Risque {r['libelle_categorie'].lower()} — {r['libelle']}" + (f" ({nom})" if nom else "")
                         + f" : {objet}. Probabilité : {probabilite} ; gravité : {r['gravite']} (règle de l'agence). Prévention : {r['prevention']}",
                         rubrique="risques", quote_id=qid, sources=(element or {}).get("sources", [])[:4] + [{"type": "base", "ref": r.get("base"), "texte": "registre des risques"}],
                         confiance="moyenne")
    r["fonde_sur"] = element["id"] if element else None
    v3["risques"].append(r)


def _synthese(R, noms, md, classement, concl, eco, e_comp, v2, v3, manquants, reco) -> list[dict]:
    out = []

    def phrase(texte, type_, fondements):
        eid = R.add(4, type_, texte, rubrique="synthese", sources=[s for f in fondements if f for s in R.items[_ix(f)]["sources"]][:8])
        R.items[_ix(eid)]["fondements"] = [f for f in fondements if f]
        out.append({"element": eid, "texte": texte, "type": type_, "fondements": [f for f in fondements if f]})

    if not md or not md.get("quote_id"):
        phrase("Les montants des offres ne permettent pas de désigner un moins-disant : la synthèse ne peut pas être établie.", "interpretation", [e_comp])
        return out
    q, nom = md["quote_id"], md["entreprise"]
    phrase(f"{nom} présente le prix initial le plus faible"
           + (f" ({eur(classement[0]['montant_calcule_ht'])} HT, contre {eur(classement[1]['montant_calcule_ht'])} HT pour {noms[classement[1]['quote_id']]})" if len(classement) >= 2 else "")
           + ".", "calcul", [eco] if eco else [])
    lacunes, fond = [], []
    courts = {"R et λ de l'isolant": "les caractéristiques de l'isolant (résistance thermique R, conductivité λ)",
              "mode de pose et ossature": "le mode de pose et l'ossature", "performance acoustique": "la performance acoustique"}
    for el in v2["postes"]:
        for eid in el["performances"] + el["fixation"] + el["acoustique"]:
            it = R.items[_ix(eid)]
            if it["quote_id"] == q and it.get("manque"):
                lacunes.append(courts.get(it["manque"], it["manque"]))
                fond.append(eid)
    pose_absente = "le mode de pose et l'ossature" in lacunes
    implicites = {}
    for bloc in v2["implicites"]:
        for x in bloc["prestations"]:
            implicites.setdefault(x["id"], {})[bloc["quote_id"]] = x
    for iid, par in implicites.items():
        x = par.get(q)
        if not x or (iid == "ossature" and pose_absente):
            continue
        autres_incl = [noms.get(k) for k, y in par.items() if k != q and y["statut"] == "inclus"]
        if x["statut"] == "a_confirmer" or (x["statut"] == "non_identifie" and autres_incl):
            lacunes.append(ARTICLES.get(iid, "« " + _min(x["libelle"].split(" (")[0]) + " »"))
            fond.append(x["element"])
    itf = []
    for i in v2["interfaces"]:
        for pt in i["points"]:
            mien = [c for c in pt["cotes"] if any(o for o in c["portent"])]
            if pt["statut"] == "a_organiser" or any(x["quote_id"] == q for c in pt["cotes"] for x in c["portent"]):
                continue
            if pt["statut"] in ("non_attribue", "exclu") or mien:
                itf.append(pt)
    if itf:
        lacunes.append("le traitement de certaines interfaces (" + _liste([_min(pt["libelle"]) for pt in itf[:3]]) + ")")
        fond += [pt["element"] for pt in itf[:3]]
    lacunes = list(dict.fromkeys(lacunes))
    if lacunes:
        phrase(f"Toutefois, son offre ne précise pas suffisamment {_liste(lacunes[:8])}.", "interpretation", fond[:12])
    mieux = []
    for el in v2["postes"]:
        for eid in el["performances"]:
            it = R.items[_ix(eid)]
            if it["quote_id"] != q and not it.get("manque"):
                mieux.append((noms.get(it["quote_id"]), eid))
    if mieux:
        qui = list(dict.fromkeys(n for n, _ in mieux))
        phrase(f"À l'inverse, {_liste(qui)} {'indiquent' if len(qui) > 1 else 'indique'} la performance thermique de l'isolant proposé.", "fait",
               [e for _, e in mieux][:4])
    if concl == "non_comparables_en_l_etat":
        phrase("Les offres ne peuvent donc pas être considérées comme techniquement équivalentes en l'état.", "interpretation", [e_comp] + fond[:3])
        if eco:
            phrase("L'économie initiale constatée est intéressante, mais elle doit être confirmée après clarification des prestations et "
                   "vérification des performances annoncées.", "interpretation", [eco, e_comp])
    elif concl:
        phrase(f"Comparabilité du lot : {_min(R.items[_ix(e_comp)]['texte'].split('.')[0])}.", "interpretation", [e_comp])
    risques_md = [r for r in v3["risques"] if r.get("quote_id") == q and r["gravite"] in ("forte", "moyenne")]
    if risques_md:
        phrase(f"Principaux risques liés à cette offre : {_liste([_min(r['libelle']) for r in risques_md[:3]])}.", "interpretation",
               [r["element"] for r in risques_md[:3]])
    if manquants.get(q):
        phrase(f"Il est recommandé de demander à {nom} une fiche technique détaillée et une confirmation écrite du périmètre de fourniture et "
               f"de pose avant toute décision, en particulier : {_liste(manquants[q][:4])}.", "recommandation", reco[:1])
    elif reco:
        phrase(R.items[_ix(reco[0])]["texte"], "recommandation", reco[:1])
    phrase("Cette synthèse est une aide à la décision : elle doit être validée par une personne habilitée.", "validation", reco[-1:])
    return out
