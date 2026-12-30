"""Coordination : tâches (actions), bordereaux de transmission, observations et réserves, comptes rendus de réunion,
tableau de bord de pilotage, et portail externe (lien de partage limité, révocable, tracé)."""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..crud import audit, create_obj, get_owned, record_change, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import (Action, Agency, ChangeLog, Comment, Company, Document, DocumentVersion, Event, Lot, MeetingPoint, Observation,
                      ObservationEvent, ObservationPhoto, Project, ShareLink, Transmittal, TransmittalItem, TransmittalRecipient, User)
from ..security import check_project_access, module_level, require
from ..services import coordination as co
from ..services import documents as docsvc
from ..services import exports, settings_store, storage
from ..services.collab import notify
from ..validation import dict_list, integer, text

router = APIRouter(prefix="/api", tags=["coordination"])
public = APIRouter(prefix="/api/share", tags=["portail externe"])


def _names(db: Session, agency_id: str) -> dict:
    return {u.id: u.full_name for u in db.query(User).filter(User.agency_id == agency_id)}


def _companies(db: Session, agency_id: str) -> dict:
    return {c.id: c.name for c in db.query(Company).filter(Company.agency_id == agency_id)}


def _proj_label(db: Session, pid: str | None) -> str | None:
    """Libellé « code – nom » ; mémorisé pour la durée de la requête (une session par requête) : évite une lecture par ligne
    dans les synthèses (audit 1.6 : 30 000 appels sur la synthèse de coordination d'une agence chargée)."""
    if not pid:
        return None
    cache = db.info.setdefault("proj_labels", {})
    if pid not in cache:
        p = db.get(Project, pid)
        cache[pid] = f"{p.code} – {p.name}" if p else None
    return cache[pid]


def _can_decide(user: User, module: str) -> bool:
    return user.role in ("admin", "manager") or module_level(user, module) == "full"


def _date(v) -> date | None:
    if not v:
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(422, "Date invalide (format AAAA-MM-JJ).")


