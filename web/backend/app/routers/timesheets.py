"""Temps passés, validation, prévu / réel par phase, charge de travail, absences.

- Chacun saisit ses propres temps (manuellement, sur une feuille hebdomadaire ou depuis une tâche) ;
- la validation est faite par le responsable de la phase ou une personne habilitée (gestion complète du module Temps),
  jamais par l'auteur des temps ;
- les temps alimentent directement le réel des phases, la charge et le tableau économique (aucune recopie).
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..crud import audit, create_obj, delete_obj, get_owned, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import Absence, Action, MissionPhase, Project, Task, TimeEntry, User
from ..security import accessible_project_ids, check_project_access, module_level, require
from ..services.collab import notify

router = APIRouter(prefix="/api", tags=["temps"])
CATEGORIES = {"production": "Production (opération)", "interne": "Interne / agence", "commercial": "Commercial", "formation": "Formation", "autre": "Autre"}
ABSENCE_KINDS = {"conges": "Congés", "maladie": "Maladie", "formation": "Formation", "recuperation": "Récupération", "autre": "Autre"}


def _full(user: User) -> bool:
    return user.role == "admin" or module_level(user, "temps") == "full"


def _date(v, label="Date") -> date:
    try:
        return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        raise HTTPException(422, f"{label} invalide.")


def _finite(txt: str) -> float:
    """Nombre fini lu dans une saisie (« 3,5 ») ; « abc », « nan », « inf » → ValueError (audit de mission B08 : erreur serveur)."""
    x = float(txt)
    if not math.isfinite(x):
        raise ValueError(txt)
    return x


def _minutes(payload: dict) -> int:
    try:
        if payload.get("minutes") not in (None, ""):
            m = int(_finite(str(payload["minutes"]).replace(",", ".")))
        else:
            txt = str(payload.get("hours") if payload.get("hours") is not None else "").strip().replace(",", ".")
            if ":" in txt:  # 3:30
                h, mm = txt.split(":", 1)
                m = int(h or 0) * 60 + int(mm or 0)
            else:
                m = round(_finite(txt) * 60)
    except ValueError:
        raise HTTPException(422, "Durée invalide (ex. 3,5 ou 3:30).") from None
    if not 0 < m <= 24 * 60:
        raise HTTPException(422, "Durée comprise entre quelques minutes et 24 heures.")
    return m


def _entry_out(e: TimeEntry, names: dict, projects: dict) -> dict:
    return to_dict(e) | {"hours": round(e.minutes / 60, 2), "user": names.get(e.user_id), "project": projects.get(e.project_id),
                         "validated_by_name": names.get(e.validated_by)}


def _ctx(db: Session, user: User):
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    projects = {p.id: f"{p.code} – {p.name}" for p in db.query(Project).filter(Project.agency_id == user.agency_id)}
    return names, projects


def _check_refs(db: Session, user: User, data: dict) -> dict:
    """Opération accessible, phase de cette opération, tâche de cette opération ; la tâche fournit opération et phase."""
    if data.get("action_id"):
        a = db.get(Action, data["action_id"])
        if not a or a.agency_id != user.agency_id or a.deleted:
            raise HTTPException(422, "Tâche introuvable.")
        data["project_id"] = data.get("project_id") or a.project_id
        data["phase_code"] = data.get("phase_code") or a.phase_code
        if a.project_id and data["project_id"] != a.project_id:
            raise HTTPException(422, "La tâche appartient à une autre opération.")
    if data.get("task_id"):
        t = db.get(Task, data["task_id"])
        if not t or t.agency_id != user.agency_id or t.deleted:
            raise HTTPException(422, "Tâche de planning introuvable.")
        data["project_id"] = data.get("project_id") or t.project_id
        data["phase_code"] = data.get("phase_code") or t.phase_code
    if data.get("project_id"):
        check_project_access(db, user, data["project_id"])
        if data.get("phase_code"):
            ok = db.query(MissionPhase.id).filter(MissionPhase.project_id == data["project_id"], MissionPhase.code == data["phase_code"],
                                                  MissionPhase.deleted.is_(False)).first()
            if not ok:
                raise HTTPException(422, f"Phase {data['phase_code']} absente de la mission de cette opération.")
        data.setdefault("category", "production")
    else:
        data["phase_code"] = None
        if data.get("category", "production") == "production":
            data["category"] = "interne"
    if data.get("category") and data["category"] not in CATEGORIES:
        raise HTTPException(422, "Catégorie de temps inconnue.")
    return data


def _day_total(db: Session, user_id: str, day: date, exclude: str | None = None) -> int:
    q = db.query(TimeEntry).filter(TimeEntry.user_id == user_id, TimeEntry.work_date == day, TimeEntry.deleted.is_(False))
    return sum(e.minutes for e in q if e.id != exclude)


@router.get("/time/meta")
def time_meta(user: User = Depends(require("read"))):
    return {"categories": CATEGORIES, "absence_kinds": ABSENCE_KINDS,
            "statuses": {"saisi": "Saisi", "soumis": "Soumis", "valide": "Validé", "refuse": "Refusé"}}


@router.get("/time-entries")
def list_entries(user_id: str | None = None, project_id: str | None = None, date_from: str | None = None, date_to: str | None = None,
                 status: str | None = None, to_validate: bool = False, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Ses propres temps ; ceux des autres pour une personne habilitée ou, à valider, pour le responsable de la phase."""
    q = db.query(TimeEntry).filter(TimeEntry.agency_id == user.agency_id, TimeEntry.deleted.is_(False))
    if to_validate:
        q = q.filter(TimeEntry.status == "soumis", TimeEntry.user_id != user.id)
        if not _full(user):
            mine = {(r.project_id, r.code) for r in db.query(MissionPhase).filter(MissionPhase.agency_id == user.agency_id,
                                                                                    MissionPhase.responsible_id == user.id, MissionPhase.deleted.is_(False))}
            rows = [e for e in q if (e.project_id, e.phase_code) in mine]
            names, projects = _ctx(db, user)
            return [_entry_out(e, names, projects) for e in sorted(rows, key=lambda e: (e.work_date, e.user_id))]
    elif user_id and user_id != user.id:
        if not _full(user):
            raise HTTPException(403, "Consultation des temps d'un autre collaborateur réservée aux personnes habilitées.")
        q = q.filter(TimeEntry.user_id == user_id)
    elif not (_full(user) and not user_id and project_id):
        q = q.filter(TimeEntry.user_id == user.id)
    if project_id:
        check_project_access(db, user, project_id)
        q = q.filter(TimeEntry.project_id == project_id)
    if date_from:
        q = q.filter(TimeEntry.work_date >= _date(date_from))
    if date_to:
        q = q.filter(TimeEntry.work_date <= _date(date_to))
    if status:
        q = q.filter(TimeEntry.status == status)
    names, projects = _ctx(db, user)
    return [_entry_out(e, names, projects) for e in q.order_by(TimeEntry.work_date.desc(), TimeEntry.created_at.desc()).limit(2000)]


