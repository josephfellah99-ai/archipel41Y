"""Scénarios économiques (phase 7) : rejouer des hypothèses sur les offres, sans toucher aux données d'origine.

Un scénario est une liste d'opérations appliquées, dans l'ordre, à une copie des données de chaque lot (vue de décision
de la phase 3). Rien n'est écrit dans les offres, les comparatifs ou les décisions : seules les opérations sont
enregistrées, et le calcul est refait à chaque lecture.

Opérations :
- ``choisir`` {lot_id, quote_id} : retenir une autre entreprise pour un lot ;
- ``regrouper`` {lot_ids, entreprise} : confier plusieurs lots à une même entreprise (seulement là où elle a remis une
  offre ; ailleurs le lot garde son choix et le scénario le signale) ;
- ``retirer`` {lot_id, poste_key} : retirer une prestation (option) de l'offre retenue ;
- ``ajouter`` {lot_id, poste_key | designation, montant?} : ajouter une prestation oubliée, valorisée comme au recalage
  (quantité de référence × PU médian des autres offres) ou au montant saisi, marqué « saisi » ;
- ``quantite`` {lot_id, poste_key, quantite} : modifier une quantité (nouveau montant = quantité × PU de l'offre) ;
- ``hausse`` {taux, lot_ids?} : simuler une hausse (ou une baisse) des prix ;
- ``delai`` {lot_id, jours} : noter un délai d'intervention modifié (repris au planning comme hypothèse).

Trois scénarios sont livrés d'office, lus dans les cinq lectures de chaque lot : économique (moins-disant), équilibré
(meilleur équilibre) et qualitatif et technique (plus conforme, à défaut plus complet). Ils ne retiennent personne :
ce sont des simulations.

Chaque résultat distingue le prix annoncé (montants des offres), le coût estimé (même périmètre, recalage) et le coût
potentiel (coût estimé + compléments chiffrés à partir des pièces). Calculs en décimal, au centime.
"""
from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation

from ai.document_analysis.numbers import fold

from . import connaissances as K

VERSION = "phase7-1"
CENT = Decimal("0.01")
OPERATIONS = {"choisir": "Changer d'entreprise", "regrouper": "Regrouper des lots", "retirer": "Retirer une prestation",
              "ajouter": "Ajouter une prestation oubliée", "quantite": "Modifier une quantité", "hausse": "Simuler une hausse des prix",
              "delai": "Modifier un délai d'intervention"}
PREDEFINIS = {
    "economique": {"nom": "Scénario économique", "lectures": ["moins_disant"],
                   "principe": "Pour chaque lot, l'offre au prix annoncé le plus bas (moins-disant). Le moins-disant n'est pas le mieux-disant."},
    "equilibre": {"nom": "Scénario équilibré", "lectures": ["meilleur_equilibre", "moins_disant"],
                  "principe": "Pour chaque lot, l'offre au meilleur équilibre prix recalé, conformité, complétude et risque (pondération lisible de la phase 3)."},
    "qualitatif": {"nom": "Scénario qualitatif et technique", "lectures": ["plus_conforme", "plus_complet", "moins_risque", "meilleur_equilibre"],
                   "principe": "Pour chaque lot, l'offre la plus conforme au CCTP ; à défaut, la plus complète, puis la moins risquée."},
}


def D(v) -> Decimal:
    return Decimal(str(v)) if v not in (None, "") else Decimal("0")


def m(v: Decimal) -> float:
    return float(D(v).quantize(CENT))


def nombre_saisi(v, libelle: str) -> Decimal:
    """Valeur saisie dans une opération : un nombre fini, sinon une erreur lisible (jamais une erreur serveur)."""
    if isinstance(v, bool):
        raise ErreurScenario(f"{libelle} : un nombre est attendu.")
    try:
        d = Decimal(str(v).strip().replace(",", ".")) if v not in (None, "") else None
    except (InvalidOperation, ValueError, TypeError):
        d = None
    if d is None or not d.is_finite():
        raise ErreurScenario(f"{libelle} : un nombre est attendu (valeur reçue : « {str(v)[:30]} »).")
    return d


def _norm(s: str | None) -> str:
    return " ".join(fold(s or "").split())


class ErreurScenario(ValueError):
    pass


def _etat_lot(lot: dict) -> dict:
    a = lot["analyse"]
    ind = {x["quote_id"]: x for x in a.get("indicateurs", [])}
    recal = {x["quote_id"]: x for x in (a.get("recalage") or {}).get("offres", [])}
    noms = {s["quote_id"]: s["company"] for s in lot.get("summaries", [])} or {k: v.get("entreprise") for k, v in ind.items()}
    postes = (a.get("comparabilite") or {}).get("postes") or []
    return {"lot": lot, "ind": ind, "recal": recal, "noms": noms, "postes": postes, "quote_id": None, "motif": "",
            "ajustements": [], "taux": Decimal("0"), "delai": None, "alertes": []}


