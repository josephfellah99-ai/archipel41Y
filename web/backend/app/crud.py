"""Moteur CRUD générique : isolation par agence, droits, concurrence optimiste,
journal des modifications (historique + synchronisation) et audit."""

import functools
import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import inspect, or_, select
from sqlalchemy import update as sql_update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db, utcnow
from .models import AuditLog, ChangeLog, Document, FeeInvoice, Project, Report, SYNC_MODELS, User
from .security import accessible_project_ids, check_project_access, require

INTERNAL_FIELDS = {"dirty", "base_version", "password_hash"}
# Jamais exportés, ni par l'API, ni par la synchronisation (secret de double authentification, propre au serveur)
SECRET_FIELDS = {"totp_secret", "totp_enabled", "token_hash"}
ENTITY_BY_MODEL = {m: name for name, m in SYNC_MODELS.items()}


def jsonable(value: Any) -> Any:
    # Une valeur non finie (NaN, Infinity) enregistrée avant le contrôle des saisies (audit de mission B01) est
    # présentée comme absente : sans cela, chaque lecture de la ligne échouait (JSON ne connaît pas ces valeurs).
    # La base n'est pas modifiée ; le contrôle d'intégrité signale la ligne.
    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    return value


def to_dict(obj, include_internal: bool = False) -> dict:
    out = {}
    for col in inspect(obj).mapper.column_attrs:
        k = col.key
        if k in SECRET_FIELDS or (not include_internal and k in INTERNAL_FIELDS):
            continue
        out[k] = jsonable(getattr(obj, k))
    return out


def column_names(model) -> set[str]:
    return {c.key for c in inspect(model).column_attrs}


def json_columns(model) -> set[str]:
    """Colonnes JSON : leurs valeurs (dates, décimaux imbriqués…) sont converties avant enregistrement."""
    from sqlalchemy import JSON

    out = set()
    for c in inspect(model).column_attrs:
        t = c.columns[0].type
        if isinstance(t, JSON) or isinstance(getattr(t, "impl", None), JSON) or "JSON" in type(t).__name__.upper():
            out.add(c.key)
    return out


def record_change(db: Session, obj, op: str, user: User | None, changes: dict | None = None) -> None:
    """Journalise une modification. En mode bureau, marque l'objet « à synchroniser »."""
    entity = ENTITY_BY_MODEL.get(type(obj))
    if entity is None:
        return
    if get_settings().mode == "desktop":
        obj.dirty = True
    db.add(
        ChangeLog(
            agency_id=obj.agency_id,
            entity=entity,
            entity_id=obj.id,
            version=obj.version,
            op=op,
            user_id=user.id if user else None,
            changes=jsonable(changes) if changes else None,
        )
    )


ENTITY_MODULES = {
    "projects": "projets", "lots": "projets", "incidents": "projets", "quotes": "devis", "quote_lines": "devis",
    "dpgf_items": "devis", "cctp_requirements": "devis", "comparisons": "devis", "events": "agenda", "tasks": "planning",
    "proposals": "planning", "documents": "documents", "document_versions": "documents", "clients": "annuaire",
    "companies": "annuaire", "finance_entries": "finances", "budget_lines": "finances", "parcel_analyses": "terrain",
    "geo_layers": "terrain", "reports": "rapports", "conversations": "assistant", "users": "equipe", "invitations": "equipe",
    "comments": "equipe", "agencies": "parametres", "settings": "parametres", "notifications": "equipe",
    # ERP et coordination (audit 1.6 : sans module, ces entrées échappaient au filtrage par module du journal)
    "cost_rates": "couts", "external_costs": "couts",
    "fee_contracts": "honoraires", "fee_contract_lines": "honoraires", "fee_amendments": "honoraires", "fee_billing_items": "honoraires",
    "fee_invoices": "honoraires", "fee_payments": "honoraires", "fee_proposals": "commercial", "opportunities": "commercial",
    "time_entries": "temps", "absences": "temps", "mission_phases": "projets", "project_parties": "projets",
    "actions": "projets", "transmittals": "projets", "transmittal_items": "projets", "transmittal_recipients": "projets",
    "share_links": "projets", "observations": "projets", "observation_events": "projets", "observation_photos": "projets",
    "meeting_points": "projets", "document_annotations": "documents",
}


