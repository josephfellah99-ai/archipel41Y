"""Classement des lignes par lot (phase 2 de l'analyse des marchés) : ce qui demande la base de données.

Le moteur est dans ai/analysis/lots.py (fonctions pures). Ici :
- le référentiel d'un projet se construit à partir de la table lots (référence), des postes de la DPGF, et de ce que
  l'agence a saisi dans lot_nodes (catégories, mots-clés, exclusions, seuil de confiance) ;
- les classements confirmés par une personne dans le projet alimentent les propositions suivantes (même libellé),
  qui restent des propositions ;
- une ligne n'a de lot (quote_lines.lot_id) que si elle est classée au-dessus du seuil ou confirmée ; un classement
  confirmé ou rejeté par une personne n'est jamais recalculé ;
- chaque décision garde l'état précédent (annulation) et passe par update_obj (journal et historique des modifications).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ai.analysis import lots as engine

from ..crud import update_obj
from ..db import utcnow
from ..models import DpgfItem, Lot, LotNode, Quote, QuoteLine, User

HISTORIQUE_MAX = 20
VALIDES = ("confirmee", "rejetee")


def nodes_of(db: Session, agency_id: str, project_id: str) -> list[LotNode]:
    return (db.query(LotNode).filter(LotNode.agency_id == agency_id, LotNode.project_id == project_id,
                                     LotNode.deleted.is_(False)).order_by(LotNode.level, LotNode.position).all())


def root_of(nodes: list[LotNode]) -> LotNode | None:
    return next((n for n in nodes if n.level == "projet"), None)


def seuil_of(nodes: list[LotNode]) -> float:
    root = root_of(nodes)
    try:
        v = float((root.settings or {}).get("seuil_confiance", engine.SEUIL_DEFAUT)) if root else engine.SEUIL_DEFAUT
    except (TypeError, ValueError):
        v = engine.SEUIL_DEFAUT
    return min(engine.SEUIL_MAX, max(engine.SEUIL_MIN, v))


def referentiel(db: Session, agency_id: str, project_id: str, nodes: list[LotNode] | None = None) -> list[engine.LotRef]:
    nodes = nodes if nodes is not None else nodes_of(db, agency_id, project_id)
    lot_nodes = {n.lot_id: n for n in nodes if n.level == "lot" and n.lot_id}
    lots = (db.query(Lot).filter(Lot.agency_id == agency_id, Lot.project_id == project_id, Lot.deleted.is_(False))
            .order_by(Lot.code).all())
    lot_dicts = []
    for lot in lots:
        n = lot_nodes.get(lot.id)
        lot_dicts.append({"id": lot.id, "code": lot.code, "name": lot.name, "noeud_id": n.id if n else None,
                          "categories": (n.categories if n else None) or None, "mots_cles": n.keywords if n else [],
                          "exclusions": n.exclusions if n else []})
    # postes : ceux du référentiel (saisis ou repris de la DPGF) ; à défaut de référentiel pour un lot, ceux de la DPGF
    by_id = {n.id: n for n in nodes}

    def lot_of(n: LotNode) -> str | None:
        seen = 0
        while n is not None and seen < 10:
            if n.lot_id:
                return n.lot_id
            n = by_id.get(n.parent_id)
            seen += 1
        return None

    postes, with_nodes = [], set()
    for n in nodes:
        if n.level in ("poste", "sous_poste", "prestation"):
            lid = lot_of(n)
            if lid:
                postes.append({"id": n.dpgf_item_id or n.id, "lot_id": lid, "code": n.code, "designation": n.name,
                               "unit": n.unit, "noeud_id": n.id})
                with_nodes.add(lid)
    for it in (db.query(DpgfItem).filter(DpgfItem.agency_id == agency_id, DpgfItem.project_id == project_id,
                                         DpgfItem.deleted.is_(False), DpgfItem.lot_id.isnot(None)).all()):
        if it.lot_id not in with_nodes:
            postes.append({"id": it.id, "lot_id": it.lot_id, "code": it.code, "designation": it.designation, "unit": it.unit})
    return engine.referentiel(lot_dicts, postes)


def project_lines(db: Session, agency_id: str, project_id: str) -> list[tuple[QuoteLine, Quote]]:
    return (db.query(QuoteLine, Quote).join(Quote, Quote.id == QuoteLine.quote_id)
            .filter(Quote.agency_id == agency_id, Quote.project_id == project_id, Quote.deleted.is_(False),
                    QuoteLine.deleted.is_(False)).all())


def a_valider_du_lot(db: Session, agency_id: str, project_id: str, lot_id: str | None) -> int:
    """Nombre de lignes du projet (ou du lot) dont le lot attend encore une personne : la décision d'un lot ne se valide
    pas sans que cette file soit vide, ou qu'un motif écrit justifie de passer outre."""
    n = 0
    for ln, q in project_lines(db, agency_id, project_id):
        if (ln.lot_classification or {}).get("statut") != "a_valider":
            continue
        prop = ((ln.lot_classification or {}).get("proposition") or {}).get("lot_id")
        if lot_id is None or prop == lot_id or (prop is None and q.lot_id == lot_id):
            n += 1
    return n


