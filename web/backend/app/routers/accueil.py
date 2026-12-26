"""Accueil (1.10, refonte étape 3) : synthèse sans surcharge, disposition personnelle, premier démarrage guidé (lot 4).

Tous les chiffres sont calculés sur les données réelles de l'agence, dans le périmètre de la personne connectée (opérations
auxquelles elle a accès). Aucun chiffre n'est estimé ni complété : un indicateur indisponible est signalé comme tel.
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..crud import audit, scoped_query
from ..db import get_db
from ..models import Action, Agency, Document, Project, User
from ..security import check_project_access, get_current_user, module_level, require
from ..services import coordination as co
from ..services import settings_store
from ..config import get_settings

router = APIRouter(prefix="/api", tags=["accueil"])

# Blocs de l'accueil. « principal » : visibles d'emblée ; les autres sont les vues détaillées, ouvertes à la demande.
BLOCKS = {
    "projets": "Projets actifs", "urgences": "Tâches par urgence", "charge": "Charge par collaborateur", "activite": "Activité récente",
    "coordination": "Coordination", "economie": "Économie", "synthese_jour": "Synthèse du jour", "alertes": "Alertes",
    "budgets": "Budgets", "meteo": "Météo des chantiers", "rendez_vous": "Prochains rendez-vous", "devis": "Devis en attente",
    "planning": "Tâches du planning",
}
DEFAULT_MAIN = ["projets", "urgences", "charge", "activite"]


def _can_read(user: User, module: str) -> bool:
    return module_level(user, module) in ("read", "write", "full")


@router.get("/dashboard/synthese")
def synthese(project_id: str | None = None, me: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Tâches ouvertes classées par urgence et charge par collaborateur (responsable désigné), sur les opérations visibles."""
    if project_id:
        check_project_access(db, me, project_id)
    if not _can_read(me, "planning"):
        return {"available": False, "reason": "Les tâches ne font pas partie de vos accès.", "counts": None, "urgences": None, "charge": None}
    today = date.today()
    week = today + timedelta(days=7)
    qy = scoped_query(db, Action, me).filter(Action.status.in_(sorted(co.TASK_OPEN)))
    if project_id:
        qy = qy.filter(Action.project_id == project_id)
    rows = qy.order_by(Action.due_date.is_(None), Action.due_date, Action.created_at).limit(5000).all()
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == me.agency_id)}
    codes = {p.id: p.code for p in scoped_query(db, Project, me)}
    groups: dict[str, list] = {"retard": [], "semaine": [], "plus_tard": [], "sans_echeance": []}
    for a in rows:
        g = "sans_echeance" if not a.due_date else "retard" if a.due_date < today else "semaine" if a.due_date <= week else "plus_tard"
        groups[g].append(a)
    light = lambda a: {"id": a.id, "title": a.title, "status": a.status, "priority": a.priority,  # noqa: E731
                       "due_date": a.due_date.isoformat() if a.due_date else None, "project": codes.get(a.project_id),
                       "responsible_name": names.get(a.responsible_id)}
    prio = {"urgente": 0, "haute": 1, "normale": 2, "basse": 3}
    urgences = {g: {"n": len(lst), "items": [light(a) for a in sorted(lst, key=lambda a: (a.due_date or week, prio.get(a.priority, 2)))[:8]]}
                for g, lst in groups.items()}
    # charge : tâches ouvertes dont la personne est responsable (toutes les personnes actives de l'agence apparaissent)
    load: dict[str, dict] = {}
    for u in db.query(User).filter(User.agency_id == me.agency_id, User.deleted.is_(False), User.active.is_(True)).order_by(User.full_name):
        load[u.id] = {"user_id": u.id, "name": u.full_name, "ouvertes": 0, "retard": 0, "semaine": 0, "bloquees": 0}
    unassigned = 0
    for a in rows:
        x = load.get(a.responsible_id)
        if not x:
            unassigned += 1
            continue
        x["ouvertes"] += 1
        x["retard"] += 1 if a.due_date and a.due_date < today else 0
        x["semaine"] += 1 if a.due_date and today <= a.due_date <= week else 0
        x["bloquees"] += 1 if a.status == "bloquee" else 0
    charge = sorted(load.values(), key=lambda x: (-x["ouvertes"], x["name"]))
    counts = {"ouvertes": len(rows), "retard": len(groups["retard"]), "semaine": len(groups["semaine"]),
              "bloquees": sum(1 for a in rows if a.status == "bloquee"),
              "a_valider_moi": sum(1 for a in rows if a.status == "a_valider" and a.validator_id == me.id)}
    return {"available": True, "counts": counts, "urgences": urgences, "charge": charge, "sans_responsable": unassigned,
            "perimetre": "Opérations auxquelles vous avez accès."}