def audit(db: Session, user: User | None, action: str, entity: str | None = None,
          entity_id: str | None = None, summary: str | None = None, request: Request | None = None, *,
          changes: dict | None = None, project_id: str | None = None, result: str = "succes", module: str | None = None) -> AuditLog:
    """Journal d'activité : auteur, date, module, projet, nature, valeurs avant/après, résultat ; entrée chaînée."""
    from .services.journal import redact, seal

    e = AuditLog(
        agency_id=user.agency_id if user else None,
        user_id=user.id if user and not str(user.id).startswith("guest:") else None,
        action=action,
        entity=entity,
        entity_id=entity_id,
        summary=(summary or "")[:2000],
        ip=request.client.host if request and request.client else None,
        module=module or ENTITY_MODULES.get(entity or ""),
        # audit 1.11 : projet retrouvé d'après l'élément quand l'appelant ne le donne pas (pièce d'un envoi, version d'un
        # document, réunion…), sans quoi l'entrée échappait au filtre des projets confidentiels
        project_id=project_id or project_of_entity(db, entity, entity_id),
        changes=redact(jsonable(changes)) if changes else None,
        result=result,
        actor_label=getattr(user, "full_name", None) if user else None,
    )
    db.add(e)
    if e.agency_id:
        seal(db, e)
    return e


# ------------------------------------------------------------------ audit 1.11 : projet d'une entrée du journal
# Colonne de rattachement → table de l'élément parent (les identifiants ne sont pas tous déclarés en clé étrangère)
_PARENT_TABLES = {"document_id": "documents", "transmittal_id": "transmittals", "contract_id": "fee_contracts",
                  "observation_id": "observations", "task_id": "tasks", "action_id": "actions",
                  "invoice_id": "fee_invoices", "quote_id": "quotes", "lot_id": "lots", "opportunity_id": "opportunities"}
_PARENT_KEYS = tuple(_PARENT_TABLES)


@functools.lru_cache(maxsize=1)
def _model_by_table() -> dict:
    from .db import Base

    return {m.class_.__tablename__: m.class_ for m in Base.registry.mappers if hasattr(m.class_, "__tablename__")}


def _project_of_obj(db: Session, obj, depth: int = 0) -> str | None:
    if obj is None:
        return None
    if isinstance(obj, Project):
        return obj.id
    pid = getattr(obj, "project_id", None)
    if pid or depth >= 2:
        return pid
    by_table = _model_by_table()
    for key in _PARENT_KEYS:
        ref = getattr(obj, key, None)
        if not ref:
            continue
        target = by_table.get(_PARENT_TABLES.get(key, ""))
        if target is not None:
            with db.no_autoflush:
                found = _project_of_obj(db, db.get(target, ref), depth + 1)
            if found:
                return found
    return None


def project_of_entity(db: Session, entity: str | None, entity_id: str | None) -> str | None:
    """Projet auquel se rattache l'élément (table, identifiant) d'une entrée du journal, ou None."""
    if not entity or not entity_id:
        return None
    model = _model_by_table().get(entity)
    if model is None:
        return None
    try:
        with db.no_autoflush:
            return _project_of_obj(db, db.get(model, entity_id))
    except Exception:  # noqa: BLE001 — le journal ne doit jamais faire échouer l'action journalisée
        return None


def project_scoped_entities() -> list[str]:
    """Tables dont les éléments se rattachent à un projet (directement ou par leur élément parent)."""
    out = []
    for table, model in _model_by_table().items():
        cols = set(getattr(getattr(model, "__table__", None), "columns", {}).keys()) if hasattr(model, "__table__") else set()
        if "project_id" in cols or cols & set(_PARENT_KEYS):
            out.append(table)
    return sorted(out)


ADMIN_ONLY_ENTITIES = {"users", "invitations", "settings", "agencies"}


