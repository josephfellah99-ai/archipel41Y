"""Analyse des marchés : observations sourcées.

Les règles de fond (vocabulaire, sources obligatoires, provenance des valeurs, transitions de statut) sont dans
ai/analysis/observations.py. Ce routeur ajoute ce qui demande la base :
- chaque source citée doit exister dans l'agence ET appartenir au projet de l'observation ;
- la version et la page citées doivent exister ;
- valider, rejeter et rouvrir sont réservés aux rôles qui valident ; toute modification du contenu d'une observation
  validée la renvoie en validation ;
- tout changement est tracé dans le journal (create_obj / update_obj).
Phase 2 : référentiel des lots du projet, classement des lignes par lot, file « À valider » (moteur :
ai/analysis/lots.py ; base : services/classement_lots.py). Aucune ligne incertaine n'est rattachée à un lot sans
une personne ; accepter, corriger, rejeter et annuler sont tracés.
Module de droits : « Devis et marchés » (security.PATH_RULES).
"""
from __future__ import annotations

import math

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ai.analysis import observations as rules

from ..crud import audit, create_obj, delete_obj, get_owned, record_change, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import (AnalysisObservation, CctpRequirement, Company, Comparison, Document, DocumentVersion, DpgfItem, Lot,
                      LotNode, Quote, QuoteLine, User)
from ..security import PERMISSIONS, check_project_access, require
from ..services import tracabilite as tr
from ..validation import integer
from ..validation import text as text_field

router = APIRouter(prefix="/api/analysis", tags=["analyse des marchés"])

EDITABLE_CONTENT = set(rules.TEXT_FIELDS) - {"decision_note"} | {"level", "nature", "confidence", "values", "hypotheses",
                                                                 "missing_info", "sources", "lot_id", "company_id", "quote_id"}


def _out(o: AnalysisObservation) -> dict:
    d = to_dict(o)
    d.update(nature_label=rules.NATURES.get(o.nature, o.nature), status_label=rules.STATUTS.get(o.status, o.status),
             level_label=rules.NIVEAUX.get(o.level, ""), origin_label=rules.ORIGINES.get(o.origin, o.origin))
    return d


def _same_project(obj, project_id: str, label: str) -> None:
    if obj is None or getattr(obj, "deleted", False):
        raise HTTPException(422, f"Source introuvable : {label}.")
    pid = getattr(obj, "project_id", None)
    if pid and pid != project_id:
        raise HTTPException(422, f"Source d'un autre projet : {label}.")


def _check_sources(db: Session, user: User, project_id: str, sources: list[dict]) -> None:
    """Chaque source doit exister dans l'agence et dans le projet de l'observation."""

    def get(model, oid):
        o = db.get(model, oid)
        return o if o is not None and o.agency_id == user.agency_id else None

    for s in sources:
        t = s["type"]
        if t == "document":
            d = get(Document, s["document_id"])
            _same_project(d, project_id, "document")
            if "version" in s and not db.query(DocumentVersion).filter(
                    DocumentVersion.document_id == d.id, DocumentVersion.number == s["version"], DocumentVersion.deleted.is_(False)).first():
                raise HTTPException(422, f"Source : version {s['version']} du document introuvable.")
            if "page" in s and d.page_count and s["page"] > d.page_count:
                raise HTTPException(422, f"Source : page {s['page']} inexistante (le document compte {d.page_count} page(s)).")
        elif t == "ligne_devis":
            ln = get(QuoteLine, s["quote_line_id"])
            if ln is None or ln.deleted:
                raise HTTPException(422, "Source introuvable : ligne de devis.")
            _same_project(get(Quote, ln.quote_id), project_id, "ligne de devis")
        elif t == "poste_dpgf":
            _same_project(get(DpgfItem, s["dpgf_item_id"]), project_id, "poste de DPGF")
        else:
            _same_project(get(CctpRequirement, s["cctp_requirement_id"]), project_id, "exigence du CCTP")


def _check_links(db: Session, user: User, project_id: str, data: dict) -> None:
    for key, model, label in (("lot_id", Lot, "lot"), ("quote_id", Quote, "devis")):
        if data.get(key):
            o = db.get(model, data[key])
            if o is None or o.agency_id != user.agency_id or o.deleted or o.project_id != project_id:
                raise HTTPException(422, f"Le {label} indiqué n'appartient pas à ce projet.")
    if data.get("company_id"):
        c = db.get(Company, data["company_id"])
        if c is None or c.agency_id != user.agency_id or c.deleted:
            raise HTTPException(422, "Entreprise introuvable.")


def _normalise(payload: dict, creating: bool) -> dict:
    try:
        return rules.normalise(payload, creating=creating)
    except rules.ObservationInvalide as exc:
        raise HTTPException(422, str(exc))


@router.get("/meta")
def meta(user: User = Depends(require("read"))):
    """Vocabulaire de l'analyse, pour les écrans."""
    return {"niveaux": rules.NIVEAUX, "natures": rules.NATURES, "provenances": rules.PROVENANCES, "origines": rules.ORIGINES,
            "statuts": rules.STATUTS, "types_source": rules.SOURCE_TYPES,
            "actions": {a: sorted(t) for a, t in rules.TRANSITIONS.items() if a != "source_modifiee"}}


@router.get("/observations")
def list_observations(project_id: str, lot_id: str | None = None, quote_id: str | None = None, status: str | None = None,
                      level: int | None = None, document_id: str | None = None, user: User = Depends(require("read")),
                      db: Session = Depends(get_db)):
    check_project_access(db, user, project_id)
    q = scoped_query(db, AnalysisObservation, user).filter(AnalysisObservation.project_id == project_id)
    for col, v in ((AnalysisObservation.lot_id, lot_id), (AnalysisObservation.quote_id, quote_id),
                   (AnalysisObservation.status, status), (AnalysisObservation.level, level)):
        if v is not None:
            q = q.filter(col == v)
    rows = q.order_by(AnalysisObservation.created_at).all()
    if document_id:
        rows = [o for o in rows if any(s.get("document_id") == document_id for s in o.sources or [])]
    return [_out(o) for o in rows]


