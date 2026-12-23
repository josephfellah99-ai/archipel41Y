"""Croisé des métrés, recalage des offres et budgets du lot (phase 3).

Portage, sous forme de fonctions pures et testées, de la logique du comparatif ``invoice_champs`` :

- **croisé des métrés** : pour chaque poste, la quantité de référence (DPGF) est comparée aux quantités des offres.
  Si la majorité des entreprises s'écarte dans le même sens, c'est le métré de référence qu'il faut vérifier ; si une
  seule s'écarte, c'est son offre (erreur ou interprétation) ;
- **recalage** : chaque offre est recalculée sur les quantités de référence (quantité de référence × prix unitaire de
  l'entreprise). Un poste omis ou exclu est valorisé au prix unitaire médian des autres offres, à défaut au prix estimé
  de la DPGF ; un poste hors DQE garde le montant de l'entreprise. Chaque montant indique sa base de calcul ;
- **budget plancher** : le moins-disant tel que présenté (montant HT recalculé le plus bas) ;
  **budget probable** : le plus bas des montants recalés, c'est-à-dire des offres ramenées au même périmètre et aux
  mêmes quantités.

Tous les montants sont calculés en ``Decimal`` et arrondis au centime. Aucun prix n'est inventé : un poste qu'aucune
base ne permet de valoriser est compté « non valorisable » et signalé.
"""
from __future__ import annotations

import statistics
from decimal import ROUND_HALF_UP, Decimal

from ai.document_analysis.numbers import normalize_unit

TOLERANCE_QUANTITE = Decimal("0.05")  # paramètre repris d'invoice_champs : au-delà, la quantité est signalée divergente
FORFAITS = {"ft", "ens"}
CENT = Decimal("0.01")
CHIFFREES = ("inclus", "a_verifier", "non_comparable")

DIAGNOSTICS = {
    "ok": "Quantités concordantes",
    "non_chiffre": "Poste chiffré par aucune offre",
    "une_seule_offre": "Écart : une seule offre chiffre ce poste",
    "metre_reference_a_verifier": "Métré de référence à vérifier",
    "ecarts_partages": "Écarts partagés : à arbitrer",
    "ecart_isole": "Écart isolé : vérifier l'offre concernée",
    "forfait": "Poste au forfait : quantité non comparée",
}


def D(v) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


def money(v: Decimal) -> Decimal:
    return D(v).quantize(CENT, rounding=ROUND_HALF_UP)


def _num(v) -> float:
    return float(money(v))


def _qte_ref(row: dict, has_reference: bool) -> tuple[Decimal | None, str]:
    """Quantité de référence d'un poste : DPGF si elle existe, sinon médiane des quantités des offres."""
    if has_reference and row.get("quantity") not in (None, ""):
        return D(row["quantity"]), "DPGF"
    qs = [D(c["quantity"]) for c in row["cells"].values()
          if c.get("status") in CHIFFREES and c.get("quantity") not in (None, "") and normalize_unit(c.get("unit")) not in FORFAITS]
    if qs:
        return D(statistics.median(qs)), "médiane des quantités des offres (pas de métré de référence)"
    return None, "aucune"