def _lecture(a: dict, codes: list[str]) -> tuple[str | None, str | None]:
    lect = {x["code"]: x for x in a.get("lectures", [])}
    for c in codes:
        x = lect.get(c)
        if x and x.get("quote_id"):
            return x["quote_id"], f"{x.get('titre') or c}"
    return None, None


def _offre(etat: dict, qid: str, key: str) -> dict | None:
    p = next((p for p in etat["postes"] if p["key"] == key), None)
    return p and next((o for o in p.get("offres") or [] if o["quote_id"] == qid), None)


def _ligne_recal(etat: dict, qid: str, key: str) -> dict | None:
    return next((x for x in (etat["recal"].get(qid) or {}).get("detail", []) if x["key"] == key), None)


def appliquer(etats: dict[str, dict], op: dict) -> None:
    kind = op.get("op")
    if kind not in OPERATIONS:
        raise ErreurScenario(f"Opération inconnue : {kind}.")
    if kind == "hausse":
        taux = nombre_saisi(op.get("taux"), "Taux de variation")
        if not Decimal("-0.5") <= taux <= Decimal("1"):
            raise ErreurScenario("Le taux de variation doit être compris entre −50 % et +100 %.")
        for lid in op.get("lot_ids") or list(etats):
            if lid in etats:
                etats[lid]["taux"] += taux
        return
    if kind == "regrouper":
        cible = _norm(op.get("entreprise"))
        if not cible or not op.get("lot_ids"):
            raise ErreurScenario("Indiquez l'entreprise et les lots à regrouper.")
        for lid in op["lot_ids"]:
            e = etats.get(lid)
            if not e:
                continue
            q = next((q for q, n in e["noms"].items() if _norm(n) == cible), None)
            if q:
                e["quote_id"], e["motif"] = q, f"regroupement auprès de {op['entreprise']}"
            else:
                e["alertes"].append(f"{op['entreprise']} n'a pas remis d'offre pour ce lot : il garde l'entreprise du scénario.")
        return
    e = etats.get(op.get("lot_id"))
    if not e:
        raise ErreurScenario("Lot inconnu ou sans comparatif dans ce scénario.")
    if kind == "choisir":
        if op.get("quote_id") not in e["noms"]:
            raise ErreurScenario("Cette offre n'appartient pas au comparatif du lot.")
        e["quote_id"], e["motif"] = op["quote_id"], "choix de l'utilisateur"
    elif kind == "delai":
        e["delai"] = int(nombre_saisi(op.get("jours") or 0, "Délai en jours"))
    else:
        e["ajustements"].append(dict(op))


def _montants(e: dict) -> dict:
    """Prix annoncé et coût estimé de l'offre retenue d'un lot, après ajustements, puis variation de prix."""
    q = e["quote_id"]
    ind, rc = e["ind"].get(q, {}), e["recal"].get(q, {})
    annonce = D(ind.get("montant_calcule_ht"))
    recale = rc.get("montant_recale_ht") if rc.get("montant_recale_ht") is not None else ind.get("montant_recale_ht")
    if recale is None:  # pas de recalage pour cette offre : le prix annoncé est repris, et le scénario le dit
        estime = annonce
        e["alertes"].append("Coût estimé non disponible (pas de recalage) : le prix annoncé est repris.")
    else:
        estime = D(recale)
    lignes = []
    for op in e["ajustements"]:
        key = op.get("poste_key")
        o = _offre(e, q, key) if key else None
        lr = _ligne_recal(e, q, key) if key else None
        des = (o or {}).get("designation") or (lr or {}).get("designation") or op.get("designation") or "prestation"
        if op["op"] == "retirer":
            if not o and not lr:
                e["alertes"].append(f"« {des} » n'est pas chiffré par l'offre retenue : rien à retirer.")
                continue
            da, de = -D((o or {}).get("amount")), -D((lr or {}).get("montant"))
            lignes.append({"op": "retirer", "designation": des, "annonce": m(da), "estime": m(de), "origine": "extrait",
                           "base": "montant de la ligne de l'offre retirée"})
        elif op["op"] == "ajouter":
            if op.get("montant") not in (None, ""):
                v = nombre_saisi(op["montant"], "Montant")
                if v < 0:
                    raise ErreurScenario("Le montant d'une prestation ajoutée ne peut pas être négatif.")
                deja = D(lr["montant"]) if lr and lr.get("ajoute") and lr.get("montant") is not None else None
                lignes.append({"op": "ajouter", "designation": op.get("designation") or des, "annonce": m(v),
                               "estime": m(v - deja) if deja is not None else m(v), "origine": "saisi",
                               "base": "montant saisi par l'utilisateur" + (f" (remplace la valorisation du recalage, {m(deja)})" if deja is not None else "")})
            elif lr and lr.get("ajoute") and lr.get("montant") is not None:
                lignes.append({"op": "ajouter", "designation": des, "annonce": m(D(lr["montant"])), "estime": 0.0, "origine": "estime",
                               "base": lr.get("base") + " (déjà compté dans le coût estimé)"})
            else:
                e["alertes"].append(f"« {des} » : aucune base de prix dans les pièces ; saisissez un montant pour l'ajouter.")
                continue
        elif op["op"] == "quantite":
            if not o or o.get("unit_price") in (None, ""):
                e["alertes"].append(f"« {des} » : pas de prix unitaire dans l'offre retenue, la quantité ne peut pas être modifiée.")
                continue
            qte = nombre_saisi(op.get("quantite"), "Quantité")
            if qte < 0:
                raise ErreurScenario("Une quantité ne peut pas être négative.")
            nouveau = (qte * D(o["unit_price"])).quantize(CENT)
            lignes.append({"op": "quantite", "designation": des, "annonce": m(nouveau - D(o.get("amount"))),
                           "estime": m(nouveau - D((lr or {}).get("montant", o.get("amount")))), "origine": "calcule",
                           "base": f"{qte} × PU {o['unit_price']} = {m(nouveau)} (au lieu de {o.get('amount')})"})
    for x in lignes:
        annonce += D(x["annonce"])
        estime += D(x["estime"])
    va, ve = (annonce * e["taux"]).quantize(CENT), (estime * e["taux"]).quantize(CENT)
    return {"annonce": annonce + va, "estime": estime + ve, "variation_annonce": va, "variation_estime": ve, "lignes": lignes}