# ======================================================================================== RÉGLAGES
@router.get("/coordination/labels")
def get_labels(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    return co.labels(db, user.agency_id)


@router.put("/coordination/settings")
def put_settings(payload: dict, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Personnalisation par l'agence : libellés des statuts, catégories d'observation actives, délai des rappels."""
    clean = {}
    for key, base in (("task_statuses", co.TASK_STATUSES), ("doc_statuses", co.DOC_STATUSES), ("obs_kinds", co.OBS_KINDS),
                      ("obs_statuses", co.OBS_STATUSES)):
        if key in payload:
            clean[key] = {k: str(v)[:60] for k, v in (payload[key] or {}).items() if k in base and str(v).strip()}
    if "obs_kinds_disabled" in payload:
        clean["obs_kinds_disabled"] = [k for k in payload["obs_kinds_disabled"] or [] if k in co.OBS_KINDS and k != "observation"]
    if "reminder_days" in payload:
        try:
            clean["reminder_days"] = max(0, min(int(payload["reminder_days"] or 2), 30))
        except (TypeError, ValueError):
            raise HTTPException(422, "Délai des rappels : nombre de jours attendu.")
    before = settings_store.get_public(db, user.agency_id, "coordination")
    after = settings_store.put(db, user.agency_id, "coordination", clean)
    audit(db, user, "parametre", "settings", None, "Réglages de coordination (statuts, catégories, rappels)", request, module="parametres",
          changes=settings_store.diff(before, after))
    db.commit()
    return co.labels(db, user.agency_id)


# ======================================================================================== ACTIONS (TÂCHES)
def action_out(db: Session, a: Action, names: dict | None = None, companies: dict | None = None) -> dict:
    names = names or _names(db, a.agency_id)
    d = to_dict(a)
    today = date.today()
    d["overdue"] = bool(a.due_date and a.due_date < today and a.status in co.TASK_OPEN)
    d["responsible_name"] = names.get(a.responsible_id)
    d["creator_name"] = names.get(a.creator_id)
    d["validator_name"] = names.get(a.validator_id)
    d["assignee_names"] = [names.get(x, "—") for x in a.assignees or []]
    if a.company_id:
        d["company_name"] = (companies or _companies(db, a.agency_id)).get(a.company_id)
    if a.depends_on:
        deps = db.query(Action).filter(Action.id.in_(a.depends_on), Action.agency_id == a.agency_id).all()
        d["blocking"] = [{"id": x.id, "title": x.title, "status": x.status} for x in deps if x.status != "terminee"]
    else:
        d["blocking"] = []
    d["subtasks"] = db.query(Action).filter(Action.parent_id == a.id, Action.deleted.is_(False)).count()
    d["project"] = _proj_label(db, a.project_id)
    return d


ACTION_FIELDS = {"title", "description", "expected_result", "result", "lot_id", "company_id", "recipient", "responsible_id", "assignees",
                 "validator_id", "start_date", "due_date", "priority", "parent_id", "depends_on", "document_ids", "project_id",
                 "source_kind", "source_id", "source_label", "phase_code"}


def _clean_action(db: Session, user: User, data: dict) -> dict:
    from ..validation import columns, str_list

    out = columns(Action, {k: v for k, v in data.items() if k in ACTION_FIELDS}, {"title": "Titre de la tâche", "recipient": "Destinataire"})
    for k in ("assignees", "depends_on", "document_ids"):
        if k in out:
            out[k] = str_list(out[k], k)
    if "title" in out and not (out["title"] or "").strip():
        raise HTTPException(422, "Le titre de la tâche est obligatoire.")
    for k in ("start_date", "due_date"):
        if k in out:
            out[k] = _date(out[k])
    if out.get("priority") and out["priority"] not in co.PRIORITIES:
        raise HTTPException(422, "Priorité inconnue.")
    for k in ("responsible_id", "validator_id"):
        if out.get(k):
            u = db.get(User, out[k])
            if not u or u.agency_id != user.agency_id or not u.active:
                raise HTTPException(422, "Collaborateur introuvable.")
    out["assignees"] = [x for x in (out.get("assignees") or []) if x] if "assignees" in out else out.get("assignees", None)
    if out.get("assignees") is None:
        out.pop("assignees", None)
    if out.get("project_id"):
        check_project_access(db, user, out["project_id"], write=True)
    return out


@router.get("/actions")
def list_actions(project_id: str | None = None, status: str | None = None, responsible_id: str | None = None, company_id: str | None = None,
                 priority: str | None = None, view: str | None = None, q: str | None = None, parent_id: str | None = None,
                 source_kind: str | None = None, source_id: str | None = None,
                 user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Vues : mes (responsable ou associé), retard, bloquees, sans_responsable, a_valider (dont je suis validateur), ouvertes."""
    qy = scoped_query(db, Action, user)
    if project_id:
        qy = qy.filter(Action.project_id == project_id)
    if status:
        qy = qy.filter(Action.status.in_(status.split(",")))
    if responsible_id:
        qy = qy.filter(Action.responsible_id == responsible_id)
    if company_id:
        qy = qy.filter(Action.company_id == company_id)
    if priority:
        qy = qy.filter(Action.priority == priority)
    if parent_id:
        qy = qy.filter(Action.parent_id == parent_id)
    if source_kind:
        qy = qy.filter(Action.source_kind == source_kind)
    if source_id:
        qy = qy.filter(Action.source_id == source_id)
    if q:
        like = f"%{q.strip()}%"
        qy = qy.filter(or_(Action.title.ilike(like), Action.description.ilike(like)))
    today = date.today()
    if view == "retard":
        qy = qy.filter(Action.status.in_(sorted(co.TASK_OPEN)), Action.due_date.isnot(None), Action.due_date < today)
    elif view == "bloquees":
        qy = qy.filter(Action.status == "bloquee")
    elif view == "sans_responsable":
        qy = qy.filter(Action.status.in_(sorted(co.TASK_OPEN)), Action.responsible_id.is_(None))
    elif view == "a_valider":
        qy = qy.filter(Action.status == "a_valider", Action.validator_id == user.id)
    elif view == "ouvertes":
        qy = qy.filter(Action.status.in_(sorted(co.TASK_OPEN)))
    rows = qy.order_by(Action.due_date.is_(None), Action.due_date, Action.created_at).limit(2000).all()
    if view == "mes":
        rows = [a for a in rows if a.responsible_id == user.id or user.id in (a.assignees or [])]
    names, companies = _names(db, user.agency_id), _companies(db, user.agency_id)
    return [action_out(db, a, names, companies) for a in rows]


@router.post("/actions", status_code=201)
def create_action(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    # 1.10 étape 2 : une tâche saisie hors connexion garde l'identifiant attribué sur l'appareil, ce qui permet d'y rattacher
    # les changements faits ensuite hors connexion (statut, commentaires) ; un rejeu renvoie la tâche existante.
    cid = request.headers.get("x-client-id")
    if cid and len(cid) == 36:
        existing = db.get(Action, cid)
        if existing:
            return action_out(db, get_owned(db, Action, cid, user))
    data = _clean_action(db, user, payload)
    if not data.get("title"):
        raise HTTPException(422, "Le titre de la tâche est obligatoire.")
    if cid and len(cid) == 36:
        data["id"] = cid
    data["creator_id"] = user.id
    data.setdefault("priority", "normale")
    data["status"] = "a_faire" if data.get("responsible_id") else "a_prendre"
    if not data.get("validator_id"):
        data["validator_id"] = user.id if data.get("responsible_id") and data.get("responsible_id") != user.id else None
    if data.get("parent_id"):
        parent = get_owned(db, Action, data["parent_id"], user)
        data.setdefault("project_id", parent.project_id)
    a = create_obj(db, Action, data, user, request)
    _notify_assignment(db, a, user, new=True)
    db.commit()
    return action_out(db, a)


def _notify_assignment(db: Session, a: Action, user: User, new: bool = False, previous_resp: str | None = None) -> None:
    link = f"/taches?tache={a.id}"
    due = f" – échéance le {a.due_date:%d/%m/%Y}" if a.due_date else ""
    if a.responsible_id and (new or a.responsible_id != previous_resp):
        notify(db, a.agency_id, {a.responsible_id}, kind="tache_attribuee", title=f"Tâche attribuée : {a.title}",
               body=f"{user.full_name} vous a désigné(e) responsable{due}.", link=link, project_id=a.project_id, actor_id=user.id,
               module="planning", level="urgent" if a.priority == "urgente" else "action")
    if new and a.assignees:
        notify(db, a.agency_id, set(a.assignees) - {a.responsible_id}, kind="tache_associee", title=f"Vous êtes associé(e) à : {a.title}",
               link=link, project_id=a.project_id, actor_id=user.id, module="planning")


@router.get("/actions/{aid}")
def get_action(aid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    a = get_owned(db, Action, aid, user)
    names = _names(db, user.agency_id)
    d = action_out(db, a, names)
    d["children"] = [action_out(db, x, names) for x in db.query(Action).filter(Action.parent_id == a.id, Action.deleted.is_(False))
                     .order_by(Action.created_at)]
    # audit de mission (même famille que S02) : les noms des documents liés suivent les droits sur les documents —
    # module Documents fermé : aucun ; sinon ceux que la personne voit (projets, rapports d'un module fermé, B41)
    from ..security import module_level

    d["documents"] = [] if module_level(user, "documents") == "none" else [
        {"id": x.id, "name": x.name, "current_version": x.current_version}
        for x in scoped_query(db, Document, user).filter(Document.id.in_(a.document_ids or [""]))]
    d["history"] = [{"at": r.at.isoformat(), "user": names.get(r.user_id, "—"), "op": r.op, "changes": r.changes}
                    for r in db.query(ChangeLog).filter(ChangeLog.entity_id == a.id).order_by(ChangeLog.seq.desc()).limit(100)]
    return d


@router.put("/actions/{aid}")
def update_action(aid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Modification d'une tâche. Changer l'échéance exige un motif (tracé et communiqué). Le statut se change par /transition."""
    a = get_owned(db, Action, aid, user)
    version = payload.pop("version", None)
    reason = (payload.pop("reason", None) or "").strip()
    data = _clean_action(db, user, payload)
    if "due_date" in data and data["due_date"] != a.due_date and a.due_date is not None:
        if not reason:
            raise HTTPException(422, "Indiquez le motif du changement d'échéance (il est conservé dans l'historique).")
        audit(db, user, "echeance_modifiee", "actions", a.id, f"{a.title} : échéance {a.due_date:%d/%m/%Y} → "
              f"{data['due_date']:%d/%m/%Y} – motif : {reason}" if data["due_date"] else f"{a.title} : échéance retirée – motif : {reason}",
              request, project_id=a.project_id, module="planning")
        notify(db, a.agency_id, {a.creator_id, a.validator_id, a.responsible_id} - {user.id}, kind="echeance_modifiee",
               title=f"Échéance modifiée : {a.title}", body=f"{user.full_name} : {reason}", link=f"/taches?tache={a.id}",
               project_id=a.project_id, actor_id=user.id, module="planning")
    prev = a.responsible_id
    update_obj(db, a, data, user, version, request)
    if a.responsible_id != prev:
        if a.status == "a_prendre" and a.responsible_id:
            a.status = "a_faire"
        _notify_assignment(db, a, user, previous_resp=prev)
    db.commit()
    return action_out(db, a)


@router.post("/actions/{aid}/transition")
def action_transition(aid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Changement de statut d'une tâche, avec ses règles :
    - « déclarer terminée » par le responsable : si un validateur est désigné, la tâche passe « à valider » ;
    - seul le validateur (ou un gestionnaire) accepte (« terminée », clôture) ou refuse (retour « en cours », motif requis) ;
    - « bloquée », « en attente » et « annulée » exigent un motif ; un commentaire seul ne change jamais le statut."""
    a = get_owned(db, Action, aid, user)
    # audit de mission B10 : consultation seule sur l'opération → aucune transition ; version facultative comparée
    # (deux transitions simultanées ne s'écrasent plus en silence)
    check_project_access(db, user, a.project_id, write=True)
    _check_version(payload, a)
    to = payload.get("to")
    comment = text(payload.get("comment"), "Commentaire", max_len=100000) or ""
    if to not in co.TASK_STATUSES and to not in ("accepter", "refuser"):
        raise HTTPException(422, "Statut inconnu.")
    # le responsable ne valide jamais son propre résultat (sauf s'il est lui-même le validateur désigné) ; quand un
    # validateur est désigné, le créateur ne le remplace pas (mission B10)
    is_validator = user.id == a.validator_id or (user.id != a.responsible_id and (
        _can_decide(user, "planning") or (not a.validator_id and user.id == a.creator_id)))
    before = a.status
    warnings = []
    if to in ("accepter", "refuser"):
        if a.status != "a_valider":
            raise HTTPException(409, "La tâche n'est pas en attente de validation.")
        if not is_validator:
            raise HTTPException(403, "Seul le validateur désigné (ou un gestionnaire) peut accepter ou refuser le résultat.")
        if to == "refuser" and not comment:
            raise HTTPException(422, "Indiquez pourquoi le résultat est refusé.")
        new = "terminee" if to == "accepter" else "en_cours"
    elif to == "terminee":
        if a.validator_id and a.validator_id != user.id and not (a.status == "a_valider" and is_validator):
            new = "a_valider"
        else:
            new = "terminee"
    else:
        new = to
    if new in ("bloquee", "attente_info", "attente_tiers", "annulee") and not comment:
        raise HTTPException(422, "Indiquez le motif (blocage, attente ou annulation).")
    if new == "annulee" and not (user.id == a.creator_id or _can_decide(user, "planning")):
        raise HTTPException(403, "Seul le créateur de la tâche ou un gestionnaire peut l'annuler.")
    if new in ("en_cours", "terminee", "a_valider") and a.depends_on:
        open_deps = db.query(Action).filter(Action.id.in_(a.depends_on), Action.status != "terminee").all()
        if open_deps:
            warnings.append("Dépendances non terminées : " + ", ".join(x.title for x in open_deps))
    a.status = new
    a.blocked_reason = comment if new == "bloquee" else (None if before == "bloquee" else a.blocked_reason)
    if new in ("a_valider", "terminee") and before not in ("a_valider", "terminee"):
        a.completed_at = utcnow()
        if payload.get("result"):
            a.result = str(payload["result"])[:5000]
    if new == "terminee":
        a.closed_at, a.closed_by = utcnow(), user.id
    if new == "en_cours" and before in ("a_valider", "terminee"):
        a.closed_at = a.closed_by = None
    a.version += 1
    a.updated_by = user.id
    record_change(db, a, "update", user, {"status": {"avant": before, "apres": new}, **({"motif": comment} if comment else {})})
    audit(db, user, "statut_tache", "actions", a.id, f"{a.title} : {co.TASK_STATUSES.get(before)} → {co.TASK_STATUSES.get(new)}"
          + (f" – {comment}" if comment else ""), request, project_id=a.project_id, module="planning")
    link = f"/taches?tache={a.id}"
    if new == "a_valider" and a.validator_id:
        notify(db, a.agency_id, {a.validator_id}, kind="tache_a_valider", title=f"Résultat à valider : {a.title}",
               body=f"{user.full_name} déclare la tâche terminée.", link=link, project_id=a.project_id, actor_id=user.id,
               module="planning", level="action")
    elif new == "terminee":
        notify(db, a.agency_id, {a.creator_id, a.responsible_id} | set(a.assignees or []), kind="tache_terminee",
               title=f"Tâche terminée : {a.title}", link=link, project_id=a.project_id, actor_id=user.id, module="planning")
        _resolve_points(db, "action", a.id)
    elif to == "refuser":
        notify(db, a.agency_id, {a.responsible_id}, kind="tache_refusee", title=f"Résultat refusé : {a.title}", body=comment, link=link,
               project_id=a.project_id, actor_id=user.id, module="planning", level="action")
    elif new == "bloquee":
        notify(db, a.agency_id, {a.creator_id, a.validator_id}, kind="tache_bloquee", title=f"Tâche bloquée : {a.title}", body=comment,
               link=link, project_id=a.project_id, actor_id=user.id, module="planning", level="urgent")
    db.commit()
    return action_out(db, a) | {"warnings": warnings}


# ======================================================================================== BORDEREAUX DE TRANSMISSION
def _item_flags(db: Session, it: TransmittalItem) -> dict:
    d = db.get(Document, it.document_id)
    out = {"document_name": d.name if d else "—", "current_version": d.current_version if d else None,
           "document_status": d.status if d else None}
    if not d or d.deleted:
        out["validity"] = "supprime"
    elif d.replaced_by_id:
        out["validity"] = "obsolete"
    elif d.current_version and d.current_version > it.version_number:
        out["validity"] = "remplacee"  # une version plus récente existe : cette transmission est peut-être obsolète
    else:
        out["validity"] = "en_vigueur"
    return out


def transmittal_out(db: Session, t: Transmittal, user: User | None = None, full: bool = True) -> dict:
    names = _names(db, t.agency_id)
    d = to_dict(t) | {"sender_name": names.get(t.sender_id), "project": _proj_label(db, t.project_id)}
    recs = db.query(TransmittalRecipient).filter(TransmittalRecipient.transmittal_id == t.id, TransmittalRecipient.deleted.is_(False)).all()
    items = db.query(TransmittalItem).filter(TransmittalItem.transmittal_id == t.id, TransmittalItem.deleted.is_(False)).all()
    d["recipients"] = [to_dict(r) | {"share": co.share_state(db.get(ShareLink, r.share_link_id)) if r.share_link_id else None} for r in recs]
    d["items"] = [to_dict(i) | _item_flags(db, i) for i in items]
    d["pending"] = len([r for r in recs if r.role == "destinataire" and r.state not in co.RECIPIENT_DONE])
    d["overdue"] = bool(t.due_date and t.due_date < date.today() and d["pending"] and t.status in ("emis", "en_cours"))
    d["obsolete_items"] = len([i for i in d["items"] if i["validity"] in ("remplacee", "obsolete")])
    return d


def _visible_transmittals(db: Session, user: User):
    """Bordereaux du projet accessible ; un bordereau d'agence sans projet n'est visible que de l'émetteur, des destinataires
    internes et des administrateurs (audit de mission B06 : la règle n'était pas appliquée, tout lecteur les voyait)."""
    qy = scoped_query(db, Transmittal, user)
    if user.role != "admin":
        mine = db.query(TransmittalRecipient.transmittal_id).filter(TransmittalRecipient.user_id == user.id,
                                                                    TransmittalRecipient.deleted.is_(False))
        qy = qy.filter(or_(Transmittal.project_id.isnot(None), Transmittal.sender_id == user.id, Transmittal.id.in_(mine)))
    return qy


def _get_transmittal(db: Session, tid: str, user: User) -> Transmittal:
    t = get_owned(db, Transmittal, tid, user)
    if not t.project_id and not co.transmittal_visible(db, user, t):
        raise HTTPException(404, "Élément introuvable.")
    return t


@router.get("/transmittals")
def list_transmittals(project_id: str | None = None, box: str | None = None, status: str | None = None,
                      user: User = Depends(require("read")), db: Session = Depends(get_db)):
    qy = _visible_transmittals(db, user)
    if project_id:
        qy = qy.filter(Transmittal.project_id == project_id)
    if status:
        qy = qy.filter(Transmittal.status.in_(status.split(",")))
    rows = qy.order_by(Transmittal.created_at.desc()).limit(1000).all()
    if box == "envoyes":
        rows = [t for t in rows if t.sender_id == user.id]
    elif box == "recus":
        mine = {r.transmittal_id for r in db.query(TransmittalRecipient).filter(TransmittalRecipient.user_id == user.id)}
        rows = [t for t in rows if t.id in mine]
    return [transmittal_out(db, t, user) for t in rows]


def _check_version(payload: dict, obj) -> None:
    """Verrou optimiste facultatif : si l'écran envoie la version lue, elle doit être la version courante."""
    if payload.get("version") is None:
        return
    v = integer(payload.get("version"), "Version")
    if v != obj.version:
        raise HTTPException(409, "Cet élément a été modifié entre-temps par une autre personne : rechargez-le avant de continuer.")


@router.post("/transmittals", status_code=201)
def create_transmittal(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Crée un bordereau : documents (version figée), destinataires internes et/ou externes, objet, échéance de réponse.
    issue=true l'émet aussitôt : notifications internes, tâches de traitement, liens de partage externes (renvoyés une seule fois)."""
    pid = payload.get("project_id") or None
    if pid:
        check_project_access(db, user, pid, write=True)
    subject = text(payload.get("subject"), "Objet", max_len=100000) or ""
    items = dict_list(payload.get("items"), "items")
    recipients = dict_list(payload.get("recipients"), "Destinataires")
    if not subject:
        raise HTTPException(422, "L'objet de la transmission est obligatoire.")
    if not items:
        raise HTTPException(422, "Ajoutez au moins un document.")
    if not recipients:
        raise HTTPException(422, "Ajoutez au moins un destinataire.")
    kind = "externe" if any(not r.get("user_id") for r in recipients) else "interne"
    from ..services.version_invites import versions_invites
    t = create_obj(db, Transmittal, {"project_id": pid, "number": co.next_transmittal_number(db, user.agency_id), "kind": kind,
                                     "sender_id": user.id, "subject": subject[:300], "message": payload.get("message"),
                                     "lot_id": payload.get("lot_id") or None, "due_date": _date(payload.get("due_date")),
                                     "status": "brouillon"}, user, request)
    for it in items:
        if not isinstance(it, dict):
            raise HTTPException(422, "items : liste de documents attendue.")
        d = get_owned(db, Document, it.get("document_id"), user)
        if pid and d.project_id and d.project_id != pid:
            raise HTTPException(422, f"« {d.name} » appartient à une autre opération : une transmission ne mélange jamais les opérations.")
        if not pid and d.project_id:
            # audit de mission B06 : hors projet, le bordereau échappe au filtre des projets ; un document d'opération n'en
            # sort que si la personne peut écrire sur l'opération, et jamais s'il est confidentiel ou si l'opération l'est
            dp = db.get(Project, d.project_id)
            if d.confidential or (dp and dp.confidential):
                raise HTTPException(422, f"« {d.name} » est confidentiel : transmettez-le depuis son opération.")
            check_project_access(db, user, d.project_id, write=True)
        if kind == "externe" and versions_invites(db, d.agency_id, [(d.id, d.current_version, d.classification)]).get(d.id, False) is None:
            # décision du propriétaire « Bordereaux sans budget » : un rapport de chantier ou une synthèse ne part chez un
            # destinataire externe que dans sa version sans budget initial
            raise HTTPException(422, f"« {d.name} » n'a pas de version sans budget initial (rapport édité avant cette règle ou "
                                     "nouvelle version déposée depuis) : rééditez le rapport et joignez la nouvelle édition.")
        purpose = it.get("purpose") or "information"
        if purpose not in co.PURPOSES:
            raise HTTPException(422, "Motif de transmission inconnu.")
        create_obj(db, TransmittalItem, {"transmittal_id": t.id, "document_id": d.id, "version_number": d.current_version,
                                         "revision": d.revision, "reference": d.name, "doc_status": d.status, "purpose": purpose,
                                         "observation": it.get("observation")}, user)
    for r in recipients:
        if r.get("user_id"):
            u = db.get(User, r["user_id"])
            if not u or u.agency_id != user.agency_id:
                raise HTTPException(422, "Destinataire interne introuvable.")
            create_obj(db, TransmittalRecipient, {"transmittal_id": t.id, "user_id": u.id, "name": u.full_name, "email": u.email,
                                                  "role": r.get("role") or "destinataire"}, user)
        else:
            if not (r.get("name") or "").strip():
                raise HTTPException(422, "Nom du destinataire externe obligatoire.")
            create_obj(db, TransmittalRecipient, {"transmittal_id": t.id, "name": r["name"][:200], "email": r.get("email"),
                                                  "company_id": r.get("company_id") or None, "organisation": r.get("organisation"),
                                                  "role": r.get("role") or "destinataire"}, user)
    db.flush()
    links = []
    if payload.get("issue", True):
        links = _issue(db, t, user, request, integer(payload.get("share_days"), "Durée du lien (jours)", 30, minimum=1, maximum=365),
                   payload.get("permissions") or {})
    db.commit()
    return transmittal_out(db, t, user) | {"links": links}


PURPOSE_STATUS = {"verification": "a_verifier", "validation": "attente_validation", "correction": "a_corriger"}


def _issue(db: Session, t: Transmittal, user: User, request: Request | None, days: int, perms: dict) -> list[dict]:
    if t.status != "brouillon":
        raise HTTPException(409, "Ce bordereau a déjà été émis.")
    t.status, t.issued_at = "emis", utcnow()
    t.version += 1
    items = db.query(TransmittalItem).filter(TransmittalItem.transmittal_id == t.id, TransmittalItem.deleted.is_(False)).all()
    # statut documentaire : la transmission met le document en circulation, sans jamais le valider
    for it in items:
        d = db.get(Document, it.document_id)
        target = PURPOSE_STATUS.get(it.purpose) or ("diffuse" if d.status == "valide" else "transmis")
        if target == "diffuse" and not _can_decide(user, "documents"):
            target = d.status
        if d.status != target and d.status not in ("archive",):
            record_change(db, d, "update", user, {"status": {"avant": d.status, "apres": target}, "bordereau": t.number})
            audit(db, user, "document_status", "documents", d.id, f"{d.name} : {co.DOC_STATUSES.get(d.status)} → {co.DOC_STATUSES.get(target)} "
                  f"(bordereau {t.number})", request, project_id=d.project_id, module="documents")
            d.status = target
            d.version += 1
    action_needed = any(it.purpose != "information" for it in items)
    links = []
    for r in db.query(TransmittalRecipient).filter(TransmittalRecipient.transmittal_id == t.id, TransmittalRecipient.deleted.is_(False)):
        if r.user_id:
            notify(db, t.agency_id, {r.user_id}, kind="transmission", title=f"Transmission {t.number} : {t.subject}",
                   body=f"{user.full_name} vous transmet {len(items)} document(s)" + (f" – réponse attendue le {t.due_date:%d/%m/%Y}." if t.due_date else "."),
                   link=f"/transmissions?bordereau={t.id}", project_id=t.project_id, actor_id=user.id, module="documents",
                   level="action" if action_needed and r.role == "destinataire" else "info")
            if action_needed and r.role == "destinataire":
                purposes = sorted({co.PURPOSES[it.purpose].lower() for it in items if it.purpose != "information"})
                create_obj(db, Action, {"project_id": t.project_id, "title": f"Traiter la transmission {t.number} : {t.subject}"[:300],
                                        "description": "Documents transmis " + ", ".join(purposes) + ".", "creator_id": user.id,
                                        "responsible_id": r.user_id, "validator_id": None, "due_date": t.due_date, "status": "a_faire",
                                        "priority": "normale", "source_kind": "transmission", "source_id": t.id,
                                        "source_label": f"Bordereau {t.number}", "document_ids": [it.document_id for it in items]}, user)
        else:
            link, token = co.new_share(db, agency_id=t.agency_id, project_id=t.project_id, kind="transmission", target_id=r.id,
                                       label=f"{t.number} – {r.name}", days=days,
                                       permissions={"download": perms.get("download", True), "respond": perms.get("respond", True)},
                                       created_by=user.id)
            r.share_link_id = link.id
            links.append({"recipient_id": r.id, "name": r.name, "url": f"/#/partage/{token}", "token": token,
                          "expires_at": co.share_state(link)["expires_at"]})
            audit(db, user, "partage_cree", "transmittals", t.id, f"Lien de consultation pour {r.name} ({t.number}), valable {days} jour(s)",
                  request, project_id=t.project_id, module="documents")
    audit(db, user, "transmission_emise", "transmittals", t.id, f"Bordereau {t.number} émis : {t.subject}", request,
          project_id=t.project_id, module="documents")
    return links


@router.post("/transmittals/{tid}/issue")
def issue_transmittal(tid: str, request: Request, payload: dict = Body(default={}), user: User = Depends(require("write")),
                      db: Session = Depends(get_db)):
    t = _get_transmittal(db, tid, user)
    if t.sender_id != user.id and not _can_decide(user, "documents"):
        raise HTTPException(403, "Seul l'émetteur peut émettre ce bordereau.")
    links = _issue(db, t, user, request, integer(payload.get("share_days"), "Durée du lien (jours)", 30, minimum=1, maximum=365),
                   payload.get("permissions") or {})
    db.commit()
    return transmittal_out(db, t, user) | {"links": links}


@router.get("/transmittals/{tid}")
def get_transmittal(tid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    t = _get_transmittal(db, tid, user)
    names = _names(db, user.agency_id)
    out = transmittal_out(db, t, user)
    from ..models import AuditLog

    out["history"] = [{"at": a.at.isoformat(), "user": names.get(a.user_id) or a.actor_label or "—", "action": a.action, "summary": a.summary}
                      for a in db.query(AuditLog).filter(AuditLog.agency_id == user.agency_id, AuditLog.entity_id == t.id)
                      .order_by(AuditLog.at.asc()).limit(300)]
    return out


@router.post("/transmittals/{tid}/recipients/{rid}/state")
def recipient_state(tid: str, rid: str, payload: dict, request: Request, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Traitement par un destinataire interne : accusé de réception, en cours, précision demandée, refus (motivé),
    version corrigée transmise, traitement terminé. Un accusé de réception n'est PAS une validation du contenu."""
    t = _get_transmittal(db, tid, user)
    r = db.get(TransmittalRecipient, rid)
    if not r or r.transmittal_id != t.id:
        raise HTTPException(404, "Destinataire introuvable.")
    if r.user_id != user.id and not _can_decide(user, "documents"):
        raise HTTPException(403, "Seul le destinataire peut indiquer l'avancement de son traitement.")
    if t.status in ("brouillon", "annule", "clos"):
        raise HTTPException(409, "Ce bordereau n'est pas en circulation.")
    state = payload.get("state")
    comment = (payload.get("comment") or "").strip()
    if state not in co.RECIPIENT_STATES or state == "envoye":
        raise HTTPException(422, "État inconnu.")
    if state in ("precision", "refuse") and not comment:
        raise HTTPException(422, "Précisez la demande ou le motif du refus.")
    before = r.state
    r.state = state
    if state == "recu" or not r.ack_at:
        r.ack_at = r.ack_at or utcnow()
    if comment:
        r.response, r.responded_at = comment[:5000], utcnow()
    r.version += 1
    if t.status == "emis":
        t.status = "en_cours"
    _maybe_answered(db, t)
    audit(db, user, "transmission_traitement", "transmittals", t.id, f"{t.number} – {r.name} : {co.RECIPIENT_STATES[state]}"
          + (f" – {comment}" if comment else ""), request, project_id=t.project_id, module="documents")
    if state != "recu" or before == "envoye":
        notify(db, t.agency_id, {t.sender_id}, kind="transmission_reponse", title=f"{t.number} : {r.name} – {co.RECIPIENT_STATES[state]}",
               body=comment or None, link=f"/transmissions?bordereau={t.id}", project_id=t.project_id, actor_id=user.id, module="documents",
               level="action" if state in ("precision", "refuse", "corrige") else "info")
    if state in co.RECIPIENT_DONE:
        for a in db.query(Action).filter(Action.source_kind == "transmission", Action.source_id == t.id, Action.responsible_id == r.user_id,
                                         Action.status.in_(sorted(co.TASK_OPEN))):
            a.status, a.completed_at, a.closed_at, a.closed_by = "terminee", utcnow(), utcnow(), user.id
            a.version += 1
            record_change(db, a, "update", user, {"status": {"avant": "en_cours", "apres": "terminee"}, "motif": "traitement de la transmission terminé"})
    db.commit()
    return transmittal_out(db, t, user)


def _maybe_answered(db: Session, t: Transmittal) -> None:
    recs = db.query(TransmittalRecipient).filter(TransmittalRecipient.transmittal_id == t.id, TransmittalRecipient.role == "destinataire",
                                                 TransmittalRecipient.deleted.is_(False)).all()
    if recs and all(r.state in co.RECIPIENT_DONE for r in recs) and t.status in ("emis", "en_cours"):
        t.status = "repondu"


@router.post("/transmittals/{tid}/close")
def close_transmittal(tid: str, request: Request, payload: dict = Body(default={}), user: User = Depends(require("write")),
                      db: Session = Depends(get_db)):
    t = _get_transmittal(db, tid, user)
    if t.sender_id != user.id and not _can_decide(user, "documents"):
        raise HTTPException(403, "Seul l'émetteur peut clore ou annuler ce bordereau.")
    to = "annule" if payload.get("cancel") else "clos"
    before = t.status
    t.status = to
    t.version += 1
    if to == "annule":  # audit de mission B05 : les liens externes du bordereau annulé sont révoqués
        for rec in db.query(TransmittalRecipient).filter(TransmittalRecipient.transmittal_id == t.id, TransmittalRecipient.share_link_id.isnot(None)):
            link = db.get(ShareLink, rec.share_link_id)
            if link and not link.revoked_at:
                link.revoked_at, link.revoked_by = utcnow(), user.id
                link.version += 1
                record_change(db, link, "update", user, {"revoked": "bordereau annulé"})
    record_change(db, t, "update", user, {"status": {"avant": before, "apres": to}})
    audit(db, user, "transmission_close", "transmittals", t.id, f"Bordereau {t.number} {'annulé' if to == 'annule' else 'clos'}", request,
          project_id=t.project_id, module="documents")
    db.commit()
    return transmittal_out(db, t, user)


@router.post("/transmittals/{tid}/recipients/{rid}/link")
def manage_link(tid: str, rid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Lien externe : action=revoke (révoque immédiatement) ou renew (nouveau lien, l'ancien est révoqué)."""
    t = _get_transmittal(db, tid, user)
    r = db.get(TransmittalRecipient, rid)
    if not r or r.transmittal_id != t.id or r.user_id:
        raise HTTPException(404, "Destinataire externe introuvable.")
    old = db.get(ShareLink, r.share_link_id) if r.share_link_id else None
    if old and not old.revoked_at:
        old.revoked_at, old.revoked_by = utcnow(), user.id
        old.version += 1
    if payload.get("action") == "revoke":
        audit(db, user, "partage_revoque", "transmittals", t.id, f"Lien de {r.name} révoqué ({t.number})", request, project_id=t.project_id,
              module="documents")
        db.commit()
        return transmittal_out(db, t, user)
    link, token = co.new_share(db, agency_id=t.agency_id, project_id=t.project_id, kind="transmission", target_id=r.id,
                               label=f"{t.number} – {r.name}", days=integer(payload.get("days"), "Durée du lien (jours)", 30, minimum=1, maximum=365),
                               permissions={"download": True, "respond": True}, created_by=user.id)
    r.share_link_id = link.id
    audit(db, user, "partage_cree", "transmittals", t.id, f"Nouveau lien pour {r.name} ({t.number})", request, project_id=t.project_id,
          module="documents")
    db.commit()
    return transmittal_out(db, t, user) | {"links": [{"recipient_id": r.id, "name": r.name, "url": f"/#/partage/{token}", "token": token}]}


@router.get("/transmittals/{tid}/pdf")
def transmittal_pdf(tid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Bordereau de transmission au format PDF (numéro, date, opération, émetteur, destinataires, documents et versions)."""
    t = _get_transmittal(db, tid, user)
    d = transmittal_out(db, t, user)
    agency = db.get(Agency, t.agency_id)
    blocks = [{"type": "table", "sheet": "Bordereau", "columns": ["Rubrique", "Valeur"], "rows": [
        ["Numéro", t.number], ["Date d'émission", t.issued_at.strftime("%d/%m/%Y") if t.issued_at else "non émis (brouillon)"],
        ["Opération", d["project"] or "—"], ["Émetteur", d["sender_name"] or "—"], ["Objet", t.subject],
        ["Réponse attendue le", t.due_date.strftime("%d/%m/%Y") if t.due_date else "—"]]}]
    blocks.append({"type": "h2", "text": "Destinataires"})
    blocks.append({"type": "table", "sheet": "Destinataires", "columns": ["Nom", "Organisation", "Rôle", "Accusé de réception", "Réponse"],
                   "rows": [[r["name"], r.get("organisation") or ("Agence" if r.get("user_id") else "—"),
                             "Destinataire" if r["role"] == "destinataire" else "Copie",
                             r["ack_at"][:10] if r.get("ack_at") else "—", co.RECIPIENT_STATES.get(r["state"], r["state"])] for r in d["recipients"]]})
    blocks.append({"type": "h2", "text": "Documents transmis"})
    blocks.append({"type": "table", "sheet": "Documents", "columns": ["Référence", "Indice", "Version", "Statut à l'envoi", "Transmis", "Observation"],
                   "rows": [[i["reference"] or i["document_name"], i.get("revision") or "—", f"v{i['version_number']}",
                             co.DOC_STATUSES.get(i.get("doc_status") or "", i.get("doc_status") or "—"), co.PURPOSES.get(i["purpose"], i["purpose"]),
                             i.get("observation") or ""] for i in d["items"]]})
    if t.message:
        blocks += [{"type": "h2", "text": "Message"}, {"type": "markdown", "text": t.message}]
    blocks.append({"type": "note", "text": "L'accusé de réception atteste la réception des documents ; il ne vaut pas validation de leur contenu."})
    data, mime = exports.render("pdf", f"Bordereau de transmission {t.number}", blocks,
                                {"agency": agency.name if agency else "", "subtitle": d["project"], "demo": bool(agency and agency.is_demo)})
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="Bordereau_{t.number}.pdf"'})


# ======================================================================================== PORTAIL EXTERNE (sans compte)
def _resolve_share(db: Session, token: str, request: Request | None = None) -> ShareLink:
    link = db.query(ShareLink).filter(ShareLink.token_hash == co.hash_token(token or ""), ShareLink.deleted.is_(False)).first()
    if not link:
        raise HTTPException(404, "Lien inconnu.")
    st = co.share_state(link)["state"]
    if st != "actif":
        raise HTTPException(410, "Ce lien a été révoqué." if st == "revoque" else "Ce lien a expiré : demandez un nouveau lien à l'agence.")
    link.last_access_at = utcnow()
    link.access_count = (link.access_count or 0) + 1
    return link


def _ext_audit(db: Session, link: ShareLink, action: str, entity: str, entity_id: str | None, summary: str, request: Request | None):
    from ..models import AuditLog
    from ..services.journal import client_ip, seal

    e = AuditLog(agency_id=link.agency_id, user_id=None, actor_label=f"Externe · {link.label}"[:200], action=action, entity=entity,
                 entity_id=entity_id, summary=summary[:500], project_id=link.project_id, module="documents", result="succes",
                 ip=client_ip(request) if request else None)
    seal(db, e)
    db.add(e)


def _external_comments(db: Session, entity: str, entity_id: str) -> list[dict]:
    return [{"author": c.author_name, "at": c.created_at.isoformat(), "body": c.body}
            for c in db.query(Comment).filter(Comment.entity == entity, Comment.entity_id == entity_id, Comment.visibility == "externe",
                                              Comment.deleted.is_(False)).order_by(Comment.created_at)]


def _live_transmission(db: Session, link: ShareLink) -> tuple[TransmittalRecipient, Transmittal]:
    """Destinataire et bordereau d'un lien de transmission : un bordereau annulé ou supprimé ferme tout le portail
    (consultation, téléchargement, accusé de réception, réponse) — audit de mission B05."""
    if link.kind != "transmission":
        raise HTTPException(404, "Action indisponible.")
    r = db.get(TransmittalRecipient, link.target_id)
    t = db.get(Transmittal, r.transmittal_id) if r else None
    if not r or r.deleted or not t or t.deleted or t.status == "annule":
        raise HTTPException(410, "Cette transmission a été annulée.")
    return r, t


@public.get("/{token}")
def share_view(token: str, request: Request, db: Session = Depends(get_db)):
    """Ce que voit l'intervenant externe : uniquement ce qui lui est destiné (aucun commentaire interne, aucune autre donnée)."""
    link = _resolve_share(db, token, request)
    agency = db.get(Agency, link.agency_id)
    project = db.get(Project, link.project_id) if link.project_id else None
    out = {"kind": link.kind, "label": link.label, "agency": agency.name if agency else "", "expires_at": co.share_state(link)["expires_at"],
           "project": f"{project.code} – {project.name}" if project else None, "permissions": link.permissions}
    if link.kind == "transmission":
        r, t = _live_transmission(db, link)
        names = _names(db, t.agency_id)
        items = db.query(TransmittalItem).filter(TransmittalItem.transmittal_id == t.id, TransmittalItem.deleted.is_(False)).all()
        out["transmittal"] = {"number": t.number, "subject": t.subject, "message": t.message, "sender": names.get(t.sender_id),
                              "issued_at": t.issued_at.isoformat() if t.issued_at else None,
                              "due_date": t.due_date.isoformat() if t.due_date else None,
                              "items": [{"id": i.id, "reference": i.reference, "revision": i.revision, "version": i.version_number,
                                         "purpose": co.PURPOSES.get(i.purpose), "observation": i.observation} for i in items]}
        out["recipient"] = {"name": r.name, "state": r.state, "state_label": co.RECIPIENT_STATES[r.state],
                            "ack_at": r.ack_at.isoformat() if r.ack_at else None, "response": r.response}
        out["comments"] = _external_comments(db, "transmittals", t.id)
        _ext_audit(db, link, "consultation_externe", "transmittals", t.id, f"Consultation du bordereau {t.number} par {r.name}", request)
    else:
        obs = db.query(Observation).filter(Observation.agency_id == link.agency_id, Observation.project_id == link.project_id,
                                           Observation.company_id == link.target_id, Observation.deleted.is_(False),
                                           ~Observation.status.in_(["constatee", "enregistree", "qualifiee", "archivee"])).order_by(Observation.number).all()
        labels = co.labels(db, link.agency_id)
        out["observations"] = [{"id": o.id, "ref": co.obs_ref(o), "kind": labels["obs_kinds"].get(o.kind, o.kind), "title": o.title,
                                "description": o.description, "location": " · ".join(x for x in (o.building, o.zone, o.level, o.room, o.location_text) if x),
                                "status": o.status, "status_label": labels["obs_statuses"].get(o.status), "due_date": o.due_date.isoformat() if o.due_date else None,
                                "photos": [{"id": p.id, "caption": p.caption, "phase": p.phase} for p in db.query(ObservationPhoto)
                                           .filter(ObservationPhoto.observation_id == o.id, ObservationPhoto.deleted.is_(False))],
                                "comments": _external_comments(db, "observations", o.id)} for o in obs]
        _ext_audit(db, link, "consultation_externe", "observations", None, f"Consultation des réserves par {link.label}", request)
    db.commit()
    return out


@public.get("/{token}/documents/{item_id}")
def share_download(token: str, item_id: str, request: Request, db: Session = Depends(get_db)):
    link = _resolve_share(db, token, request)
    if link.kind != "transmission" or not (link.permissions or {}).get("download", True):
        raise HTTPException(403, "Téléchargement non autorisé par ce lien.")
    r, _t = _live_transmission(db, link)
    it = db.get(TransmittalItem, item_id)
    if not it or it.transmittal_id != r.transmittal_id or it.deleted:
        raise HTTPException(404, "Document introuvable.")
    v = db.query(DocumentVersion).filter(DocumentVersion.document_id == it.document_id, DocumentVersion.number == it.version_number).first()
    d = db.get(Document, it.document_id)
    # document mis à la corbeille ou purgé : retiré du portail (audit de mission B05)
    if not v or not d or d.deleted or d.purged_at or not storage.exists(v.storage_key):
        raise HTTPException(410, "Ce document n'est plus disponible.")
    from ..services.version_invites import versions_invites

    # décision du propriétaire « Bordereaux sans budget » : version sans budget initial d'un rapport de chantier ou d'une
    # synthèse (celle de la version transmise) ; sans elle, rien n'est servi
    rv = versions_invites(db, d.agency_id, [(d.id, v.number, d.classification)]).get(d.id, False)
    if rv is None:
        raise HTTPException(409, "Ce rapport n'a pas de version sans budget initial pour un destinataire externe : "
                                 "demandez à l'agence de vous le transmettre à nouveau.")
    chemin = storage.path_for(rv["key"]) if rv else storage.path_for(v.storage_key)
    _ext_audit(db, link, "download", "documents", d.id, f"Téléchargement externe de « {v.filename} » (version {v.number}"
               + (", sans budget initial" if rv else "") + f") par {r.name}", request)
    db.commit()
    from .documents import _disposition

    return FileResponse(chemin, media_type=d.mime or "application/octet-stream",
                        headers={"Content-Disposition": _disposition("attachment", v.filename), "X-Content-Type-Options": "nosniff"})


@public.post("/{token}/ack")
def share_ack(token: str, request: Request, db: Session = Depends(get_db)):
    link = _resolve_share(db, token, request)
    r, t = _live_transmission(db, link)
    if not r.ack_at:
        r.ack_at = utcnow()
        if r.state == "envoye":
            r.state = "recu"
        r.version += 1
        if t.status == "emis":
            t.status = "en_cours"
        _ext_audit(db, link, "accuse_reception", "transmittals", t.id, f"Accusé de réception de {r.name} ({t.number})", request)
        notify(db, t.agency_id, {t.sender_id}, kind="transmission_reponse", title=f"{t.number} : accusé de réception de {r.name}",
               link=f"/transmissions?bordereau={t.id}", project_id=t.project_id, module="documents")
    db.commit()
    return {"ok": True, "ack_at": r.ack_at.isoformat()}


@public.post("/{token}/respond")
async def share_respond(token: str, request: Request, state: str = Form("termine"), message: str = Form(""),
                        files: list[UploadFile] = File(default=[]), db: Session = Depends(get_db)):
    """Réponse de l'intervenant : message et documents joints (classés « à vérifier » dans l'opération, jamais validés d'office)."""
    link = _resolve_share(db, token, request)
    if link.kind != "transmission" or not (link.permissions or {}).get("respond", True):
        raise HTTPException(403, "Réponse non autorisée par ce lien.")
    if state not in ("precision", "refuse", "corrige", "termine"):
        raise HTTPException(422, "Type de réponse inconnu.")
    message = (message or "").strip()
    if state in ("precision", "refuse") and not message:
        raise HTTPException(422, "Précisez votre demande ou le motif du refus.")
    r, t = _live_transmission(db, link)
    sender = db.get(User, t.sender_id)
    received = []
    for f in files[:20]:
        data = await f.read()
        if not data:
            continue
        d, _ = docsvc.add_document(db, sender, f.filename or "piece_jointe", data, project_id=t.project_id,
                                   description=f"Reçu de {r.name} en réponse au bordereau {t.number}.",
                                   linked={"transmittal_id": t.id, "from_external": r.name})
        d.status = "a_verifier"
        received.append(d.name)
    r.state, r.response, r.responded_at = state, message[:5000] or None, utcnow()
    r.ack_at = r.ack_at or utcnow()
    r.version += 1
    if t.status == "emis":
        t.status = "en_cours"
    _maybe_answered(db, t)
    _ext_audit(db, link, "reponse_externe", "transmittals", t.id, f"Réponse de {r.name} ({t.number}) : {co.RECIPIENT_STATES[state]}"
               + (f" – {len(received)} document(s) joint(s)" if received else ""), request)
    notify(db, t.agency_id, {t.sender_id}, kind="transmission_reponse", title=f"{t.number} : réponse de {r.name} – {co.RECIPIENT_STATES[state]}",
           body=(message or "") + (f"\nDocuments reçus : {', '.join(received)} (à vérifier)." if received else ""),
           link=f"/transmissions?bordereau={t.id}", project_id=t.project_id, module="documents", level="action")
    db.commit()
    return {"ok": True, "received": received}


@public.get("/{token}/photos/{photo_id}")
def share_photo(token: str, photo_id: str, request: Request, db: Session = Depends(get_db)):
    link = _resolve_share(db, token, request)
    p = db.get(ObservationPhoto, photo_id)
    o = db.get(Observation, p.observation_id) if p else None
    # mêmes règles que la liste servie à l'entreprise : réserve de l'entreprise, de l'opération, déjà attribuée, non supprimée
    if (link.kind != "reserves" or not o or o.deleted or p.deleted or o.company_id != link.target_id or o.project_id != link.project_id
            or o.status in ("constatee", "enregistree", "qualifiee", "archivee")):
        raise HTTPException(404, "Photo introuvable.")
    d = db.get(Document, p.document_id)
    v = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == d.current_version).first() if d else None
    if not v or d.purged_at or not storage.exists(v.storage_key):
        raise HTTPException(410, "Photo indisponible.")
    db.commit()
    return FileResponse(storage.path_for(v.storage_key), media_type=d.mime or "image/jpeg", headers={"X-Content-Type-Options": "nosniff"})


@public.post("/{token}/observations/{oid}/declare")
async def share_declare(token: str, oid: str, request: Request, comment: str = Form(""), files: list[UploadFile] = File(default=[]),
                        db: Session = Depends(get_db)):
    """L'entreprise déclare la correction réalisée (avec photos éventuelles). Elle ne peut JAMAIS lever la réserve :
    la levée est décidée par la personne habilitée après vérification."""
    link = _resolve_share(db, token, request)
    o = db.get(Observation, oid)
    if link.kind != "reserves" or not o or o.company_id != link.target_id or o.project_id != link.project_id or o.deleted:
        raise HTTPException(404, "Réserve introuvable.")
    if o.status not in ("attribuee", "notifiee", "intervention_programmee", "correction_en_cours", "rouverte"):
        raise HTTPException(409, "Cette réserve n'attend pas de déclaration de correction.")
    _check_photos(files[:10])
    author = db.get(User, o.responsible_id or o.author_id) or db.query(User).filter(User.agency_id == o.agency_id, User.role == "admin").first()
    docs = [_add_photo(db, o, author, f.filename or "photo.jpg", await f.read(), "correction", None, link.label).document_id
            for f in files[:10]]
    co.obs_event(db, o, actor=None, actor_label=f"Entreprise · {link.label}", kind="declaration", to_status="correction_declaree",
                 comment=comment.strip() or None, document_ids=docs, external=True)
    o.status = "correction_declaree"
    o.version += 1
    _ext_audit(db, link, "reserve_declaree", "observations", o.id, f"{co.obs_ref(o)} : correction déclarée réalisée par l'entreprise", request)
    notify(db, o.agency_id, {o.responsible_id, o.author_id}, kind="reserve_declaree", title=f"{co.obs_ref(o)} déclarée corrigée : {o.title}",
           body=(comment or "") + " — à vérifier avant levée.", link=f"/reserves?obs={o.id}", project_id=o.project_id, module="projets",
           level="action")
    db.commit()
    return {"ok": True, "status": o.status}


# ======================================================================================== OBSERVATIONS ET RÉSERVES
def _anchor_state(db: Session, o: Observation) -> dict | None:
    a = o.anchor or {}
    if not a.get("document_id"):
        return None
    d = db.get(Document, a["document_id"])
    outdated = bool(d and d.current_version and a.get("version_number") and d.current_version > int(a["version_number"]))
    return {**a, "document_name": d.name if d else "—", "outdated": outdated,
            "message": f"Repère posé sur la version {a.get('version_number')} ; le plan est aujourd'hui en version {d.current_version}." if outdated else None}


def obs_out(db: Session, o: Observation, names: dict | None = None, companies: dict | None = None, full: bool = False) -> dict:
    names = names or _names(db, o.agency_id)
    d = to_dict(o) | {"ref": co.obs_ref(o), "author_name": names.get(o.author_id), "responsible_name": names.get(o.responsible_id),
                      "verified_by_name": names.get(o.verified_by), "company_name": (companies or _companies(db, o.agency_id)).get(o.company_id),
                      "overdue": bool(o.due_date and o.due_date < date.today() and o.status in co.OBS_OPEN), "anchor_state": _anchor_state(db, o)}
    lot = db.get(Lot, o.lot_id) if o.lot_id else None
    lot = lot if lot and lot.agency_id == o.agency_id else None
    d["lot"] = f"Lot {lot.code} – {lot.name}" if lot else None
    photos = db.query(ObservationPhoto).filter(ObservationPhoto.observation_id == o.id, ObservationPhoto.deleted.is_(False)).all()
    d["photo_count"] = len(photos)
    if full:
        d["photos"] = [to_dict(p) for p in photos]
        d["events"] = [to_dict(e) for e in db.query(ObservationEvent).filter(ObservationEvent.observation_id == o.id)
                       .order_by(ObservationEvent.created_at)]
        d["similar"] = co.similar_observations(db, o)
        d["actions"] = [{"id": a.id, "title": a.title, "status": a.status} for a in db.query(Action)
                        .filter(Action.source_kind == "reserve", Action.source_id == o.id, Action.deleted.is_(False))]
    return d


OBS_FIELDS = {"kind", "title", "description", "building", "zone", "level", "room", "location_text", "lot_id", "company_id", "observed_at",
              "responsible_id", "priority", "due_date", "anchor", "reception", "source_kind", "source_id"}


@router.get("/observations")
def list_observations(project_id: str | None = None, kind: str | None = None, status: str | None = None, company_id: str | None = None,
                      lot_id: str | None = None, open: bool = False, reception: bool = False, q: str | None = None,
                      user: User = Depends(require("read")), db: Session = Depends(get_db)):
    qy = scoped_query(db, Observation, user)
    if project_id:
        qy = qy.filter(Observation.project_id == project_id)
    if kind:
        qy = qy.filter(Observation.kind.in_(kind.split(",")))
    if status:
        qy = qy.filter(Observation.status.in_(status.split(",")))
    if company_id:
        qy = qy.filter(Observation.company_id == company_id)
    if lot_id:
        qy = qy.filter(Observation.lot_id == lot_id)
    if open:
        qy = qy.filter(Observation.status.in_(sorted(co.OBS_OPEN)))
    if reception:
        qy = qy.filter(Observation.kind == "reserve_reception")
    if q:
        like = f"%{q.strip()}%"
        qy = qy.filter(or_(Observation.title.ilike(like), Observation.description.ilike(like), Observation.room.ilike(like)))
    names, companies = _names(db, user.agency_id), _companies(db, user.agency_id)
    return [obs_out(db, o, names, companies) for o in qy.order_by(Observation.project_id, Observation.number).limit(3000)]


def _clean_obs(db: Session, user: User, data: dict) -> dict:
    from ..validation import columns

    out = columns(Observation, {k: v for k, v in data.items() if k in OBS_FIELDS}, {"title": "Constat (titre)"})
    if out.get("anchor") is not None and not isinstance(out["anchor"], dict):
        raise HTTPException(422, "Repère sur plan invalide.")
    if out.get("kind") and out["kind"] not in co.OBS_KINDS:
        raise HTTPException(422, "Catégorie inconnue.")
    for k in ("observed_at", "due_date"):
        if k in out:
            out[k] = _date(out[k])
    if out.get("company_id"):
        c = db.get(Company, out["company_id"])
        if not c or c.agency_id != user.agency_id:  # jamais une entreprise d'une autre agence
            raise HTTPException(422, "Entreprise introuvable.")
    if out.get("anchor"):
        a = out["anchor"]
        d = get_owned(db, Document, a.get("document_id"), user)
        out["anchor"] = {"document_id": d.id, "version_number": int(a.get("version_number") or d.current_version), "page": int(a.get("page") or 1),
                         "x": max(0.0, min(1.0, float(a.get("x", 0)))), "y": max(0.0, min(1.0, float(a.get("y", 0))))}
    return out


@router.post("/observations", status_code=201)
def create_observation(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Enregistre une observation. La catégorie par défaut est « observation de chantier » : une qualification formelle
    (réserve, non-conformité) est un choix explicite de l'utilisateur, jamais une conversion automatique."""
    pid = payload.get("project_id")
    check_project_access(db, user, pid, write=True)
    data = _clean_obs(db, user, payload)
    if not (data.get("title") or "").strip():
        raise HTTPException(422, "Décrivez brièvement le constat (titre).")
    data.setdefault("kind", "observation")
    data.setdefault("observed_at", date.today())
    data.update({"project_id": pid, "number": co.next_observation_number(db, user.agency_id, pid), "author_id": user.id,
                 "status": "enregistree"})
    o = create_obj(db, Observation, data, user, request)
    co.obs_event(db, o, actor=user, kind="creation", to_status="enregistree", comment=f"Catégorie : {co.OBS_KINDS[o.kind]}")
    if o.company_id:
        co.obs_event(db, o, actor=user, kind="attribution", to_status="attribuee", comment="Entreprise désignée à la création")
        o.status = "attribuee"
    if o.responsible_id:
        notify(db, o.agency_id, {o.responsible_id}, kind="observation", title=f"{co.obs_ref(o)} : {o.title}", link=f"/reserves?obs={o.id}",
               project_id=o.project_id, actor_id=user.id, module="projets", level="action")
    db.commit()
    return obs_out(db, o, full=True)


@router.get("/observations/{oid}")
def get_observation(oid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    return obs_out(db, get_owned(db, Observation, oid, user), full=True)


@router.put("/observations/{oid}")
def update_observation(oid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    o = get_owned(db, Observation, oid, user)
    version = payload.pop("version", None)
    reason = (payload.pop("reason", None) or "").strip()
    data = _clean_obs(db, user, payload)
    if "kind" in data and data["kind"] != o.kind:
        if (data["kind"] in co.FORMAL_KINDS or o.kind in co.FORMAL_KINDS) and not reason:
            raise HTTPException(422, "Justifiez la qualification (réserve, non-conformité) : elle engage la procédure de l'opération.")
        co.obs_event(db, o, actor=user, kind="qualification", to_status="qualifiee" if o.status in ("constatee", "enregistree") else o.status,
                     comment=f"{co.OBS_KINDS[o.kind]} → {co.OBS_KINDS[data['kind']]}" + (f" – {reason}" if reason else ""))
        if o.status in ("constatee", "enregistree"):
            o.status = "qualifiee"
    if data.get("company_id") and data["company_id"] != o.company_id:
        co.obs_event(db, o, actor=user, kind="attribution", to_status="attribuee", comment=f"Entreprise : {_companies(db, user.agency_id).get(data['company_id'])}")
        if o.status in ("constatee", "enregistree", "qualifiee"):
            o.status = "attribuee"
    if "due_date" in data and data["due_date"] != o.due_date and o.due_date:
        co.obs_event(db, o, actor=user, kind="echeance", comment=f"Échéance {o.due_date:%d/%m/%Y} → "
                     f"{data['due_date']:%d/%m/%Y}" + (f" – {reason}" if reason else "") if data["due_date"] else "Échéance retirée")
    update_obj(db, o, data, user, version, request)
    db.commit()
    return obs_out(db, o, full=True)


@router.post("/observations/{oid}/transition")
def observation_transition(oid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Cycle de vie. La levée, le refus de levée, la clôture et l'archivage sont réservés à la personne habilitée
    (gestionnaire, administrateur) et exigent un résultat de vérification ; un refus rouvre la réserve sans effacer l'historique."""
    o = get_owned(db, Observation, oid, user)
    check_project_access(db, user, o.project_id, write=True)  # audit de mission B10
    _check_version(payload, o)
    to = payload.get("to")
    comment = text(payload.get("comment"), "Commentaire", max_len=100000) or ""
    if to not in co.OBS_STATUSES and to != "refuser_levee":
        raise HTTPException(422, "Statut inconnu.")
    if to in co.OBS_VERIFY or to == "refuser_levee":
        if not _can_decide(user, "projets"):
            raise HTTPException(403, "La levée, le refus et la clôture sont réservés à la personne habilitée (maîtrise d'œuvre).")
    before = o.status
    if to == "levee":
        if o.status not in ("correction_declaree", "correction_en_cours", "rouverte", "intervention_programmee"):
            raise HTTPException(409, "La levée suit une correction déclarée ou en cours, après vérification.")
        o.verified_by, o.verified_at, o.verification_result = user.id, utcnow(), "acceptee"
        co.obs_event(db, o, actor=user, kind="verification", to_status="levee", comment=comment or "Vérification : correction acceptée.",
                     document_ids=payload.get("document_ids") or [])
    elif to == "refuser_levee":
        if not comment:
            raise HTTPException(422, "Indiquez pourquoi la correction est insuffisante.")
        o.verified_by, o.verified_at, o.verification_result = user.id, utcnow(), "refusee"
        co.obs_event(db, o, actor=user, kind="verification", to_status="rouverte", comment=comment, document_ids=payload.get("document_ids") or [])
        to = "rouverte"
    elif to == "close":
        if o.status != "levee":
            raise HTTPException(409, "Seule une réserve levée peut être clôturée.")
        o.closed_at = utcnow()
        co.obs_event(db, o, actor=user, kind="cloture", to_status="close", comment=comment or None)
    elif to == "rouverte":
        if not comment:
            raise HTTPException(422, "Indiquez le motif de la réouverture.")
        co.obs_event(db, o, actor=user, kind="reouverture", to_status="rouverte", comment=comment)
        o.closed_at = None
    else:
        if to == "attribuee" and not o.company_id and not o.responsible_id:
            raise HTTPException(422, "Désignez l'entreprise ou le responsable.")
        co.obs_event(db, o, actor=user, kind="statut", to_status=to, comment=comment or None)
    o.status = to
    o.version += 1
    o.updated_by = user.id
    record_change(db, o, "update", user, {"status": {"avant": before, "apres": to}})
    audit(db, user, "reserve_statut", "observations", o.id, f"{co.obs_ref(o)} : {co.OBS_STATUSES.get(before)} → {co.OBS_STATUSES.get(to)}"
          + (f" – {comment}" if comment else ""), request, project_id=o.project_id, module="projets")
    if to in ("levee", "rouverte"):
        notify(db, o.agency_id, {o.author_id, o.responsible_id}, kind="reserve_verifiee",
               title=f"{co.obs_ref(o)} {'levée' if to == 'levee' else 'réouverte (levée refusée)'} : {o.title}", body=comment or None,
               link=f"/reserves?obs={o.id}", project_id=o.project_id, actor_id=user.id, module="projets")
        if to == "levee":
            _resolve_points(db, "observation", o.id)
    db.commit()
    return obs_out(db, o, full=True)


def _exif_date(data: bytes) -> datetime | None:
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        exif = img.getexif()
        raw = exif.get(36867) or exif.get(306)  # DateTimeOriginal, DateTime
        if not raw:
            sub = exif.get_ifd(0x8769) if hasattr(exif, "get_ifd") else {}
            raw = sub.get(36867) if sub else None
        return datetime.strptime(str(raw), "%Y:%m:%d %H:%M:%S").replace(tzinfo=timezone.utc) if raw else None
    except Exception:  # noqa: BLE001 — format sans EXIF
        return None


PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".tif", ".tiff", ".bmp")


def _check_photos(files) -> None:
    """Tout le lot est contrôlé avant d'enregistrer une seule photo (pas de lot à moitié importé)."""
    bad = [f.filename or "?" for f in files if not (f.filename or "photo.jpg").lower().endswith(PHOTO_EXT)]
    if bad:
        raise HTTPException(415, f"{', '.join('« ' + b + ' »' for b in bad)} : pas une photographie (formats acceptés : JPEG, PNG, "
                                 "WebP, HEIC, TIFF, GIF, BMP). Aucune photo n'a été enregistrée.")


def _add_photo(db: Session, o: Observation, user: User, filename: str, data: bytes, phase: str, caption: str | None,
               uploaded_by: str | None = None, comment: str | None = None) -> ObservationPhoto:
    # audit 1.9 : une « photo » de réserve est une image (auparavant tout type autorisé, SVG compris, était accepté et servi
    # tel quel par l'espace entreprise) ; les autres pièces passent par les documents de l'opération
    if not (filename or "").lower().endswith(PHOTO_EXT):
        raise HTTPException(415, f"« {filename} » n'est pas une photographie (formats acceptés : JPEG, PNG, WebP, HEIC, TIFF, GIF, BMP).")
    d, _ = docsvc.add_document(db, user, filename, data, project_id=o.project_id, category="photo",
                               description=f"{co.obs_ref(o)} – {o.title} ({phase})", linked={"observation_id": o.id})
    p = ObservationPhoto(agency_id=o.agency_id, observation_id=o.id, project_id=o.project_id, document_id=d.id, caption=caption,
                         comment=comment, taken_at=_exif_date(data), phase=phase, uploaded_by=(uploaded_by or user.full_name)[:200], version=1)
    db.add(p)
    db.flush()
    return p


@router.post("/observations/{oid}/photos", status_code=201)
async def add_photos(oid: str, request: Request, files: list[UploadFile] = File(...), caption: str = Form(""), comment: str = Form(""),
                     phase: str = Form("constat"), user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Photographies (originaux conservés, date de prise de vue lue si disponible). Une photo ne vaut jamais levée à elle seule."""
    o = get_owned(db, Observation, oid, user)
    if phase not in ("constat", "correction", "verification"):
        raise HTTPException(422, "Phase inconnue.")
    _check_photos(files[:20])
    out = []
    for f in files[:20]:
        p = _add_photo(db, o, user, f.filename or "photo.jpg", await f.read(), phase, caption or None, comment=comment or None)
        out.append(to_dict(p))
    co.obs_event(db, o, actor=user, kind="photos", comment=f"{len(out)} photo(s) ajoutée(s) ({phase})", document_ids=[x["document_id"] for x in out])
    db.commit()
    return out


@router.post("/observations/share")
def share_reserves(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Espace de l'entreprise : lien limité à SES observations attribuées sur l'opération (déclaration de correction possible,
    levée impossible). Les observations attribuées passent « notifiées » (aucun courriel n'est envoyé : le lien est à transmettre)."""
    pid, cid = payload.get("project_id"), payload.get("company_id")
    check_project_access(db, user, pid, write=True)
    company = db.get(Company, cid)
    if not company or company.agency_id != user.agency_id:
        raise HTTPException(404, "Entreprise introuvable.")
    for old in db.query(ShareLink).filter(ShareLink.agency_id == user.agency_id, ShareLink.kind == "reserves", ShareLink.project_id == pid,
                                          ShareLink.target_id == cid, ShareLink.revoked_at.is_(None)):
        old.revoked_at, old.revoked_by = utcnow(), user.id
    link, token = co.new_share(db, agency_id=user.agency_id, project_id=pid, kind="reserves", target_id=cid, label=company.name,
                               days=int(payload.get("days") or 60), permissions={"declare": True}, created_by=user.id)
    n = 0
    for o in db.query(Observation).filter(Observation.agency_id == user.agency_id, Observation.project_id == pid, Observation.company_id == cid,
                                          Observation.status == "attribuee", Observation.deleted.is_(False)):
        co.obs_event(db, o, actor=user, kind="notification", to_status="notifiee", comment=f"Lien de suivi remis à {company.name}")
        o.status = "notifiee"
        o.version += 1
        n += 1
    audit(db, user, "partage_cree", "companies", cid, f"Espace réserves pour {company.name} ({n} observation(s) notifiée(s))", request,
          project_id=pid, module="projets")
    db.commit()
    return {"url": f"/#/partage/{token}", "token": token, "notified": n, "share": co.share_state(link)}


@router.get("/observations-links")
def list_reserve_links(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id)  # audit de mission B13 : liens d'une opération confidentielle
    companies = _companies(db, user.agency_id)
    return [co.share_state(l) | {"company": companies.get(l.target_id), "company_id": l.target_id} for l in db.query(ShareLink)
            .filter(ShareLink.agency_id == user.agency_id, ShareLink.kind == "reserves", ShareLink.project_id == project_id).order_by(ShareLink.created_at.desc())]


@router.post("/observations-links/{lid}/revoke")
def revoke_reserve_link(lid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    link = db.get(ShareLink, lid)
    if not link or link.agency_id != user.agency_id:
        raise HTTPException(404, "Lien introuvable.")
    check_project_access(db, user, link.project_id, write=True)
    link.revoked_at, link.revoked_by = utcnow(), user.id
    link.version += 1
    audit(db, user, "partage_revoque", "companies", link.target_id, f"Espace réserves révoqué : {link.label}", request, project_id=link.project_id,
          module="projets")
    db.commit()
    return co.share_state(link)



def _jj_mm_aaaa(v) -> str:
    """Date ISO (« 2026-12-09… ») écrite à la française ; l'export Excel la reconnaît alors comme une vraie date."""
    v = str(v or "")[:10]
    return f"{v[8:10]}/{v[5:7]}/{v[:4]}" if len(v) == 10 and v[4] == "-" and v[7] == "-" else v

@router.get("/observations/export/{fmt}")
def export_observations(fmt: str, project_id: str, group: str = "lot", scope: str = "toutes", reception: bool = False,
                        user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Listes de suivi : générale, par entreprise, par lot, par procès-verbal ; état des réserves non levées ; rapport de levée."""
    if fmt not in ("pdf", "xlsx"):
        raise HTTPException(422, "Format : pdf ou xlsx.")
    check_project_access(db, user, project_id)
    rows = list_observations(project_id=project_id, reception=reception, user=user, db=db)
    if scope == "non_levees":
        rows = [r for r in rows if r["status"] in co.OBS_OPEN]
    elif scope == "levees":
        rows = [r for r in rows if r["status"] in ("levee", "close")]
    labels = co.labels(db, user.agency_id)
    title = {"toutes": "Liste générale des observations et réserves", "non_levees": "État des réserves non levées",
             "levees": "Rapport de levée des réserves"}.get(scope, "Observations et réserves")
    if reception:
        title += " – réception"
    keyf = {"lot": lambda r: r.get("lot") or "Sans lot", "entreprise": lambda r: r.get("company_name") or "Entreprise non désignée",
            "pv": lambda r: (r.get("reception") or {}).get("pv_reference") or "Sans procès-verbal",
            "batiment": lambda r: r.get("building") or "Sans bâtiment"}.get(group, lambda r: "Toutes")
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(keyf(r), []).append(r)
    blocks = [{"type": "note", "text": f"{len(rows)} élément(s) · édité le {date.today():%d/%m/%Y} · {_proj_label(db, project_id)}"}]
    cols = ["N°", "Catégorie", "Localisation", "Constat", "Entreprise", "Constaté le", "Échéance", "Statut"]
    if scope == "levees":
        cols += ["Vérifié par", "Le"]
    for g, items in sorted(groups.items()):
        blocks.append({"type": "h2", "text": f"{g} ({len(items)})"})
        tab = []
        for r in items:
            line = [r["ref"], labels["obs_kinds"].get(r["kind"], r["kind"]),
                    " · ".join(x for x in (r.get("building"), r.get("level"), r.get("room"), r.get("location_text")) if x) or "—",
                    r["title"], r.get("company_name") or "—", _jj_mm_aaaa(r.get("observed_at")),
                    _jj_mm_aaaa(r.get("due_date")) or "—", labels["obs_statuses"].get(r["status"], r["status"])]
            if scope == "levees":
                line += [r.get("verified_by_name") or "—", _jj_mm_aaaa(r.get("verified_at"))]
            tab.append(line)
        blocks.append({"type": "table", "sheet": g[:28], "columns": cols, "rows": tab, "raw_rows": tab})
    if not groups:  # 1.12 : une liste vide garde ses colonnes et le dit, au lieu d'un document sans tableau
        blocks.append({"type": "table", "columns": cols, "rows": [], "empty": "Aucune observation pour ce filtre."})
    agency = db.get(Agency, user.agency_id)
    data, mime = exports.render(fmt, title, blocks, {"agency": agency.name, "landscape": True, "subtitle": _proj_label(db, project_id),
                                                     "demo": agency.is_demo})
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{re.sub(r"[^A-Za-z0-9]+", "_", title)}.{fmt}"'})


# ======================================================================================== RÉUNIONS ET COMPTES RENDUS
MEETING_KINDS = ("reunion_chantier", "reunion_entreprise", "visite_chantier", "rdv_client", "interne", "autre")


def point_out(db: Session, p: MeetingPoint, names: dict) -> dict:
    d = to_dict(p) | {"responsible_name": names.get(p.responsible_id)}
    if p.action_id:
        a = db.get(Action, p.action_id)
        d["action"] = {"id": a.id, "title": a.title, "status": a.status} if a else None
    if p.observation_id:
        o = db.get(Observation, p.observation_id)
        d["observation"] = {"id": o.id, "ref": co.obs_ref(o), "status": o.status, "kind": o.kind} if o else None
    d["carried"] = bool(p.origin_id)
    return d


def _resolve_points(db: Session, kind: str, target_id: str) -> None:
    """Un point de réunion dont l'action est terminée (ou la réserve levée) est résolu automatiquement."""
    col = MeetingPoint.action_id if kind == "action" else MeetingPoint.observation_id
    for p in db.query(MeetingPoint).filter(col == target_id, MeetingPoint.status == "ouvert", MeetingPoint.deleted.is_(False)):
        p.status, p.resolved_at = "resolu", utcnow()
        p.version += 1


@router.get("/meetings")
def list_meetings(project_id: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    qy = scoped_query(db, Event, user).filter(Event.kind.in_(list(MEETING_KINDS)))
    if project_id:
        qy = qy.filter(Event.project_id == project_id)
    out = []
    for e in qy.order_by(Event.start.desc()).limit(500):
        pts = db.query(MeetingPoint).filter(MeetingPoint.event_id == e.id, MeetingPoint.deleted.is_(False)).all()
        out.append({"id": e.id, "title": e.title, "kind": e.kind, "start": e.start.isoformat(), "project_id": e.project_id,
                    "project": _proj_label(db, e.project_id), "points": len(pts), "open_points": len([p for p in pts if p.status == "ouvert"])})
    return out


@router.get("/meetings/{eid}/points")
def meeting_points(eid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    e = get_owned(db, Event, eid, user)
    names = _names(db, user.agency_id)
    rows = db.query(MeetingPoint).filter(MeetingPoint.event_id == e.id, MeetingPoint.deleted.is_(False)).order_by(MeetingPoint.number).all()
    for p in rows:  # état des actions et réserves liées reporté sur le point
        if p.status == "ouvert" and p.action_id and (a := db.get(Action, p.action_id)) and a.status == "terminee":
            p.status, p.resolved_at = "resolu", utcnow()
        if p.status == "ouvert" and p.observation_id and (o := db.get(Observation, p.observation_id)) and o.status in ("levee", "close"):
            p.status, p.resolved_at = "resolu", utcnow()
    db.commit()
    return {"meeting": {"id": e.id, "title": e.title, "start": e.start.isoformat(), "project_id": e.project_id, "minutes": e.minutes},
            "points": [point_out(db, p, names) for p in rows]}


@router.post("/meetings/{eid}/points", status_code=201)
def add_point(eid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    e = get_owned(db, Event, eid, user)
    if e.project_id:
        check_project_access(db, user, e.project_id, write=True)
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(422, "Le point doit comporter un libellé.")
    n = (db.query(MeetingPoint).filter(MeetingPoint.event_id == e.id).count() or 0) + 1
    p = create_obj(db, MeetingPoint, {"project_id": e.project_id, "event_id": e.id, "number": n, "text": text,
                                      "kind": payload.get("kind") if payload.get("kind") in co.POINT_KINDS else "information",
                                      "lot_id": payload.get("lot_id") or None, "company_id": payload.get("company_id") or None,
                                      "responsible_id": payload.get("responsible_id") or None, "due_date": _date(payload.get("due_date")),
                                      "status": "resolu" if payload.get("kind") == "decision" else "ouvert"}, user, request)
    db.commit()
    return point_out(db, p, _names(db, user.agency_id))


@router.put("/meeting-points/{pid}")
def update_point(pid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    p = get_owned(db, MeetingPoint, pid, user)
    data = {k: v for k, v in payload.items() if k in ("text", "kind", "lot_id", "company_id", "responsible_id", "due_date", "status")}
    if "due_date" in data:
        data["due_date"] = _date(data["due_date"])
    if data.get("status") == "resolu":
        data["resolved_at"] = utcnow()
    update_obj(db, p, data, user, payload.get("version"), request)
    db.commit()
    return point_out(db, p, _names(db, user.agency_id))


@router.post("/meeting-points/{pid}/convert")
def convert_point(pid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Transforme un point de compte rendu en tâche, observation, réserve (qualification justifiée), demande de précision,
    décision ou point à suivre. Le lien vers le compte rendu d'origine est conservé."""
    p = get_owned(db, MeetingPoint, pid, user)
    e = db.get(Event, p.event_id)
    to = payload.get("to")
    label = f"{e.title} – point {p.number:02d}"
    if to in ("action", "precision"):
        if p.action_id:
            raise HTTPException(409, "Ce point est déjà relié à une tâche.")
        a = create_action({"project_id": p.project_id, "title": payload.get("title") or (("Précision : " if to == "precision" else "") + p.text)[:300],
                           "description": p.text, "responsible_id": payload.get("responsible_id") or p.responsible_id,
                           "company_id": payload.get("company_id") or p.company_id, "lot_id": p.lot_id,
                           "due_date": payload.get("due_date") or (p.due_date.isoformat() if p.due_date else None),
                           "source_kind": "reunion", "source_id": p.id, "source_label": label}, request, user, db)
        p.action_id, p.kind = a["id"], "precision" if to == "precision" else "action"
    elif to in ("observation", "reserve"):
        if p.observation_id:
            raise HTTPException(409, "Ce point est déjà relié à une observation.")
        if to == "reserve" and not (payload.get("reason") or "").strip():
            raise HTTPException(422, "Justifiez la qualification en réserve.")
        o = create_observation({"project_id": p.project_id, "title": payload.get("title") or p.text[:300], "description": p.text,
                                "kind": "reserve" if to == "reserve" else (payload.get("kind") or "observation"), "lot_id": p.lot_id,
                                "company_id": payload.get("company_id") or p.company_id, "responsible_id": payload.get("responsible_id") or p.responsible_id,
                                "due_date": payload.get("due_date") or (p.due_date.isoformat() if p.due_date else None),
                                "location_text": payload.get("location_text"), "source_kind": "reunion", "source_id": p.id}, request, user, db)
        if to == "reserve":
            ob = db.get(Observation, o["id"])
            co.obs_event(db, ob, actor=user, kind="qualification", comment=f"Qualifiée en réserve depuis {label} – {payload['reason']}")
        p.observation_id, p.kind = o["id"], "observation"
    elif to in ("decision", "suivi"):
        p.kind = to
        if to == "decision":
            p.status, p.resolved_at = "resolu", utcnow()
    else:
        raise HTTPException(422, "Conversion inconnue.")
    p.version += 1
    record_change(db, p, "update", user, {"conversion": to})
    db.commit()
    return point_out(db, p, _names(db, user.agency_id))


@router.post("/meetings/{eid}/carry-over")
def carry_over(eid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Reprend dans cette réunion les points non résolus de la réunion précédente de la même opération,
    sans doublon (un point reporté garde son origine ; un point déjà repris n'est pas recopié)."""
    e = get_owned(db, Event, eid, user)
    if not e.project_id:
        raise HTTPException(422, "Rattachez la réunion à une opération.")
    prev = (scoped_query(db, Event, user).filter(Event.project_id == e.project_id, Event.start < e.start, Event.id != e.id,
                                                 Event.kind.in_(list(MEETING_KINDS)))
            .order_by(Event.start.desc()).all())
    prev = next((x for x in prev if db.query(MeetingPoint).filter(MeetingPoint.event_id == x.id, MeetingPoint.deleted.is_(False)).count()), None)
    if not prev:
        return {"carried": 0, "message": "Aucune réunion précédente avec des points pour cette opération."}
    meeting_points(prev.id, user, db)  # met à jour l'état des points liés à des actions terminées / réserves levées
    existing = {p.origin_id or p.id for p in db.query(MeetingPoint).filter(MeetingPoint.event_id == e.id, MeetingPoint.deleted.is_(False))}
    n = db.query(MeetingPoint).filter(MeetingPoint.event_id == e.id).count()
    carried = 0
    for p in db.query(MeetingPoint).filter(MeetingPoint.event_id == prev.id, MeetingPoint.status == "ouvert", MeetingPoint.deleted.is_(False))\
            .order_by(MeetingPoint.number):
        origin = p.origin_id or p.id
        if origin in existing:
            continue
        n += 1
        create_obj(db, MeetingPoint, {"project_id": e.project_id, "event_id": e.id, "origin_id": origin, "carried_from_event_id": prev.id,
                                      "number": n, "text": p.text, "kind": p.kind, "status": "ouvert", "lot_id": p.lot_id,
                                      "company_id": p.company_id, "responsible_id": p.responsible_id, "due_date": p.due_date,
                                      "action_id": p.action_id, "observation_id": p.observation_id}, user)
        p.status = "reporte"
        p.version += 1
        carried += 1
    audit(db, user, "report_points", "events", e.id, f"{carried} point(s) reporté(s) depuis « {prev.title} »", request,
          project_id=e.project_id, module="agenda")
    db.commit()
    return {"carried": carried, "from": prev.title}


ACTION_HINTS = re.compile(r"(?i)\b(doit|doivent|devra|devront|à faire|a faire|à reprendre|reprendre|transmettre|fournir|envoyer|vérifier|"
                          r"verifier|corriger|compléter|completer|prévoir|prevoir|relancer|remplacer|réaliser|realiser)\b")
DEADLINE = re.compile(r"(?i)\b(?:pour le|avant le|d'ici le|au plus tard le)\s+(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?")


@router.post("/meetings/{eid}/extract")
def extract_points(eid: str, payload: dict = Body(default={}), user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Propositions de points d'action extraites du texte du compte rendu (règles explicables). RIEN n'est créé :
    chaque proposition est relue puis ajoutée par l'utilisateur."""
    e = get_owned(db, Event, eid, user)
    text = payload.get("text") or e.minutes or ""
    companies = {c.name.lower(): c.id for c in db.query(Company).filter(Company.agency_id == user.agency_id)}
    out = []
    for raw in re.split(r"\n+|(?<=[.;])\s+(?=[A-ZÉÈÀ0-9])", text):
        line = raw.strip(" -•\t")
        if len(line) < 8 or not ACTION_HINTS.search(line):
            continue
        m = DEADLINE.search(line)
        due = None
        if m:
            y = int(m.group(3)) if m.group(3) else date.today().year
            y = y + 2000 if y < 100 else y
            try:
                due = date(y, int(m.group(2)), int(m.group(1))).isoformat()
            except ValueError:
                due = None
        comp = next((cid for name, cid in companies.items() if name and name in line.lower()), None)
        out.append({"text": line[:500], "kind": "action", "due_date": due, "company_id": comp,
                    "reason": "Verbe d'action détecté" + (" ; échéance lue dans le texte" if due else "") + (" ; entreprise citée" if comp else "")})
    return {"proposals": out[:60], "note": "Propositions à relire : rien n'est enregistré tant que vous ne les ajoutez pas."}


# ======================================================================================== DOCUMENTS : CIRCULATION ET VERSIONS
@router.get("/documents/{did}/circulation")
def document_circulation(did: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Tout ce qui concerne la circulation d'un document : versions (en vigueur / remplacées), transmissions, tâches, réserves."""
    d = get_owned(db, Document, did, user)
    names = _names(db, user.agency_id)
    versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.deleted.is_(False)).order_by(DocumentVersion.number).all()
    items = db.query(TransmittalItem).filter(TransmittalItem.document_id == d.id, TransmittalItem.deleted.is_(False)).all()
    tr = []
    for it in items:
        t = db.get(Transmittal, it.transmittal_id)
        if t and not t.deleted:
            tr.append({"id": t.id, "number": t.number, "subject": t.subject, "status": t.status, "issued_at": t.issued_at.isoformat() if t.issued_at else None,
                       "version_number": it.version_number, "purpose": it.purpose, "obsolete": it.version_number < (d.current_version or 1)})
    actions = [{"id": a.id, "title": a.title, "status": a.status} for a in db.query(Action).filter(Action.deleted.is_(False))
               .filter(Action.agency_id == user.agency_id) if d.id in (a.document_ids or [])]
    obs = [{"id": o.id, "ref": co.obs_ref(o), "title": o.title, "status": o.status, "version": (o.anchor or {}).get("version_number")}
           for o in db.query(Observation).filter(Observation.agency_id == user.agency_id, Observation.deleted.is_(False))
           if (o.anchor or {}).get("document_id") == d.id]
    return {"document": {"id": d.id, "name": d.name, "status": d.status, "revision": d.revision, "current_version": d.current_version,
                         "validity": document_validity(d)},
            "versions": [{"number": v.number, "revision": v.revision, "filename": v.filename, "author": names.get(v.updated_by),
                          "at": v.created_at.isoformat(), "comment": v.comment, "change_summary": v.change_summary,
                          "validity": "en_vigueur" if v.number == d.current_version else "remplacee"} for v in versions],
            "transmittals": tr, "actions": actions, "observations": obs}


def document_validity(d: Document) -> str:
    if d.replaced_by_id:
        return "obsolete"
    if d.status in ("a_corriger",):
        return "a_mettre_a_jour"
    if d.status in ("valide", "diffuse"):
        return "valide"
    return "en_vigueur"


@router.get("/documents/{did}/compare")
def compare_versions(did: str, a: int, b: int, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Comparaison du texte extrait de deux versions (lignes ajoutées et supprimées) : possible pour les formats dont le texte est lisible."""
    import difflib

    d = get_owned(db, Document, did, user)
    va = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == a).first()
    vb = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == b).first()
    if not va or not vb:
        raise HTTPException(404, "Version introuvable.")
    if not (va.text and vb.text):
        return {"comparable": False, "message": "Le texte de ces versions n'est pas lisible (plan, image…) : comparez-les visuellement côte à côte."}
    la, lb = va.text.splitlines(), vb.text.splitlines()
    diff = [ln for ln in difflib.unified_diff(la, lb, lineterm="", n=1) if not ln.startswith(("---", "+++"))]
    return {"comparable": True, "added": len([x for x in diff if x.startswith("+")]), "removed": len([x for x in diff if x.startswith("-")]),
            "diff": diff[:800], "truncated": len(diff) > 800}


@router.post("/documents/{did}/replace-by")
def mark_replaced(did: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Signale qu'un autre document remplace celui-ci (document obsolète, jamais présenté comme la référence actuelle)."""
    d = get_owned(db, Document, did, user)
    new = get_owned(db, Document, payload.get("document_id"), user) if payload.get("document_id") else None
    if new and new.id == d.id:
        raise HTTPException(422, "Un document ne peut pas se remplacer lui-même.")
    before = d.replaced_by_id
    d.replaced_by_id = new.id if new else None
    d.version += 1
    record_change(db, d, "update", user, {"replaced_by_id": {"avant": before, "apres": d.replaced_by_id}})
    audit(db, user, "document_remplace", "documents", d.id, f"« {d.name} » " + (f"remplacé par « {new.name} »" if new else "n'est plus marqué remplacé"),
          request, project_id=d.project_id, module="documents")
    db.commit()
    return {"ok": True, "validity": document_validity(d)}


# ======================================================================================== TABLEAU DE BORD DE COORDINATION
@router.get("/coordination/overview")
def coordination_overview(project_id: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Ce qui doit être fait, par qui, pour quand ; ce qui est bloqué, attend une réponse ou une validation — par opération
    et par collaborateur. Chaque bloc respecte les droits de l'utilisateur."""
    co.run_reminders(db, user)
    today = date.today()
    horizon = today + timedelta(days=14)
    names = _names(db, user.agency_id)
    acts = scoped_query(db, Action, user)
    obs = scoped_query(db, Observation, user)
    trs = _visible_transmittals(db, user)  # audit de mission B19 : mêmes règles que la liste
    docs = scoped_query(db, Document, user)
    if project_id:
        acts, obs, trs, docs = (acts.filter(Action.project_id == project_id), obs.filter(Observation.project_id == project_id),
                                trs.filter(Transmittal.project_id == project_id), docs.filter(Document.project_id == project_id))
    acts, obs, trs = acts.all(), obs.all(), trs.all()
    open_acts = [a for a in acts if a.status in co.TASK_OPEN]
    small = lambda a: {"id": a.id, "title": a.title, "due_date": a.due_date.isoformat() if a.due_date else None, "status": a.status,  # noqa: E731
                       "responsible": names.get(a.responsible_id), "project": _proj_label(db, a.project_id), "priority": a.priority}
    tr_wait = []
    for t in trs:
        if t.status in ("emis", "en_cours"):
            pend = db.query(TransmittalRecipient).filter(TransmittalRecipient.transmittal_id == t.id, TransmittalRecipient.role == "destinataire",
                                                         ~TransmittalRecipient.state.in_(sorted(co.RECIPIENT_DONE))).count()
            if pend:
                tr_wait.append({"id": t.id, "number": t.number, "subject": t.subject, "pending": pend, "due_date": t.due_date.isoformat() if t.due_date else None,
                                "overdue": bool(t.due_date and t.due_date < today), "project": _proj_label(db, t.project_id)})
    see_docs = module_level(user, "documents") != "none"  # audit de mission T01 : module Documents fermé → aucun nom de document
    received = [{"id": d.id, "name": d.name, "from": (d.linked or {}).get("from_external"), "at": d.created_at.isoformat()}
                for d in docs.filter(Document.created_at >= utcnow() - timedelta(days=7)).order_by(Document.created_at.desc()).limit(15)] if see_docs else []
    to_validate = ([{"id": d.id, "name": d.name, "status": d.status} for d in docs.filter(Document.status.in_(["a_verifier", "attente_validation"])).limit(50)]
                   if see_docs else [])
    obs_groups = {"ouvertes": [o for o in obs if o.status in ("constatee", "enregistree", "qualifiee", "attribuee", "notifiee")],
                  "en_traitement": [o for o in obs if o.status in ("intervention_programmee", "correction_en_cours", "rouverte")],
                  "a_verifier": [o for o in obs if o.status == "correction_declaree"],
                  "levees": [o for o in obs if o.status in ("levee", "close")]}
    deadlines = sorted([{"kind": "tache", "id": a.id, "label": a.title, "date": a.due_date.isoformat(), "who": names.get(a.responsible_id)}
                        for a in open_acts if a.due_date and today <= a.due_date <= horizon] +
                       [{"kind": "reserve", "id": o.id, "label": f"{co.obs_ref(o)} {o.title}", "date": o.due_date.isoformat(), "who": names.get(o.responsible_id)}
                        for o in obs if o.status in co.OBS_OPEN and o.due_date and today <= o.due_date <= horizon] +
                       [{"kind": "transmission", "id": t["id"], "label": f"{t['number']} {t['subject']}", "date": t["due_date"], "who": None}
                        for t in tr_wait if t["due_date"] and today.isoformat() <= t["due_date"] <= horizon.isoformat()], key=lambda x: x["date"])
    mine = [a for a in open_acts if a.responsible_id == user.id or user.id in (a.assignees or [])]
    to_me = [a for a in acts if a.status == "a_valider" and a.validator_id == user.id]
    late = sorted((a for a in open_acts if a.due_date and a.due_date < today), key=lambda a: a.due_date)
    blocked = [a for a in open_acts if a.status == "bloquee"]
    orphan = [a for a in open_acts if not a.responsible_id]
    cap = 50  # listes abrégées (l'écran en montre 8) ; les totaux exacts sont dans « compteurs »
    out = {
        "compteurs": {"mes_taches": len(mine), "a_valider_par_moi": len(to_me), "taches_en_retard": len(late), "taches_bloquees": len(blocked),
                      "taches_sans_responsable": len(orphan), "transmissions_en_attente": len(tr_wait)},
        "mes_taches": [small(a) for a in mine[:cap]],
        "a_valider_par_moi": [small(a) for a in to_me[:cap]],
        "taches_en_retard": [small(a) for a in late[:cap]],
        "taches_bloquees": [small(a) | {"reason": a.blocked_reason} for a in blocked[:cap]],
        "taches_sans_responsable": [small(a) for a in orphan[:cap]],
        "transmissions_en_attente": tr_wait, "documents_recus": received, "documents_a_valider": to_validate,
        "reserves": {k: len(v) for k, v in obs_groups.items()},
        "reserves_a_verifier": [{"id": o.id, "ref": co.obs_ref(o), "title": o.title, "project": _proj_label(db, o.project_id)} for o in obs_groups["a_verifier"][:cap]],
        "echeances": deadlines[:40],
    }
    if not project_id:
        by_project: dict = {}
        for a in open_acts:
            r = by_project.setdefault(a.project_id, {"project": _proj_label(db, a.project_id) or "Hors opération", "taches": 0, "retard": 0, "bloquees": 0,
                                                    "reserves_ouvertes": 0, "transmissions": 0})
            r["taches"] += 1
            r["retard"] += int(bool(a.due_date and a.due_date < today))
            r["bloquees"] += int(a.status == "bloquee")
        for o in obs:
            if o.status in co.OBS_OPEN:
                by_project.setdefault(o.project_id, {"project": _proj_label(db, o.project_id), "taches": 0, "retard": 0, "bloquees": 0,
                                                     "reserves_ouvertes": 0, "transmissions": 0})["reserves_ouvertes"] += 1
        tr_pid = {x.id: x.project_id for x in trs}
        for t in tr_wait:
            pid = tr_pid.get(t["id"])
            by_project.setdefault(pid, {"project": t["project"] or "Hors opération", "taches": 0, "retard": 0, "bloquees": 0,
                                        "reserves_ouvertes": 0, "transmissions": 0})["transmissions"] += 1
        by_user: dict = {}
        for a in open_acts:
            if not a.responsible_id:
                continue
            r = by_user.setdefault(a.responsible_id, {"user": names.get(a.responsible_id, "—"), "taches": 0, "retard": 0, "a_valider": 0})
            r["taches"] += 1
            r["retard"] += int(bool(a.due_date and a.due_date < today))
        for a in acts:
            if a.status == "a_valider" and a.validator_id:
                by_user.setdefault(a.validator_id, {"user": names.get(a.validator_id, "—"), "taches": 0, "retard": 0, "a_valider": 0})["a_valider"] += 1
        out["par_operation"] = [{"project_id": k, **v} for k, v in by_project.items()]
        out["par_collaborateur"] = [{"user_id": k, **v} for k, v in by_user.items()]
    return out


@router.get("/coordination/weekly")
def weekly_summary(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Bilan hebdomadaire PROPOSÉ (règles, à relire) : ce qui a été fait, ce qui reste, ce qui bloque."""
    check_project_access(db, user, project_id)
    since = utcnow() - timedelta(days=7)
    acts = scoped_query(db, Action, user).filter(Action.project_id == project_id).all()
    obs = scoped_query(db, Observation, user).filter(Observation.project_id == project_id).all()
    today = date.today()
    done = [a for a in acts if a.closed_at and (a.closed_at if a.closed_at.tzinfo else a.closed_at.replace(tzinfo=timezone.utc)) >= since]
    late = [a for a in acts if a.status in co.TASK_OPEN and a.due_date and a.due_date < today]
    blocked = [a for a in acts if a.status == "bloquee"]
    lifted = [o for o in obs if o.verified_at and o.verification_result == "acceptee"
              and (o.verified_at if o.verified_at.tzinfo else o.verified_at.replace(tzinfo=timezone.utc)) >= since]
    lines = [f"# Bilan de la semaine – {_proj_label(db, project_id)}", "",
             f"- Tâches terminées : {len(done)}" + (" (" + "; ".join(a.title for a in done[:8]) + ")" if done else ""),
             f"- Tâches en retard : {len(late)}" + (" (" + "; ".join(a.title for a in late[:8]) + ")" if late else ""),
             f"- Tâches bloquées : {len(blocked)}" + (" (" + "; ".join(f'{a.title} – {a.blocked_reason}' for a in blocked[:5]) + ")" if blocked else ""),
             f"- Réserves levées : {len(lifted)}", f"- Réserves ouvertes : {len([o for o in obs if o.status in co.OBS_OPEN])}", "",
             "_Bilan proposé à partir des données de l'application : à relire avant diffusion._"]
    return {"text": "\n".join(lines)}