def visible_audit_entries(db: Session, user: User, rows: list) -> list:
    """Entrées du journal qu'un utilisateur peut voir (fil d'activité, tableau de bord, fiche d'un collaborateur).

    Mêmes règles que l'historique d'activité : un administrateur voit tout ; les autres ne voient ni les entrées
    d'administration, ni celles d'un module qui leur est fermé, ni les coûts horaires individuels, ni ce qui touche un
    projet qu'ils ne voient pas — y compris une entrée ancienne enregistrée sans projet, dont le projet est retrouvé."""
    from .security import MODULES, module_level

    if user.role == "admin":
        return list(rows)
    allowed = accessible_project_ids(db, user)
    hidden = {m for m in MODULES if module_level(user, m) == "none"}
    no_costs = module_level(user, "couts") == "none"
    out = []
    for a in rows:
        if a.entity in ADMIN_ONLY_ENTITIES:
            continue
        mod = a.module or ENTITY_MODULES.get(a.entity or "")
        if mod in hidden or (no_costs and a.entity == "cost_rates"):
            continue
        if allowed is not None:
            pid = a.project_id or project_of_entity(db, a.entity, a.entity_id)
            if pid and pid not in allowed:
                continue
        out.append(a)
    return out


def _project_of(obj) -> str | None:
    return obj.id if isinstance(obj, Project) else getattr(obj, "project_id", None)


def get_owned(db: Session, model, obj_id: str, user: User, allow_deleted: bool = False):
    obj = db.get(model, obj_id)
    if obj is None or obj.agency_id != user.agency_id or (obj.deleted and not allow_deleted):
        raise HTTPException(404, "Élément introuvable.")
    pid = obj.id if isinstance(obj, Project) else getattr(obj, "project_id", None)
    if pid:
        check_project_access(db, user, pid)
    if isinstance(obj, (Document, Report)):
        check_report_access(db, user, obj)
    return obj


LIST_REFS = {"assignees": "User", "document_ids": "Document", "depends_on": None, "related_ids": "Document", "quote_ids": "Quote"}  # None : même modèle


def check_refs(db: Session, user, model, data: dict) -> None:
    """Toute référence enregistrée (identifiant d'un autre objet) doit désigner un objet EXISTANT de la MÊME agence.
    Appliqué à chaque création et modification : un identifiant d'une autre agence n'est jamais accepté."""
    from . import models as M
    from .services.integrity import REFS

    agency = getattr(user, "agency_id", None)
    cols = model.__table__.columns
    for k, v in data.items():
        if k not in cols or not v:
            continue
        target = None
        values: list = []
        if k in REFS and isinstance(v, str):
            target, values = REFS[k] or model, [v]
        elif k in LIST_REFS and isinstance(v, list):
            target, values = (getattr(M, LIST_REFS[k]) if LIST_REFS[k] else model), [x for x in v if isinstance(x, str) and x]
        elif k == "team" and isinstance(v, list):  # équipe d'un projet : comptes de l'agence seulement (audit de mission B15)
            target, values = M.User, [m["user_id"] for m in v if isinstance(m, dict) and isinstance(m.get("user_id"), str) and m["user_id"]]
        if target is None:
            continue
        for oid in values:
            o = db.get(target, oid)
            if o is None or getattr(o, "agency_id", agency) != agency:
                raise HTTPException(422, f"Référence invalide ({k}) : élément introuvable dans votre agence.")


def create_obj(db: Session, model, data: dict, user: User, request: Request | None = None):
    cols = column_names(model)
    # password_hash n'est jamais présent dans un schéma de formulaire (extra="forbid") : seul le code serveur le fournit
    data = {k: v for k, v in data.items() if k in cols and k not in {"dirty", "base_version", "agency_id", "version"}}
    jcols = json_columns(model)
    data = {k: (jsonable(v) if k in jcols else v) for k, v in data.items()}
    if "project_id" in data and data["project_id"]:
        check_project_access(db, user, data["project_id"], write=True)
    if model is not User:
        check_refs(db, user, model, {k: v for k, v in data.items() if k != "id"})
    obj = model(**data)
    obj.agency_id = user.agency_id
    obj.updated_by = user.id
    obj.version = 1
    db.add(obj)
    db.flush()
    record_change(db, obj, "create", user)
    audit(db, user, "create", ENTITY_BY_MODEL.get(model), obj.id, _label(obj), request, project_id=_project_of(obj),
          changes={k: {"avant": None, "apres": jsonable(v)} for k, v in data.items() if k not in INTERNAL_FIELDS and k != "id"} or None)
    from .services.collab import on_change

    on_change(db, obj, "create", user)
    return obj