# ------------------------------------------------------------------------------------------------- disposition personnelle
def _layout(user: User) -> dict:
    saved = (user.preferences or {}).get("accueil") or {}
    main = [b for b in saved.get("principal", DEFAULT_MAIN) if b in BLOCKS]
    return {"principal": main, "blocs": BLOCKS, "defaut": DEFAULT_MAIN}


@router.get("/me/accueil")
def get_layout(user: User = Depends(get_current_user)):
    if str(user.id).startswith("guest:"):
        raise HTTPException(403, "Réservé aux comptes de l'agence.")
    return _layout(user)


@router.put("/me/accueil")
def put_layout(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Blocs visibles d'emblée sur l'accueil, dans l'ordre choisi. Les autres restent dans les vues détaillées."""
    if str(user.id).startswith("guest:"):
        raise HTTPException(403, "Réservé aux comptes de l'agence.")
    main = payload.get("principal")
    # audit de mission B32 : un élément non textuel ({"x": 1}) levait TypeError au test d'appartenance (erreur 500)
    if (not isinstance(main, list) or not all(isinstance(b, str) for b in main) or len(main) > len(BLOCKS)
            or any(b not in BLOCKS for b in main) or len(set(main)) != len(main)):
        raise HTTPException(422, "Disposition invalide : blocs inconnus ou en double.")
    u = db.get(User, user.id)
    u.preferences = {**(u.preferences or {}), "accueil": {"principal": main}}
    db.commit()
    return _layout(u)


# ------------------------------------------------------------------------------------- lot 4 : premier démarrage guidé
def _admin(user: User) -> User:
    if user.role != "admin" or str(user.id).startswith("guest:"):
        raise HTTPException(403, "La liste de démarrage est réservée aux administrateurs.")
    return user


def _last_backup(at) -> str:
    d = str(at)[:10]
    return f"Dernière sauvegarde le {d[8:10]}/{d[5:7]}/{d[0:4]}." if len(d) == 10 else "Une sauvegarde a été réalisée."


def _steps(db: Session, user: User) -> list[dict]:
    ag = db.get(Agency, user.agency_id)
    vat = (settings_store.get(db, user.agency_id, "facturation") or {}).get("vat_number")
    missing = [lbl for lbl, v in (("nom", ag.name), ("adresse", ag.address), ("n° de TVA", vat)) if not (v or "").strip()]
    others = db.query(User).filter(User.agency_id == user.agency_id, User.deleted.is_(False), User.active.is_(True), User.id != user.id).count()
    projects = db.query(Project).filter(Project.agency_id == user.agency_id, Project.deleted.is_(False)).count()
    docs = db.query(Document).filter(Document.agency_id == user.agency_id, Document.deleted.is_(False)).count()
    backup = settings_store.get(db, user.agency_id, "backup") or {}
    folder = get_settings().backups_dir / user.agency_id
    has_backup = bool(backup.get("last_backup_at")) or (folder.exists() and any(folder.glob("*.zip")))
    return [
        {"id": "identite", "label": "Identité de l'agence (nom, adresse, n° de TVA)", "done": not missing, "link": "/parametres?onglet=agence",
         "detail": "Complète." if not missing else "À compléter : " + ", ".join(missing) + "."},
        {"id": "collaborateur", "label": "Au moins un collaborateur en plus de l'administrateur", "done": others > 0, "link": "/equipe",
         "detail": f"{others} autre(s) compte(s) actif(s)."},
        {"id": "projet", "label": "Un premier projet", "done": projects > 0, "link": "/projets", "detail": f"{projects} projet(s)."},
        {"id": "document", "label": "Un premier document déposé", "done": docs > 0, "link": "/documents", "detail": f"{docs} document(s)."},
        {"id": "sauvegarde", "label": "Une sauvegarde de l'agence", "done": has_backup, "link": "/parametres?onglet=sauvegardes",
         "detail": _last_backup(backup.get("last_backup_at")) if backup.get("last_backup_at")
         else ("Une archive est présente." if has_backup else "Aucune sauvegarde réalisée.")},
    ]


@router.get("/demarrage")
def demarrage(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Chaque étape est cochée d'après les données réelles, jamais à la main."""
    _admin(user)
    steps = _steps(db, user)
    return {"steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps),
            "masque": bool((user.preferences or {}).get("demarrage_masque"))}


@router.put("/demarrage")
def demarrage_masquer(payload: dict, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _admin(user)
    u = db.get(User, user.id)
    u.preferences = {**(u.preferences or {}), "demarrage_masque": bool(payload.get("masque"))}
    audit(db, u, "parametre", "users", u.id, "Liste de démarrage " + ("masquée" if payload.get("masque") else "réaffichée"), request)
    db.commit()
    return demarrage(u, db)
