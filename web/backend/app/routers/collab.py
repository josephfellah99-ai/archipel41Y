"""Espace collaboratif : équipe, notifications, commentaires et activité récente."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..crud import audit, check_project_access, to_dict, visible_audit_entries
from ..db import get_db, utcnow
from ..models import AuditLog, Comment, Document, Event, Notification, Project, Task, User
from ..security import ROLE_LABELS, accessible_project_ids, get_current_user, module_level, require
from ..services.collab import entity_label, mentions_in, notify_comment

router = APIRouter(prefix="/api", tags=["collaboration"])

from ..models import Action, MeetingPoint, Observation, Transmittal  # noqa: E402

# Échanges contextualisés : chaque commentaire reste rattaché à son élément (document, tâche, réserve, transmission…)
COMMENTABLE = {"projects": Project, "documents": Document, "tasks": Task, "events": Event, "actions": Action, "observations": Observation,
               "transmittals": Transmittal, "meeting_points": MeetingPoint}
# Les commentaires passent par /api/comments (module Équipe) : l'élément commenté garde le module de sa propre route
# (security.PATH_RULES), sinon un membre sans ce module lirait et écrirait ses commentaires (audit de mission, R08).
COMMENT_MODULE = {"documents": "documents", "transmittals": "documents", "tasks": "planning", "actions": "planning",
                  "events": "agenda", "projects": "projets", "observations": "projets", "meeting_points": "projets"}
COMMENT_MODULE_REFUS = {"documents": "Accès aux documents non autorisé.", "planning": "Accès au planning non autorisé.",
                        "agenda": "Accès à l'agenda non autorisé.", "projets": "Accès aux projets non autorisé."}


# ------------------------------------------------------------------ notifications
@router.get("/notifications")
def my_notifications(unread: bool = False, limit: int = Query(50, ge=1), level: str | None = None, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    from ..services.coordination import run_reminders

    run_reminders(db, user)  # rappels regroupés : au plus une notification par jour
    q = db.query(Notification).filter(Notification.user_id == user.id, Notification.agency_id == user.agency_id,
                                      Notification.deleted.is_(False))
    if unread:
        q = q.filter(Notification.read_at.is_(None))
    if level:
        q = q.filter(Notification.level.in_(level.split(",")))
    rows = q.order_by(Notification.created_at.desc()).limit(min(limit, 200)).all()
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    unread_n = db.query(func.count(Notification.id)).filter(Notification.user_id == user.id, Notification.read_at.is_(None),
                                                             Notification.deleted.is_(False)).scalar()
    return {"unread": unread_n, "items": [{**to_dict(n), "actor": names.get(n.actor_id)} for n in rows]}


# Préférences de notification de l'utilisateur (les notifications urgentes ne peuvent pas être coupées).
NOTIF_GROUPS = {
    "commentaires": ("Commentaires et mentions", ["commentaire", "mention"]),
    "taches": ("Tâches (attribution, validation, blocage)", ["tache_attribuee", "tache_associee", "tache_a_valider", "tache_terminee", "tache_refusee",
                                                          "tache_bloquee", "echeance_modifiee"]),
    "transmissions": ("Transmissions et réponses", ["transmission", "transmission_reponse"]),
    "documents": ("Documents (ajouts, nouvelles versions)", ["document_ajoute", "document_modifie", "nouvelle_version"]),
    "reserves": ("Observations et réserves", ["reserve_declaree", "reserve_verifiee", "observation", "attribution"]),
    "projets": ("Modifications de projet", ["projet_modifie"]),
    "rappels": ("Rappel quotidien regroupé", ["rappel"]),
}


@router.get("/notifications/preferences")
def notification_prefs(user: User = Depends(get_current_user)):
    prefs = (getattr(user, "preferences", None) or {}).get("notifications") or {}
    return {"only_actions": prefs.get("__info") is False,
            "groups": [{"id": k, "label": lbl, "enabled": all(prefs.get(x) is not False for x in kinds)} for k, (lbl, kinds) in NOTIF_GROUPS.items()],
            "note": "Les notifications urgentes (retards, échéances dépassées) sont toujours reçues."}


@router.put("/notifications/preferences")
def set_notification_prefs(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not isinstance(user, User):
        raise HTTPException(403, "Réservé aux comptes de l'agence.")
    prefs = dict((user.preferences or {}).get("notifications") or {})
    if "only_actions" in payload:
        if payload["only_actions"]:
            prefs["__info"] = False
        else:
            prefs.pop("__info", None)
    for gid, enabled in (payload.get("groups") or {}).items():
        for k in NOTIF_GROUPS.get(gid, ("", []))[1]:
            if enabled:
                prefs.pop(k, None)
            else:
                prefs[k] = False
    user.preferences = {**(user.preferences or {}), "notifications": prefs}
    db.commit()
    return notification_prefs(user)


@router.post("/notifications/read")
def mark_read(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None))
    from ..validation import str_list

    ids = str_list(payload.get("ids"), "Notifications")
    if ids:
        q = q.filter(Notification.id.in_(ids))
    n = 0
    for x in q:
        x.read_at = utcnow()
        n += 1
    db.commit()
    return {"ok": True, "marked": n}


# ------------------------------------------------------------------ commentaires
def _target(db: Session, user: User, entity: str, entity_id: str):
    model = COMMENTABLE.get(entity)
    if not model:
        raise HTTPException(422, "Type d'élément non commentable.")
    obj = db.get(model, entity_id)
    if not obj or obj.agency_id != user.agency_id or obj.deleted:
        raise HTTPException(404, "Élément introuvable.")
    pid = obj.id if model is Project else getattr(obj, "project_id", None)
    check_project_access(db, user, pid)
    if entity == "transmittals":  # audit de mission B06 : bordereau hors projet réservé à ses participants
        from ..services.coordination import transmittal_visible

        if not transmittal_visible(db, user, obj):
            raise HTTPException(404, "Élément introuvable.")
    module = COMMENT_MODULE.get(entity)  # audit de mission (R08) : même module que la route de l'élément lui-même
    if module and module_level(user, module) == "none":
        raise HTTPException(403, COMMENT_MODULE_REFUS[module])
    if entity == "documents":  # audit de mission (revue du cycle 2) : rapport ou facture d'honoraires d'un module fermé (B41)
        from ..crud import check_report_access

        check_report_access(db, user, obj)
    return obj, pid


def _comment_out(c: Comment, me: User) -> dict:
    d = to_dict(c)
    d["mine"] = c.author_id == me.id
    return d


@router.get("/comments")
def list_comments(entity: str, entity_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    _target(db, user, entity, entity_id)
    rows = db.query(Comment).filter(Comment.agency_id == user.agency_id, Comment.entity == entity, Comment.entity_id == entity_id,
                                    Comment.deleted.is_(False)).order_by(Comment.created_at).all()
    return [_comment_out(c, user) for c in rows]


@router.post("/comments", status_code=201)
def add_comment(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    body = str(payload.get("body") or "").strip()
    if not body:
        raise HTTPException(422, "Le commentaire est vide.")
    if len(body) > 5000:
        raise HTTPException(422, "Le commentaire ne doit pas dépasser 5 000 caractères.")
    entity, entity_id = str(payload.get("entity") or ""), str(payload.get("entity_id") or "")
    _, pid = _target(db, user, entity, entity_id)
    mentions = mentions_in(db, user.agency_id, body)
    visibility = "externe" if payload.get("visibility") == "externe" else "interne"
    # « externe » : lu par les intervenants (transmission, réserve) ou par les invités du portail (projet, document) ;
    # un commentaire interne ne leur est jamais montré (audit de mission B07)
    if visibility == "externe" and entity not in ("transmittals", "observations", "projects", "documents"):
        raise HTTPException(422, "Un commentaire visible de l'extérieur se rattache à un projet, un document, une transmission ou une réserve.")
    cid = request.headers.get("x-client-id")
    if cid and len(cid) == 36:
        existing = db.get(Comment, cid)
        if existing:
            # rejeu d'un message écrit hors connexion : jamais dupliqué, et jamais renvoyé à une autre personne que son auteur
            if existing.agency_id != user.agency_id or existing.deleted or existing.author_id != user.id:
                raise HTTPException(404, "Commentaire introuvable.")
            return _comment_out(existing, user)
    c = Comment(agency_id=user.agency_id, project_id=pid, entity=entity, entity_id=entity_id, author_id=user.id,
                author_name=user.full_name, body=body, mentions=mentions, updated_by=user.id, version=1, visibility=visibility,
                **({"id": cid} if cid and len(cid) == 36 else {}))
    db.add(c)
    db.flush()
    from ..crud import record_change

    record_change(db, c, "create", user)
    audit(db, user, "commentaire", entity, entity_id, f"Commentaire sur {entity_label(db, entity, entity_id)}", request, project_id=pid)
    notify_comment(db, c, user)
    db.commit()
    return _comment_out(c, user)


@router.put("/comments/{cid}")
def edit_comment(cid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    c = db.get(Comment, cid)
    if not c or c.agency_id != user.agency_id or c.deleted:
        raise HTTPException(404, "Commentaire introuvable.")
    if c.author_id != user.id:
        raise HTTPException(403, "Seul l'auteur peut modifier son commentaire.")
    body = str(payload.get("body") or "").strip()
    if not body:
        raise HTTPException(422, "Le commentaire est vide.")
    old = c.body
    c.body, c.edited, c.version, c.updated_at = body, True, c.version + 1, utcnow()
    audit(db, user, "commentaire_modifie", c.entity, c.entity_id, "Commentaire modifié", request, project_id=c.project_id,
          changes={"texte": {"avant": old, "apres": body}})
    db.commit()
    return _comment_out(c, user)


@router.delete("/comments/{cid}")
def delete_comment(cid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    c = db.get(Comment, cid)
    if not c or c.agency_id != user.agency_id or c.deleted:
        raise HTTPException(404, "Commentaire introuvable.")
    if c.author_id != user.id and user.role != "admin":
        raise HTTPException(403, "Seul l'auteur ou un administrateur peut supprimer ce commentaire.")
    c.deleted, c.version = True, c.version + 1
    audit(db, user, "commentaire_supprime", c.entity, c.entity_id, f"Commentaire de {c.author_name} supprimé", request,
          project_id=c.project_id, changes={"texte": {"avant": c.body, "apres": None}})
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ équipe
def _visible_projects(db: Session, viewer: User) -> list[Project]:
    allowed = accessible_project_ids(db, viewer)
    q = db.query(Project).filter(Project.agency_id == viewer.agency_id, Project.deleted.is_(False))
    if allowed is not None:
        q = q.filter(Project.id.in_(allowed or [""]))
    return q.all()


@router.get("/team")
def team(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    users = db.query(User).filter(User.agency_id == user.agency_id, User.deleted.is_(False)).order_by(User.full_name).all()
    projects = _visible_projects(db, user)
    open_tasks = dict(db.query(Task.responsible_id, func.count(Task.id)).filter(
        Task.agency_id == user.agency_id, Task.deleted.is_(False), Task.progress < 100, Task.responsible_id.isnot(None),
        Task.project_id.in_([p.id for p in projects] or [""])).group_by(Task.responsible_id).all())
    out = []
    for u in users:
        mine = [p for p in projects if any(m.get("user_id") == u.id for m in (p.team or []))]
        out.append({"id": u.id, "full_name": u.full_name, "email": u.email, "phone": u.phone, "job_title": u.job_title,
                    "position": u.position, "skills": u.skills or [], "weekly_hours": u.weekly_hours,
                    "role": u.role, "role_label": ROLE_LABELS.get(u.role, u.role), "color": u.color, "active": u.active,
                    "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
                    "projects": [{"id": p.id, "code": p.code, "name": p.name,
                                  "role": next((m.get("role") for m in p.team if m.get("user_id") == u.id), None)} for p in mine],
                    "open_tasks": open_tasks.get(u.id, 0)})
    return out


@router.get("/team/{user_id}")
def member(user_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u or u.agency_id != user.agency_id or u.deleted:
        raise HTTPException(404, "Collaborateur introuvable.")
    projects = _visible_projects(db, user)
    pids = [p.id for p in projects]
    tasks = db.query(Task).filter(Task.agency_id == user.agency_id, Task.deleted.is_(False), Task.responsible_id == u.id,
                                  Task.project_id.in_(pids or [""])).order_by(Task.start_date).all()
    pname = {p.id: f"{p.code} – {p.name}" for p in projects}
    acts = (db.query(AuditLog).filter(AuditLog.agency_id == user.agency_id, AuditLog.user_id == u.id,
                                      AuditLog.action.in_(["create", "update", "delete", "commentaire"]))
            .order_by(AuditLog.at.desc()).limit(200).all())
    acts = [a for a in visible_audit_entries(db, user, acts) if not a.project_id or a.project_id in pname][:30]  # audit 1.11
    return {"id": u.id, "full_name": u.full_name, "email": u.email, "phone": u.phone, "job_title": u.job_title,
            "role_label": ROLE_LABELS.get(u.role, u.role), "color": u.color, "active": u.active,
            "projects": [{"id": p.id, "label": pname[p.id]} for p in projects if any(m.get("user_id") == u.id for m in (p.team or []))],
            "tasks": [{"id": t.id, "name": t.name, "project": pname.get(t.project_id), "start_date": t.start_date.isoformat() if t.start_date else None,
                       "duration_days": t.duration_days, "progress": t.progress} for t in tasks],
            "activity": [{"at": a.at.isoformat(), "action": a.action, "entity": a.entity, "summary": a.summary,
                          "project": pname.get(a.project_id)} for a in acts]}


@router.get("/team/activity/recent")
def recent_activity(days: int = 14, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Activité récente visible par l'utilisateur (projets autorisés uniquement)."""
    since = utcnow() - timedelta(days=max(1, min(days, 90)))
    rows = (db.query(AuditLog).filter(AuditLog.agency_id == user.agency_id, AuditLog.at >= since,
                                      AuditLog.action.in_(["create", "update", "delete", "commentaire", "invitation_creee"]))
            .order_by(AuditLog.at.desc()).limit(400).all())
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    out = []
    # audit 1.11 : filtre commun (tous les modules fermés, projets confidentiels y compris pour les entrées sans projet)
    for a in visible_audit_entries(db, user, rows):
        out.append({"at": a.at.isoformat(), "user": names.get(a.user_id, a.actor_label or "—"), "action": a.action,
                    "entity": a.entity, "module": a.module, "summary": a.summary, "project_id": a.project_id})
        if len(out) >= 60:
            break
    return out


