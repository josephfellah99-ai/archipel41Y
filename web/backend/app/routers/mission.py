"""Socle ERP de l'opération : phases de mission (catalogue de l'agence, phases de chaque opération) et intervenants.

Droits : module « projets » (lecture / modification) ; validation d'une phase réservée aux personnes habilitées.
Chaque modification passe par crud.create_obj / update_obj : historique, journal scellé et synchronisation.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from decimal import InvalidOperation
from ..validation import parse_number
from ..crud import audit, create_obj, delete_obj, get_owned, record_change, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import Client, Company, Document, MissionPhase, Project, ProjectParty, User
from ..security import check_project_access, module_level, require
from ..services import mission as ms
from ..services import settings_store
from ..services.collab import notify

router = APIRouter(prefix="/api", tags=["mission"])


def _can_decide(user: User) -> bool:
    return user.role in ("admin", "manager") or module_level(user, "projets") == "full"


def _date(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(422, f"Date invalide : {v}")


def _num(v, label: str, lo: float = 0, hi: float = 1e9) -> float | None:
    if v in (None, ""):
        return None
    try:
        d = parse_number(v)
        if not d.is_finite():
            raise InvalidOperation(v)
        x = float(d)
    except (InvalidOperation, ValueError):
        raise HTTPException(422, f"{label} : nombre attendu.")
    if not lo <= x <= hi:
        raise HTTPException(422, f"{label} : valeur hors limites.")
    return x


# ======================================================================================== CATALOGUE
@router.get("/mission/meta")
def mission_meta(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    return {"catalog": ms.catalog(db, user.agency_id), "party_roles": ms.PARTY_ROLES, "company_categories": ms.COMPANY_CATEGORIES,
            "positions": ms.POSITIONS, "phase_statuses": ms.PHASE_STATUSES, "default_catalog": ms.DEFAULT_CATALOG}


@router.put("/mission/catalog")
def put_catalog(payload: dict, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Catalogue des phases de l'agence (codes, libellés, ordre, dossier, active par défaut). N'altère aucune opération
    existante : il sert aux nouvelles opérations et à l'ajout d'une phase."""
    from ..validation import dict_list

    items = ms.clean_catalog(dict_list(payload.get("items"), "Catalogue"))
    if not items:
        raise HTTPException(422, "Le catalogue doit contenir au moins une phase (code et libellé).")
    settings_store.put(db, user.agency_id, "mission_catalog", {"items": items})
    audit(db, user, "parametre", "settings", None, f"Catalogue des phases de mission : {', '.join(i['code'] for i in items)}", request,
          module="parametres")
    db.commit()
    return {"catalog": items}


# ======================================================================================== PHASES D'UNE OPÉRATION
def _deliverable_docs(db: Session, user: User, ids: set) -> dict:
    """Documents liés aux livrables, tels que la personne peut les voir (audit de mission, même famille que S02) :
    module Documents fermé → aucun nom ; sinon les documents visibles (projets, rapports et factures d'un module fermé
    exclus, B41). Les identifiants restent dans `deliverables[].document_ids`."""
    if not ids or user is None or module_level(user, "documents") == "none":
        return {}
    return {x.id: {"id": x.id, "name": x.name, "status": x.status, "current_version": x.current_version, "revision": x.revision}
            for x in scoped_query(db, Document, user).filter(Document.id.in_(ids))}


def _phase_out(db: Session, r: MissionPhase, names: dict, docs: dict | None = None, user: User | None = None) -> dict:
    d = to_dict(r)
    d["responsible_name"] = names.get(r.responsible_id)
    d["members"] = [{**m, "name": names.get(m.get("user_id"), "—")} for m in (r.members or [])]
    members_hours = sum(float(m.get("planned_hours") or 0) for m in r.members or [])
    d["planned_hours_total"] = r.planned_hours if r.planned_hours is not None else (members_hours or None)
    d["validated_by_name"] = names.get(r.validated_by)
    if docs is None:
        docs = _deliverable_docs(db, user, {i for dl in r.deliverables or [] for i in dl.get("document_ids") or []})
    out = []
    for dl in r.deliverables or []:
        items = [docs.get(i) for i in dl.get("document_ids") or [] if docs and docs.get(i)]
        out.append({**dl, "documents": items})
    d["deliverables"] = out
    today = date.today()
    d["late"] = bool(r.end_date and r.end_date < today and r.enabled and r.status in ("a_venir", "en_cours"))
    return d


