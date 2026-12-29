"""Sauvegarde et restauration d'une agence (données + fichiers) au format ZIP.

Contenu de l'archive :
  manifest.json   – version, date, agence, nombre d'enregistrements, empreintes SHA-256 ;
  data/<table>.json – enregistrements de l'agence (toutes tables) ;
  files/<clé>     – fichiers des documents (adressage par contenu).
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import date, datetime

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from ..config import APP_VERSION, get_settings
from ..crud import jsonable
from ..db import utcnow
from ..models import (Agency, AuditLog, ChangeLog, DocumentChunk, DocumentVersion, SYNC_MODELS, Setting, SyncConflict)
from . import storage

FORMAT = "archipel41-backup/1"
EXTRA = {"settings": Setting, "change_log": ChangeLog, "audit_logs": AuditLog, "sync_conflicts": SyncConflict}


def _rows(db: Session, model, agency_id: str) -> list[dict]:
    cols = [c.key for c in inspect(model).mapper.column_attrs]
    return [{c: jsonable(getattr(o, c)) for c in cols} for o in db.query(model).filter(model.agency_id == agency_id)]


def create_backup(db: Session, agency_id: str, include_files: bool = True) -> tuple[bytes, dict]:
    agency = db.get(Agency, agency_id)
    buf = io.BytesIO()
    counts, hashes = {}, {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("data/agency.json", json.dumps({c.key: jsonable(getattr(agency, c.key)) for c in inspect(Agency).mapper.column_attrs}))
        for name, model in {**SYNC_MODELS, **EXTRA}.items():
            rows = _rows(db, model, agency_id)
            raw = json.dumps(rows, ensure_ascii=False).encode()
            zf.writestr(f"data/{name}.json", raw)
            counts[name] = len(rows)
            hashes[name] = hashlib.sha256(raw).hexdigest()
        nfiles = 0
        if include_files:
            ecrits = set()
            for v in db.query(DocumentVersion).filter(DocumentVersion.agency_id == agency_id):
                if storage.exists(v.storage_key) and v.storage_key not in ecrits:
                    zf.write(storage.path_for(v.storage_key), f"files/{v.storage_key}")
                    ecrits.add(v.storage_key)
                    nfiles += 1
            # versions pour invités des rapports (sans budget initial) : fichiers stockés par contenu, hors versions de
            # document ; la restauration les replace sous l'agence de destination comme les autres
            from ..models import Report

            for (params,) in db.query(Report.params).filter(Report.agency_id == agency_id):
                sha = ((params or {}).get("version_invites") or {}).get("sha256") if isinstance(params, dict) else None
                key = f"{agency_id}/{sha[:2]}/{sha}" if isinstance(sha, str) and len(sha) == 64 else None
                if key and key not in ecrits and storage.exists(key):
                    zf.write(storage.path_for(key), f"files/{key}")
                    ecrits.add(key)
                    nfiles += 1
        manifest = {"format": FORMAT, "app_version": APP_VERSION, "created_at": utcnow().isoformat(), "agency_id": agency_id,
                    "agency_name": agency.name, "is_demo": agency.is_demo, "counts": counts, "sha256": hashes, "files": nfiles,
                    "database": "sqlite" if get_settings().is_sqlite else "postgresql", "mode": get_settings().mode}
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return buf.getvalue(), manifest


def _coerce(model, row: dict) -> dict:
    out = {}
    for col in inspect(model).mapper.columns:
        k = col.key
        if k not in row:
            continue
        v = row[k]
        if v is not None:
            pytype = None
            try:
                pytype = col.type.python_type
            except NotImplementedError:
                pass
            if pytype is datetime and isinstance(v, str):
                v = datetime.fromisoformat(v)
            elif pytype is date and isinstance(v, str):
                v = date.fromisoformat(v[:10])
        out[k] = v
    return out


def read_manifest(data: bytes) -> dict:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        m = json.loads(zf.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError):
        raise ValueError("Archive de sauvegarde invalide (manifest.json absent ou illisible).")
    if m.get("format") != FORMAT:
        raise ValueError("Format de sauvegarde non reconnu.")
    names = set(zf.namelist())
    for name, h in (m.get("sha256") or {}).items():
        if f"data/{name}.json" not in names:
            raise ValueError(f"Archive incomplète : la table « {name} » annoncée dans le manifeste est absente.")
        if hashlib.sha256(zf.read(f"data/{name}.json")).hexdigest() != h:
            raise ValueError(f"Archive corrompue : empreinte invalide pour « {name} ».")
    return m


def _as_datetime(obj) -> None:
    """Les dates lues dans l'archive sont des chaînes ISO : converties avant le calcul des empreintes."""
    if isinstance(getattr(obj, "at", None), str):
        obj.at = datetime.fromisoformat(obj.at)


