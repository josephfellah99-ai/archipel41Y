"""Analyse des marchés : observations sourcées.

Les règles de fond (vocabulaire, sources obligatoires, provenance des valeurs, transitions de statut) sont dans
ai/analysis/observations.py. Ce routeur ajoute ce qui demande la base :
- chaque source citée doit exister dans l'agence ET appartenir au projet de l'observation ;
- la version et la page citées doivent exister ;
- valider, rejeter et rouvrir sont réservés aux rôles qui valident ; toute modification du contenu d'une observation
  validée la renvoie en validation ;
- tout changement est tracé dans le journal (create_obj / update_obj).
Module de droits : « Devis et marchés » (security.PATH_RULES).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ai.analysis import observations as rules

from ..crud import create_obj, delete_obj, get_owned, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import (AnalysisObservation, CctpRequirement, Company, Document, DocumentVersion, DpgfItem, Lot, Quote,
                      QuoteLine, User)
from ..security import PERMISSIONS, check_project_access, require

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
                      level: int | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id)
    q = scoped_query(db, AnalysisObservation, user).filter(AnalysisObservation.project_id == project_id)
    for col, v in ((AnalysisObservation.lot_id, lot_id), (AnalysisObservation.quote_id, quote_id),
                   (AnalysisObservation.status, status), (AnalysisObservation.level, level)):
        if v is not None:
            q = q.filter(col == v)
    return [_out(o) for o in q.order_by(AnalysisObservation.created_at)]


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
    o = update_obj(db, o, data, user, payload.get("version"), request)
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