def appris(db: Session, agency_id: str, project_id: str) -> dict:
    """Libellé normalisé → lot confirmé le plus souvent par une personne dans le projet."""
    counts: dict[str, dict[str, int]] = {}
    for ln, _ in project_lines(db, agency_id, project_id):
        v = (ln.lot_classification or {}).get("validation") or {}
        if v.get("etat") == "confirmee" and ln.lot_id:
            k = engine.cle_libelle(ln.designation)
            counts.setdefault(k, {})
            counts[k][ln.lot_id] = counts[k].get(ln.lot_id, 0) + 1
    out = {}
    for k, c in counts.items():
        lot_id, n = max(c.items(), key=lambda x: x[1])
        out[k] = {"lot_id": lot_id, "nombre": n}
    return out


def _snapshot(ln: QuoteLine) -> dict:
    c = ln.lot_classification or {}
    return {"lot_id": ln.lot_id, "lot_node_id": ln.lot_node_id, "statut": c.get("statut"), "validation": c.get("validation")}


def classer_devis(db: Session, user: User, q: Quote, *, request=None, refs=None, learned=None, seuil=None) -> dict:
    """Classe les lignes d'une pièce qui n'ont pas été validées par une personne. Rend un résumé par statut."""
    if refs is None:
        nodes = nodes_of(db, q.agency_id, q.project_id)
        refs, seuil = referentiel(db, q.agency_id, q.project_id, nodes), seuil_of(nodes)
    if learned is None:
        learned = appris(db, q.agency_id, q.project_id)
    seuil = engine.SEUIL_DEFAUT if seuil is None else seuil
    summary = {"classee": 0, "a_valider": 0, "confirmee": 0, "rejetee": 0, "lots": len(refs)}
    if not refs:
        return summary
    lines = (db.query(QuoteLine).filter(QuoteLine.quote_id == q.id, QuoteLine.deleted.is_(False))
             .order_by(QuoteLine.position).all())
    for ln in lines:
        prev = ln.lot_classification or {}
        if (prev.get("validation") or {}).get("etat") in VALIDES:
            summary[prev["validation"]["etat"]] += 1
            continue
        r = engine.classer_ligne(ln.designation, refs, unit=ln.unit, section=ln.section, contexte_lot_id=q.lot_id,
                                 appris=learned, seuil=seuil)
        prop = r["proposition"] or {}
        lot_id = prop.get("lot_id") if r["statut"] == "classee" else None
        node_id = prop.get("noeud_id") if r["statut"] == "classee" else None
        r["historique"] = prev.get("historique") or []
        same = (prev.get("statut") == r["statut"] and (prev.get("proposition") or {}).get("lot_id") == prop.get("lot_id")
                and prev.get("confiance") == r["confiance"] and ln.lot_id == lot_id and prev.get("version") == r["version"])
        if not same:
            r["classe_le"] = utcnow().isoformat()
            update_obj(db, ln, {"lot_id": lot_id, "lot_node_id": node_id, "lot_classification": r}, user, None, request)
        summary[r["statut"]] += 1
    return summary