def croise_metres(result: dict) -> dict:
    """Diagnostic par poste du croisé des métrés. ``result`` : sortie de ``comparator.compare``."""
    has_ref = bool(result.get("has_reference"))
    noms = {s["quote_id"]: s["company"] for s in result["summaries"]}
    postes = []
    for row in result["rows"]:
        if row.get("extra"):
            continue
        ref, base = _qte_ref(row, has_ref)
        ref_u = normalize_unit(row.get("unit"))
        offres = []
        for qid, c in row["cells"].items():
            if c.get("status") not in CHIFFREES or c.get("quantity") in (None, ""):
                continue
            if normalize_unit(c.get("unit")) in FORFAITS:
                continue
            q = D(c["quantity"])
            ecart = (q / ref - 1) if ref else None
            offres.append({"quote_id": qid, "entreprise": noms.get(qid, qid), "quantite": float(q), "unite": c.get("unit"),
                           "ecart": (round(float(ecart), 4) if ecart is not None else None),
                           "hors_tolerance": bool(ecart is not None and abs(ecart) > TOLERANCE_QUANTITE),
                           "line_id": c.get("line_id")})
        nb = len(offres)
        nh = sum(1 for o in offres if o["hors_tolerance"])
        if ref_u in FORFAITS:
            diag = "forfait"
        elif nb == 0:
            diag = "non_chiffre"
        elif nh == 0:
            diag = "ok"
        elif nb == 1:
            diag = "une_seule_offre"
        elif nh * 2 > nb:
            diag = "metre_reference_a_verifier"
        elif nh * 2 == nb:
            diag = "ecarts_partages"
        else:
            diag = "ecart_isole"
        if diag == "metre_reference_a_verifier" and not has_ref:
            diag = "ecarts_partages"  # sans métré de référence, la référence est la médiane : seul l'écart isolé est probant
        med = statistics.median([o["quantite"] for o in offres]) if offres else None
        postes.append({"key": row["key"], "code": row.get("code"), "designation": row["designation"], "unite": row.get("unit"),
                       "quantite_reference": (float(ref) if ref is not None else None), "base_reference": base,
                       "quantite_mediane": med,
                       "ecart_mediane": (round(med / float(ref) - 1, 4) if med is not None and ref else None),
                       "offres": offres, "nb_offres": nb, "nb_hors_tolerance": nh,
                       "diagnostic": diag, "libelle": DIAGNOSTICS[diag],
                       "isolees": [o["quote_id"] for o in offres if o["hors_tolerance"]] if diag == "ecart_isole" else []})
    return {"tolerance": float(TOLERANCE_QUANTITE), "reference": "DPGF" if has_ref else "médiane des offres",
            "postes": postes,
            "a_verifier": [p for p in postes if p["diagnostic"] in ("metre_reference_a_verifier", "ecarts_partages", "ecart_isole",
                                                                     "une_seule_offre")],
            "lecture": ("Si la majorité des entreprises s'écarte dans le même sens, c'est le métré de référence qu'il faut "
                        "vérifier ; si une seule s'écarte, c'est son offre (erreur ou interprétation)."),
            "limite": (None if has_ref else "Aucun métré de référence : la référence est la médiane des quantités des offres. "
                                            "Le croisé ne peut alors détecter que les écarts isolés.")}


