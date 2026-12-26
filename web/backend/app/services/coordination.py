"""Coordination : circuit documentaire, bordereaux, actions (tâches), observations et réserves, réunions.

Règles communes :
- chaque changement de statut est historisé (journal d'activité scellé + historique propre de la réserve) ;
- un commentaire ne change jamais un statut ; un accusé de réception n'est pas une validation ;
- les décisions qui engagent (validation, levée de réserve, clôture) sont réservées aux personnes habilitées ;
- les libellés des statuts et des catégories sont configurables par l'agence (les codes restent stables).
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy import update as sql_update
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import Observation, ObservationEvent, ShareLink, Transmittal, User
from . import settings_store

# ------------------------------------------------------------------ statuts et catégories (codes stables, libellés configurables)
DOC_STATUSES = {
    "travail": "Document de travail", "brouillon": "Brouillon", "en_preparation": "En préparation", "a_verifier": "À vérifier",
    "attente_validation": "En attente de validation", "transmis": "Transmis", "en_traitement": "En cours de traitement",
    "a_corriger": "À corriger", "corrige": "Corrigé", "valide": "Validé", "refuse": "Refusé", "diffuse": "Diffusé", "archive": "Archivé",
}
DOC_DECISION_STATUSES = {"valide", "refuse", "diffuse", "archive"}  # réservés aux personnes habilitées

TASK_STATUSES = {
    "a_faire": "À faire", "a_prendre": "À prendre en charge", "en_cours": "En cours", "attente_info": "En attente d'information",
    "attente_tiers": "En attente d'un tiers", "bloquee": "Bloquée", "a_verifier": "À vérifier", "a_valider": "À valider",
    "terminee": "Terminée", "annulee": "Annulée",
}
TASK_OPEN = set(TASK_STATUSES) - {"terminee", "annulee"}
PRIORITIES = {"basse": "Basse", "normale": "Normale", "haute": "Haute", "urgente": "Urgente"}

OBS_KINDS = {
    "observation": "Observation de chantier", "anomalie": "Anomalie", "non_conformite": "Non-conformité", "reserve": "Réserve",
    "reserve_reception": "Réserve de réception", "demande_correction": "Demande de correction", "demande_precision": "Demande de précision",
    "vigilance": "Point de vigilance", "desordre": "Désordre constaté",
}
FORMAL_KINDS = {"reserve", "reserve_reception", "non_conformite"}  # qualification formelle : décision explicite d'un utilisateur
OBS_STATUSES = {
    "constatee": "Constatée", "enregistree": "Enregistrée", "qualifiee": "Qualifiée", "attribuee": "Responsable désigné",
    "notifiee": "Notifiée", "intervention_programmee": "Intervention programmée", "correction_en_cours": "Correction en cours",
    "correction_declaree": "Correction déclarée réalisée", "rouverte": "Réouverte (levée refusée)", "levee": "Levée",
    "close": "Clôturée", "archivee": "Archivée",
}
OBS_OPEN = set(OBS_STATUSES) - {"levee", "close", "archivee"}
OBS_VERIFY = {"levee", "close", "archivee"}  # réservés à la personne habilitée (maîtrise d'œuvre)

RECIPIENT_STATES = {"envoye": "Envoyé", "recu": "Reçu (accusé de réception)", "en_traitement": "En cours de traitement",
                    "precision": "Précision demandée", "refuse": "Refusé", "corrige": "Version corrigée transmise", "termine": "Traitement terminé"}
RECIPIENT_DONE = {"refuse", "corrige", "termine"}
PURPOSES = {"information": "Pour information", "verification": "Pour vérification", "correction": "Pour correction",
            "validation": "Pour validation", "execution": "Pour exécution"}
POINT_KINDS = {"information": "Information", "decision": "Décision", "action": "Action", "observation": "Observation",
               "precision": "Demande de précision", "suivi": "Point à suivre"}


def labels(db: Session, agency_id: str) -> dict:
    """Libellés effectifs (personnalisation de l'agence appliquée) et catégories d'observation actives."""
    cfg = settings_store.get(db, agency_id, "coordination") or {}
    out = {}
    for key, base in (("task_statuses", TASK_STATUSES), ("doc_statuses", DOC_STATUSES), ("obs_kinds", OBS_KINDS),
                      ("obs_statuses", OBS_STATUSES)):
        custom = cfg.get(key) or {}
        out[key] = {k: (custom.get(k) or v) for k, v in base.items()}
    disabled = set(cfg.get("obs_kinds_disabled") or [])
    out["obs_kinds_enabled"] = [k for k in OBS_KINDS if k not in disabled]
    out["priorities"], out["purposes"], out["recipient_states"], out["point_kinds"] = PRIORITIES, PURPOSES, RECIPIENT_STATES, POINT_KINDS
    out["reminder_days"] = int(cfg.get("reminder_days") or 2)
    return out


# ------------------------------------------------------------------ numérotation
def _serialize_numbering(db: Session, model, row_id: str) -> None:
    """Audit de mission B11 : deux créations simultanées lisaient le même plus grand numéro et obtenaient le même
    numéro. Une écriture neutre sur la ligne parente (« SET id = id ») prend son verrou d'écriture jusqu'à la fin de la
    transaction : la seconde création attend la première, puis lit son numéro. Portable : verrou de ligne sous
    PostgreSQL, verrou d'écriture de la base sous SQLite. Pas d'index unique en base : les postes hors connexion
    numérotent localement et la synchronisation échouerait sur un doublon (numérotation hors ligne inchangée)."""
    tbl = model.__table__
    values = {"id": tbl.c.id}
    if "updated_at" in tbl.c:  # pas de date de modification : la ligne n'est pas modifiée
        values["updated_at"] = tbl.c.updated_at
    db.execute(sql_update(tbl).where(tbl.c.id == row_id).values(**values).execution_options(synchronize_session=False))


def next_transmittal_number(db: Session, agency_id: str) -> str:
    """Numéro suivant d'après le plus grand numéro de l'année (audit de mission B11 : « nombre + 1 » redonnait un numéro
    existant après une suppression définitive). Lecture numérique : « BT-2026-10000 » suit « BT-2026-9999 »."""
    from ..models import Agency

    _serialize_numbering(db, Agency, agency_id)
    year = date.today().year
    prefix = f"BT-{year}-"
    nums = [int(x[len(prefix):]) for (x,) in db.query(Transmittal.number).filter(Transmittal.agency_id == agency_id,
                                                                                  Transmittal.number.like(f"{prefix}%"))
            if x and x[len(prefix):].isdigit()]
    return f"{prefix}{max(nums, default=0) + 1:04d}"


def next_observation_number(db: Session, agency_id: str, project_id: str) -> int:
    from ..models import Project

    _serialize_numbering(db, Project, project_id)
    m = db.query(func.max(Observation.number)).filter(Observation.agency_id == agency_id, Observation.project_id == project_id).scalar()
    return int(m or 0) + 1


def obs_ref(o: Observation) -> str:
    prefix = "R" if o.kind in ("reserve", "reserve_reception") else "O"
    return f"{prefix}-{o.number:03d}"


# ------------------------------------------------------------------ liens de partage
def new_share(db: Session, *, agency_id: str, project_id: str | None, kind: str, target_id: str, label: str, days: int,
              permissions: dict, created_by: str | None) -> tuple[ShareLink, str]:
    """Crée un lien d'accès externe. Le jeton n'est renvoyé qu'une fois ; seule son empreinte est conservée."""
    token = secrets.token_urlsafe(32)
    link = ShareLink(agency_id=agency_id, project_id=project_id, kind=kind, target_id=target_id, label=label[:300],
                     token_hash=hash_token(token), permissions=permissions, created_by=created_by,
                     expires_at=utcnow() + timedelta(days=max(1, min(days, 180))), version=1)
    db.add(link)
    db.flush()
    return link, token


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def share_state(link: ShareLink | None) -> dict | None:
    if not link:
        return None
    now = datetime.now(timezone.utc)
    exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
    state = "revoque" if link.revoked_at else ("expire" if exp < now else "actif")
    return {"id": link.id, "state": state, "expires_at": exp.isoformat(), "revoked_at": link.revoked_at.isoformat() if link.revoked_at else None,
            "last_access_at": link.last_access_at.isoformat() if link.last_access_at else None, "access_count": link.access_count,
            "permissions": link.permissions}


# ------------------------------------------------------------------ historique des observations / réserves
def obs_event(db: Session, o: Observation, *, actor: User | None, actor_label: str | None = None, kind: str,
              to_status: str | None = None, comment: str | None = None, document_ids: list | None = None, external: bool = False) -> None:
    db.add(ObservationEvent(agency_id=o.agency_id, observation_id=o.id, project_id=o.project_id, actor_id=getattr(actor, "id", None),
                            actor_label=(actor_label or getattr(actor, "full_name", None) or "Système")[:200], kind=kind,
                            from_status=o.status, to_status=to_status, comment=comment, document_ids=document_ids or [],
                            external=external, version=1))


def similar_observations(db: Session, o: Observation, limit: int = 5) -> list[dict]:
    """Observations proches (même projet), pour signaler les doublons possibles — simple proposition."""
    from ai.document_analysis.comparator import similarity

    rows = db.query(Observation).filter(Observation.agency_id == o.agency_id, Observation.project_id == o.project_id,
                                        Observation.id != o.id, Observation.deleted.is_(False)).all()
    scored = []
    for x in rows:
        s = similarity(f"{o.title} {o.description or ''} {o.room or ''}", f"{x.title} {x.description or ''} {x.room or ''}")
        if s >= 0.45:
            scored.append({"id": x.id, "ref": obs_ref(x), "title": x.title, "status": x.status, "score": round(s, 2)})
    return sorted(scored, key=lambda r: r["score"], reverse=True)[:limit]


# ------------------------------------------------------------------ rappels regroupés (une notification par jour et par personne)
def run_reminders(db: Session, user: User) -> int:
    """Échéances proches, retards et réponses attendues : regroupés en une notification par jour et par personne."""
    from ..models import Action, TransmittalRecipient
    from .collab import notify

    key = f"rappels:{user.id}"
    today = date.today()
    state = settings_store.get(db, user.agency_id, key) or {}
    if state.get("date") == today.isoformat():
        return 0
    days = labels(db, user.agency_id)["reminder_days"]
    mine = db.query(Action).filter(Action.agency_id == user.agency_id, Action.deleted.is_(False), Action.status.in_(sorted(TASK_OPEN)),
                                   Action.responsible_id == user.id).all()
    late = [a for a in mine if a.due_date and a.due_date < today]
    soon = [a for a in mine if a.due_date and today <= a.due_date <= today + timedelta(days=days)]
    to_validate = db.query(Action).filter(Action.agency_id == user.agency_id, Action.deleted.is_(False), Action.status == "a_valider",
                                          Action.validator_id == user.id).count()
    obs_late = db.query(Observation).filter(Observation.agency_id == user.agency_id, Observation.deleted.is_(False),
                                            Observation.responsible_id == user.id, Observation.status.in_(sorted(OBS_OPEN)),
                                            Observation.due_date.isnot(None), Observation.due_date < today).count()
    waiting = (db.query(TransmittalRecipient).join(Transmittal, Transmittal.id == TransmittalRecipient.transmittal_id)
               .filter(Transmittal.agency_id == user.agency_id, Transmittal.sender_id == user.id, Transmittal.deleted.is_(False),
                       Transmittal.status.in_(["emis", "en_cours"]), Transmittal.due_date.isnot(None), Transmittal.due_date < today,
                       ~TransmittalRecipient.state.in_(sorted(RECIPIENT_DONE)), TransmittalRecipient.role == "destinataire").count())
    parts = []
    if late:
        parts.append(f"{len(late)} tâche(s) en retard")
    if soon:
        parts.append(f"{len(soon)} échéance(s) dans les {days} jours")
    if to_validate:
        parts.append(f"{to_validate} tâche(s) à valider")
    if obs_late:
        parts.append(f"{obs_late} réserve(s) ou observation(s) dont l'échéance est dépassée")
    if waiting:
        parts.append(f"{waiting} réponse(s) de transmission en retard")
    settings_store.put(db, user.agency_id, key, {"date": today.isoformat()})
    if not parts:
        db.commit()
        return 0
    notify(db, user.agency_id, {user.id}, kind="rappel", title="Rappel du jour : " + ", ".join(parts), link="/taches?vue=retard",
           level="urgent" if late or obs_late else "action")
    db.commit()
    return 1


def transmittal_visible(db: Session, user, t) -> bool:
    """Un bordereau sans projet n'est visible que de son émetteur, de ses destinataires internes et des administrateurs
    (audit de mission B06). Un bordereau d'opération suit les droits de l'opération (contrôlés ailleurs)."""
    from ..models import TransmittalRecipient

    if t.project_id or user.role == "admin" or t.sender_id == user.id:
        return True
    return db.query(TransmittalRecipient.id).filter(TransmittalRecipient.transmittal_id == t.id, TransmittalRecipient.user_id == user.id,
                                                    TransmittalRecipient.deleted.is_(False)).first() is not None