def update_obj(db: Session, obj, data: dict, user: User, expected_version: int | None,
               request: Request | None = None):
    conflict = HTTPException(
        409,
        detail={
            "message": "Conflit de modification : cet élément a été modifié entre-temps par un autre utilisateur ou appareil.",
            "current": to_dict(obj),
        },
    )
    if expected_version is not None and expected_version != obj.version:
        raise conflict
    if expected_version is not None:
        # Contrôle ATOMIQUE de la version (audit 1.7, test REL-03) : la comparaison en mémoire ne suffit pas quand deux
        # modifications arrivent en même temps. « UPDATE … SET version = version WHERE version = attendue » verrouille la
        # ligne ; la seconde modification attend, puis ne trouve plus la version attendue → 409, rien n'est écrasé.
        tbl = type(obj).__table__
        res = db.execute(sql_update(tbl).where(tbl.c.id == obj.id, tbl.c.version == expected_version)
                         .values(version=tbl.c.version).execution_options(synchronize_session=False))
        if res.rowcount != 1:
            db.rollback()
            db.refresh(obj)
            conflict.detail["current"] = to_dict(obj)
            raise conflict
    pid0 = obj.id if isinstance(obj, Project) else getattr(obj, "project_id", None)
    if pid0:
        check_project_access(db, user, pid0, write=True)
    cols = column_names(type(obj))
    jcols = json_columns(type(obj))
    if not isinstance(obj, User):
        check_refs(db, user, type(obj), {k: v for k, v in data.items() if k in cols and jsonable(getattr(obj, k)) != jsonable(v)})
    changes = {}
    for k, v in data.items():
        if k in jcols:
            v = jsonable(v)
        if k in cols and k not in INTERNAL_FIELDS | SECRET_FIELDS | {"id", "agency_id", "version", "created_at"}:
            old = getattr(obj, k)
            if jsonable(old) != jsonable(v):
                changes[k] = {"avant": jsonable(old), "apres": jsonable(v)}
                setattr(obj, k, v)
    if "project_id" in changes and data.get("project_id"):
        check_project_access(db, user, data["project_id"], write=True)
    if changes:
        obj.version += 1
        obj.updated_by = user.id
        obj.updated_at = utcnow()
        record_change(db, obj, "update", user, changes)
        audit(db, user, "update", ENTITY_BY_MODEL.get(type(obj)), obj.id,
              f"{_label(obj)} : {', '.join(changes)}", request, changes=changes, project_id=_project_of(obj))
        from .services.collab import on_change

        on_change(db, obj, "update", user, changes)
    return obj


def delete_obj(db: Session, obj, user: User, request: Request | None = None):
    pid0 = obj.id if isinstance(obj, Project) else getattr(obj, "project_id", None)
    if pid0:
        check_project_access(db, user, pid0, write=True)
    obj.deleted = True
    obj.version += 1
    obj.updated_by = user.id
    obj.updated_at = utcnow()
    record_change(db, obj, "delete", user)
    audit(db, user, "delete", ENTITY_BY_MODEL.get(type(obj)), obj.id, _label(obj), request, project_id=_project_of(obj))


def _label(obj) -> str:
    for attr in ("name", "title", "designation", "label", "reference", "email"):
        v = getattr(obj, attr, None)
        if v:
            return str(v)[:120]
    return obj.id


def scoped_query(db: Session, model, user: User):
    q = db.query(model).filter(model.agency_id == user.agency_id, model.deleted.is_(False))
    if model is Project or hasattr(model, "project_id"):
        allowed = accessible_project_ids(db, user)
        if allowed is not None:
            if model is Project:
                q = q.filter(model.id.in_(allowed))
            else:
                q = q.filter(or_(model.project_id.is_(None), model.project_id.in_(allowed)))
    if model is Document or model is Report:
        q = without_hidden_reports(db, q, model, user.agency_id, closed_modules(user))
    return q


# ------------------------------------------------------------------ rapports édités (audit de mission B41)
# Décision du propriétaire : un rapport édité reste classé dans les documents du projet (guide d'utilisation, module 11),
# mais seules les personnes qui ont le module dont il reprend le contenu peuvent le voir dans une liste, l'ouvrir ou le
# télécharger. L'origine se lit dans la fiche du rapport (reports.kind, reports.document_id) : les rapports déjà classés
# sont couverts sans réécrire aucune donnée.
REPORT_MODULES = {"chantier": "projets", "synthese": "projets", "financier": "finances", "devis": "devis",
                  "urbanisme": "terrain", "compte_rendu": "agenda"}