def recaler(result: dict) -> dict:
    """Montant de chaque offre recalculé sur les quantités de référence, omissions valorisées, avec la base de chaque montant."""
    has_ref = bool(result.get("has_reference"))
    sums = result["summaries"]
    detail: dict[str, list] = {s["quote_id"]: [] for s in sums}
    tot: dict[str, Decimal] = {s["quote_id"]: Decimal("0") for s in sums}
    ajoute: dict[str, Decimal] = {s["quote_id"]: Decimal("0") for s in sums}
    non_val: dict[str, int] = {s["quote_id"]: 0 for s in sums}
    for row in result["rows"]:
        ref, base_ref = _qte_ref(row, has_ref)
        ref_u = normalize_unit(row.get("unit"))
        cells = row["cells"]
        for qid, c in cells.items():
            if qid not in tot:
                continue
            st = c.get("status")
            ligne = {"key": row["key"], "designation": row["designation"], "statut": st}
            if row.get("extra"):
                if st in CHIFFREES and c.get("amount") is not None:
                    m = money(D(c["amount"]))
                    ligne.update(montant=_num(m), base="poste hors DQE : montant de l'entreprise conservé", provenance="extrait")
                    tot[qid] += m
                    detail[qid].append(ligne)
                continue
            if st in CHIFFREES and c.get("amount") is not None:
                u = normalize_unit(c.get("unit"))
                if ref is not None and c.get("unit_price") not in (None, "") and u not in FORFAITS and ref_u not in FORFAITS \
                        and (not ref_u or not u or u == ref_u):
                    m = money(ref * D(c["unit_price"]))
                    ligne.update(montant=_num(m), base=f"quantité de référence ({base_ref}) {_q(ref)} × PU de l'offre {_q(D(c['unit_price']))}",
                                 provenance="calcule", quantite_offre=c.get("quantity"))
                else:
                    m = money(D(c["amount"]))
                    ligne.update(montant=_num(m), base="montant de l'offre (forfait ou quantité non recalculable)", provenance="extrait")
                tot[qid] += m
                detail[qid].append(ligne)
                continue
            if st in ("non_renseigne", "non_inclus"):
                autres = [D(x["unit_price"]) for q2, x in cells.items() if q2 != qid and x.get("status") == "inclus"
                          and x.get("unit_price") not in (None, "") and normalize_unit(x.get("unit")) not in FORFAITS]
                autres_m = [D(x["amount"]) for q2, x in cells.items() if q2 != qid and x.get("status") == "inclus" and x.get("amount")]
                if ref is not None and autres and ref_u not in FORFAITS:
                    pu = D(statistics.median(autres))
                    m = money(ref * pu)
                    base = f"poste {'exclu' if st == 'non_inclus' else 'omis'} : quantité de référence {_q(ref)} × PU médian des autres offres {_q(pu)} ({len(autres)} offre(s))"
                elif ref is not None and row.get("estimated_unit_price") not in (None, ""):
                    m = money(ref * D(row["estimated_unit_price"]))
                    base = f"poste {'exclu' if st == 'non_inclus' else 'omis'} : quantité de référence {_q(ref)} × PU estimé de la DPGF"
                elif autres_m:
                    m = money(D(statistics.median(autres_m)))
                    base = f"poste {'exclu' if st == 'non_inclus' else 'omis'} : montant médian des autres offres ({len(autres_m)})"
                else:
                    non_val[qid] += 1
                    ligne.update(montant=None, base="poste omis : aucune base de valorisation (ni PU d'une autre offre, ni estimation)",
                                 provenance="non_disponible")
                    detail[qid].append(ligne)
                    continue
                ligne.update(montant=_num(m), base=base, provenance="estime", ajoute=True)
                tot[qid] += m
                ajoute[qid] += m
                detail[qid].append(ligne)
    offres = []
    for s in sums:
        qid = s["quote_id"]
        offres.append({"quote_id": qid, "entreprise": s["company"], "montant_calcule_ht": s["total_ht"],
                       "montant_recale_ht": _num(tot[qid]), "montant_ajoute_ht": _num(ajoute[qid]),
                       "ecart_recalage_ht": _num(tot[qid] - D(s["total_ht"] or 0)),
                       "postes_non_valorisables": non_val[qid], "detail": detail[qid]})
    return {"offres": offres,
            "methode": ("Montant recalé = quantité de référence × PU de l'entreprise. Poste omis ou exclu : quantité de "
                        "référence × PU médian des autres offres, à défaut PU estimé de la DPGF. Poste hors DQE : montant "
                        "de l'entreprise conservé. Neutralise les écarts de métré pour comparer les prix à quantités égales."),
            "reference": "DPGF" if has_ref else "médiane des quantités des offres"}


def budgets(result: dict, recalage: dict) -> dict:
    """Budget plancher (moins-disant tel que présenté) et budget probable (plus bas des montants recalés)."""
    sums = [s for s in result["summaries"] if s.get("total_ht")]
    if not sums:
        return {"plancher": None, "probable": None}
    md = min(sums, key=lambda s: s["total_ht"])
    offres = [o for o in recalage["offres"] if o["montant_recale_ht"]]
    pr = min(offres, key=lambda o: o["montant_recale_ht"]) if offres else None
    vals = sorted(o["montant_recale_ht"] for o in offres)
    return {
        "plancher": {"montant_ht": md["total_ht"], "quote_id": md["quote_id"], "entreprise": md["company"],
                     "base": "montant HT recalculé le plus bas, offre telle que présentée (sans correction de périmètre)"},
        "probable": ({"montant_ht": pr["montant_recale_ht"], "quote_id": pr["quote_id"], "entreprise": pr["entreprise"],
                      "base": "plus bas des montants recalés : mêmes quantités de référence, omissions valorisées",
                      "fourchette": [vals[0], vals[-1]]} if pr else None),
        "ecart_ht": (_num(D(pr["montant_recale_ht"]) - D(md["total_ht"])) if pr else None),
    }


def _q(v: Decimal) -> str:
    v = D(v).normalize()
    return format(v, "f").replace(".", ",")