def _verify_backup_chain(model, rows: list[dict], src_agency: str) -> dict:
    """Vérifie le chaînage du journal tel qu'il figure dans la sauvegarde (empreintes calculées avec l'agence d'origine)."""
    from .journal import _entry_digest

    own = sorted([r for r in rows if r.get("agency_id") == src_agency and r.get("hash")], key=lambda r: (r.get("at") or "", r.get("id")))
    hashes = {r["hash"] for r in own}
    bad = 0
    for i, r in enumerate(own):
        e = model(**_coerce(model, dict(r)))
        _as_datetime(e)
        if r["hash"] != _entry_digest(e, r.get("prev_hash")) or (i > 0 and r.get("prev_hash") and r["prev_hash"] not in hashes):
            bad += 1
    return {"entrees_verifiees": len(own), "chaine_sauvegarde_intacte": bad == 0, "anomalies": bad}


def restore_backup(db: Session, agency_id: str, data: bytes) -> dict:
    """Remplace toutes les données de l'agence courante par celles de l'archive."""
    m = read_manifest(data)
    zf = zipfile.ZipFile(io.BytesIO(data))
    src_agency = m["agency_id"]
    models = {**SYNC_MODELS, **EXTRA}
    # audit 1.9 : la sauvegarde d'une AUTRE agence encore présente sur ce serveur partage ses comptes et identifiants avec
    # elle ; la restaurer ici échouait en cours de route (erreur 500). Refus explicite AVANT toute suppression.
    if src_agency != agency_id and db.get(Agency, src_agency) is not None:
        raise ValueError(f"Cette sauvegarde est celle d'une autre agence présente sur ce serveur (« {m.get('agency_name')} ») : "
                         "elle ne peut pas être restaurée dans votre agence. Aucune donnée n'a été modifiée.")
    names = set(zf.namelist())
    # une archive d'une version antérieure ne contient pas les tables apparues depuis : restaurées vides
    tables = {name: (json.loads(zf.read(f"data/{name}.json")) if f"data/{name}.json" in names else []) for name in models}
    # audit de mission B29 : un identifiant de ligne déjà porté par une autre agence faisait échouer l'insertion après la
    # suppression (annulée en bloc, message générique). Contrôle AVANT toute suppression, avec la table en cause.
    for name, model in models.items():
        if "id" not in model.__table__.c:
            continue
        ids = [r.get("id") for r in tables[name] if r.get("id")]
        for i in range(0, len(ids), 500):
            clash = (db.query(model.id).filter(model.id.in_(ids[i:i + 500]), model.agency_id != agency_id).limit(1).first())
            if clash:
                raise ValueError(f"Cette sauvegarde contient des éléments (« {name} ») qui appartiennent à une autre agence "
                                 "présente sur ce serveur : elle ne peut pas être restaurée dans votre agence. "
                                 "Aucune donnée n'a été modifiée.")
    # suppression (ordre inverse des dépendances) ; PostgreSQL : autorise la purge du journal protégé, pour cette opération seulement
    if db.bind.dialect.name == "postgresql":
        from sqlalchemy import text

        db.execute(text("SET LOCAL archipel.allow_log_purge = 'on'"))
    db.query(DocumentChunk).filter(DocumentChunk.agency_id == agency_id).delete()
    for name in reversed(list(models)):
        db.query(models[name]).filter(models[name].agency_id == agency_id).delete(synchronize_session=False)
    db.flush()
    restored = {}
    chain: dict = {}
    prev_hash = None
    for name, model in models.items():
        rows = tables[name]
        if name == "audit_logs":
            chain = _verify_backup_chain(model, rows, src_agency)
            rows = sorted(rows, key=lambda r: (r.get("at") or "", r.get("id") or ""))
            prev_hash = None
        for row in rows:
            if name == "audit_logs" and row.get("agency_id") != src_agency:
                row["hash"] = row["prev_hash"] = None  # entrées d'une autre agence : conservées, hors chaînage
            row["agency_id"] = agency_id  # restauration dans l'agence courante
            if name == "change_log":
                row.pop("seq", None)
            obj = model(**_coerce(model, row))
            if name == "audit_logs" and row.get("hash"):
                # re-scellement sous l'identifiant de l'agence courante, à l'insertion (le journal est protégé en écriture)
                from .journal import _entry_digest

                _as_datetime(obj)
                obj.prev_hash = prev_hash
                obj.hash = _entry_digest(obj, prev_hash)
                prev_hash = obj.hash
            db.add(obj)
        restored[name] = len(rows)
        db.flush()
    a = json.loads(zf.read("data/agency.json"))
    agency = db.get(Agency, agency_id)
    for k in ("name", "siret", "address", "email", "phone"):
        setattr(agency, k, a.get(k))
    nfiles, rejected = 0, []
    for info in zf.infolist():
        if info.filename.startswith("files/") and not info.is_dir():
            key = info.filename[len("files/"):]
            parts = key.split("/")
            if len(parts) != 3 or ".." in parts:
                continue
            content = zf.read(info)
            # audit de mission B29 : le nom du fichier est son empreinte SHA-256 (stockage par contenu). Une archive
            # modifiée pouvait remplacer un fichier par un autre contenu sous le même nom : empreinte recalculée,
            # fichier écarté (et signalé) si elle diffère. Le fichier déjà présent sur le serveur n'est pas touché.
            sha = hashlib.sha256(content).hexdigest()
            if sha != parts[2] or parts[1] != sha[:2]:
                rejected.append(parts[2])
                continue
            new_key = f"{agency_id}/{parts[1]}/{parts[2]}"
            p = storage.path_for(new_key)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
            nfiles += 1
    if src_agency != agency_id:
        for v in db.query(DocumentVersion).filter(DocumentVersion.agency_id == agency_id):
            v.storage_key = v.storage_key.replace(src_agency + "/", agency_id + "/", 1)
    # Journal d'activité : la chaîne de la sauvegarde a été vérifiée AVANT restauration (avec l'identifiant d'agence
    # d'origine) ; elle est ensuite re-scellée sous l'identifiant de l'agence courante, contenu inchangé.
    db.info[("audit_last", agency_id)] = prev_hash
    resealed = chain.get("entrees_verifiees", 0)
    # Double authentification : un secret chiffré par un autre serveur (autre clé) est illisible ici. Plutôt que de
    # bloquer définitivement le compte, la double authentification est désactivée et signalée (à reconfigurer).
    from ..models import User
    from . import crypto

    totp_off = []
    for u in db.query(User).filter(User.agency_id == agency_id, User.totp_secret.isnot(None)):
        if not crypto.decrypt(u.totp_secret):
            u.totp_secret, u.totp_enabled = None, False
            totp_off.append(u.email)
    db.flush()
    out = {"restored": restored, "files": nfiles, "source": {k: m[k] for k in ("created_at", "agency_name", "app_version")},
           "journal": {**chain, "rescelle": resealed}}
    notices = []
    if rejected:
        out["files_rejected"] = len(rejected)
        notices.append(f"{len(rejected)} fichier(s) de l'archive écarté(s) : leur contenu ne correspond pas à leur empreinte "
                       "SHA-256 (archive modifiée ou endommagée). Les documents concernés gardent le fichier déjà présent "
                       "sur ce serveur, s'il existe.")
    if totp_off:
        notices.append(f"Double authentification désactivée pour {len(totp_off)} compte(s) (sauvegarde issue d'un autre serveur) : "
                       "à reconfigurer dans menu personnel › Mon compte et sécurité.")
    if notices:
        out["notice"] = " ".join(notices)
    return out
