"""Analyse des marchés, phase 7 : trois niveaux et scénarios, à partir des données du projet.

Ce service lit, pour chaque lot du projet, le comparatif le plus récent (vue de décision de la phase 3), les offres du
lot (pour les interfaces) et la base de connaissances, puis appelle les moteurs purs :
- ``ai/analysis/niveaux.py`` : vues 1 à 4 d'un lot ;
- ``ai/analysis/scenarios.py`` : scénarios livrés d'office et scénarios de l'utilisateur.
Rien n'est écrit ici : les scénarios enregistrés ne contiennent que leurs hypothèses (table market_scenarios).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ai.analysis import connaissances as K
from ai.analysis import lexique
from ai.analysis import niveaux as N
from ai.analysis import scenarios as S

from ..models import Comparison, Lot, MarketScenario, Quote, QuoteLine, User

LIBELLE_QUOTE = "Offre"


def _lot_label(lt: Lot) -> str:
    return f"Lot {lt.code} – {lt.name}"


def contexte(db: Session, user: User, project_id: str) -> list[dict]:
    """Lots du projet avec leur dernier comparatif analysé et les lignes de leurs offres (pour les interfaces)."""
    lots = (db.query(Lot).filter(Lot.agency_id == user.agency_id, Lot.project_id == project_id, Lot.deleted.is_(False))
            .order_by(Lot.code).all())
    latest: dict[str, Comparison] = {}
    for c in (db.query(Comparison).filter(Comparison.agency_id == user.agency_id, Comparison.project_id == project_id,
                                          Comparison.deleted.is_(False)).order_by(Comparison.created_at)):
        if c.lot_id and (c.result or {}).get("analyse_marche"):
            latest[c.lot_id] = c
    out = []
    for lt in lots:
        c = latest.get(lt.id)
        res = (c.result or {}) if c else {}
        a = res.get("analyse_marche")
        offres = []
        if a:
            summ = {s["quote_id"]: s for s in res.get("summaries", [])}
            lignes: dict[str, list] = {q: [] for q in summ}
            for p in (a.get("comparabilite") or {}).get("postes", []):
                for o in p.get("offres") or []:
                    lignes.setdefault(o["quote_id"], []).append({"line_id": o.get("line_id"), "page": o.get("page"),
                                                                 "designation": o.get("designation")})
            offres = [{"quote_id": q, "entreprise": s["company"], "lignes": lignes.get(q, []),
                       "exclusions": s.get("exclusions") or []} for q, s in summ.items()]
        else:
            qs = (db.query(Quote).filter(Quote.agency_id == user.agency_id, Quote.project_id == project_id, Quote.lot_id == lt.id,
                                         Quote.deleted.is_(False), Quote.status != "rejete").all())
            for q in qs:
                lns = db.query(QuoteLine).filter(QuoteLine.quote_id == q.id, QuoteLine.deleted.is_(False)).order_by(QuoteLine.position).all()
                offres.append({"quote_id": q.id, "entreprise": q.company_name_raw or q.reference or LIBELLE_QUOTE,
                               "lignes": [{"line_id": ln.id, "page": getattr(ln, "page", None), "designation": ln.designation} for ln in lns],
                               "exclusions": q.exclusions or []})
        out.append({"id": lt.id, "code": lt.code, "libelle": _lot_label(lt), "categories": lexique.lot_categories(lt.name),
                    "budget": float(lt.budget) if lt.budget is not None else None, "analyse": a,
                    "summaries": res.get("summaries", []), "comparison_id": c.id if c else None,
                    "comparison_title": c.title if c else None,
                    "comparison_date": c.created_at.isoformat() if c else None, "offres": offres})
    return out


def niveaux(db: Session, user: User, project_id: str, lot_id: str, ctx: list[dict] | None = None) -> dict:
    ctx = ctx if ctx is not None else contexte(db, user, project_id)
    lot = next((x for x in ctx if x["id"] == lot_id), None)
    if not lot:
        raise LookupError("lot")
    if not lot["analyse"]:
        return {"lot": {k: lot[k] for k in ("id", "code", "libelle", "categories")}, "disponible": False,
                "motif": "Ce lot n'a pas encore de comparatif analysé : lancez la comparaison des offres du lot."}
    r = N.analyser(lot, lot["analyse"], lot["summaries"], ctx)
    r.update(disponible=True, comparison_id=lot["comparison_id"], comparison_title=lot["comparison_title"],
             comparison_date=lot["comparison_date"])
    return r


def _apports(db, user, project_id, ctx) -> tuple[dict, dict, dict]:
    """Compléments chiffrés, prestations non chiffrables et risques de chaque offre, lus dans les trois niveaux de chaque lot."""
    compl, risques, nonch = {}, {}, {}
    for lot in ctx:
        if not lot["analyse"]:
            continue
        r = N.analyser(lot, lot["analyse"], lot["summaries"], ctx)
        v3 = r["vues"]["3"]
        compl[lot["id"]] = {x["quote_id"]: x["complements_chiffres_ht"] for x in v3["montants"]}
        nonch[lot["id"]] = {x["quote_id"]: x.get("non_chiffrables") or [] for x in v3["montants"]}
        rs: dict = {}
        for x in v3["risques"]:
            rs.setdefault(x.get("quote_id"), []).append({k: x.get(k) for k in ("id", "libelle", "libelle_categorie", "gravite",
                                                                                 "probabilite", "objet", "quote_id", "entreprise", "prevention")})
        risques[lot["id"]] = rs
    return compl, risques, nonch


def _ctx_cache(db, user, project_id, cache: dict | None):
    if cache is not None and "ctx" in cache:
        return cache["ctx"], cache["compl"], cache["risques"], cache["nonch"]
    ctx = contexte(db, user, project_id)
    compl, risques, nonch = _apports(db, user, project_id, ctx)
    if cache is not None:
        cache.update(ctx=ctx, compl=compl, risques=risques, nonch=nonch)
    return ctx, compl, risques, nonch


def calculer(db: Session, user: User, project_id: str, base: str, operations: list[dict], reference: str | None = None,
             cache: dict | None = None, _profondeur: int = 0) -> dict:
    cache = cache if cache is not None else {}
    ctx, compl, risques, nonch = _ctx_cache(db, user, project_id, cache)
    ref, ref_nom = None, None
    if reference and _profondeur < 2:
        if reference in S.PREDEFINIS:
            ref, ref_nom = calculer(db, user, project_id, reference, [], None, cache, _profondeur + 1), S.PREDEFINIS[reference]["nom"]
        else:
            sc = db.get(MarketScenario, reference)
            if sc and sc.agency_id == user.agency_id and sc.project_id == project_id and not sc.deleted:
                ref = calculer(db, user, project_id, sc.base, sc.operations or [], None, cache, _profondeur + 1)
                ref_nom = sc.name  # le nom n'est lu que pour un scénario de la même agence et du même projet
    r = S.calculer(ctx, operations, base=base, complements=compl, risques=risques, reference=ref, non_chiffrables=nonch)
    r["reference"] = reference
    r["reference_nom"] = ref_nom
    return r


def predefinis(db: Session, user: User, project_id: str, cache: dict | None = None) -> list[dict]:
    cache = cache if cache is not None else {}
    out = []
    for k, d in S.PREDEFINIS.items():
        r = calculer(db, user, project_id, k, [], None if k == "equilibre" else "equilibre", cache)
        out.append({"id": k, "nom": d["nom"], "predefini": True, "base": k, "principe": d["principe"], "resultat": r})
    return out


def catalogue(db: Session, user: User, project_id: str, cache: dict | None = None) -> list[dict]:
    """Ce que l'éditeur de scénario propose : lots comparés, offres avec leurs montants, postes avec PU et quantité."""
    ctx, _, _, _ = _ctx_cache(db, user, project_id, cache if cache is not None else {})
    out = []
    for lot in ctx:
        a = lot["analyse"]
        if not a:
            out.append({"lot_id": lot["id"], "code": lot["code"], "libelle": lot["libelle"], "compare": False, "offres": [], "postes": []})
            continue
        ind = {x["quote_id"]: x for x in a.get("indicateurs", [])}
        recal = {x["quote_id"]: {d["key"]: d for d in x.get("detail", [])} for x in (a.get("recalage") or {}).get("offres", [])}
        postes = []
        for p in (a.get("comparabilite") or {}).get("postes", []):
            postes.append({"key": p["key"], "designation": p["designation"], "unite": p.get("unite"),
                           "offres": {o["quote_id"]: {"quantite": o.get("quantity"), "pu": o.get("unit_price"), "montant": o.get("amount")}
                                      for o in p.get("offres") or []},
                           "omis": {q: d.get("montant") for q, dd in recal.items() for k, d in dd.items() if k == p["key"] and d.get("ajoute")}})
        out.append({"lot_id": lot["id"], "code": lot["code"], "libelle": lot["libelle"], "compare": True, "budget": lot["budget"],
                    "offres": [{"quote_id": s["quote_id"], "entreprise": s["company"],
                                "prix_annonce_ht": (ind.get(s["quote_id"]) or {}).get("montant_calcule_ht"),
                                "cout_estime_ht": (ind.get(s["quote_id"]) or {}).get("montant_recale_ht")} for s in lot["summaries"]],
                    "postes": postes})
    return out


def entreprises(cat: list[dict]) -> list[str]:
    vus = []
    for lot in cat:
        for o in lot["offres"]:
            if o["entreprise"] not in vus:
                vus.append(o["entreprise"])
    return vus


def base_connaissances() -> dict:
    b = K.charger()
    return {"bases": b["bases"], "ouvrages": [{"id": o["id"], "libelle": o["libelle"], "fonction": o.get("fonction"),
                                              "implicites": [{"id": i["id"], "libelle": i["libelle"]} for i in o.get("implicites", [])]}
                                             for o in b["ouvrages"]],
            "interfaces": [{"id": i["id"], "libelle": i["libelle"], "lots": i["lots"], "points": [p["libelle"] for p in i["points"]]}
                           for i in b["interfaces"]],
            "risques": list(b["risques"].values()), "planning": b["planning"],
            "statuts_implicites": K.STATUTS_IMPLICITE, "statuts_interfaces": K.STATUTS_INTERFACE}