# ------------------------------------------------------------------ chantiers
@router.get("/chantiers")
def chantiers(all: bool = False, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Vue d'ensemble des chantiers : avancement, phase, incidents ouverts, tâches en retard, prochaine visite."""
    from datetime import date as _date

    from ..models import Incident

    works = {"EXE", "VISA", "EXE/VISA", "DET", "OPC", "AOR"}
    projects = [p for p in _visible_projects(db, user)
                if all or p.status in ("chantier", "reception") or (p.status == "suspendu" and (p.current_phase or "") in works)]
    today = _date.today()
    see_planning = module_level(user, "planning") != "none"
    out = []
    for p in sorted(projects, key=lambda x: (x.status != "chantier", x.code)):
        incidents = db.query(Incident).filter(Incident.project_id == p.id, Incident.deleted.is_(False), Incident.status != "clos").all()
        # audit de mission (revue du cycle 2, même famille que S02) : tâches du module Planning ; fermé → ni nombre ni nom
        tasks = db.query(Task).filter(Task.project_id == p.id, Task.deleted.is_(False)).all() if see_planning else []
        late = [t for t in tasks if t.start_date and t.progress < 100 and (t.start_date + timedelta(days=t.duration_days or 0)) < today]
        upcoming = sorted([t for t in tasks if t.progress < 100 and t.start_date and t.start_date >= today], key=lambda t: t.start_date)[:3]
        nxt = None
        if module_level(user, "agenda") != "none":
            ev = (db.query(Event).filter(Event.project_id == p.id, Event.deleted.is_(False), Event.start >= utcnow())
                  .order_by(Event.start).first())
            nxt = {"title": ev.title, "start": ev.start.isoformat(), "location": ev.location} if ev else None
        out.append({"id": p.id, "code": p.code, "name": p.name, "status": p.status, "city": p.city, "progress": p.progress,
                    "current_phase": p.current_phase, "color": getattr(p, "color", None),
                    "incidents": len(incidents), "incidents_graves": sum(1 for i in incidents if i.severity in ("haute", "critique")),
                    "tasks": len(tasks) if see_planning else None, "late": [{"name": t.name, "start_date": t.start_date.isoformat()} for t in late[:5]],
                    "late_count": len(late) if see_planning else None,
                    "upcoming": [{"name": t.name, "start_date": t.start_date.isoformat()} for t in upcoming], "next_event": nxt})
    return out
