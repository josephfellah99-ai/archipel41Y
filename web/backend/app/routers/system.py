"""Paramètres, informations système, sauvegarde/restauration, synchronisation, audit, démonstration."""
from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai.document_analysis.extract import find_libreoffice, find_tesseract
from ai.llm.providers import AIError

from ..config import APP_VERSION, get_settings
from ..crud import audit, jsonable
from ..db import get_db, utcnow
from ..models import (Agency, AuditLog, Document, DocumentVersion, SYNC_MODELS, SyncConflict, User)
from ..security import get_current_user, require
from ..services import ai as ai_service
from ..services import backup as backup_svc
from ..services import documents as docsvc
from ..services import settings_store, storage
from ..services import sync as sync_svc

router = APIRouter(prefix="/api", tags=["système"])
log = logging.getLogger("archipel41")
EDITABLE = {"ai", "weather", "urbanisme", "agency", "backup"}

# Guides embarqués dans l'application (liste fermée : aucun chemin arbitraire n'est servi)
GUIDES = {
    "guide-pratique": ("ARCHIPEL41_GUIDE_PRATIQUE.pdf", "Guide pratique (style suisse)"),
    "utilisation": ("GUIDE_UTILISATION_ARCHIPEL41.pdf", "Guide d'utilisation détaillé"),
    "installation": ("GUIDE_INSTALLATION_ARCHIPEL41.pdf", "Guide d'installation"),
    "technique": ("DOCUMENTATION_TECHNIQUE.pdf", "Documentation technique"),
    "hebergement": ("GUIDE_HEBERGEMENT_ET_TEST_ARCHIPEL41.pdf", "Héberger et tester, pas à pas"),
}


def _guides_dir():
    from ..config import ROOT_DIR
    return ROOT_DIR / "docs"


@router.get("/guides")
def list_guides(user: User = Depends(require("read"))):
    d = _guides_dir()
    return [{"id": k, "title": t, "available": (d / f).exists()} for k, (f, t) in GUIDES.items()]