@router.get("/observations/{oid}")
def get_observation(oid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    return _out(get_owned(db, AnalysisObservation, oid, user))


@router.post("/observations", status_code=201)
def create_observation(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise HTTPException(422, "Indiquez le projet de l'observation.")
    check_project_access(db, user, project_id, write=True)
    data = _normalise(payload, creating=True)
    links = {k: payload.get(k) or None for k in ("lot_id", "company_id", "quote_id")}
    _check_links(db, user, project_id, links)
    _check_sources(db, user, project_id, data["sources"])
    o = create_obj(db, AnalysisObservation, {**data, **links, "project_id": project_id, "reference": rules.new_reference(),
                                             "status": "proposee", "author_id": user.id}, user, request)
    db.commit()
    return _out(o)


@router.put("/observations/{oid}")
def update_observation(oid: str, payload: dict, request: Request, user: User = Depends(require("write")),
                       db: Session = Depends(get_db)):
    o = get_owned(db, AnalysisObservation, oid, user)
    data = _normalise(payload, creating=False)
    links = {k: payload[k] or None for k in ("lot_id", "company_id", "quote_id") if k in payload}
    _check_links(db, user, o.project_id, links)
    if "sources" in data:
        _check_sources(db, user, o.project_id, data["sources"])
    data.update(links)
    if o.status == "resolue":
        raise HTTPException(409, "Observation résolue : rouvrez-la avant de la modifier.")
    changed = {k for k, v in data.items() if k in EDITABLE_CONTENT and getattr(o, k) != v}
    if o.status == "validee" and changed:
        # une observation validée dont le contenu change n'est plus validée : elle repasse par la validation
        data.update(status="proposee", validated_by=None, validated_at=None)
    o = update_obj(db, o, data, user, payload.get("version"), request)
    db.commit()
    return _out(o)


@router.post("/observations/{oid}/{action}")
def act_on_observation(oid: str, action: str, request: Request, payload: dict | None = None,
                       user: User = Depends(require("write")), db: Session = Depends(get_db)):
    payload = payload or {}
    if action not in rules.TRANSITIONS or action == "source_modifiee":
        raise HTTPException(404, "Action inconnue.")
    if action in rules.ACTIONS_VALIDATION and user.role not in PERMISSIONS["validate"]:
        raise HTTPException(403, "Valider, rejeter ou rouvrir une observation est réservé aux gestionnaires et administrateurs.")
    o = get_owned(db, AnalysisObservation, oid, user)
    try:
        new = rules.transition(o.status, action)
    except rules.TransitionInterdite as exc:
        raise HTTPException(409, str(exc))
    note = (payload.get("note") or "").strip()[:2000] or None
    if action in ("rejeter", "rouvrir") and not note:
        raise HTTPException(422, "Indiquez le motif.")
    data = {"status": new, "decision_note": note if note else o.decision_note}
    if new == "validee" and action == "valider":
        data.update(validated_by=user.id, validated_at=utcnow())
    if action == "annuler_decision":
        data.update(validated_by=None, validated_at=None)
    o = update_obj(db, o, data, user, payload.get("version"), request)
    tr.lier_annotations(db, user, o, new)  # les annotations proposées suivent la décision
    db.commit()
    return _out(o)


@router.delete("/observations/{oid}")
def delete_observation(oid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    o = get_owned(db, AnalysisObservation, oid, user)
    if o.status not in ("proposee", "rejetee"):
        raise HTTPException(409, "Seule une observation proposée ou rejetée peut être supprimée ; une observation validée se résout.")
    if o.author_id != user.id and user.role not in PERMISSIONS["validate"]:
        raise HTTPException(403, "Seuls l'auteur, les gestionnaires et les administrateurs peuvent supprimer cette observation.")
    delete_obj(db, o, user, request)
    db.commit()
    return {"ok": True}


# =========================================================================== phase 2 : lots
from ai.analysis import lexique as lex  # noqa: E402
from ai.analysis import lots as lots_engine  # noqa: E402

from ..services import classement_lots as cl  # noqa: E402

NIVEAUX_NOEUD = {"projet": "Projet", "lot": "Lot", "sous_lot": "Sous-lot", "poste": "Poste", "sous_poste": "Sous-poste",
                 "prestation": "Prestation"}
ENFANTS = {"projet": ("lot",), "lot": ("sous_lot", "poste"), "sous_lot": ("poste",), "poste": ("sous_poste", "prestation"),
           "sous_poste": ("prestation",), "prestation": ()}


def _clean_list(v, label: str, n: int = 50) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
        raise HTTPException(422, f"{label} : une liste de textes est attendue.")
    out = list(dict.fromkeys(x.strip()[:80] for x in v if x.strip()))
    if len(out) > n:
        raise HTTPException(422, f"{label} : {n} éléments au plus.")
    return out


def _referentiel_out(db: Session, user: User, project_id: str) -> dict:
    nodes = cl.nodes_of(db, user.agency_id, project_id)
    refs = cl.referentiel(db, user.agency_id, project_id, nodes)
    return {"seuil": cl.seuil_of(nodes), "seuil_min": lots_engine.SEUIL_MIN, "seuil_max": lots_engine.SEUIL_MAX,
            "noeuds": [to_dict(n) for n in nodes], "niveaux": NIVEAUX_NOEUD, "categories": lex.LOT_CATEGORIES,
            "lots": [{"id": r.id, "code": r.code, "name": r.name, "categories": r.categories, "noeud_id": r.noeud_id,
                      "categories_postes": sorted(r.categories_postes, key=lambda c: -r.categories_postes[c]), "postes": len(r.postes)} for r in refs],
            "statuts": lots_engine.STATUTS, "motifs": lots_engine.MOTIFS_FILE, "version": lots_engine.VERSION}


@router.get("/referentiel-lots")
def get_referentiel(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Référentiel des lots du projet, catégories effectivement retenues pour chaque lot, seuil de confiance."""
    check_project_access(db, user, project_id)
    return _referentiel_out(db, user, project_id)


@router.post("/referentiel-lots/generer")
def generer_referentiel(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Crée ce qui manque (lots du projet, postes de la DPGF) ; ne modifie aucun nœud existant."""
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise HTTPException(422, "Indiquez le projet.")
    check_project_access(db, user, project_id, write=True)
    created = cl.generer_referentiel(db, user, project_id, request)
    db.commit()
    return {"crees": created, **_referentiel_out(db, user, project_id)}


@router.post("/referentiel-lots/noeuds", status_code=201)
def create_node(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    parent = get_owned(db, LotNode, payload.get("parent_id") or "", user)
    check_project_access(db, user, parent.project_id, write=True)
    level = payload.get("level")
    if level not in ENFANTS.get(parent.level, ()) or level == "lot":
        raise HTTPException(422, f"Sous un nœud « {NIVEAUX_NOEUD[parent.level]} », niveaux possibles : "
                            + (", ".join(NIVEAUX_NOEUD[x] for x in ENFANTS[parent.level] if x != "lot") or "aucun")
                            + ". Les lots se créent dans le projet, puis « Compléter le référentiel ».")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "L'intitulé est obligatoire.")
    n = create_obj(db, LotNode, {"project_id": parent.project_id, "parent_id": parent.id, "level": level, "name": name[:300],
                                 "code": (str(payload.get("code") or "").strip()[:40] or None),
                                 "unit": (str(payload.get("unit") or "").strip()[:20] or None),
                                 "keywords": _clean_list(payload.get("keywords"), "Mots-clés"),
                                 "exclusions": _clean_list(payload.get("exclusions"), "Exclusions"), "source": "saisie",
                                 "position": integer(payload.get("position"), "Position", 0)}, user, request)
    db.commit()
    return to_dict(n)


@router.put("/referentiel-lots/noeuds/{nid}")
def update_node(nid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    n = get_owned(db, LotNode, nid, user)
    data = {}
    if "categories" in payload:
        cats = _clean_list(payload["categories"], "Catégories")
        unknown = [c for c in cats if c not in lex.LOT_CATEGORIES]
        if unknown:
            raise HTTPException(422, f"Catégories inconnues : {', '.join(unknown)}.")
        if n.level != "lot":
            raise HTTPException(422, "Les catégories se règlent au niveau d'un lot.")
        data["categories"] = cats
    for k, label in (("keywords", "Mots-clés"), ("exclusions", "Exclusions")):
        if k in payload:
            data[k] = _clean_list(payload[k], label)
    for k, size in (("name", 300), ("code", 40), ("unit", 20)):
        if k in payload:
            if n.level in ("projet", "lot"):
                raise HTTPException(422, "L'intitulé et le code d'un lot se modifient dans la liste des lots du projet.")
            v = str(payload[k] or "").strip()[:size]
            if k == "name" and not v:
                raise HTTPException(422, "L'intitulé est obligatoire.")
            data[k] = v or None
    if "seuil_confiance" in payload:
        if n.level != "projet":
            raise HTTPException(422, "Le seuil de confiance se règle au niveau du projet.")
        try:
            v = float(payload["seuil_confiance"])
        except (TypeError, ValueError):
            raise HTTPException(422, "Seuil de confiance invalide.")
        if not lots_engine.SEUIL_MIN <= v <= lots_engine.SEUIL_MAX:
            raise HTTPException(422, f"Le seuil doit être compris entre {round(lots_engine.SEUIL_MIN * 100)} % "
                                     f"et {round(lots_engine.SEUIL_MAX * 100)} %.")
        data["settings"] = {**(n.settings or {}), "seuil_confiance": round(v, 2)}
    n = update_obj(db, n, data, user, payload.get("version"), request)
    db.commit()
    return to_dict(n)


@router.delete("/referentiel-lots/noeuds/{nid}")
def delete_node(nid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    n = get_owned(db, LotNode, nid, user)
    if n.level == "projet":
        raise HTTPException(409, "Le nœud du projet porte le seuil de confiance : il ne se supprime pas.")
    if db.query(LotNode).filter(LotNode.parent_id == n.id, LotNode.deleted.is_(False)).first():
        raise HTTPException(409, "Ce nœud a des éléments rattachés : supprimez-les d'abord.")
    delete_obj(db, n, user, request)
    db.commit()
    return {"ok": True}


@router.post("/classer")
def classer(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """(Re)classe les lignes d'une pièce ou de toutes les pièces d'un projet. Les classements confirmés ou rejetés par une
    personne ne sont pas touchés."""
    if payload.get("quote_id"):
        quotes = [get_owned(db, Quote, payload["quote_id"], user)]
        project_id = quotes[0].project_id
    else:
        project_id = payload.get("project_id")
        if not isinstance(project_id, str) or not project_id:
            raise HTTPException(422, "Indiquez le projet ou la pièce.")
        quotes = scoped_query(db, Quote, user).filter(Quote.project_id == project_id).all()
    check_project_access(db, user, project_id, write=True)
    nodes = cl.nodes_of(db, user.agency_id, project_id)
    refs, seuil = cl.referentiel(db, user.agency_id, project_id, nodes), cl.seuil_of(nodes)
    if not refs:
        raise HTTPException(409, "Ce projet n'a aucun lot : créez les lots avant de classer les lignes.")
    learned = cl.appris(db, user.agency_id, project_id)
    total = {"pieces": 0, "classee": 0, "a_valider": 0, "confirmee": 0, "rejetee": 0}
    for q in quotes:
        r = cl.classer_devis(db, user, q, request=request, refs=refs, learned=learned, seuil=seuil)
        total["pieces"] += 1
        for k in ("classee", "a_valider", "confirmee", "rejetee"):
            total[k] += r[k]
    db.commit()
    return {**total, "seuil": seuil}


def _item(ln: QuoteLine, q: Quote, companies: dict) -> dict:
    c = ln.lot_classification or {}
    return {"line_id": ln.id, "version": ln.version, "quote_id": q.id, "quote_reference": q.reference, "quote_lot_id": q.lot_id,
            "company": companies.get(q.company_id) or q.company_name_raw, "document_id": q.document_id, "doc_kind": q.doc_kind,
            "code": ln.code, "designation": ln.designation, "unit": ln.unit, "quantity": ln.quantity, "total_ht": ln.total_ht,
            "page": ln.page, "location": ln.location, "raw": ln.raw, "provenance": ln.provenance, "lot_id": ln.lot_id,
            "classement": {k: c.get(k) for k in ("statut", "motif_file", "motif_libelle", "proposition", "confiance", "seuil",
                                                  "candidats", "famille", "perimetre_libelle", "ambiguite", "explication",
                                                  "validation", "concordance_dpgf")},
            "annulable": bool(c.get("historique"))}


def _queue(db: Session, user: User, project_id: str) -> list[tuple[QuoteLine, Quote]]:
    rows = cl.project_lines(db, user.agency_id, project_id)
    return [(ln, q) for ln, q in rows if (ln.lot_classification or {}).get("statut") == "a_valider"]


def _in_lot(ln: QuoteLine, q: Quote, lot_id: str | None) -> bool:
    if not lot_id:
        return True
    prop = ((ln.lot_classification or {}).get("proposition") or {}).get("lot_id")
    if lot_id == "aucun":
        return prop is None
    return prop == lot_id or (prop is None and q.lot_id == lot_id)


@router.get("/a-valider")
def a_valider(project_id: str, lot_id: str | None = None, motif: str | None = None, user: User = Depends(require("read")),
              db: Session = Depends(get_db)):
    """File « À valider » : lignes dont le lot attend une personne, avec la proposition, la confiance, les indices et la
    place de la ligne dans le document source (page, position, texte lu)."""
    check_project_access(db, user, project_id)
    rows = [(ln, q) for ln, q in _queue(db, user, project_id) if _in_lot(ln, q, lot_id)
            and (not motif or (ln.lot_classification or {}).get("motif_file") == motif)]
    ids = {q.company_id for _, q in rows if q.company_id}
    companies = {c.id: c.name for c in db.query(Company).filter(Company.id.in_(ids)).all()} if ids else {}
    rows.sort(key=lambda r: (r[1].created_at, r[0].position))
    return [_item(ln, q, companies) for ln, q in rows]


@router.get("/a-valider/compteurs")
def compteurs(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id)
    par_lot: dict[str, int] = {}
    aucun = 0
    rows = _queue(db, user, project_id)
    for ln, q in rows:
        prop = ((ln.lot_classification or {}).get("proposition") or {}).get("lot_id") or q.lot_id
        if prop:
            par_lot[prop] = par_lot.get(prop, 0) + 1
        else:
            aucun += 1
    return {"total": len(rows), "par_lot": par_lot, "sans_proposition": aucun}


@router.post("/lignes/{line_id}/lot")
def decide_line(line_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                db: Session = Depends(get_db)):
    """accepter la proposition, corriger (choisir le lot), rejeter (la ligne ne relève d'aucun lot), annuler."""
    ln = get_owned(db, QuoteLine, line_id, user)
    q = get_owned(db, Quote, ln.quote_id, user)
    check_project_access(db, user, q.project_id, write=True)
    action = payload.get("action")
    if action not in ("accepter", "corriger", "rejeter", "annuler"):
        raise HTTPException(422, "Action attendue : accepter, corriger, rejeter ou annuler.")
    if payload.get("version") is not None and payload["version"] != ln.version:
        raise HTTPException(409, {"message": "Cette ligne a été modifiée entre-temps : rechargez la file.", "current": to_dict(ln)})
    lot_id, node_id = payload.get("lot_id") or None, payload.get("lot_node_id") or None
    if action == "corriger":
        lot = db.get(Lot, lot_id) if lot_id else None
        if lot is None or lot.agency_id != user.agency_id or lot.deleted or lot.project_id != q.project_id:
            raise HTTPException(422, "Le lot choisi n'appartient pas au projet de la pièce.")
        if node_id:
            node = db.get(LotNode, node_id)
            if node is None or node.agency_id != user.agency_id or node.deleted or node.project_id != q.project_id:
                raise HTTPException(422, "Le poste choisi n'appartient pas au référentiel du projet.")
    try:
        cl.decider(db, user, ln, action, lot_id=lot_id, lot_node_id=node_id,
                   note=(str(payload.get("note") or "").strip()[:500] or None), request=request)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    db.commit()
    ids = {q.company_id} if q.company_id else set()
    companies = {c.id: c.name for c in db.query(Company).filter(Company.id.in_(ids)).all()} if ids else {}
    return _item(ln, q, companies)


@router.post("/a-valider/accepter-en-lot")
def accept_batch(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Validation en lot : seulement des lignes de même nature (motif « confiance inférieure au seuil », même lot
    proposé) au-dessus d'une confiance choisie. Avec « apercu », rend le nombre sans rien changer. Jamais pour une
    description ambiguë, une prestation commune, une ligne sans lot ou d'un autre lot que celui de la pièce."""
    project_id, lot_id = payload.get("project_id"), payload.get("lot_id")
    if not isinstance(project_id, str) or not isinstance(lot_id, str) or not project_id or not lot_id:
        raise HTTPException(422, "Indiquez le projet et le lot proposé.")
    check_project_access(db, user, project_id, write=not payload.get("apercu"))
    try:
        mini = float(payload.get("confiance_min", 0.9))
    except (TypeError, ValueError):
        raise HTTPException(422, "Confiance minimale invalide.")
    if not lots_engine.SEUIL_MIN <= mini <= 1:
        raise HTTPException(422, f"La confiance minimale doit être d'au moins {round(lots_engine.SEUIL_MIN * 100)} %.")
    rows = [(ln, q) for ln, q in _queue(db, user, project_id)
            if (ln.lot_classification or {}).get("motif_file") == "confiance_insuffisante"
            and ((ln.lot_classification or {}).get("proposition") or {}).get("lot_id") == lot_id
            and float((ln.lot_classification or {}).get("confiance") or 0) >= mini]
    lot = db.get(Lot, lot_id)
    label = f"Lot {lot.code}" if lot is not None and lot.agency_id == user.agency_id else "ce lot"
    if payload.get("apercu"):
        return {"nombre": len(rows), "message": f"Accepter les {len(rows)} ligne(s) classée(s) en {label} "
                                                 f"(confiance ≥ {round(mini * 100)} %)."}
    for ln, _ in rows:
        cl.decider(db, user, ln, "accepter", request=request)
    db.commit()
    return {"nombre": len(rows), "ids": [ln.id for ln, _ in rows]}


# =========================================================================== phase 3 : décision d'un lot
STATUTS_DECISION = {"retenir": "Retenir", "retenir_sous_reserve": "Retenir sous réserve", "a_departager": "À départager"}


def _analyse_of(cmp: Comparison) -> dict:
    a = (cmp.result or {}).get("analyse_marche")
    if not a:
        raise HTTPException(409, "Ce comparatif a été créé avant la vue de décision : relancez la comparaison pour l'obtenir.")
    return a


def _stale(db: Session, cmp: Comparison) -> list[str]:
    from .quotes import comparison_staleness  # import local : les deux routeurs restent indépendants au chargement
    return comparison_staleness(db, cmp)


@router.post("/comparatifs/{cmp_id}/decision")
def valider_decision(cmp_id: str, payload: dict, request: Request, user: User = Depends(require("validate")),
                     db: Session = Depends(get_db)):
    """Valide la décision d'un lot. Exige : une confirmation explicite, un statut, l'offre retenue (sauf « À départager »),
    un motif si la décision s'écarte de la proposition ou si la file « À valider » du lot n'est pas vide. La décision
    fige le comparatif (versions des pièces, valeurs, règles). Elle n'attribue pas le marché."""
    cmp = get_owned(db, Comparison, cmp_id, user)
    check_project_access(db, user, cmp.project_id, write=True)
    a = _analyse_of(cmp)
    dec = (cmp.result or {}).get("decision") or {}
    if dec.get("etat") == "validee":
        raise HTTPException(409, "La décision de ce lot est déjà validée : rouvrez-la, avec un motif, pour la modifier.")
    if not payload.get("confirmer"):
        raise HTTPException(422, "Confirmez la décision : elle est engageante et ne s'annule pas en un clic.")
    stale = _stale(db, cmp)
    if stale:
        raise HTTPException(409, "Des pièces ont changé depuis l'analyse : relancez la comparaison avant de décider. " + " ".join(stale))
    statut = payload.get("statut")
    if statut not in STATUTS_DECISION:
        raise HTTPException(422, "Statut attendu : retenir, retenir_sous_reserve ou a_departager.")
    qid = payload.get("quote_id") or None
    if statut != "a_departager":
        if not qid or qid not in (cmp.quote_ids or []):
            raise HTTPException(422, "Indiquez l'offre retenue parmi les offres du comparatif.")
    else:
        qid = None
    motif = (payload.get("motif") or "").strip()
    prop = a.get("decision_proposee") or {}
    ecart = statut != prop.get("statut") or (qid and prop.get("quote_id") and qid != prop.get("quote_id"))
    if ecart and not motif:
        raise HTTPException(422, f"La décision s'écarte de la proposition ({prop.get('libelle')}"
                                 f"{' : ' + prop['entreprise'] if prop.get('entreprise') else ''}) : un motif écrit est obligatoire.")
    n_file = cl.a_valider_du_lot(db, user.agency_id, cmp.project_id, cmp.lot_id)
    motif_file = (payload.get("motif_file") or "").strip()
    if n_file and not motif_file:
        raise HTTPException(422, f"{n_file} ligne(s) du lot attendent encore la validation de leur lot : videz la file "
                                 "« À valider » ou écrivez le motif qui justifie de passer outre.")
    rec = next((o for o in a["recalage"]["offres"] if o["quote_id"] == qid), None)
    noms = {s["quote_id"]: s["company"] for s in cmp.result.get("summaries", [])}
    entry = {"etat": "validee", "statut": statut, "libelle": STATUTS_DECISION[statut], "quote_id": qid,
             "entreprise": noms.get(qid), "motif": motif or None, "motif_file": motif_file or None, "a_valider": n_file,
             "ecart_proposition": bool(ecart),
             "proposee": {"statut": prop.get("statut"), "quote_id": prop.get("quote_id"), "libelle": prop.get("libelle")},
             "budget_retenu_ht": rec["montant_recale_ht"] if rec else None,
             "montant_offre_ht": rec["montant_calcule_ht"] if rec else None,
             "reserves": (prop.get("reserves") or []) if statut == "retenir_sous_reserve" else [],
             "questions": sum(len(d["questions"]) for d in a.get("demandes", [])),
             "versions": [{"quote_id": x["quote_id"], "quote_version": x["quote_version"], "document_id": x.get("document_id"),
                           "document_version": x.get("document_version")} for x in cmp.result.get("sources", [])],
             "regles": [r["texte"] for r in prop.get("regles", [])],
             "par": user.id, "par_nom": user.full_name, "le": utcnow().isoformat()}
    hist = list(dec.get("historique") or [])
    hist.append({k: entry[k] for k in ("etat", "statut", "quote_id", "motif", "par_nom", "le")})
    entry["historique"] = hist
    cmp.result = {**cmp.result, "decision": entry}
    cmp.version += 1
    record_change(db, cmp, "update", user, {"decision": statut})
    audit(db, user, "decision", "comparisons", cmp.id,
          f"{cmp.title} – {entry['libelle']}{' : ' + entry['entreprise'] if entry['entreprise'] else ''}"
          + (f" – motif : {motif}" if motif else "") + (f" – file À valider ({n_file}) : {motif_file}" if n_file else ""),
          request, project_id=cmp.project_id)
    db.commit()
    return entry


@router.post("/comparatifs/{cmp_id}/decision/rouvrir")
def rouvrir_decision(cmp_id: str, payload: dict, request: Request, user: User = Depends(require("validate")),
                     db: Session = Depends(get_db)):
    cmp = get_owned(db, Comparison, cmp_id, user)
    check_project_access(db, user, cmp.project_id, write=True)
    dec = (cmp.result or {}).get("decision") or {}
    if dec.get("etat") != "validee":
        raise HTTPException(409, "Aucune décision validée à rouvrir.")
    motif = (payload.get("motif") or "").strip()
    if not motif:
        raise HTTPException(422, "Un motif est obligatoire pour rouvrir une décision.")
    hist = list(dec.get("historique") or [])
    hist.append({"etat": "rouverte", "statut": dec.get("statut"), "quote_id": dec.get("quote_id"), "motif": motif,
                 "par_nom": user.full_name, "le": utcnow().isoformat()})
    cmp.result = {**cmp.result, "decision": {"etat": "rouverte", "derniere": {k: v for k, v in dec.items() if k != "historique"},
                                             "motif_reouverture": motif, "historique": hist}}
    cmp.version += 1
    record_change(db, cmp, "update", user, {"decision": "rouverte"})
    audit(db, user, "decision_reouverte", "comparisons", cmp.id, f"{cmp.title} – motif : {motif}", request, project_id=cmp.project_id)
    db.commit()
    return cmp.result["decision"]


def pieces_apres_decision(db: Session, cmp: Comparison) -> list[str]:
    """Une pièce du lot arrivée après la décision ne la modifie pas : elle est seulement signalée."""
    dec = (cmp.result or {}).get("decision") or {}
    if dec.get("etat") != "validee" or not cmp.lot_id:
        return []
    from datetime import datetime
    le = datetime.fromisoformat(dec["le"])
    out = []
    for q in db.query(Quote).filter(Quote.project_id == cmp.project_id, Quote.lot_id == cmp.lot_id, Quote.deleted.is_(False)):
        created = q.created_at if q.created_at.tzinfo else q.created_at.replace(tzinfo=le.tzinfo)
        if q.id not in (cmp.quote_ids or []) and created > le:
            out.append(f"Nouvelle pièce reçue après la décision : {q.company_name_raw or q.reference or q.id[:6]} "
                       f"({created:%d/%m/%Y}). La décision n'est pas modifiée.")
    return out


@router.get("/budget")
def budget_projet(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Budget plancher (cumul des moins-disants) et budget probable (offres ramenées au même périmètre), lot par lot, à
    partir du comparatif le plus récent de chaque lot. Avec une décision validée, le budget retenu est indiqué."""
    check_project_access(db, user, project_id)
    from ai.analysis.decision import total_budget
    cmps = scoped_query(db, Comparison, user).filter(Comparison.project_id == project_id).order_by(Comparison.created_at.desc()).all()
    lots = {lt.id: lt for lt in db.query(Lot).filter(Lot.project_id == project_id, Lot.deleted.is_(False))}
    vus, out, analyses = set(), [], []
    for c in cmps:
        a = (c.result or {}).get("analyse_marche")
        if not a or c.lot_id in vus or not c.lot_id:
            continue
        vus.add(c.lot_id)
        analyses.append(a)
        lt = lots.get(c.lot_id)
        dec = (c.result or {}).get("decision") or {}
        out.append({"lot_id": c.lot_id, "code": lt.code if lt else None, "name": lt.name if lt else None,
                    "comparison_id": c.id, "titre": c.title, "budgets": a.get("budgets"),
                    "comparabilite": (a.get("comparabilite") or {}).get("libelle"),
                    "decision_proposee": (a.get("decision_proposee") or {}).get("libelle"),
                    "decision": ({"statut": dec.get("libelle"), "entreprise": dec.get("entreprise"),
                                  "budget_retenu_ht": dec.get("budget_retenu_ht")} if dec.get("etat") == "validee" else None)})
    out.sort(key=lambda x: x["code"] or "")
    retenu = [x["decision"]["budget_retenu_ht"] for x in out if x["decision"] and x["decision"]["budget_retenu_ht"] is not None]
    return {"lots": out, "totaux": {**total_budget(analyses), "retenu_ht": round(sum(retenu), 2) if retenu else None,
                                    "lots_decides": len(retenu), "lots_compares": len(out),
                                    "lots_sans_comparatif": sorted(lt.code for lid, lt in lots.items() if lid not in vus)},
            "definitions": {"plancher": "Cumul des moins-disants : montant HT le plus bas de chaque lot, offre telle que présentée.",
                            "probable": "Cumul des offres ramenées au même périmètre : plus bas montant recalé de chaque lot "
                                        "(quantités de référence, omissions valorisées).",
                            "retenu": "Cumul des montants recalés des offres retenues par une décision validée."}}


# --------------------------------------------------------------------------- Phase 4 : pièces financières lues
def _piece(db: Session, user: User, pid: str, write: bool = False):
    from ..models import FinancePiece

    p = get_owned(db, FinancePiece, pid, user)
    check_project_access(db, user, p.project_id, write=write)
    return p


def _finances_write(user: User) -> None:
    """Enregistrer une pièce dans le suivi financier demande aussi le droit de modifier le module Finances."""
    from ..security import LEVELS, module_level

    if LEVELS.index(module_level(user, "finances")) < LEVELS.index("write"):
        raise HTTPException(403, "Enregistrer une pièce dans le suivi financier demande le droit de modifier le module Finances.")


@router.get("/pieces")
def list_pieces(project_id: str, lot_id: str | None = None, status: str | None = None, user: User = Depends(require("read")),
                db: Session = Depends(get_db)):
    """Pièces financières lues du projet ; avec lot_id, celles dont au moins une ligne relève du lot."""
    from ..models import FinancePiece, FinancePieceLine
    from ..services import pieces as ps

    check_project_access(db, user, project_id)
    q = scoped_query(db, FinancePiece, user).filter(FinancePiece.project_id == project_id)
    if status:
        q = q.filter(FinancePiece.status == status)
    rows = q.order_by(FinancePiece.piece_date, FinancePiece.created_at).all()
    if lot_id:
        ids = {pid for (pid,) in db.query(FinancePieceLine.piece_id).filter(FinancePieceLine.lot_id == lot_id,
                                                                             FinancePieceLine.deleted.is_(False))}
        rows = [p for p in rows if p.id in ids or (p.lot_id == lot_id and not ps.lignes_of(db, p.id))]
    out = []
    for p in rows:
        d = ps.piece_out(db, p, detail=False)
        d.pop("lecture", None)
        out.append(d)
    return out


@router.get("/pieces/{pid}")
def get_piece(pid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    from ..services import pieces as ps

    return ps.piece_out(db, _piece(db, user, pid))


@router.post("/pieces/lire", status_code=201)
def lire_piece(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Lit ligne par ligne un document du projet déjà identifié comme pièce financière (facture, situation, avenant…).
    Le document n'est pas modifié ; la lecture est conservée à part."""
    from ai.document_analysis.quote_parser import parse_quote

    from ..models import FinancePiece
    from ..services import documents as docsvc
    from ..services import pieces as ps
    from .quotes import match_company

    doc = get_owned(db, Document, str(payload.get("document_id") or ""), user)
    if not doc.project_id:
        raise HTTPException(422, "Le document n'est rattaché à aucun projet.")
    check_project_access(db, user, doc.project_id, write=True)
    kind = payload.get("kind") or doc.doc_kind
    if kind not in ps.PIECE_KINDS:
        raise HTTPException(422, "Ce document n'est pas une pièce financière ou contractuelle (facture, situation, acompte, "
                                 "décompte, avoir, avenant, marché, bon de commande) : précisez sa nature.")
    old = (db.query(FinancePiece).filter(FinancePiece.document_id == doc.id, FinancePiece.deleted.is_(False)).first())
    if old:
        raise HTTPException(409, {"message": "Ce document a déjà été lu.", "piece_id": old.id})
    lot_id = payload.get("lot_id") or (doc.linked or {}).get("lot_id")
    if lot_id:
        lot = db.get(Lot, lot_id)
        if lot is None or lot.agency_id != user.agency_id or lot.deleted or lot.project_id != doc.project_id:
            raise HTTPException(422, "Le lot indiqué n'appartient pas au projet du document.")
    ver = docsvc.current_version(db, doc)
    ex = docsvc.extract_from_version(ver)
    parsed = parse_quote(ex)
    company = match_company(db, user.agency_id, parsed.company_name, parsed.siret)
    p = ps.lire(db, user, project_id=doc.project_id, kind=kind, document=doc, parsed=parsed,
                pages=[{"number": pg.number, "text": pg.text} for pg in ex.pages], lot_id=lot_id, company=company,
                request=request, sha256=ver.sha256, version_id=ver.id)
    db.commit()
    return ps.piece_out(db, p)


@router.post("/pieces/lignes/{line_id}/lot")
def decide_piece_line(line_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                      db: Session = Depends(get_db)):
    """Lot d'une ligne de pièce : accepter la proposition, corriger, rejeter (aucun lot), annuler la dernière décision.
    Impossible sur une pièce déjà enregistrée : annulez d'abord l'enregistrement."""
    from ..models import FinancePieceLine
    from ..services import pieces as ps

    ln = get_owned(db, FinancePieceLine, line_id, user)
    p = _piece(db, user, ln.piece_id, write=True)
    if p.status == "enregistree":
        raise HTTPException(409, "La pièce est enregistrée dans le suivi financier : annulez l'enregistrement pour changer la ventilation.")
    action = payload.get("action")
    if action not in ("accepter", "corriger", "rejeter", "annuler"):
        raise HTTPException(422, "Action attendue : accepter, corriger, rejeter ou annuler.")
    if payload.get("version") is not None and payload["version"] != ln.version:
        raise HTTPException(409, {"message": "Cette ligne a été modifiée entre-temps : rechargez la pièce.", "current": to_dict(ln)})
    lot_id = payload.get("lot_id") or None
    if action == "corriger":
        lot = db.get(Lot, lot_id) if lot_id else None
        if lot is None or lot.agency_id != user.agency_id or lot.deleted or lot.project_id != p.project_id:
            raise HTTPException(422, "Le lot choisi n'appartient pas au projet de la pièce.")
    try:
        cl.decider(db, user, ln, action, lot_id=lot_id, note=(str(payload.get("note") or "").strip()[:500] or None), request=request)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    db.commit()
    return ps.piece_out(db, p)


@router.post("/pieces/{pid}/enregistrer")
def enregistrer_piece(pid: str, payload: dict, request: Request, user: User = Depends(require("write")),
                      db: Session = Depends(get_db)):
    """Enregistre la ventilation dans le suivi financier : une écriture par lot (et par taux de TVA)."""
    from ..services import pieces as ps

    _finances_write(user)
    p = _piece(db, user, pid, write=True)
    if payload.get("version") is not None and payload["version"] != p.version:
        raise HTTPException(409, "La pièce a été modifiée entre-temps : rechargez-la.")
    created = ps.enregistrer(db, user, p, motif_doublon=(str(payload.get("motif_doublon") or "").strip()[:500] or None), request=request)
    db.commit()
    return {"piece": ps.piece_out(db, p), "entries": [to_dict(e) for e in created]}


@router.post("/pieces/{pid}/annuler-enregistrement")
def annuler_enregistrement_piece(pid: str, payload: dict, request: Request, user: User = Depends(require("write")),
                                 db: Session = Depends(get_db)):
    from ..services import pieces as ps

    _finances_write(user)
    p = _piece(db, user, pid, write=True)
    motif = (payload.get("motif") or "").strip()
    if not motif:
        raise HTTPException(422, "Un motif est obligatoire pour annuler l'enregistrement.")
    ps.annuler_enregistrement(db, user, p, motif[:500], request)
    db.commit()
    return ps.piece_out(db, p)


@router.post("/pieces/{pid}/{action}")
def ecarter_piece(pid: str, action: str, payload: dict, request: Request, user: User = Depends(require("write")),
                  db: Session = Depends(get_db)):
    """écarter (doublon, second envoi) | retablir. La pièce et son document restent consultables."""
    from ..services import pieces as ps

    if action not in ("ecarter", "retablir"):
        raise HTTPException(404, "Action inconnue.")
    p = _piece(db, user, pid, write=True)
    motif = (payload.get("motif") or "").strip()
    if action == "ecarter":
        if p.status == "enregistree":
            raise HTTPException(409, "Annulez d'abord l'enregistrement de la pièce.")
        if not motif:
            raise HTTPException(422, "Indiquez pourquoi la pièce est écartée (par exemple : second envoi de la facture n° …).")
        p.status, p.notes = "ecartee", motif[:500]
    else:
        if p.status != "ecartee":
            raise HTTPException(409, "Cette pièce n'est pas écartée.")
        p.status, p.notes = "lue", None
    p.version += 1
    record_change(db, p, "update", user, {"status": p.status})
    audit(db, user, action, "finance_pieces", p.id, f"{ps.label(p)}" + (f" – motif : {motif}" if motif else ""), request,
          project_id=p.project_id, module="devis")
    db.commit()
    return ps.piece_out(db, p)


@router.get("/chaine")
def chaine_du_lot(project_id: str, lot_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Chaîne devis → offre retenue → marché → avenants → situations → factures → solde du lot, poste par poste."""
    from ..services import pieces as ps

    check_project_access(db, user, project_id)
    lot = get_owned(db, Lot, lot_id, user)
    if lot.project_id != project_id:
        raise HTTPException(422, "Ce lot n'appartient pas au projet.")
    return ps.chaine_lot(db, user.agency_id, project_id, lot_id)


# =========================================================================== phase 5 : traçabilité bidirectionnelle
from ai.analysis import tracabilite as T  # noqa: E402

from ..models import DocumentAnnotation  # noqa: E402


@router.post("/proposer")
def proposer_observations(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """L'analyse propose des observations sourcées et des annotations « à valider » ; rien n'est posé définitivement."""
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise HTTPException(422, "Indiquez le projet.")
    check_project_access(db, user, project_id, write=True)
    lot_id = payload.get("lot_id") or None
    if lot_id:
        lot = get_owned(db, Lot, lot_id, user)
        if lot.project_id != project_id:
            raise HTTPException(422, "Ce lot n'appartient pas au projet.")
    res = tr.proposer(db, user, project_id, lot_id, request)
    audit(db, user, "proposer_observations", "devis", project_id,
          f"{res['creees']} observation(s) proposée(s), {res['annotations_proposees']} annotation(s) à valider")
    db.commit()
    return res


@router.get("/observations/{oid}/source")
def observation_source(oid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """De l'analyse vers le document : version citée, page, zone de la ligne, fil, avertissement de version."""
    o = get_owned(db, AnalysisObservation, oid, user)
    return tr.source(db, user, o)


@router.get("/documents/{doc_id}/annotations")
def annotations_document(doc_id: str, version: int | None = None, rejetees: bool = False, user: User = Depends(require("read")),
                         db: Session = Depends(get_db)):
    """Du document vers l'analyse : annotations liées à des observations, avec leurs observations."""
    from ..security import module_level

    if module_level(user, "documents") == "none":  # audit de mission (revue) : texte des annotations d'un document
        raise HTTPException(403, "Le module « Documents » ne fait pas partie de vos accès.")
    d = get_owned(db, Document, doc_id, user)
    return [tr.annotation_out(db, a) for a in tr.annotations_de(db, user.agency_id, document_id=d.id, version=version or d.current_version,
                                                                 inclure_rejetees=rejetees)]


def _obs_du_projet(db: Session, user: User, ids, project_id: str) -> list[AnalysisObservation]:
    if not isinstance(ids, list) or not ids or len(ids) > 20:
        raise HTTPException(422, "Une annotation d'analyse est toujours rattachée à une à vingt observations.")
    out = []
    for i in ids:
        o = db.get(AnalysisObservation, i) if isinstance(i, str) else None
        if o is None or o.deleted or o.agency_id != user.agency_id or o.project_id != project_id:
            raise HTTPException(422, "Observation introuvable dans ce projet.")
        out.append(o)
    return out


def _forme(payload: dict) -> tuple[str, dict, dict | None]:
    kind = payload.get("kind") or "zone"
    if kind not in T.FORMES:
        raise HTTPException(422, "Forme d'annotation inconnue (" + ", ".join(T.FORMES) + ").")
    arrow = None
    if kind == "fleche":
        try:
            a = {k: float(payload["arrow"][k]) for k in ("x1", "y1", "x2", "y2")}
        except (TypeError, KeyError, ValueError):
            raise HTTPException(422, "Flèche invalide : point de départ et d'arrivée attendus.")
        if not all(0 <= v <= 1 for v in a.values()):
            raise HTTPException(422, "La flèche doit rester dans les limites de la page.")
        if abs(a["x2"] - a["x1"]) < 0.005 and abs(a["y2"] - a["y1"]) < 0.005:
            raise HTTPException(422, "Flèche trop courte.")
        arrow = {k: round(v, 5) for k, v in a.items()}
        geometry = {"x": min(a["x1"], a["x2"]), "y": min(a["y1"], a["y2"]), "w": abs(a["x2"] - a["x1"]), "h": abs(a["y2"] - a["y1"])}
    else:
        g = payload.get("geometry") or {}
        try:
            geometry = {"x": float(g["x"]), "y": float(g["y"]), "w": float(g.get("w") or 0), "h": float(g.get("h") or 0)}
        except (TypeError, KeyError, ValueError):
            raise HTTPException(422, "Position de l'annotation invalide.")
        if kind in ("zone", "surlignage") and (geometry["w"] <= 0 or geometry["h"] <= 0):
            raise HTTPException(422, "Faites glisser pour tracer la zone.")
    if not all(math.isfinite(v) for v in geometry.values()):  # audit de mission (revue) : NaN passait les bornes
        raise HTTPException(422, "Position de l'annotation invalide.")
    if min(geometry.values()) < 0 or geometry["x"] + geometry["w"] > 1.0001 or geometry["y"] + geometry["h"] > 1.0001:
        raise HTTPException(422, "L'annotation doit rester dans les limites de la page.")
    return kind, {k: round(v, 5) for k, v in geometry.items()}, arrow


@router.post("/annoter", status_code=201)
def annoter(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Pose une annotation rattachée à une ou plusieurs observations existantes, ou à une nouvelle observation dont la
    source (document, version, page, zone) est remplie d'office. Le fichier original n'est jamais modifié."""
    d = get_owned(db, Document, payload.get("document_id") or "", user)
    if not d.project_id:
        raise HTTPException(422, "Seul un document rattaché à un projet peut porter une annotation d'analyse.")
    check_project_access(db, user, d.project_id, write=True)
    ver = integer(payload.get("version_number"), "Version", d.current_version)  # audit de mission B08 : 422, jamais 500
    if not db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == ver,
                                            DocumentVersion.deleted.is_(False)).first():
        raise HTTPException(404, "Version introuvable.")
    page = integer(payload.get("page"), "Page", 1)
    if page < 1 or (d.page_count and page > d.page_count):
        raise HTTPException(422, "Page inexistante.")
    atype = payload.get("annotation_type")
    if atype not in T.TYPES:
        raise HTTPException(422, "Type d'annotation inconnu (" + ", ".join(T.TYPES) + ").")
    kind, geometry, arrow = _forme(payload)
    text = (text_field(payload.get("text"), "Texte de l'annotation", max_len=100000) or "")[:2000]
    if payload.get("observation_ids"):
        obs = _obs_du_projet(db, user, payload["observation_ids"], d.project_id)
    elif isinstance(payload.get("observation"), dict):
        src = {"type": "document", "document_id": d.id, "version": ver, "page": page}
        if geometry["w"] > 0 and geometry["h"] > 0:
            src["bbox"] = geometry
        if payload["observation"].get("excerpt"):
            src["excerpt"] = payload["observation"]["excerpt"]
        data = _normalise({"level": 1, "nature": "hypothese", "confidence": 1, "origin": "utilisateur",
                           **{k: v for k, v in payload["observation"].items() if k not in ("sources", "origin", "excerpt")},
                           "sources": [src]}, creating=True)
        links = {k: payload["observation"].get(k) or None for k in ("lot_id", "company_id", "quote_id")}
        _check_links(db, user, d.project_id, links)
        obs = [create_obj(db, AnalysisObservation, {**data, **links, "project_id": d.project_id, "reference": rules.new_reference(),
                                                    "status": "proposee", "author_id": user.id}, user, request)]
        text = text or data["title"]
    else:
        raise HTTPException(422, "Une annotation d'analyse est toujours rattachée à une observation : choisissez-en une ou "
                                 "décrivez-en une nouvelle.")
    if not text:
        raise HTTPException(422, "Saisissez le texte de l'annotation.")
    t = T.type_info(atype)
    a = create_obj(db, DocumentAnnotation, {"document_id": d.id, "project_id": d.project_id, "version_number": ver, "page": page,
                                             "kind": kind, "geometry": geometry, "arrow": arrow, "text": text, "color": t["color"],
                                             "annotation_type": atype, "observation_ids": [o.id for o in obs],
                                             "status": "validee", "origin": "utilisateur", "author_id": user.id}, user, request)
    db.commit()
    return tr.annotation_out(db, a)


@router.post("/annotations/{aid}/{action}")
def decider_annotation(aid: str, action: str, request: Request, payload: dict | None = None,
                       user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Accepter ou rejeter une annotation proposée par l'analyse ; lier ou délier une observation."""
    payload = payload or {}
    a = get_owned(db, DocumentAnnotation, aid, user)
    if action in ("accepter", "rejeter", "retablir"):
        if user.role not in PERMISSIONS["validate"]:
            raise HTTPException(403, "Accepter ou rejeter une annotation proposée est réservé aux gestionnaires et administrateurs.")
        allowed = {"accepter": ("proposee", "validee"), "rejeter": ("proposee", "rejetee"), "retablir": ("rejetee", "proposee")}[action]
        if a.status != allowed[0]:
            raise HTTPException(409, f"Action impossible : l'annotation est « {a.status} ».")
        data = {"status": allowed[1]}
    elif action in ("lier", "delier"):
        oid = payload.get("observation_id")
        ids = list(a.observation_ids or [])
        if action == "lier":
            _obs_du_projet(db, user, [oid], a.project_id)
            if oid not in ids:
                ids.append(oid)
        else:
            if oid not in ids:
                raise HTTPException(404, "Cette observation n'est pas liée à l'annotation.")
            if len(ids) == 1:
                raise HTTPException(409, "Une annotation d'analyse garde au moins une observation : supprimez-la plutôt.")
            ids.remove(oid)
        data = {"observation_ids": ids}
    else:
        raise HTTPException(404, "Action inconnue.")
    update_obj(db, a, data, user, payload.get("version"), request)
    db.commit()
    return tr.annotation_out(db, a)


# =========================================================================== Phase 7 : trois niveaux et scénarios
from ai.analysis import scenarios as sc_engine  # noqa: E402

from ..models import MarketScenario  # noqa: E402
from ..services import marches_niveaux as mn  # noqa: E402


@router.get("/niveaux")
def trois_niveaux(project_id: str, lot_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Vues 1 à 4 d'un lot : documentaire, technique, stratégique, synthèse croisée ; chaque élément porte ses sources."""
    check_project_access(db, user, project_id)
    try:
        return mn.niveaux(db, user, project_id, lot_id)
    except LookupError:
        raise HTTPException(404, "Lot introuvable dans ce projet.")


@router.get("/connaissances")
def connaissances(user: User = Depends(require("read"))):
    """Base de connaissances appliquée (version, source, statut) : prestations implicites, interfaces, risques, planning."""
    return mn.base_connaissances()


def _scenario_payload(payload: dict, db: Session | None = None, user: User | None = None, project_id: str | None = None) -> dict:
    base = payload.get("base") or "equilibre"
    if base not in sc_engine.PREDEFINIS:
        raise HTTPException(422, "Base de scénario inconnue (économique, équilibré ou qualitatif).")
    ops = payload.get("operations") or []
    if not isinstance(ops, list) or len(ops) > 100 or any(not isinstance(o, dict) or o.get("op") not in sc_engine.OPERATIONS for o in ops):
        raise HTTPException(422, "Opérations de scénario invalides.")
    ref = payload.get("reference") or None
    if ref is not None:
        # une base livrée, ou un scénario enregistré de la même agence et du même projet (identifiant de 36 caractères)
        if not isinstance(ref, str) or len(ref) > 36:
            raise HTTPException(422, "Scénario de comparaison inconnu.")
        if ref not in sc_engine.PREDEFINIS and db is not None:
            sc = db.get(MarketScenario, ref)
            if sc is None or sc.agency_id != user.agency_id or sc.deleted or sc.project_id != project_id:
                raise HTTPException(422, "Scénario de comparaison inconnu dans ce projet.")
    return {"base": base, "operations": ops, "reference": ref}


def _scenario_out(db, user, s: MarketScenario, cache: dict) -> dict:
    try:
        res = mn.calculer(db, user, s.project_id, s.base, s.operations or [], s.reference, cache)
    except sc_engine.ErreurScenario as exc:  # les données ont changé depuis l'enregistrement : le scénario le dit
        res = {"erreur": str(exc)}
    return {**to_dict(s), "predefini": False, "resultat": res}


@router.get("/scenarios")
def list_scenarios(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id)
    cache: dict = {}
    saved = (scoped_query(db, MarketScenario, user).filter(MarketScenario.project_id == project_id)
             .order_by(MarketScenario.created_at).all())
    cat = mn.catalogue(db, user, project_id, cache)
    return {"predefinis": mn.predefinis(db, user, project_id, cache), "scenarios": [_scenario_out(db, user, s, cache) for s in saved],
            "catalogue": cat, "entreprises": mn.entreprises(cat), "operations": sc_engine.OPERATIONS,
            "bases": {k: {"nom": v["nom"], "principe": v["principe"]} for k, v in sc_engine.PREDEFINIS.items()}}


def _scenario_project(payload: dict) -> str:
    """Un scénario appartient toujours à un projet (audit de mission, revue) : sans projet, check_project_access ne
    contrôlait rien et le scénario, enregistré sans projet, devenait visible de toute l'agence."""
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise HTTPException(422, "Indiquez le projet du scénario.")
    return project_id


@router.post("/scenarios/calculer")
def preview_scenario(payload: dict, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Calcul sans enregistrement : rien n'est écrit."""
    project_id = _scenario_project(payload)
    check_project_access(db, user, project_id)
    p = _scenario_payload(payload, db, user, project_id)
    try:
        return mn.calculer(db, user, project_id, p["base"], p["operations"], p["reference"])
    except sc_engine.ErreurScenario as exc:
        raise HTTPException(422, str(exc))


@router.post("/scenarios", status_code=201)
def create_scenario(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    project_id = _scenario_project(payload)
    check_project_access(db, user, project_id, write=True)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "Donnez un nom au scénario.")
    p = _scenario_payload(payload, db, user, project_id)
    try:
        mn.calculer(db, user, project_id, p["base"], p["operations"], p["reference"])
    except sc_engine.ErreurScenario as exc:
        raise HTTPException(422, str(exc))
    s = create_obj(db, MarketScenario, {"project_id": project_id, "name": name[:200], "description": payload.get("description"),
                                        "author_id": user.id, **p}, user, request)
    db.commit()
    return _scenario_out(db, user, s, {})


@router.put("/scenarios/{sid}")
def update_scenario(sid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    s = get_owned(db, MarketScenario, sid, user)
    check_project_access(db, user, s.project_id, write=True)
    p = _scenario_payload({"base": s.base, "operations": s.operations, "reference": s.reference, **payload}, db, user, s.project_id)
    if p["reference"] == s.id:
        raise HTTPException(422, "Un scénario ne peut pas se comparer à lui-même.")
    try:
        mn.calculer(db, user, s.project_id, p["base"], p["operations"], p["reference"])
    except sc_engine.ErreurScenario as exc:
        raise HTTPException(422, str(exc))
    data = {**p, **({"name": payload["name"].strip()[:200]} if (payload.get("name") or "").strip() else {}),
            **({"description": payload["description"]} if "description" in payload else {})}
    update_obj(db, s, data, user, payload.get("version"), request)
    db.commit()
    return _scenario_out(db, user, s, {})


@router.delete("/scenarios/{sid}")
def delete_scenario(sid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    s = get_owned(db, MarketScenario, sid, user)
    check_project_access(db, user, s.project_id, write=True)
    delete_obj(db, s, user, request)
    db.commit()
    return {"ok": True}


@router.get("/scenarios/comparer")
def compare_scenarios(project_id: str, a: str, b: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Deux scénarios (livrés ou enregistrés) côte à côte, lot par lot."""
    check_project_access(db, user, project_id)
    cache: dict = {}

    def res(x):
        if x in sc_engine.PREDEFINIS:
            return sc_engine.PREDEFINIS[x]["nom"], mn.calculer(db, user, project_id, x, [], None, cache)
        s = get_owned(db, MarketScenario, x, user)
        if s.project_id != project_id:
            raise HTTPException(404, "Scénario introuvable dans ce projet.")
        return s.name, mn.calculer(db, user, project_id, s.base, s.operations or [], None, cache)
    (na, ra), (nb, rb) = res(a), res(b)
    lots = []
    for la in ra["lots"]:
        lb = next((x for x in rb["lots"] if x["lot_id"] == la["lot_id"]), None)
        lots.append({"lot_id": la["lot_id"], "code": la["code"], "libelle": la["libelle"],
                     "a": {k: la[k] for k in ("entreprise", "prix_annonce_ht", "cout_estime_ht", "cout_potentiel_ht")},
                     "b": {k: lb[k] for k in ("entreprise", "prix_annonce_ht", "cout_estime_ht", "cout_potentiel_ht")} if lb else None,
                     "ecart_ht": round((lb["cout_estime_ht"] if lb else 0) - la["cout_estime_ht"], 2)})
    return {"a": {"id": a, "nom": na, "totaux": ra["totaux"]}, "b": {"id": b, "nom": nb, "totaux": rb["totaux"]}, "lots": lots,
            "ecart_ht": round(rb["totaux"]["cout_estime_ht"] - ra["totaux"]["cout_estime_ht"], 2),
            "lecture": "Écart = coût estimé de B − coût estimé de A (positif : B coûte plus cher)."}