SYNTHESE_PARTS = ("devis", "finances")  # parties reprises par une synthèse quand son auteur avait ces modules


def report_modules(kind: str | None, params: dict | None = None) -> set[str] | None:
    """Modules dont relève le contenu d'un rapport. None : type inconnu (alors lisible des seules personnes à qui aucun
    module n'est fermé). Synthèse : le module Projets, plus les parties qu'elle reprend — enregistrées à l'édition
    (`modules_inclus`) ; une synthèse plus ancienne, sans cette trace, est réputée les reprendre toutes."""
    from .services.rapport_analyse import KINDS as ANALYSES

    if kind in ANALYSES:
        return {"devis"}
    if kind not in REPORT_MODULES:
        return None
    mods = {REPORT_MODULES[kind]}
    if kind == "synthese":
        inclus = (params or {}).get("modules_inclus") if isinstance(params, dict) else None
        mods |= ({m for m in inclus if m in SYNTHESE_PARTS} if isinstance(inclus, list) else set(SYNTHESE_PARTS))
    return mods


def report_readable(kind: str | None, params: dict | None, closed: set[str]) -> bool:
    mods = report_modules(kind, params)
    return not closed if mods is None else not (mods & closed)


def closed_modules(user) -> set[str]:
    from .security import MODULES, module_level

    return {m for m in MODULES if module_level(user, m) == "none"}


def hidden_reports_clause(db: Session, agency_id: str, closed: set[str]):
    """Condition SQL (sur reports) des rapports illisibles avec ces modules fermés ; None quand tout est lisible."""
    if not closed:
        return None
    from .services.rapport_analyse import KINDS as ANALYSES

    known = list(REPORT_MODULES) + list(ANALYSES)
    strict = [k for k in known if k != "synthese" and report_modules(k) & closed]
    # type inconnu : la règle la plus sûre. Revue du cycle 2 : « kind NOT IN (…) » est NULL (donc faux) pour un type
    # absent ; le rapport échappait au filtre des listes alors que check_report_access le refusait — NULL est inconnu.
    conds = [Report.kind.notin_(known), Report.kind.is_(None)]
    if strict:
        conds.append(Report.kind.in_(strict))
    if "projets" in closed:
        conds.append(Report.kind == "synthese")
    elif closed & set(SYNTHESE_PARTS):
        ids = [rid for rid, params in db.query(Report.id, Report.params).filter(Report.agency_id == agency_id, Report.kind == "synthese")
               if not report_readable("synthese", params, closed)]
        if ids:
            conds.append(Report.id.in_(ids))
    return or_(*conds)


def without_hidden_reports(db: Session, q, model, agency_id: str, closed: set[str]):
    """Retire d'une requête sur Document ou Report les rapports illisibles (documents liés compris, même supprimés),
    et, module Honoraires fermé, les PDF des factures d'honoraires émises (même règle, liés par fee_invoices.document_id)."""
    clause = hidden_reports_clause(db, agency_id, closed)
    if clause is None:
        return q
    if model is Report:
        return q.filter(~clause)
    hidden = select(Report.document_id).where(Report.agency_id == agency_id, Report.document_id.isnot(None), clause)
    q = q.filter(model.id.notin_(hidden))
    if "honoraires" in closed:
        q = q.filter(model.id.notin_(select(FeeInvoice.document_id).where(FeeInvoice.agency_id == agency_id,
                                                                          FeeInvoice.document_id.isnot(None))))
    return q


def check_report_access(db: Session, user, obj) -> None:
    """403 quand un document est un rapport édité (ou un rapport) dont le module d'origine est fermé à la personne."""
    closed = closed_modules(user)
    if not closed:
        return
    if isinstance(obj, Document) and "honoraires" in closed and db.query(FeeInvoice.id).filter(
            FeeInvoice.agency_id == obj.agency_id, FeeInvoice.document_id == obj.id).first():
        from .security import MODULES

        raise HTTPException(403, f"Ce document est une facture d'honoraires : il relève du module « {MODULES['honoraires']} », "
                                 "qui ne fait pas partie de vos accès.")
    rows = ([(obj.kind, obj.params)] if isinstance(obj, Report) else
            db.query(Report.kind, Report.params).filter(Report.agency_id == obj.agency_id, Report.document_id == obj.id).all())
    for kind, params in rows:
        if not report_readable(kind, params, closed):
            from .security import MODULES

            mods = sorted((report_modules(kind, params) or set(MODULES)) & closed)
            names = ", ".join(f"« {MODULES[m]} »" for m in mods)
            what = f"le module {names}, qui ne fait" if len(mods) == 1 else f"les modules {names}, qui ne font"
            raise HTTPException(403, f"Ce rapport reprend {what} pas partie de vos accès.")