def _names(db: Session, agency_id: str) -> dict:
    return {u.id: u.full_name for u in db.query(User).filter(User.agency_id == agency_id)}


@router.get("/projects/{pid}/phases")
def list_phases(pid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, pid, user)
    had = db.query(MissionPhase.id).filter(MissionPhase.project_id == p.id, MissionPhase.deleted.is_(False)).count()
    rows = ms.ensure_phases(db, p, user)
    if not had and rows:
        db.commit()  # reprise de l'existant : la liste historique n'est pas modifiée
    names = _names(db, user.agency_id)
    doc_ids = {i for r in rows for dl in r.deliverables or [] for i in dl.get("document_ids") or []}
    docs = _deliverable_docs(db, user, doc_ids)
    from .timesheets import phase_hours

    hours = phase_hours(db, p.id)
    out = []
    for r in rows:
        d = _phase_out(db, r, names, docs)
        h = hours.get(r.code)
        d["spent_hours"] = round(h["spent"], 2) if h else 0
        d["overrun"] = bool(d["planned_hours_total"] and d["spent_hours"] > d["planned_hours_total"])
        out.append(d)
    return {"project_id": p.id, "current_phase": p.current_phase, "phases": out}


PHASE_FIELDS = {"label", "enabled", "folder", "responsible_id", "members", "start_date", "end_date", "milestones", "deliverables",
                "services", "planned_hours", "budget_ht", "progress", "status", "notes"}


def _clean_phase(db: Session, user: User, p: Project, data: dict) -> dict:
    from ..validation import columns, dict_list

    out = columns(MissionPhase, {k: v for k, v in data.items() if k in PHASE_FIELDS}, {"label": "Libellé de la phase"})
    for k in ("members", "milestones", "deliverables"):
        if k in out:
            out[k] = dict_list(out[k], k)
    for k in ("start_date", "end_date"):
        if k in out:
            out[k] = _date(out[k])
    if out.get("start_date") and out.get("end_date") and out["end_date"] < out["start_date"]:
        raise HTTPException(422, "La date de fin précède la date de début.")
    if "planned_hours" in out:
        out["planned_hours"] = _num(out["planned_hours"], "Temps prévisionnel", 0, 100000)
    if "budget_ht" in out:
        out["budget_ht"] = _num(out["budget_ht"], "Budget prévisionnel", 0)
    if "progress" in out:
        out["progress"] = int(_num(out["progress"], "Avancement", 0, 100) or 0)
    if "status" in out and out["status"] not in ("a_venir", "en_cours", "terminee"):
        raise HTTPException(422, "Statut inconnu (la validation se fait par le bouton « Valider la phase »).")
    if "label" in out and not str(out["label"] or "").strip():
        raise HTTPException(422, "Le libellé de la phase est obligatoire.")
    valid_users = {u.id for u in db.query(User).filter(User.agency_id == user.agency_id, User.active.is_(True), User.deleted.is_(False))}
    if out.get("responsible_id") and out["responsible_id"] not in valid_users:
        raise HTTPException(422, "Responsable introuvable.")
    if "members" in out:
        seen, members = set(), []
        for m in out["members"] or []:
            uid = (m or {}).get("user_id")
            if not uid or uid in seen:
                continue
            if uid not in valid_users:
                raise HTTPException(422, "Collaborateur introuvable.")
            seen.add(uid)
            members.append({"user_id": uid, "planned_hours": _num(m.get("planned_hours"), "Heures prévues", 0, 100000)})
        out["members"] = members
    if "milestones" in out:
        out["milestones"] = [{"label": str(x.get("label") or "")[:200], "date": _date(x.get("date")).isoformat() if _date(x.get("date")) else None,
                              "done": bool(x.get("done"))} for x in out["milestones"] or [] if (x or {}).get("label")]
    if "deliverables" in out:
        dl = []
        for x in out["deliverables"] or []:
            if not (x or {}).get("label"):
                continue
            ids = [i for i in x.get("document_ids") or [] if i]
            for i in ids:
                d = db.get(Document, i)
                if not d or d.agency_id != user.agency_id or d.project_id != p.id:
                    raise HTTPException(422, "Un livrable ne peut citer que des documents de la même opération.")
            dl.append({"label": str(x["label"])[:200], "due_date": _date(x.get("due_date")).isoformat() if _date(x.get("due_date")) else None,
                       "document_ids": ids, "done": bool(x.get("done"))})
        out["deliverables"] = dl
    return out