def calculer(lots: list[dict], operations: list[dict], *, base: str = "equilibre", complements: dict | None = None,
             risques: dict | None = None, reference: dict | None = None, kb: dict | None = None,
             non_chiffrables: dict | None = None) -> dict:
    """``lots`` : [{id, code, libelle, categories, budget, analyse, summaries, offres (pour les interfaces)}] ;
    ``complements`` : {lot_id: {quote_id: montant chiffré}} et ``risques`` : {lot_id: {quote_id: [risque]}} (trois
    niveaux) ; ``reference`` : résultat d'un autre scénario, pour l'économie ou le surcoût."""
    complements, risques, non_chiffrables = complements or {}, risques or {}, non_chiffrables or {}
    etats = {lt["id"]: _etat_lot(copy.deepcopy(lt)) for lt in lots if lt.get("analyse")}
    sans = [lt for lt in lots if not lt.get("analyse")]
    codes = PREDEFINIS.get(base, PREDEFINIS["equilibre"])["lectures"]
    for e in etats.values():
        q, titre = _lecture(e["lot"]["analyse"], codes)
        if not q:
            q, titre = _lecture(e["lot"]["analyse"], ["meilleur_equilibre", "moins_disant"])
            e["alertes"].append("Lecture du scénario non déterminable pour ce lot : offre au meilleur équilibre, à défaut moins-disant.")
        if not q and e["ind"]:
            q = min(e["ind"], key=lambda k: D(e["ind"][k].get("montant_calcule_ht")) or Decimal("1e18"))
            titre = "montant le plus bas"
        # espaces insécables dans les guillemets : le « » » ne part pas seul à la ligne dans une colonne étroite
        e["quote_id"], e["motif"] = q, f"lecture «\u00a0{titre}\u00a0»"
    for op in operations:
        appliquer(etats, op)

    out_lots, tot = [], {"annonce": Decimal(0), "estime": Decimal(0), "potentiel": Decimal(0), "budget": Decimal(0)}
    budgets_connus = 0
    for lid, e in etats.items():
        lt = e["lot"]
        q = e["quote_id"]
        mt = _montants(e)
        compl = D((complements.get(lid) or {}).get(q))
        pot = mt["estime"] + compl
        bud = D(lt.get("budget")) if lt.get("budget") not in (None, "") else None
        if bud is not None:
            budgets_connus += 1
            tot["budget"] += bud
        tot["annonce"] += mt["annonce"]
        tot["estime"] += mt["estime"]
        tot["potentiel"] += pot
        ref_lot = next((x for x in (reference or {}).get("lots", []) if x["lot_id"] == lid), None)
        out_lots.append({
            "lot_id": lid, "code": lt.get("code"), "libelle": lt.get("libelle"), "quote_id": q, "entreprise": e["noms"].get(q),
            "motif": e["motif"], "prix_annonce_ht": m(mt["annonce"]), "cout_estime_ht": m(mt["estime"]),
            "complements_ht": m(compl), "cout_potentiel_ht": m(pot), "variation_prix_ht": m(mt["variation_estime"]),
            "taux": float(e["taux"]), "ajustements": mt["lignes"], "delai_jours": e["delai"],
            "budget_ht": m(bud) if bud is not None else None, "ecart_budget_ht": m(mt["estime"] - bud) if bud is not None else None,
            "incidence_ht": m(mt["estime"] - D(ref_lot["cout_estime_ht"])) if ref_lot else None,
            "change_entreprise": bool(ref_lot and ref_lot["quote_id"] != q),
            "risques": (risques.get(lid) or {}).get(q, []) + (risques.get(lid) or {}).get(None, []),
            "non_chiffrables": (non_chiffrables.get(lid) or {}).get(q, []),
            "alertes": e["alertes"]})
    out_lots.sort(key=lambda x: x["code"] or "")

    # incidences sur les interfaces : lecture des seules offres retenues
    matrice = []
    choix = {x["lot_id"]: x["quote_id"] for x in out_lots}
    lots_itf = [{"id": lt["id"], "libelle": lt.get("libelle"), "categories": lt.get("categories") or [], "offres": lt.get("offres") or []}
                for lt in lots]
    if any(x["offres"] for x in lots_itf):
        for itf in K.matrice_interfaces(lots_itf, choix=choix, base=kb):
            ents = {x["lot_id"]: next((y["entreprise"] for y in out_lots if y["lot_id"] == x["lot_id"]), None) for x in itf["lots"]}
            meme = len({v for v in ents.values() if v}) == 1 and len(ents) > 1
            ref_itf = next((x for x in (reference or {}).get("interfaces", []) if x["id"] == itf["id"]), None)
            points = []
            for pt in itf["points"]:
                avant = next((p["statut"] for p in (ref_itf or {}).get("points", []) if p["id"] == pt["id"]), None)
                points.append({"id": pt["id"], "libelle": pt["libelle"], "statut": pt["statut"], "libelle_statut": pt["libelle_statut"],
                               "avant": avant, "change": avant is not None and avant != pt["statut"], "question": pt.get("question")})
            matrice.append({"id": itf["id"], "libelle": itf["libelle"], "entreprises": ents, "meme_entreprise": meme,
                            "note": ("Une seule entreprise porte les deux côtés : l'interface devient interne à son marché." if meme else None),
                            "points": points})

    ref_tot = (reference or {}).get("totaux")
    totaux = {"prix_annonce_ht": m(tot["annonce"]), "cout_estime_ht": m(tot["estime"]), "cout_potentiel_ht": m(tot["potentiel"]),
              "budget_ht": m(tot["budget"]) if budgets_connus else None,
              "budget_complet": budgets_connus == len(out_lots) and budgets_connus > 0,
              "ecart_budget_ht": m(tot["estime"] - tot["budget"]) if budgets_connus else None,
              "economie_ht": m(D(ref_tot["cout_estime_ht"]) - tot["estime"]) if ref_tot else None,
              "lots_chiffres": len(out_lots),
              # le coût potentiel est un minimum quand des prestations restent sans prix dans les pièces
              "non_chiffrables": sum(len(x["non_chiffrables"]) for x in out_lots),
              "risques": sum(len(x["risques"]) for x in out_lots), "lots_sans_comparatif": [x.get("code") for x in sans]}
    risques_sup = []
    if reference:
        avant = {(r.get("id"), r.get("quote_id"), r.get("objet")) for x in reference.get("lots", []) for r in x.get("risques", [])}
        risques_sup = [dict(r, lot=x["code"]) for x in out_lots for r in x["risques"] if (r.get("id"), r.get("quote_id"), r.get("objet")) not in avant]
    return {"version": VERSION, "base": base, "principe": PREDEFINIS.get(base, {}).get("principe"),
            "operations": operations, "lots": out_lots, "totaux": totaux, "interfaces": matrice,
            "risques_supplementaires": risques_sup,
            "definitions": {"prix_annonce": "Somme des montants HT recalculés des offres retenues, telles que présentées.",
                            "cout_estime": "Offres ramenées au même périmètre (quantités de référence, omissions valorisées : recalage).",
                            "cout_potentiel": "Coût estimé + compléments chiffrés à partir d'autres offres ; les prestations sans prix dans les pièces ne sont pas comptées.",
                            "economie": "Coût estimé du scénario de référence − coût estimé de ce scénario (positif : économie ; négatif : surcoût)."},
            "avertissement": "Simulation : les offres, comparatifs et décisions d'origine ne sont pas modifiés. Aucun scénario ne retient une entreprise."}