def decider(db: Session, user: User, ln: QuoteLine, action: str, *, lot_id: str | None = None, lot_node_id: str | None = None,
            note: str | None = None, request=None) -> QuoteLine:
    """accepter (la proposition) | corriger (autre lot) | rejeter (aucun lot) | annuler (revenir à l'état précédent)."""
    c = dict(ln.lot_classification or {})
    hist = list(c.get("historique") or [])
    if action == "annuler":
        if not hist:
            raise ValueError("Rien à annuler pour cette ligne.")
        last = hist.pop()
        c.update(statut=last.get("statut") or "a_valider", validation=last.get("validation"), historique=hist)
        return update_obj(db, ln, {"lot_id": last.get("lot_id"), "lot_node_id": last.get("lot_node_id"),
                                   "lot_classification": c}, user, None, request)
    hist = (hist + [_snapshot(ln)])[-HISTORIQUE_MAX:]
    now = utcnow().isoformat()
    if action == "accepter":
        prop = c.get("proposition") or {}
        if not prop.get("lot_id"):
            raise ValueError("Cette ligne n'a pas de proposition : choisissez le lot (corriger) ou indiquez qu'elle n'en a pas (rejeter).")
        lot_id, lot_node_id = prop["lot_id"], prop.get("noeud_id")
    elif action == "corriger":
        if not lot_id:
            raise ValueError("Indiquez le lot de la ligne.")
    elif action == "rejeter":
        lot_id = lot_node_id = None
    else:
        raise ValueError("Action inconnue.")
    etat = "rejetee" if action == "rejeter" else "confirmee"
    c.update(statut=etat, historique=hist,
             validation={"etat": etat, "action": action, "lot_id": lot_id, "par": user.id, "le": now, "note": note})
    return update_obj(db, ln, {"lot_id": lot_id, "lot_node_id": lot_node_id, "lot_classification": c}, user, None, request)


def generer_referentiel(db: Session, user: User, project_id: str, request=None) -> dict:
    """Crée ce qui manque du référentiel : nœud projet, un nœud par lot (catégories déduites de l'intitulé), et les postes
    de la DPGF (regroupés par chapitre en sous-lots). Ne modifie ni ne supprime aucun nœud existant."""
    from ..crud import create_obj

    from ai.analysis import lexique

    nodes = nodes_of(db, user.agency_id, project_id)
    created = {"projet": 0, "lot": 0, "sous_lot": 0, "poste": 0}
    root = root_of(nodes)
    if root is None:
        root = create_obj(db, LotNode, {"project_id": project_id, "level": "projet", "name": "Projet", "source": "lots",
                                        "settings": {"seuil_confiance": engine.SEUIL_DEFAUT}}, user, request)
        created["projet"] += 1
    by_lot = {n.lot_id: n for n in nodes if n.level == "lot" and n.lot_id}
    has_item = {n.dpgf_item_id for n in nodes if n.dpgf_item_id}
    sous = {(n.parent_id, n.name): n for n in nodes if n.level == "sous_lot"}
    lots = (db.query(Lot).filter(Lot.agency_id == user.agency_id, Lot.project_id == project_id, Lot.deleted.is_(False))
            .order_by(Lot.code).all())
    for i, lot in enumerate(lots):
        ln = by_lot.get(lot.id)
        if ln is None:
            ln = create_obj(db, LotNode, {"project_id": project_id, "parent_id": root.id, "lot_id": lot.id, "level": "lot",
                                          "code": lot.code, "name": lot.name, "position": i, "source": "lots",
                                          "categories": lexique.lot_categories(lot.name)}, user, request)
            created["lot"] += 1
        items = (db.query(DpgfItem).filter(DpgfItem.agency_id == user.agency_id, DpgfItem.project_id == project_id,
                                           DpgfItem.lot_id == lot.id, DpgfItem.deleted.is_(False))
                 .order_by(DpgfItem.position).all())
        for it in items:
            if it.id in has_item:
                continue
            parent = ln
            if it.section:
                key = (ln.id, it.section[:300])
                if key not in sous:
                    sous[key] = create_obj(db, LotNode, {"project_id": project_id, "parent_id": ln.id, "level": "sous_lot",
                                                         "name": it.section[:300], "position": len(sous), "source": "dpgf"},
                                           user, request)
                    created["sous_lot"] += 1
                parent = sous[key]
            create_obj(db, LotNode, {"project_id": project_id, "parent_id": parent.id, "level": "poste", "code": it.code,
                                     "name": it.designation[:300], "unit": it.unit, "position": it.position,
                                     "dpgf_item_id": it.id, "source": "dpgf"}, user, request)
            created["poste"] += 1
    return created