def _ensure_team(db: Session, p: Project, user_ids: set, actor: User, request: Request | None) -> list[str]:
    """L'équipe du projet reste la source unique des affectations (et des droits) : un collaborateur affecté à une phase
    y est ajouté s'il n'y figure pas."""
    team = list(p.team or [])
    have = {m.get("user_id") for m in team}
    added = [u for u in user_ids if u and u not in have]
    if added:
        update_obj(db, p, {"team": team + [{"user_id": u, "role": "Collaborateur"} for u in added]}, actor, None, request)
    return added


def _after_phase_change(db: Session, p: Project, user: User, request: Request | None, phase: MissionPhase, before_members: set) -> None:
    rows = db.query(MissionPhase).filter(MissionPhase.project_id == p.id, MissionPhase.deleted.is_(False)).all()
    ms.sync_legacy(p, rows)
    p.version += 1
    now_members = {m.get("user_id") for m in phase.members or []} | ({phase.responsible_id} if phase.responsible_id else set())
    _ensure_team(db, p, now_members, user, request)
    new = now_members - before_members - {user.id}
    if new:
        notify(db, user.agency_id, new, kind="phase_affectation", title=f"{p.code} : vous êtes affecté(e) à la phase {phase.code} – {phase.label}",
               link=f"/projets/{p.id}?onglet=mission", project_id=p.id, actor_id=user.id, module="projets", level="action")