def crud_router(
    model,
    path: str,
    schema: type[BaseModel],
    *,
    search_fields: tuple[str, ...] = ("name",),
    filter_fields: tuple[str, ...] = ("project_id",),
    order_by: str | None = None,
    after_change: Callable[[Session, Any, User], None] | None = None,
    tag: str | None = None,
) -> APIRouter:
    router = APIRouter(prefix=f"/api/{path}", tags=[tag or path])

    @router.get("")
    def list_items(
        request: Request,
        q: str | None = None,
        limit: int = Query(500, ge=1, le=5000),  # audit de mission B14 : négatif → erreur SQL sous PostgreSQL
        offset: int = Query(0, ge=0),
        user: User = Depends(require("read")),
        db: Session = Depends(get_db),
    ):
        query = scoped_query(db, model, user)
        for f in filter_fields:
            v = request.query_params.get(f)
            if v:
                query = query.filter(getattr(model, f) == v)
        if q:
            like = f"%{q}%"
            query = query.filter(or_(*[getattr(model, f).ilike(like) for f in search_fields]))
        col = getattr(model, order_by or "updated_at")
        query = query.order_by(col.desc() if not order_by else col)
        return [to_dict(o) for o in query.offset(offset).limit(limit).all()]

    @router.get("/{obj_id}")
    def get_item(obj_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
        return to_dict(get_owned(db, model, obj_id, user))

    @router.post("", status_code=201)
    def create_item(payload: schema, request: Request, user: User = Depends(require("write")),  # type: ignore[valid-type]
                    db: Session = Depends(get_db)):
        data = payload.model_dump()
        client_id = request.headers.get("x-client-id")
        if client_id and len(client_id) == 36:
            if db.get(model, client_id):
                # Rejeu idempotent d'une création hors ligne
                return to_dict(get_owned(db, model, client_id, user))
            data["id"] = client_id
        obj = create_obj(db, model, data, user, request)
        if after_change:
            after_change(db, obj, user)
        db.commit()
        return to_dict(obj)

    @router.put("/{obj_id}")
    def update_item(obj_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                    db: Session = Depends(get_db)):
        obj = get_owned(db, model, obj_id, user)
        version = payload.pop("version", None)
        current = {k: v for k, v in to_dict(obj).items() if k in schema.model_fields}
        current.update({k: v for k, v in payload.items() if k in schema.model_fields})
        validated = schema.model_validate(current).model_dump()
        update_obj(db, obj, validated, user, version, request)
        if after_change:
            after_change(db, obj, user)
        db.commit()
        return to_dict(obj)

    @router.delete("/{obj_id}")
    def delete_item(obj_id: str, request: Request, version: int | None = None,
                    user: User = Depends(require("delete")), db: Session = Depends(get_db)):
        obj = get_owned(db, model, obj_id, user)
        if version is not None and version != obj.version:
            raise HTTPException(409, detail={"message": "Conflit : élément modifié entre-temps.", "current": to_dict(obj)})
        delete_obj(db, obj, user, request)
        if after_change:
            after_change(db, obj, user)
        db.commit()
        return {"ok": True}

    @router.get("/{obj_id}/history")
    def history(obj_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
        get_owned(db, model, obj_id, user, allow_deleted=True)
        rows = (
            db.query(ChangeLog)
            .filter(ChangeLog.agency_id == user.agency_id, ChangeLog.entity_id == obj_id)
            .order_by(ChangeLog.seq.desc())
            .limit(200)
            .all()
        )
        names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
        return [
            {"seq": r.seq, "op": r.op, "version": r.version, "at": jsonable(r.at),
             "user": names.get(r.user_id, "—"), "changes": r.changes}
            for r in rows
        ]

    return router