@router.post("/time-entries", status_code=201)
def add_entry(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    owner = payload.get("user_id") or user.id
    if owner != user.id and not _full(user):
        raise HTTPException(403, "Vous saisissez vos propres temps.")
    data = _check_refs(db, user, {k: payload.get(k) for k in ("project_id", "phase_code", "action_id", "task_id", "category") if payload.get(k)})
    day = _date(payload.get("work_date") or date.today().isoformat())
    if day > date.today() + timedelta(days=7):
        raise HTTPException(422, "Date trop lointaine dans le futur.")
    m = _minutes(payload)
    if _day_total(db, owner, day) + m > 24 * 60:
        raise HTTPException(422, "Plus de 24 heures saisies sur cette journée.")
    e = create_obj(db, TimeEntry, data | {"user_id": owner, "work_date": day, "minutes": m, "comment": (payload.get("comment") or None), "status": "saisi"},
                   user, request)
    db.commit()
    names, projects = _ctx(db, user)
    return _entry_out(e, names, projects)


# ======================================================================================== FEUILLE HEBDOMADAIRE
def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@router.get("/time-entries/week")
def week(start: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    d0 = _monday(_date(start) if start else date.today())
    days = [d0 + timedelta(days=i) for i in range(7)]
    rows: dict = {}
    for e in db.query(TimeEntry).filter(TimeEntry.user_id == user.id, TimeEntry.deleted.is_(False), TimeEntry.work_date >= days[0],
                                        TimeEntry.work_date <= days[-1]):
        key = (e.project_id or "", e.phase_code or "", e.category, e.action_id or "")
        r = rows.setdefault(key, {"project_id": e.project_id, "phase_code": e.phase_code, "category": e.category, "action_id": e.action_id,
                                  "days": [0] * 7, "statuses": [None] * 7})
        i = (e.work_date - d0).days
        r["days"][i] += e.minutes
        r["statuses"][i] = e.status if r["statuses"][i] in (None, e.status) else "mixte"
    names, projects = _ctx(db, user)
    absences = [to_dict(a) for a in db.query(Absence).filter(Absence.user_id == user.id, Absence.deleted.is_(False), Absence.status == "validee",
                                                             Absence.end_date >= days[0], Absence.start_date <= days[-1])]
    for r in rows.values():
        r["project"] = projects.get(r["project_id"])
    totals = [sum(r["days"][i] for r in rows.values()) for i in range(7)]
    return {"start": d0.isoformat(), "days": [d.isoformat() for d in days], "rows": list(rows.values()), "totals": totals,
            "capacity_hours": user.weekly_hours or 35, "absences": absences}


@router.put("/time-entries/week")
def save_week(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Enregistre la feuille : une ligne (opération, phase, catégorie, tâche) × 7 jours. Les temps soumis ou validés
    ne sont pas modifiés (signalés)."""
    d0 = _monday(_date(payload.get("start")))
    locked, changed = [], 0
    for row in payload.get("rows") or []:
        base = _check_refs(db, user, {k: row.get(k) for k in ("project_id", "phase_code", "category", "action_id") if row.get(k)})
        for i, raw in enumerate((row.get("days") or [])[:7]):
            day = d0 + timedelta(days=i)
            try:
                m = int(round(_finite(str(raw or 0).replace(",", ".")) * (60 if row.get("unit") == "hours" else 1)))
            except ValueError:
                raise HTTPException(422, f"Durée invalide le {day:%d/%m} (ex. 3,5).") from None
            if m < 0 or m > 24 * 60:
                raise HTTPException(422, f"Durée invalide le {day:%d/%m}.")
            existing = [e for e in db.query(TimeEntry).filter(TimeEntry.user_id == user.id, TimeEntry.work_date == day, TimeEntry.deleted.is_(False),
                                                               TimeEntry.project_id == base.get("project_id"), TimeEntry.phase_code == base.get("phase_code"),
                                                               TimeEntry.category == base.get("category", "interne"), TimeEntry.action_id == base.get("action_id"))]
            current = sum(e.minutes for e in existing)
            if current == m:
                continue
            if any(e.status in ("soumis", "valide") for e in existing):
                locked.append(f"{day:%d/%m}")
                continue
            if _day_total(db, user.id, day) - current + m > 24 * 60:
                raise HTTPException(422, f"Plus de 24 heures saisies le {day:%d/%m}.")
            for e in existing[1:]:
                delete_obj(db, e, user, request)
            if existing and m:
                update_obj(db, existing[0], {"minutes": m, "status": "saisi"}, user, None, request)
            elif existing:
                delete_obj(db, existing[0], user, request)
            elif m:
                create_obj(db, TimeEntry, base | {"user_id": user.id, "work_date": day, "minutes": m, "status": "saisi"}, user, request)
            changed += 1
    db.commit()
    return {"changed": changed, "locked": locked}


@router.put("/time-entries/{eid}")
def update_entry(eid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    e = get_owned(db, TimeEntry, eid, user)
    if e.user_id != user.id and not _full(user):
        raise HTTPException(403, "Vous modifiez vos propres temps.")
    if e.status in ("soumis", "valide"):
        raise HTTPException(409, "Temps soumis ou validé : il n'est plus modifiable (demandez un refus pour le corriger).")
    data = {}
    if any(k in payload for k in ("project_id", "phase_code", "action_id", "task_id", "category")):
        data = _check_refs(db, user, {k: payload.get(k, getattr(e, k)) for k in ("project_id", "phase_code", "action_id", "task_id", "category")})
    if "work_date" in payload:
        data["work_date"] = _date(payload["work_date"])
    if "minutes" in payload or "hours" in payload:
        data["minutes"] = _minutes(payload)
        if _day_total(db, e.user_id, data.get("work_date", e.work_date), exclude=e.id) + data["minutes"] > 24 * 60:
            raise HTTPException(422, "Plus de 24 heures saisies sur cette journée.")
    if "comment" in payload:
        data["comment"] = payload["comment"] or None
    data["status"] = "saisi"
    update_obj(db, e, data, user, payload.get("version"), request)
    db.commit()
    names, projects = _ctx(db, user)
    return _entry_out(e, names, projects)


@router.delete("/time-entries/{eid}")
def delete_entry(eid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    e = get_owned(db, TimeEntry, eid, user)
    if e.user_id != user.id and not _full(user):
        raise HTTPException(403, "Vous supprimez vos propres temps.")
    if e.status in ("soumis", "valide"):
        raise HTTPException(409, "Temps soumis ou validé : non supprimable.")
    delete_obj(db, e, user, request)
    db.commit()
    return {"ok": True}


@router.post("/time-entries/submit")
def submit_entries(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    d1, d2 = _date(payload.get("date_from")), _date(payload.get("date_to"))
    rows = db.query(TimeEntry).filter(TimeEntry.user_id == user.id, TimeEntry.deleted.is_(False), TimeEntry.status.in_(["saisi", "refuse"]),
                                      TimeEntry.work_date >= d1, TimeEntry.work_date <= d2).all()
    validators = set()
    for e in rows:
        update_obj(db, e, {"status": "soumis"}, user, None, request)
        if e.project_id and e.phase_code:
            ph = db.query(MissionPhase).filter(MissionPhase.project_id == e.project_id, MissionPhase.code == e.phase_code).first()
            if ph and ph.responsible_id and ph.responsible_id != user.id:
                validators.add(ph.responsible_id)
    if rows:
        notify(db, user.agency_id, validators, kind="temps_a_valider", title=f"Temps de {user.full_name} à valider ({d1:%d/%m} – {d2:%d/%m})",
               link="/temps?vue=valider", actor_id=user.id, module="temps", level="action")
    db.commit()
    return {"submitted": len(rows)}


@router.post("/time-entries/validate")
def validate_entries(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Validation ou refus (motivé) de temps soumis : responsable de la phase ou personne habilitée, jamais l'auteur."""
    decision = payload.get("decision")
    reason = (payload.get("reason") or "").strip()
    if decision not in ("valide", "refuse"):
        raise HTTPException(422, "Décision inconnue.")
    if decision == "refuse" and not reason:
        raise HTTPException(422, "Indiquez le motif du refus.")
    done, refused_for = 0, set()
    for eid in payload.get("ids") or []:
        e = get_owned(db, TimeEntry, eid, user)
        if e.status != "soumis":
            continue
        if e.user_id == user.id:
            raise HTTPException(403, "Personne ne valide ses propres temps.")
        ph = db.query(MissionPhase).filter(MissionPhase.project_id == e.project_id, MissionPhase.code == e.phase_code).first() if e.phase_code else None
        if not (_full(user) or (ph and ph.responsible_id == user.id)):
            raise HTTPException(403, "Validation réservée au responsable de la phase ou à une personne habilitée.")
        update_obj(db, e, {"status": decision, "validated_by": user.id, "validated_at": utcnow(),
                           "refusal_reason": reason if decision == "refuse" else None}, user, None, request)
        done += 1
        if decision == "refuse":
            refused_for.add(e.user_id)
    if refused_for:
        notify(db, user.agency_id, refused_for, kind="temps_refuse", title=f"Temps refusés par {user.full_name} : {reason}", link="/temps",
               actor_id=user.id, module="temps", level="action")
    db.commit()
    return {"done": done}


# ======================================================================================== PRÉVU / RÉEL, CHARGE
def phase_hours(db: Session, project_id: str) -> dict:
    """Heures saisies par phase (toutes) et validées."""
    out: dict = defaultdict(lambda: {"spent": 0.0, "validated": 0.0, "by_user": defaultdict(float)})
    for e in db.query(TimeEntry).filter(TimeEntry.project_id == project_id, TimeEntry.deleted.is_(False), TimeEntry.status != "refuse"):
        r = out[e.phase_code or ""]
        r["spent"] += e.minutes / 60
        r["by_user"][e.user_id] += e.minutes / 60
        if e.status == "valide":
            r["validated"] += e.minutes / 60
    return out


@router.get("/projects/{pid}/production")
def production(pid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, pid, user)
    from ..services import mission as ms

    phases = ms.ensure_phases(db, p, user)
    hours = phase_hours(db, p.id)
    names, _ = _ctx(db, user)
    rows = []
    for ph in phases:
        if not ph.enabled:
            continue
        planned = ph.planned_hours if ph.planned_hours is not None else (sum(float(m.get("planned_hours") or 0) for m in ph.members or []) or None)
        h = hours.get(ph.code, {"spent": 0, "validated": 0, "by_user": {}})
        members = {m.get("user_id"): float(m.get("planned_hours") or 0) for m in ph.members or []}
        who = sorted(set(members) | set(h["by_user"]))
        rows.append({"code": ph.code, "label": ph.label, "status": ph.status, "planned_hours": planned, "spent_hours": round(h["spent"], 2),
                     "validated_hours": round(h["validated"], 2), "remaining_hours": round(planned - h["spent"], 2) if planned else None,
                     "consumed_pct": round(h["spent"] / planned * 100, 1) if planned else None, "progress": ph.progress,
                     "overrun": bool(planned and h["spent"] > planned),
                     "members": [{"user_id": u, "name": names.get(u, "—"), "planned_hours": members.get(u), "spent_hours": round(h["by_user"].get(u, 0), 2)} for u in who]})
    other = hours.get("", {"spent": 0})
    db.commit()
    return {"phases": rows, "unassigned_hours": round(other["spent"], 2),
            "total_planned": round(sum(r["planned_hours"] or 0 for r in rows), 2), "total_spent": round(sum(r["spent_hours"] for r in rows) + other["spent"], 2)}


def _workdays(d1: date, d2: date) -> int:
    return sum(1 for i in range((d2 - d1).days + 1) if (d1 + timedelta(days=i)).weekday() < 5)


@router.get("/workload")
def workload(date_from: str | None = None, date_to: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Charge par collaborateur sur la période : capacité (horaire hebdomadaire, absences validées déduites), heures
    prévues sur les phases (réparties au prorata des jours ouvrés de la phase dans la période), heures saisies."""
    d1 = _date(date_from) if date_from else _monday(date.today())
    d2 = _date(date_to) if date_to else d1 + timedelta(days=27)
    if d2 < d1 or (d2 - d1).days > 366:
        raise HTTPException(422, "Période invalide (un an au plus).")
    users = db.query(User).filter(User.agency_id == user.agency_id, User.deleted.is_(False), User.active.is_(True)).all()
    if not _full(user):
        users = [u for u in users if u.id == user.id]
    allowed = accessible_project_ids(db, user)
    phases = db.query(MissionPhase).filter(MissionPhase.agency_id == user.agency_id, MissionPhase.deleted.is_(False), MissionPhase.enabled.is_(True),
                                           MissionPhase.status.in_(["a_venir", "en_cours"])).all()
    projects = {p.id: p for p in db.query(Project).filter(Project.agency_id == user.agency_id, Project.deleted.is_(False))}
    out = []
    period_days = _workdays(d1, d2)
    for u in users:
        weekly = u.weekly_hours or 35
        absent = 0.0
        for a in db.query(Absence).filter(Absence.user_id == u.id, Absence.deleted.is_(False), Absence.status == "validee",
                                          Absence.end_date >= d1, Absence.start_date <= d2):
            absent += _workdays(max(a.start_date, d1), min(a.end_date, d2)) * (0.5 if a.half_day else 1)
        capacity = (period_days - absent) * weekly / 5
        planned, by_project = 0.0, defaultdict(float)
        for ph in phases:
            if ph.project_id not in projects or (allowed is not None and ph.project_id not in allowed and not _full(user)):
                continue
            mine = next((float(m.get("planned_hours") or 0) for m in ph.members or [] if m.get("user_id") == u.id), 0.0)
            if not mine or not ph.start_date or not ph.end_date:
                continue
            span = _workdays(ph.start_date, ph.end_date) or 1
            overlap = _workdays(max(ph.start_date, d1), min(ph.end_date, d2)) if ph.end_date >= d1 and ph.start_date <= d2 else 0
            share = mine * overlap / span
            planned += share
            by_project[projects[ph.project_id].code] += share
        spent = sum(e.minutes for e in db.query(TimeEntry).filter(TimeEntry.user_id == u.id, TimeEntry.deleted.is_(False), TimeEntry.status != "refuse",
                                                                    TimeEntry.work_date >= d1, TimeEntry.work_date <= d2)) / 60
        out.append({"user_id": u.id, "name": u.full_name, "capacity_hours": round(capacity, 1), "absence_days": absent, "planned_hours": round(planned, 1),
                    "spent_hours": round(spent, 1), "load_pct": round(planned / capacity * 100) if capacity else None,
                    "overload": bool(capacity and planned > capacity * 1.0001), "by_project": {k: round(v, 1) for k, v in by_project.items()}})
    return {"date_from": d1.isoformat(), "date_to": d2.isoformat(), "workdays": period_days, "users": out}


# ======================================================================================== ABSENCES
@router.get("/absences")
def list_absences(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    names, _ = _ctx(db, user)
    q = db.query(Absence).filter(Absence.agency_id == user.agency_id, Absence.deleted.is_(False))
    if not (user.role in ("admin", "manager")):
        q = q.filter(Absence.user_id == user.id)
    return [to_dict(a) | {"user": names.get(a.user_id), "kind_label": ABSENCE_KINDS.get(a.kind, a.kind)} for a in q.order_by(Absence.start_date.desc())]


@router.post("/absences", status_code=201)
def add_absence(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    owner = payload.get("user_id") or user.id
    if owner != user.id and user.role not in ("admin", "manager"):
        raise HTTPException(403, "Vous déclarez vos propres absences.")
    d1, d2 = _date(payload.get("start_date"), "Début"), _date(payload.get("end_date"), "Fin")
    if d2 < d1:
        raise HTTPException(422, "La fin précède le début.")
    if payload.get("kind", "conges") not in ABSENCE_KINDS:
        raise HTTPException(422, "Nature d'absence inconnue.")
    a = create_obj(db, Absence, {"user_id": owner, "kind": payload.get("kind", "conges"), "start_date": d1, "end_date": d2,
                                 "half_day": bool(payload.get("half_day")), "notes": payload.get("notes"), "status": "demandee"}, user, request)
    managers = {u.id for u in db.query(User).filter(User.agency_id == user.agency_id, User.role.in_(["admin", "manager"]), User.active.is_(True))}
    notify(db, user.agency_id, managers - {user.id}, kind="absence_demandee", title=f"Absence demandée : {user.full_name} du {d1:%d/%m} au {d2:%d/%m}",
           link="/temps?vue=absences", actor_id=user.id, module="equipe", level="action")
    db.commit()
    return to_dict(a)


@router.post("/absences/{aid}/{decision}")
def decide_absence(aid: str, decision: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    a = get_owned(db, Absence, aid, user)
    if decision == "annuler":
        if a.user_id != user.id and user.role not in ("admin", "manager"):
            raise HTTPException(403, "Action non autorisée.")
        update_obj(db, a, {"status": "annulee"}, user, None, request)
    elif decision in ("valider", "refuser"):
        if user.role not in ("admin", "manager") or a.user_id == user.id:
            raise HTTPException(403, "Décision réservée à la direction (jamais sur sa propre demande).")
        update_obj(db, a, {"status": "validee" if decision == "valider" else "refusee", "validated_by": user.id}, user, None, request)
        notify(db, user.agency_id, {a.user_id}, kind="absence_decision", title=f"Absence du {a.start_date:%d/%m} : {'validée' if decision == 'valider' else 'refusée'}",
               link="/temps?vue=absences", actor_id=user.id, module="equipe")
    else:
        raise HTTPException(404, "Décision inconnue.")
    audit(db, user, "absence", "absences", a.id, f"Absence {a.start_date:%d/%m/%Y} – {a.end_date:%d/%m/%Y} : {a.status}", request, module="equipe")
    db.commit()
    return to_dict(a)