@router.get("/guides/{gid}")
def get_guide(gid: str, user: User = Depends(require("read"))):
    if gid not in GUIDES:
        raise HTTPException(404, "Guide inconnu.")
    f = _guides_dir() / GUIDES[gid][0]
    if not f.exists():
        raise HTTPException(404, "Ce guide n'est pas installé sur ce poste.")
    return FileResponse(f, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{GUIDES[gid][0]}"'})


@router.get("/system/info")
def info(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    out = {"version": APP_VERSION, "mode": s.mode, "env": s.env, "database": "sqlite" if s.is_sqlite else "postgresql",
           "ocr": bool(find_tesseract(s.tesseract_cmd or None)), "libreoffice": bool(find_libreoffice(s.libreoffice_cmd or None)),
           "ai": ai_service.status(db, user.agency_id)}
    if user.role == "admin":
        out["data_dir"] = str(s.data_dir)
        if not s.is_sqlite:
            try:
                exts = {r[0]: r[1] for r in db.execute(__import__("sqlalchemy").text("select extname, extversion from pg_extension"))}
                out["extensions"] = exts
            except Exception:
                out["extensions"] = {}
    return out


# adresses de services interrogées par le serveur (l'adresse du fournisseur d'IA en est exclue : serveur local admis)
SERVICE_URL_FIELDS = {"weather": ("base_url", "geocoder"),
                      "urbanisme": ("apicarto", "georisques", "geocoder", "legifrance_oauth", "legifrance_api")}


@router.get("/settings/{key}")
def get_setting(key: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    if key not in EDITABLE | {"sync"}:
        raise HTTPException(404, "Paramètre inconnu.")
    return settings_store.get_public(db, user.agency_id, key)


@router.put("/settings/{key}")
def put_setting(key: str, payload: dict, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    if key not in EDITABLE:
        raise HTTPException(404, "Paramètre inconnu.")
    if key == "ai" and payload.get("provider") not in (None, "aucun", "anthropic", "openai_compat"):
        raise HTTPException(422, "Fournisseur d'IA inconnu.")
    if key in SERVICE_URL_FIELDS:
        from ..services.net import check_outbound_url

        for field in SERVICE_URL_FIELDS[key]:
            if payload.get(field):  # audit de mission S08 : refus immédiat (422) d'une adresse locale ou réservée
                if not isinstance(payload[field], str):
                    raise HTTPException(422, f"{field} : adresse http(s) attendue.")
                check_outbound_url(payload[field].strip(), allow_private=True)
    before = settings_store.get_public(db, user.agency_id, key)
    out = settings_store.put(db, user.agency_id, key, payload)
    audit(db, user, "settings", "settings", None, f"Paramètres « {key} » modifiés", request, changes=settings_store.diff(before, out))
    db.commit()
    return out


@router.post("/settings/ai/test")
def test_ai(user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    p = ai_service.get_provider(db, user.agency_id)
    if not p.available:
        return {"ok": False, "message": "Aucun fournisseur configuré : l'application fonctionne en mode sans IA générative."}
    try:
        r = p.chat("Réponds uniquement par le mot OK.", [{"role": "user", "content": "Test de connexion Archipel41."}], 50)
        return {"ok": True, "message": f"Connexion réussie ({r.provider} – {r.model}).", "reply": r.text[:100]}
    except AIError as exc:
        return {"ok": False, "message": str(exc)}


@router.post("/settings/{key}/test")
def test_service(key: str, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    cfg = settings_store.get(db, user.agency_id, key)
    # construit uniquement pour le service demandé ; une adresse non configurée est signalée, jamais concaténée à None
    if key == "weather":
        targets = [cfg.get("base_url"), cfg.get("geocoder")]
    elif key == "urbanisme":
        targets = [(cfg.get("apicarto") or "") and cfg["apicarto"] + "/gpu/municipality?insee=44109",
                   (cfg.get("georisques") or "") and cfg["georisques"] + "/gaspar/risques?code_insee=44109",
                   (cfg.get("geocoder") or "") and cfg["geocoder"] + "?q=nantes&limit=1"]
    else:
        targets = None
    if targets is not None and not all(targets):
        raise HTTPException(422, "Adresse du service non configurée : complétez les paramètres puis relancez le test.")
    if not targets:
        raise HTTPException(404, "Aucun test pour ce service.")
    from ..services.net import BlockedAddress, guarded_client

    res = []
    with guarded_client(timeout=10, headers={"User-Agent": "Archipel41/1.0"}) as http:  # audit de mission S08
        for url in targets:
            try:
                r = http.get(url, params={"latitude": 47.2, "longitude": -1.55, "daily": "temperature_2m_max"} if "open-meteo" in url else None)
                res.append({"url": url.split("?")[0], "ok": r.status_code < 500, "status": r.status_code})
            except BlockedAddress as exc:
                res.append({"url": url.split("?")[0], "ok": False, "status": "adresse refusée", "message": str(exc)})
            except httpx.HTTPError as exc:
                res.append({"url": url.split("?")[0], "ok": False, "status": type(exc).__name__})
    return {"ok": all(x["ok"] for x in res), "results": res}


# ------------------------------------------------------------------ sauvegardes
@router.post("/backups")
def make_backup(request: Request, include_files: bool = True, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    data, manifest = backup_svc.create_backup(db, user.agency_id, include_files)
    name = f"archipel41_sauvegarde_{utcnow():%Y%m%d_%H%M%S}.zip"
    path = get_settings().backups_dir / user.agency_id
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_bytes(data)
    cfg = settings_store.get(db, user.agency_id, "backup")
    keep = int(cfg.get("keep") or 10)
    files = sorted(path.glob("archipel41_sauvegarde_*.zip"))
    for old in files[:-keep]:
        old.unlink(missing_ok=True)
    settings_store.put(db, user.agency_id, "backup", {"last_backup_at": manifest["created_at"]})
    audit(db, user, "backup", None, None, name, request)
    db.commit()
    return {"name": name, "size": len(data), "manifest": manifest}


@router.get("/backups")
def list_backups(user: User = Depends(require("admin"))):
    path = get_settings().backups_dir / user.agency_id
    return [{"name": p.name, "size": p.stat().st_size, "created_at": p.stat().st_mtime}
            for p in sorted(path.glob("*.zip"), reverse=True)] if path.exists() else []


@router.get("/backups/{name}")
def download_backup(name: str, user: User = Depends(require("admin"))):
    path = (get_settings().backups_dir / user.agency_id / storage.safe_filename(name))
    if not path.exists() or not name.endswith(".zip"):
        raise HTTPException(404, "Sauvegarde introuvable.")
    return FileResponse(path, media_type="application/zip", filename=path.name)


@router.post("/backups/inspect")
async def inspect_backup(file: UploadFile = File(...), user: User = Depends(require("admin"))):
    try:
        return backup_svc.read_manifest(await file.read())
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post("/restore")
async def restore(request: Request, file: UploadFile = File(...), confirm: str = "", user: User = Depends(require("admin")),
                  db: Session = Depends(get_db)):
    if confirm != "RESTAURER":
        raise HTTPException(422, "Confirmation requise : saisissez RESTAURER.")
    data = await file.read()
    # sauvegarde de sécurité avant écrasement
    pre, _ = backup_svc.create_backup(db, user.agency_id, True)
    path = get_settings().backups_dir / user.agency_id
    path.mkdir(parents=True, exist_ok=True)
    (path / f"archipel41_sauvegarde_{utcnow():%Y%m%d_%H%M%S}_avant_restauration.zip").write_bytes(pre)
    try:
        res = backup_svc.restore_backup(db, user.agency_id, data)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    except SQLAlchemyError as exc:
        # restauration annulée en bloc (transaction) : les données de l'agence sont celles d'avant la tentative
        db.rollback()
        log.error("Restauration annulée : %s", type(exc).__name__)
        raise HTTPException(409, "La restauration n'a pas pu aboutir (données de la sauvegarde incompatibles avec ce serveur) : "
                                 "elle a été annulée en entier, aucune donnée n'a été modifiée. Une sauvegarde de sécurité a été créée.")
    for d in db.query(Document).filter(Document.agency_id == user.agency_id, Document.deleted.is_(False)):
        v = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == d.current_version).first()
        if v and storage.exists(v.storage_key):
            ex = docsvc.run_extraction(storage.path_for(v.storage_key), v.filename)
            docsvc.index_document(db, d, v, ex)
    from ..crud import audit

    j = res.get("journal") or {}
    audit(db, user, "restore", "agencies", user.agency_id, f"Restauration depuis {file.filename} – journal de la sauvegarde : "
          f"{j.get('entrees_verifiees', 0)} entrée(s), chaîne {'intacte' if j.get('chaine_sauvegarde_intacte', True) else 'ALTÉRÉE'}",
          request, module="parametres")
    db.commit()
    return res


# ------------------------------------------------------------------ synchronisation (serveur)
# Réservée aux comptes ADMINISTRATEURS du serveur (audit 1.6) : la synchronisation échange des lignes complètes de toutes les
# tables de l'agence (empreintes de mots de passe comprises, pour la connexion hors ligne) sans les filtres par opération et
# par module des routes ordinaires. Un poste se raccorde donc toujours avec un compte administrateur.
@router.post("/sync/push")
def sync_push(payload: dict, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    if get_settings().mode != "server":
        raise HTTPException(409, "Ce poste n'est pas un serveur de synchronisation.")
    return {"results": sync_svc.server_push(db, user, str(payload.get("device_id") or "")[:64], payload.get("changes") or [])}


@router.get("/sync/pull")
def sync_pull(since: int = 0, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    if get_settings().mode != "server":
        raise HTTPException(409, "Ce poste n'est pas un serveur de synchronisation.")
    return sync_svc.server_pull(db, user, since)


@router.get("/sync/files/{version_id}")
def sync_file_get(version_id: str, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    # audit de mission B18 / S06 : réservé au compte de synchronisation (administrateur), comme /sync/push et /sync/pull ;
    # en lecture, tout compte récupérait un fichier, même module Documents fermé
    v = db.get(DocumentVersion, version_id)
    if not v or v.agency_id != user.agency_id:
        raise HTTPException(404, "Fichier introuvable.")
    d = db.get(Document, v.document_id)
    if d and d.project_id:
        from ..security import accessible_project_ids

        allowed = accessible_project_ids(db, user)
        if allowed is not None and d.project_id not in allowed:
            raise HTTPException(404, "Fichier introuvable.")
    key = f"{user.agency_id}/{v.sha256[:2]}/{v.sha256}"
    if not storage.exists(key):
        raise HTTPException(404, "Fichier non encore reçu par le serveur.")
    return FileResponse(storage.path_for(key), media_type="application/octet-stream")


@router.put("/sync/files/{version_id}")
async def sync_file_put(version_id: str, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Dépôt du fichier d'une version par un poste synchronisé (audit de mission S06) : compte de synchronisation
    (administrateur) seulement ; taille plafonnée à max_upload_mb pendant la lecture ; empreinte contrôlée AVANT
    l'écriture sur disque (un contenu refusé n'est plus jamais stocké)."""
    import hashlib

    v = db.get(DocumentVersion, version_id)
    if not v or v.agency_id != user.agency_id:
        raise HTTPException(404, "Version inconnue : synchronisez d'abord les métadonnées.")
    limit = get_settings().max_upload_mb * 1024 * 1024
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, f"Fichier trop volumineux (plus de {get_settings().max_upload_mb} Mo).")
        chunks.append(chunk)
    data = b"".join(chunks)
    if hashlib.sha256(data).hexdigest() != v.sha256:
        raise HTTPException(422, "Empreinte SHA-256 du fichier incorrecte.")
    key, sha = storage.store_bytes(user.agency_id, data)
    v.storage_key, v.file_synced = key, True
    db.commit()
    return {"ok": True}


def _version_invites_sha(db: Session, user: User, report_id: str) -> str:
    """Empreinte de la version pour invités d'un rapport (décision « Masquer pour invités ») ; 404 sinon."""
    from ..models import Report

    r = db.get(Report, report_id)
    key = storage.guest_report_key(user.agency_id, r.params) if r and r.agency_id == user.agency_id else None
    if not key:
        raise HTTPException(404, "Version pour invités inconnue : synchronisez d'abord les métadonnées.")
    d = db.get(Document, r.document_id) if r.document_id else None
    if d and d.purged_at:  # contenu effacé par une suppression définitive : jamais redéposé
        raise HTTPException(410, "Document supprimé définitivement.")
    return key.rsplit("/", 1)[1]


@router.get("/sync/report-files/{report_id}")
def sync_report_file_get(report_id: str, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Version pour invités d'un rapport (sans budget initial), pour un poste synchronisé : compte de synchronisation."""
    sha = _version_invites_sha(db, user, report_id)
    key = f"{user.agency_id}/{sha[:2]}/{sha}"
    if not storage.exists(key):
        raise HTTPException(404, "Fichier non encore reçu par le serveur.")
    return FileResponse(storage.path_for(key), media_type="application/octet-stream")


@router.put("/sync/report-files/{report_id}")
async def sync_report_file_put(report_id: str, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Dépôt de la version pour invités d'un rapport par un poste synchronisé : mêmes contrôles que les fichiers des
    versions de documents (compte de synchronisation, taille plafonnée, empreinte vérifiée avant l'écriture)."""
    import hashlib

    sha = _version_invites_sha(db, user, report_id)
    limit = get_settings().max_upload_mb * 1024 * 1024
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, f"Fichier trop volumineux (plus de {get_settings().max_upload_mb} Mo).")
        chunks.append(chunk)
    data = b"".join(chunks)
    if hashlib.sha256(data).hexdigest() != sha:
        raise HTTPException(422, "Empreinte SHA-256 du fichier incorrecte.")
    storage.store_bytes(user.agency_id, data)
    return {"ok": True}


# ------------------------------------------------------------------ synchronisation (poste)
@router.get("/sync/status")
def sync_status(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    cfg = settings_store.get_public(db, user.agency_id, "sync")
    pending = sum(db.query(m).filter(m.agency_id == user.agency_id, m.dirty.is_(True)).count() for m in SYNC_MODELS.values())
    conflicts = db.query(SyncConflict).filter(SyncConflict.agency_id == user.agency_id, SyncConflict.status == "ouvert").count()
    return {"mode": get_settings().mode, "configured": bool(cfg.get("server_url") and cfg.get("token_set")),
            "server_url": cfg.get("server_url"), "email": cfg.get("email"), "enabled": cfg.get("enabled"),
            "interval_minutes": cfg.get("interval_minutes"), "last_sync_at": cfg.get("last_sync_at"),
            "last_error": cfg.get("last_error"), "pending_changes": pending, "open_conflicts": conflicts}


@router.post("/sync/configure")
def sync_configure(payload: dict, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    if get_settings().mode != "desktop":
        raise HTTPException(409, "La synchronisation se configure sur les postes en mode bureau.")
    url = (payload.get("server_url") or "").strip()
    if not url.startswith(("https://", "http://")):
        raise HTTPException(422, "Adresse du serveur invalide (https://…).")
    try:
        res = sync_svc.SyncClient(db, user.agency_id).link(url, payload.get("email", ""), payload.get("password", ""),
                                                                payload.get("totp") or None)
    except ValueError as exc:
        raise HTTPException(401, str(exc))
    except httpx.HTTPError as exc:
        raise HTTPException(503, f"Serveur injoignable : {type(exc).__name__}")
    if "interval_minutes" in payload:
        settings_store.put(db, res["agency_id"], "sync", {"interval_minutes": int(payload["interval_minutes"] or 5)})
    from ..services.journal import seal

    e = AuditLog(agency_id=res["agency_id"], user_id=user.id, action="sync_link", summary=url, module="parametres")
    seal(db, e)  # entrée scellée (audit 1.9)
    db.add(e)
    db.commit()
    return {**res, "message": "Poste raccordé. Reconnectez-vous si l'agence a changé." if res["relinked"] else "Poste raccordé."}


@router.post("/sync/run")
def sync_run(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    try:
        return sync_svc.SyncClient(db, user.agency_id).run()
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    except PermissionError as exc:
        raise HTTPException(401, str(exc))
    except httpx.HTTPError:
        raise HTTPException(503, settings_store.get(db, user.agency_id, "sync").get("last_error") or "Serveur injoignable.")


@router.post("/sync/disable")
def sync_disable(user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    settings_store.put(db, user.agency_id, "sync", {"enabled": False})
    db.commit()
    return {"ok": True}


def _conflict_allowed(db: Session, user: User, c: SyncConflict, write: bool = False) -> bool:
    """Audit 1.9 : un conflit contient la ligne complète (locale et serveur). Il n'est montré, et ne peut être tranché,
    que par qui a les droits sur cet élément : module (consultation / modification) et opération ; comptes : administrateurs."""
    from ..crud import ENTITY_MODULES
    from ..security import _rank, accessible_project_ids, module_level, project_level

    if user.role == "admin":
        return True
    if c.entity in ("users", "settings", "agencies") or c.entity not in SYNC_MODELS:
        return False
    module = ENTITY_MODULES.get(c.entity)
    if module and _rank(module_level(user, module)) < (2 if write else 1):
        return False
    data = c.local_data or c.remote_data or {}
    pid = c.entity_id if c.entity == "projects" else data.get("project_id")
    if pid:
        allowed = accessible_project_ids(db, user)
        if allowed is not None and pid not in allowed:
            return False
        if write and project_level(user, pid) == "read":
            return False
    return True


def _conflict_out(x: SyncConflict) -> dict:
    from ..crud import INTERNAL_FIELDS, SECRET_FIELDS

    hidden = INTERNAL_FIELDS | SECRET_FIELDS  # empreintes de mots de passe, secrets : jamais renvoyés
    out = {c.key: jsonable(getattr(x, c.key)) for c in x.__table__.columns}
    for k in ("local_data", "remote_data"):
        if isinstance(out.get(k), dict):
            out[k] = {f: v for f, v in out[k].items() if f not in hidden}
    return out


@router.get("/sync/conflicts")
def conflicts(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    rows = db.query(SyncConflict).filter(SyncConflict.agency_id == user.agency_id).order_by(SyncConflict.detected_at.desc()).limit(200)
    return [_conflict_out(x) for x in rows if _conflict_allowed(db, user, x)]


@router.post("/sync/conflicts/{cid}/resolve")
def resolve(cid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    c = db.get(SyncConflict, cid)
    if not c or c.agency_id != user.agency_id or c.status != "ouvert" or not _conflict_allowed(db, user, c):
        raise HTTPException(404, "Conflit introuvable ou déjà résolu.")
    if not _conflict_allowed(db, user, c, write=True):
        raise HTTPException(403, "Vous n'avez pas les droits de modification sur cet élément : demandez à un administrateur.")
    choice = payload.get("keep")
    model = SYNC_MODELS[c.entity]
    obj = db.get(model, c.entity_id)
    if obj is None or obj.agency_id != user.agency_id:
        raise HTTPException(409, "L'élément concerné n'existe plus sur ce poste : le conflit ne peut pas être tranché ici.")
    if choice == "local":
        data = sync_svc._coerce(model, c.local_data)
        data.pop("agency_id", None)
        for k, v in data.items():
            if k != "id":
                setattr(obj, k, v)
        obj.base_version = c.remote_version
        obj.dirty = True  # sera poussé au prochain cycle et remplacera la version serveur
    elif choice == "remote":
        data = sync_svc._coerce(model, c.remote_data)
        data.pop("agency_id", None)
        for k, v in data.items():
            if k != "id":
                setattr(obj, k, v)
        obj.version = obj.base_version = c.remote_version
        obj.dirty = False
    else:
        raise HTTPException(422, "Choix attendu : local ou remote.")
    c.status, c.resolution, c.resolved_by, c.resolved_at = "resolu", choice, user.id, utcnow()
    # entrée scellée (audit 1.9 : elle ne l'était pas) ; l'autre version reste lisible dans le conflit
    audit(db, user, "sync_resolve", c.entity, c.entity_id,
          f"Conflit de synchronisation résolu : version {'locale' if choice == 'local' else 'serveur'} conservée", request,
          project_id=getattr(obj, "project_id", None))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ audit
@router.get("/audit")
def audit_log(limit: int = 200, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    rows = db.query(AuditLog).filter(AuditLog.agency_id == user.agency_id).order_by(AuditLog.at.desc()).limit(min(limit, 2000))
    return [{"at": r.at.isoformat(), "user": names.get(r.user_id, "—"), "action": r.action, "entity": r.entity,
             "entity_id": r.entity_id, "summary": r.summary, "ip": r.ip} for r in rows]


# ------------------------------------------------------------------ démonstration
@router.post("/demo")
def create_demo(payload: dict, request: Request, db: Session = Depends(get_db)):
    """Crée l'espace de DÉMONSTRATION (agence fictive séparée, comptes dédiés).

    Sans compte seulement à l'installation (aucune agence réelle, comme l'écran de mise en service) ; ensuite, réservé
    à un administrateur d'une agence réelle (audit de mission S03 : n'importe qui créait l'agence fictive et en
    devenait administrateur, avec accès aux requêtes sortantes et à l'énumération des adresses de connexion)."""
    from ..config import get_settings as _gs
    from ..security import get_current_user

    if db.query(Agency).filter(Agency.is_demo.is_(False)).count():
        u = get_current_user(request, db)
        agency = db.get(Agency, u.agency_id)
        if u.role != "admin" or not agency or agency.is_demo:
            raise HTTPException(403, "Seul un administrateur de l'agence peut créer l'espace de démonstration.")

    if _gs().demo_environment:
        raise HTTPException(409, "Cet environnement de démonstration contient déjà son agence fictive.")
    if db.query(Agency).filter(Agency.is_demo.is_(True)).count():
        raise HTTPException(409, "L'espace de démonstration existe déjà (compte demo@archipel41.demo).")
    from ..security import validate_password_strength

    pw = payload.get("password") or ""
    validate_password_strength(pw)
    import sys

    from ..config import ROOT_DIR

    sys.path.insert(0, str(ROOT_DIR / "database" / "seeds"))
    from demo_seed import seed_demo  # noqa: E402

    info = seed_demo(db, pw)
    db.commit()
    return info


@router.get("/system/integrity")
def integrity_check(user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Contrôle d'intégrité des références (lecture seule) : orphelines, vers une autre agence, vers un élément supprimé."""
    from ..services.integrity import check

    return check(db, user.agency_id)