@router.put("/mission-phases/{phid}")
def update_phase(phid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    r = get_owned(db, MissionPhase, phid, user)
    p = get_owned(db, Project, r.project_id, user)
    if r.status == "validee" and any(k in payload for k in ("deliverables", "budget_ht", "status", "progress")) and not _can_decide(user):
        raise HTTPException(409, "Phase validée : seule une personne habilitée peut la modifier.")
    data = _clean_phase(db, user, p, payload)
    before = {m.get("user_id") for m in r.members or []} | ({r.responsible_id} if r.responsible_id else set())
    update_obj(db, r, data, user, payload.get("version"), request)
    _after_phase_change(db, p, user, request, r, before)
    db.commit()
    return _phase_out(db, r, _names(db, user.agency_id), user=user)


@router.post("/projects/{pid}/phases", status_code=201)
def add_phase(pid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Ajoute une phase du catalogue ou une phase propre à l'opération (code et libellé)."""
    p = get_owned(db, Project, pid, user)
    check_project_access(db, user, p.id, write=True)
    rows = ms.ensure_phases(db, p, user)
    code = str(payload.get("code") or "").strip().upper()[:20]
    if not code:
        raise HTTPException(422, "Code de phase obligatoire.")
    cat = {c["code"]: c for c in ms.catalog(db, user.agency_id)}
    label = str(payload.get("label") or cat.get(code, {}).get("label") or "").strip()
    if not label:
        raise HTTPException(422, "Libellé obligatoire pour une phase hors catalogue.")
    existing = db.get(MissionPhase, ms.phase_id(p.id, code))
    if existing and not existing.deleted:
        raise HTTPException(409, f"La phase {code} existe déjà dans cette opération (activez-la si elle est désactivée).")
    order = max([x.sort_order for x in rows] or [0]) + 10
    if existing:  # phase retirée puis rajoutée : même identifiant, historique conservé
        existing.deleted = False
        update_obj(db, existing, {"enabled": True, "label": label}, user, None, request)
        r = existing
    else:
        r = create_obj(db, MissionPhase, {"id": ms.phase_id(p.id, code), "project_id": p.id, "code": code, "label": label[:200],
                                          "sort_order": order, "enabled": True, "folder": cat.get(code, {}).get("folder")}, user, request)
    _after_phase_change(db, p, user, request, r, set())
    db.commit()
    return _phase_out(db, r, _names(db, user.agency_id), user=user)


@router.post("/projects/{pid}/phases/reorder")
def reorder_phases(pid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, pid, user)
    # audit de mission (passe 2) : l'ordre est écrit directement (sans update_obj) → droit d'écriture vérifié ici
    check_project_access(db, user, p.id, write=True)
    raw = payload.get("ids") or []
    if not isinstance(raw, list):
        raise HTTPException(422, "L'ordre doit être une liste d'identifiants de phases.")
    rows = {r.id: r for r in ms.ensure_phases(db, p, user)}
    ids = [i for i in raw if isinstance(i, str) and i in rows]
    if len(ids) != len(rows):
        raise HTTPException(422, "L'ordre doit citer toutes les phases de l'opération.")
    for i, x in enumerate(ids):
        if rows[x].sort_order != (i + 1) * 10:
            rows[x].sort_order = (i + 1) * 10
            rows[x].version += 1
            rows[x].updated_by = user.id
            record_change(db, rows[x], "update", user, {"sort_order": (i + 1) * 10})
    ms.sync_legacy(p, list(rows.values()))
    p.version += 1
    audit(db, user, "update", "mission_phases", None, f"{p.code} : ordre des phases {' → '.join(rows[i].code for i in ids)}", request,
          project_id=p.id, module="projets")
    db.commit()
    return {"ok": True}


@router.post("/mission-phases/{phid}/validate")
def validate_phase(phid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Validation d'une phase : décision d'une personne habilitée, tracée (qui, quand, commentaire). Réversible par
    une personne habilitée (« rouvrir »), l'historique étant conservé."""
    r = get_owned(db, MissionPhase, phid, user)
    p = get_owned(db, Project, r.project_id, user)
    if not _can_decide(user):
        raise HTTPException(403, "La validation d'une phase est réservée aux personnes habilitées (gestion complète du module Projets).")
    from ..validation import text

    reopen = bool(payload.get("reopen"))
    comment = text(payload.get("comment"), "Commentaire", 2000) or ""  # audit de mission (passe 2) : 422, jamais 500
    if reopen:
        if r.status != "validee":
            raise HTTPException(409, "Cette phase n'est pas validée.")
        if not comment:
            raise HTTPException(422, "Indiquez le motif de la réouverture.")
        update_obj(db, r, {"status": "en_cours", "validated_by": None, "validated_at": None}, user, payload.get("version"), request)
    else:
        if r.status == "validee":
            raise HTTPException(409, "Phase déjà validée.")
        open_deliv = [d.get("label") for d in r.deliverables or [] if not d.get("done")]
        if open_deliv and not payload.get("force"):
            raise HTTPException(409, {"message": f"Livrables non remis : {', '.join(open_deliv)}. Confirmez pour valider malgré tout.",
                                      "open_deliverables": open_deliv})
        update_obj(db, r, {"status": "validee", "progress": 100, "validated_by": user.id, "validated_at": utcnow()}, user,
                   payload.get("version"), request)
    audit(db, user, "phase_reouverte" if reopen else "phase_validee", "mission_phases", r.id,
          f"{p.code} – phase {r.code} {'rouverte' if reopen else 'validée'}" + (f" : {comment}" if comment else ""), request,
          project_id=p.id, module="projets")
    _after_phase_change(db, p, user, request, r, {m.get("user_id") for m in r.members or []} | {r.responsible_id})
    db.commit()
    return _phase_out(db, r, _names(db, user.agency_id), user=user)


# ======================================================================================== INTERVENANTS
def _party_out(x: ProjectParty) -> dict:
    return to_dict(x) | {"role_label": ms.PARTY_ROLES.get(x.role, x.role)}


@router.get("/projects/{pid}/parties")
def list_parties(pid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, pid, user)
    rows = scoped_query(db, ProjectParty, user).filter(ProjectParty.project_id == p.id).order_by(ProjectParty.created_at).all()
    out = [_party_out(x) for x in rows]
    if p.client_id and not any(x.org_kind == "client" and x.org_id == p.client_id for x in rows):
        c = db.get(Client, p.client_id)
        if c:  # maître d'ouvrage de la fiche projet, affiché sans être recopié
            out.insert(0, {"id": None, "virtual": True, "project_id": p.id, "org_kind": "client", "org_id": c.id, "name": c.name, "role": "moa",
                           "role_label": ms.PARTY_ROLES["moa"], "is_mandataire": False, "contact_email": c.email, "contact_phone": c.phone})
    total = sum(float(x.share_percent or 0) for x in rows)
    warnings = [f"La somme des parts d'honoraires atteint {total:g} % (au-delà de 100 %)."] if total > 100.0001 else []
    return {"parties": out, "share_total": round(total, 2), "warnings": warnings}


PARTY_FIELDS = {"org_kind", "org_id", "name", "role", "is_mandataire", "mission", "share_percent", "contact_name", "contact_email",
                "contact_phone", "start_date", "end_date", "notes"}


def _clean_party(db: Session, user: User, data: dict, current: ProjectParty | None = None) -> dict:
    from ..validation import columns

    out = columns(ProjectParty, {k: v for k, v in data.items() if k in PARTY_FIELDS}, {"name": "Nom"})
    kind = out.get("org_kind", current.org_kind if current else "company")
    if kind not in ("client", "company", "libre"):
        raise HTTPException(422, "Type d'organisation inconnu.")
    role = out.get("role", current.role if current else None)
    if role not in ms.PARTY_ROLES:
        raise HTTPException(422, "Rôle d'intervenant inconnu.")
    org_id = out.get("org_id", current.org_id if current else None)
    if kind in ("client", "company"):
        model = Client if kind == "client" else Company
        org = db.get(model, org_id) if org_id else None
        if not org or org.agency_id != user.agency_id or org.deleted:
            raise HTTPException(422, "Choisissez l'organisation dans l'annuaire (ou « hors annuaire »).")
        if not out.get("name") and not (current and current.name):
            out["name"] = org.name
        if "org_id" in out or "org_kind" in out:
            out["name"] = out.get("name") or org.name
    else:
        out["org_id"] = None
        if not (out.get("name") or (current and current.name)):
            raise HTTPException(422, "Nom de l'intervenant obligatoire.")
    if "share_percent" in out:
        out["share_percent"] = _num(out["share_percent"], "Part des honoraires", 0, 100)
    for k in ("start_date", "end_date"):
        if k in out:
            out[k] = _date(out[k])
    return out


def _single_mandataire(db: Session, x: ProjectParty, user: User, request: Request | None):
    if not x.is_mandataire:
        return
    for o in db.query(ProjectParty).filter(ProjectParty.project_id == x.project_id, ProjectParty.id != x.id,
                                           ProjectParty.is_mandataire.is_(True), ProjectParty.deleted.is_(False)):
        update_obj(db, o, {"is_mandataire": False}, user, None, request)


@router.post("/projects/{pid}/parties", status_code=201)
def add_party(pid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, pid, user)
    data = _clean_party(db, user, payload) | {"project_id": p.id}
    x = create_obj(db, ProjectParty, data, user, request)
    _single_mandataire(db, x, user, request)
    db.commit()
    return _party_out(x)


@router.put("/project-parties/{xid}")
def update_party(xid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    x = get_owned(db, ProjectParty, xid, user)
    update_obj(db, x, _clean_party(db, user, payload, x), user, payload.get("version"), request)
    _single_mandataire(db, x, user, request)
    db.commit()
    return _party_out(x)


@router.delete("/project-parties/{xid}")
def delete_party(xid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    x = get_owned(db, ProjectParty, xid, user)
    delete_obj(db, x, user, request)
    db.commit()
    return {"ok": True}
