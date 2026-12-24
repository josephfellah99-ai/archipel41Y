"""Commercial : prospects (annuaire), opportunités, propositions d'honoraires versionnées, transformation en opération.

Une opportunité gagnée devient UNE SEULE FOIS une opération : le client, les phases proposées et le contrat
d'honoraires (brouillon, à vérifier puis signer) en sont repris ; les liens sont conservés dans les deux sens.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..crud import audit, create_obj, get_owned, to_dict, update_obj
from ..db import get_db
from ..models import Client, FeeContract, FeeContractLine, FeeProposal, MissionPhase, Opportunity, Project, User
from ..security import module_level, require
from ..services import fees as fs
from ..services import mission as ms
from ..validation import decimal as _decimal

router = APIRouter(prefix="/api", tags=["commercial"])
STAGES = {"demande": "Demande / consultation", "etude": "En étude", "offre": "Offre transmise", "negociation": "Négociation",
          "gagnee": "Gagnée", "perdue": "Perdue", "abandonnee": "Abandonnée"}
SOURCES = {"consultation": "Consultation directe", "appel_offres": "Appel d'offres public", "concours": "Concours",
           "recommandation": "Recommandation", "client": "Client existant", "autre": "Autre"}
PROPOSAL_STATUSES = {"brouillon": "Brouillon", "envoyee": "Transmise", "acceptee": "Acceptée", "refusee": "Refusée", "remplacee": "Remplacée"}


def _date(v):
    if v in (None, ""):
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(422, "Date invalide.")


def _amount(v, label):
    from ..validation import decimal

    x = decimal(v, label)
    return None if x is None else fs.money(x)


def _rate_percent(v) -> float | None:
    """Taux d'honoraires d'une proposition : 0 à 100 %, comme le contrat qui le reprend (audit de mission, passe 2)."""
    if v in (None, ""):
        return None
    x = _amount(v, "Taux")
    if x is None or x < 0 or x > 100:
        raise HTTPException(422, "Taux : un taux compris entre 0 et 100 % est attendu.")
    return float(x)


@router.get("/commercial/meta")
def meta(user: User = Depends(require("read"))):
    return {"stages": STAGES, "sources": SOURCES, "proposal_statuses": PROPOSAL_STATUSES, "modes": fs.MODES}


def _opp_out(db: Session, o: Opportunity, names: dict, clients: dict) -> dict:
    props = db.query(FeeProposal).filter(FeeProposal.opportunity_id == o.id, FeeProposal.deleted.is_(False)).order_by(FeeProposal.version_number).all()
    return to_dict(o) | {"stage_label": STAGES.get(o.stage, o.stage), "owner_name": names.get(o.owner_id), "client_name": clients.get(o.client_id),
                         "weighted_fees": fs.f2(fs.money(o.estimated_fees_ht) * (o.probability or 0) / 100) if o.estimated_fees_ht else None,
                         "proposals": [to_dict(x) | {"status_label": PROPOSAL_STATUSES.get(x.status, x.status)} for x in props]}


def _ctx(db, user):
    return ({u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)},
            {c.id: c.name for c in db.query(Client).filter(Client.agency_id == user.agency_id)})


@router.get("/opportunities")
def list_opps(stage: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    q = db.query(Opportunity).filter(Opportunity.agency_id == user.agency_id, Opportunity.deleted.is_(False))
    if stage:
        q = q.filter(Opportunity.stage == stage)
    names, clients = _ctx(db, user)
    rows = [_opp_out(db, o, names, clients) for o in q.order_by(Opportunity.created_at.desc())]
    open_rows = [r for r in rows if r["stage"] not in ("gagnee", "perdue", "abandonnee")]
    return {"rows": rows, "pipeline": {s: sum(1 for r in rows if r["stage"] == s) for s in STAGES},
            "open_fees": round(sum(float(r["estimated_fees_ht"] or 0) for r in open_rows), 2),
            "weighted_fees": round(sum(r["weighted_fees"] or 0 for r in open_rows), 2),
            "won": sum(1 for r in rows if r["stage"] == "gagnee"), "lost": sum(1 for r in rows if r["stage"] in ("perdue", "abandonnee"))}


FIELDS = {"client_id", "title", "source", "stage", "owner_id", "program", "city", "estimated_works_ht", "estimated_fees_ht", "probability",
          "response_date", "outcome_reason", "notes"}


def _clean(db: Session, user: User, data: dict, current: Opportunity | None = None) -> dict:
    from ..validation import columns

    out = columns(Opportunity, {k: v for k, v in data.items() if k in FIELDS}, {"title": "Intitulé"})
    if "title" in out and not str(out["title"] or "").strip():
        raise HTTPException(422, "Intitulé obligatoire.")
    if "stage" in out and out["stage"] not in STAGES:
        raise HTTPException(422, "Étape inconnue.")
    if out.get("source") and out["source"] not in SOURCES:
        raise HTTPException(422, "Origine inconnue.")
    if out.get("client_id"):
        c = db.get(Client, out["client_id"])
        if not c or c.agency_id != user.agency_id:
            raise HTTPException(422, "Client ou prospect introuvable.")
    for k in ("estimated_works_ht", "estimated_fees_ht"):
        if k in out:
            out[k] = _amount(out[k], k)
    if "probability" in out:
        pr = _decimal(out["probability"], "Probabilité")
        if pr is not None and pr > 100:
            raise HTTPException(422, "Probabilité : valeur entre 0 et 100 %.")
        out["probability"] = None if pr is None else int(pr)
    if "response_date" in out:
        out["response_date"] = _date(out["response_date"])
    stage = out.get("stage", current.stage if current else "demande")
    if stage in ("perdue", "abandonnee") and not (out.get("outcome_reason") or (current and current.outcome_reason)):
        raise HTTPException(422, "Indiquez le motif (marché perdu ou abandonné).")
    if current and current.project_id and "stage" in out and out["stage"] != "gagnee":
        raise HTTPException(409, "Opportunité déjà transformée en opération.")
    return out


@router.post("/opportunities", status_code=201)
def create_opp(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    if not str(payload.get("title") or "").strip():
        raise HTTPException(422, "Intitulé de l'opportunité obligatoire.")
    data = _clean(db, user, {"stage": "demande", "owner_id": user.id, **payload})
    o = create_obj(db, Opportunity, data, user, request)
    db.commit()
    return _opp_out(db, o, *_ctx(db, user))


@router.put("/opportunities/{oid}")
def update_opp(oid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    o = get_owned(db, Opportunity, oid, user)
    update_obj(db, o, _clean(db, user, payload, o), user, payload.get("version"), request)
    db.commit()
    return _opp_out(db, o, *_ctx(db, user))


# ---------------------------------------------------------------------------------- propositions
def _lines(payload: dict) -> tuple[list, Decimal]:
    out, total = [], Decimal(0)
    from ..validation import dict_list, text

    for i, l in enumerate(dict_list(payload.get("lines"), "Lignes")):
        amt = _amount(l.get("amount_ht"), f"Ligne {i + 1}") or Decimal(0)
        l["phase_code"] = text(l.get("phase_code"), "Phase", 20)
        label = text(l.get("label"), f"Ligne {i + 1} : libellé", 300) or "" or (f"Phase {l.get('phase_code')}" if l.get("phase_code") else "")
        if not label:
            raise HTTPException(422, f"Ligne {i + 1} : libellé ou phase obligatoire.")
        out.append({"phase_code": (l.get("phase_code") or None), "label": label[:300], "amount_ht": float(amt)})
        total += amt
    return out, total


@router.post("/opportunities/{oid}/proposals", status_code=201)
def add_proposal(oid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    o = get_owned(db, Opportunity, oid, user)
    lines, total = _lines(payload)
    n = max([x.version_number for x in db.query(FeeProposal).filter(FeeProposal.opportunity_id == o.id)] or [0]) + 1
    x = create_obj(db, FeeProposal, {"opportunity_id": o.id, "version_number": n, "title": (payload.get("title") or f"Proposition d'honoraires v{n}")[:300],
                                     "mode": payload.get("mode") if payload.get("mode") in fs.MODES else "forfait",
                                     "works_amount_ht": _amount(payload.get("works_amount_ht"), "Montant des travaux"),
                                     "rate_percent": _rate_percent(payload.get("rate_percent")),
                                     "lines": lines, "total_ht": total, "status": "brouillon", "notes": payload.get("notes")}, user, request)
    if o.stage == "demande":
        update_obj(db, o, {"stage": "etude"}, user, None, request)
    db.commit()
    return to_dict(x)


@router.put("/fee-proposals/{xid}")
def update_proposal(xid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    x = get_owned(db, FeeProposal, xid, user)
    if x.status != "brouillon":
        raise HTTPException(409, "Proposition transmise : créez une nouvelle version (la précédente est conservée).")
    from ..validation import text

    data = {k: text(payload[k], k, 300 if k == "title" else 20000) for k in ("title", "notes") if k in payload}
    if "lines" in payload:
        data["lines"], data["total_ht"] = _lines(payload)
    update_obj(db, x, data, user, payload.get("version"), request)
    db.commit()
    return to_dict(x)


@router.post("/fee-proposals/{xid}/{action}")
def proposal_action(xid: str, action: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    x = get_owned(db, FeeProposal, xid, user)
    o = get_owned(db, Opportunity, x.opportunity_id, user)
    if action == "send":
        if x.status != "brouillon":
            raise HTTPException(409, "Seul un brouillon se transmet.")
        if float(x.total_ht or 0) <= 0:
            raise HTTPException(422, "Proposition sans montant.")
        for prev in db.query(FeeProposal).filter(FeeProposal.opportunity_id == o.id, FeeProposal.status == "envoyee", FeeProposal.id != x.id):
            update_obj(db, prev, {"status": "remplacee"}, user, None, request)
        update_obj(db, x, {"status": "envoyee", "sent_at": _date(payload.get("sent_at")) or date.today()}, user, None, request)
        if o.stage in ("demande", "etude"):
            update_obj(db, o, {"stage": "offre", "estimated_fees_ht": x.total_ht}, user, None, request)
    elif action in ("accept", "refuse"):
        if x.status != "envoyee":
            raise HTTPException(409, "Seule une proposition transmise est acceptée ou refusée.")
        update_obj(db, x, {"status": "acceptee" if action == "accept" else "refusee"}, user, None, request)
        if action == "accept":
            update_obj(db, o, {"stage": "gagnee", "estimated_fees_ht": x.total_ht}, user, None, request)
    else:
        raise HTTPException(404, "Action inconnue.")
    audit(db, user, f"proposition_{action}", "fee_proposals", x.id, f"{o.title} – proposition v{x.version_number} : {PROPOSAL_STATUSES.get(x.status)}", request,
          module="commercial")
    db.commit()
    return to_dict(x)


@router.post("/opportunities/{oid}/convert")
def convert(oid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Transforme une opportunité gagnée en opération : créée une seule fois, avec son client, ses phases (celles de la
    proposition acceptée activées) et un contrat d'honoraires en brouillon repris de la proposition."""
    o = get_owned(db, Opportunity, oid, user)
    if o.project_id:
        raise HTTPException(409, "Opportunité déjà transformée en opération.")
    if o.stage != "gagnee":
        raise HTTPException(409, "Seule une opportunité gagnée devient une opération.")
    for mod, need in (("projets", "write"), ("honoraires", "write")):
        if user.role != "admin" and {"none": 0, "read": 1, "write": 2, "full": 3}[module_level(user, mod)] < 2:
            raise HTTPException(403, f"Créer l'opération demande le droit de modification sur le module « {mod} ».")
    code = (payload.get("code") or "").strip()
    if not code:
        raise HTTPException(422, "Code de l'opération obligatoire.")
    from ..routers.entities import _project_defaults

    prop = db.query(FeeProposal).filter(FeeProposal.opportunity_id == o.id, FeeProposal.status == "acceptee").order_by(FeeProposal.version_number.desc()).first()
    p = create_obj(db, Project, {"code": code[:40], "name": (payload.get("name") or o.title)[:200], "client_id": o.client_id, "program": o.program,
                                 "city": o.city, "budget_initial": o.estimated_works_ht, "status": "etude",
                                 "team": [{"user_id": o.owner_id or user.id, "role": "Chef de projet"}], "phases": []}, user, request)
    _project_defaults(db, p, user)
    if prop:
        wanted = {l["phase_code"] for l in prop.lines if l.get("phase_code")}
        if wanted:
            for ph in db.query(MissionPhase).filter(MissionPhase.project_id == p.id):
                ph.enabled = ph.code in wanted
            missing = wanted - {ph.code for ph in db.query(MissionPhase).filter(MissionPhase.project_id == p.id)}
            cat = {c["code"]: c for c in ms.catalog(db, user.agency_id)}
            for i, code_ in enumerate(sorted(missing)):
                create_obj(db, MissionPhase, {"id": ms.phase_id(p.id, code_), "project_id": p.id, "code": code_, "label": cat.get(code_, {}).get("label") or code_,
                                              "sort_order": 900 + i, "enabled": True}, user, request)
            db.flush()
            ms.sync_legacy(p, db.query(MissionPhase).filter(MissionPhase.project_id == p.id).all())
    c = create_obj(db, FeeContract, {"project_id": p.id, "client_id": o.client_id, "title": f"Contrat issu de « {prop.title if prop else o.title} »"[:300],
                                     "mode": prop.mode if prop else "forfait", "works_amount_ht": prop.works_amount_ht if prop else o.estimated_works_ht,
                                     "rate_percent": prop.rate_percent if prop else None, "status": "brouillon", "opportunity_id": o.id,
                                     "payment_days": fs.billing_settings(db, user.agency_id)["payment_days"]}, user, request)
    phase_codes = {ph.code for ph in db.query(MissionPhase).filter(MissionPhase.project_id == p.id)}
    for i, l in enumerate(prop.lines if prop else []):
        create_obj(db, FeeContractLine, {"contract_id": c.id, "project_id": p.id, "phase_code": l["phase_code"] if l.get("phase_code") in phase_codes else None,
                                         "label": l["label"], "amount_ht": l["amount_ht"], "sort_order": i}, user, request)
    if o.client_id:
        cl = db.get(Client, o.client_id)
        if cl and cl.status == "prospect":
            update_obj(db, cl, {"status": "client"}, user, None, request)
    update_obj(db, o, {"project_id": p.id}, user, None, request)
    audit(db, user, "opportunite_convertie", "opportunities", o.id, f"« {o.title} » devient l'opération {p.code}" +
          (f" ; contrat brouillon repris de la proposition v{prop.version_number}" if prop else ""), request, project_id=p.id, module="commercial")
    db.commit()
    return {"project_id": p.id, "contract_id": c.id}
