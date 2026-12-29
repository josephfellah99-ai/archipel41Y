"""Synchronisation local-first entre un poste (mode bureau, SQLite) et le serveur central.

Principe (concurrence optimiste par version) :
- chaque modification locale marque la ligne `dirty` ; `base_version` mémorise la
  dernière version connue du serveur ;
- PUSH : le serveur accepte si sa version == base_version, sinon il renvoie un
  CONFLIT avec sa propre version des données ;
- PULL : le poste reçoit les lignes modifiées depuis son curseur (journal des
  modifications du serveur) ; une ligne locale non poussée et modifiée à distance
  devient un conflit ;
- les conflits ne sont jamais résolus silencieusement : l'utilisateur choisit
  « garder ma version » ou « garder la version du serveur ».
Les fichiers des documents sont transférés séparément et vérifiés par SHA-256.
"""
from __future__ import annotations

import hashlib
import logging
import math
import threading
import time
import uuid
from datetime import date, datetime
from decimal import Decimal

import httpx
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..crud import jsonable, to_dict
from ..db import SessionLocal, utcnow
from ..models import (Agency, ChangeLog, Document, DocumentVersion, Event, Project, SYNC_MODELS, Setting, SyncConflict,
                      Task, User, Conversation)
from . import settings_store, storage

log = logging.getLogger("archipel41.sync")
SKIP = {"dirty", "base_version"}
BATCH = 200


def row_payload(obj) -> dict:
    d = to_dict(obj, include_internal=True)
    for k in SKIP:
        d.pop(k, None)
    return d


def _coerce(model, data: dict) -> dict:
    out = {}
    cols = {c.key: c for c in inspect(model).mapper.columns}
    for k, v in data.items():
        if k not in cols or k in SKIP:
            continue
        col = cols[k]
        if v is not None:
            try:
                pt = col.type.python_type
            except NotImplementedError:
                pt = None
            if pt is datetime and isinstance(v, str):
                v = datetime.fromisoformat(v)
            elif pt is date and isinstance(v, str):
                v = date.fromisoformat(v[:10])
        out[k] = v
    return out


def _non_finite(value) -> bool:
    """Vrai si la valeur contient un nombre non fini (NaN, Infinity), y compris dans une colonne JSON."""
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, Decimal):
        return not value.is_finite()
    if isinstance(value, dict):
        return any(_non_finite(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_non_finite(v) for v in value)
    return False


# =========================================================================== côté SERVEUR
# Pièces figées : une facture ou un avoir émis, un contrat ou un avenant signé ne changent jamais par synchronisation, sauf
# les transitions de statut prévues par l'application (encaissement, solde, annulation par avoir).
_META = {"updated_at", "updated_by", "dirty", "created_at", "created_by"}
_FROZEN = {
    "FeeInvoice": (lambda o: o.status != "brouillon", {"status": {"emise": {"payee_partiellement", "payee", "annulee"},
                                                                   "payee_partiellement": {"payee", "annulee"}}}),
    "FeeContract": (lambda o: o.status in ("signe", "solde", "resilie"), {"status": {"signe": {"solde", "resilie"}}, "notes": None}),
    "FeeContractLine": (lambda o: _contract_signed(o.contract_id, o), {}),
    "FeeAmendment": (lambda o: o.status in ("signe", "annule"), {}),
    "FeePayment": (lambda o: True, {}),
}


def _contract_signed(contract_id, ref) -> bool:
    from sqlalchemy.orm import object_session

    from ..models import FeeContract

    sess = object_session(ref)
    c = sess.get(FeeContract, contract_id) if (sess and contract_id) else None
    return bool(c and c.status in ("signe", "solde", "resilie"))


def _frozen_violation(obj, data: dict) -> str | None:
    rule = _FROZEN.get(type(obj).__name__)
    if not rule or not rule[0](obj):
        return None
    allowed = rule[1]
    for k, v in data.items():
        if k in _META or k == "id":
            continue
        cur = getattr(obj, k, None)
        if to_dict(obj).get(k, cur) == v or cur == v:
            continue
        if k in allowed and (allowed[k] is None or v in allowed[k].get(str(cur), set())):
            continue
        return f"Pièce émise ou signée : « {k} » n'est pas modifiable (synchronisation refusée, établissez un avoir ou un avenant)."
    return None


def server_push(db: Session, user: User, device_id: str, changes: list[dict]) -> list[dict]:
    results = []
    for ch in changes[:1000]:
        entity, oid = ch.get("entity"), ch.get("id")
        model = SYNC_MODELS.get(entity)
        if model is None or not oid:
            results.append({"entity": entity, "id": oid, "status": "rejected", "reason": "Entité inconnue."})
            continue
        if entity == "users" and user.role != "admin" and oid != user.id:
            results.append({"entity": entity, "id": oid, "status": "rejected", "reason": "Droits insuffisants."})
            continue
        if user.role == "viewer":
            results.append({"entity": entity, "id": oid, "status": "rejected", "reason": "Compte en lecture seule."})
            continue
        # audit de mission B28 : une valeur mal formée (date illisible, texte dans une colonne numérique…) faisait
        # échouer tout le lot (erreur 500, jusqu'à 1 000 changements annulés) et les nombres non finis étaient stockés.
        # Le changement fautif est désormais rejeté avec son motif ; les autres sont appliqués.
        try:
            data = _coerce(model, ch.get("data") or {})
        except (ValueError, TypeError) as exc:
            results.append({"entity": entity, "id": oid, "status": "rejected", "reason": f"Valeur illisible ({exc})."})
            continue
        bad = sorted(k for k, v in data.items() if _non_finite(v))
        if bad:
            results.append({"entity": entity, "id": oid, "status": "rejected",
                            "reason": f"Nombre non fini (NaN ou infini) refusé : {', '.join(bad)}."})
            continue
        data.pop("agency_id", None)
        data.pop("version", None)
        obj = db.get(model, oid)
        base = int(ch.get("base_version") or 0)
        if obj is not None and obj.agency_id != user.agency_id:
            results.append({"entity": entity, "id": oid, "status": "rejected", "reason": "Isolation des agences."})
            continue
        frozen = _frozen_violation(obj, data) if obj is not None else None
        if obj is None and entity == "fee_contract_lines":
            from ..models import FeeContract

            parent = db.get(FeeContract, data.get("contract_id")) if data.get("contract_id") else None
            if parent is not None and (parent.agency_id != user.agency_id or parent.status in ("signe", "solde", "resilie")):
                frozen = "Contrat signé : ses lignes ne changent que par avenant (synchronisation refusée)."
        if frozen:
            results.append({"entity": entity, "id": oid, "status": "rejected", "reason": frozen})
            continue
        if obj is not None and obj.version != base:
            results.append({"entity": entity, "id": oid, "status": "conflict", "version": obj.version, "server": row_payload(obj)})
            continue
        try:
            # point de sauvegarde : une écriture refusée par la base n'annule que ce changement
            with db.begin_nested():
                if obj is None:
                    obj = model(**{**data, "id": oid})
                    obj.agency_id = user.agency_id
                    obj.version = 1
                    db.add(obj)
                    op = "create"
                else:
                    for k, v in data.items():
                        if k not in ("id", "created_at"):
                            setattr(obj, k, v)
                    obj.version = base + 1
                    op = "delete" if obj.deleted else "update"
                db.flush()
                db.add(ChangeLog(agency_id=user.agency_id, entity=entity, entity_id=oid, version=obj.version, op=op,
                                 user_id=user.id, device_id=device_id))
                db.flush()
        except (SQLAlchemyError, ValueError, TypeError) as exc:
            if obj is not None and obj in db:
                db.expire(obj)
            results.append({"entity": entity, "id": oid, "status": "rejected",
                            "reason": f"Écriture refusée par la base ({type(exc).__name__})."})
            continue
        results.append({"entity": entity, "id": oid, "status": "accepted", "version": obj.version})
    db.commit()
    return results


def server_pull(db: Session, user: User, since: int, limit: int = 500) -> dict:
    rows = (db.query(ChangeLog).filter(ChangeLog.agency_id == user.agency_id, ChangeLog.seq > since)
            .order_by(ChangeLog.seq).limit(limit).all())
    latest: dict[tuple, int] = {}
    for r in rows:
        latest[(r.entity, r.entity_id)] = r.seq
    out = []
    order = list(SYNC_MODELS)
    for (entity, eid), seq in sorted(latest.items(), key=lambda kv: (order.index(kv[0][0]) if kv[0][0] in order else 99, kv[1])):
        model = SYNC_MODELS.get(entity)
        obj = db.get(model, eid) if model else None
        if obj is None or obj.agency_id != user.agency_id:
            continue
        out.append({"entity": entity, "id": eid, "version": obj.version, "data": row_payload(obj)})
    cursor = rows[-1].seq if rows else since
    agency = db.get(Agency, user.agency_id)
    return {"changes": out, "cursor": cursor, "more": len(rows) == limit,
            "agency": {"id": agency.id, "name": agency.name, "is_demo": agency.is_demo}}


# =========================================================================== côté POSTE
class SyncClient:
    def __init__(self, db: Session, agency_id: str, http: httpx.Client | None = None):
        self.db = db
        self.agency_id = agency_id
        self.cfg = settings_store.get(db, agency_id, "sync")
        self.http = http or httpx.Client(timeout=60.0)

    def _url(self, path: str) -> str:
        return self.cfg["server_url"].rstrip("/") + path

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.cfg['token']}"}

    def _save_cfg(self, **patch) -> None:
        self.cfg.update(patch)
        settings_store.put(self.db, self.agency_id, "sync", patch)

    # ------------------------------------------------------------- raccordement
    def link(self, server_url: str, email: str, password: str, totp: str | None = None) -> dict:
        import platform

        device_id = self.cfg.get("device_id") or str(uuid.uuid4())
        body = {"email": email, "password": password, "device": f"{platform.node() or 'Poste'} ({device_id[:8]})"}
        if totp:
            body["totp"] = totp
        r = self.http.post(server_url.rstrip("/") + "/api/auth/login", json=body)
        if r.status_code == 401:
            detail = (r.json() or {}).get("detail") if r.headers.get("content-type", "").startswith("application/json") else None
            if isinstance(detail, dict) and detail.get("code") == "totp_requis":
                raise ValueError("Ce compte est protégé par la double authentification : saisissez le code à 6 chiffres.")
            raise ValueError("Identifiants refusés par le serveur.")
        r.raise_for_status()
        body = r.json()
        if (body.get("user") or {}).get("role") != "admin":
            raise ValueError("Le raccordement d'un poste au serveur exige un compte ADMINISTRATEUR du serveur "
                             "(la synchronisation échange toutes les données de l'agence).")
        remote_agency = body["agency"]["id"]
        new_agency = self.agency_id
        relinked = remote_agency != self.agency_id
        if relinked:
            new_agency = relink_agency(self.db, self.agency_id, remote_agency, body["agency"]["name"])
            self.agency_id = new_agency
        settings_store.put(self.db, new_agency, "sync", {
            "server_url": server_url.rstrip("/"), "email": email, "token": body["token"], "device_id": device_id,
            "enabled": True, "remote_agency_id": remote_agency, "last_pull_seq": 0, "last_error": None})
        self.db.commit()
        self.cfg = settings_store.get(self.db, new_agency, "sync")
        return {"agency_id": new_agency, "agency_name": body["agency"]["name"], "relinked": relinked}

    # ------------------------------------------------------------- push
    def push(self) -> dict:
        stats = {"sent": 0, "accepted": 0, "conflicts": 0, "rejected": 0, "files": 0}
        files: list = []
        self._send_queued_files(stats)  # fichiers restés en attente d'un cycle précédent
        for entity, model in SYNC_MODELS.items():
            while True:
                dirty = (self.db.query(model).filter(model.agency_id == self.agency_id, model.dirty.is_(True))
                         .limit(BATCH).all())
                if not dirty:
                    break
                payload = [{"entity": entity, "id": o.id, "base_version": o.base_version, "data": row_payload(o)} for o in dirty]
                r = self.http.post(self._url("/api/sync/push"), headers=self._headers(),
                                   json={"device_id": self.cfg["device_id"], "changes": payload})
                if r.status_code == 401:
                    raise PermissionError("Session expirée sur le serveur : reconnectez le poste (menu personnel › Synchronisation du poste).")
                r.raise_for_status()
                by_id = {o.id: o for o in dirty}
                for res in r.json()["results"]:
                    o = by_id.get(res["id"])
                    if o is None:
                        continue
                    stats["sent"] += 1
                    if res["status"] == "accepted":
                        o.version = o.base_version = res["version"]
                        o.dirty = False
                        stats["accepted"] += 1
                        if entity in ("document_versions", "reports"):
                            files.append([entity, o.id])
                    elif res["status"] == "conflict":
                        self._conflict(entity, o, res["server"], res["version"])
                        o.dirty = False
                        stats["conflicts"] += 1
                    else:
                        o.dirty = False
                        stats["rejected"] += 1
                        log.warning("Synchronisation refusée %s/%s : %s", entity, o.id, res.get("reason"))
                # le résultat du lot est enregistré AVANT l'envoi des fichiers : un envoi en échec ne l'annule plus
                # (faux conflits au cycle suivant, fichier jamais renvoyé) ; il reste dans la file, repris à chaque cycle
                self._queue_files(files)
                self.db.commit()
                self._send_queued_files(stats)
        return stats

    def _queue_files(self, items: list) -> None:
        pending = [x for x in (self.cfg.get("pending_files") or []) if isinstance(x, list) and len(x) == 2]
        for it in items:
            if it not in pending:
                pending.append(it)
        if items:
            self._save_cfg(pending_files=pending)
        items.clear()

    def _send_queued_files(self, stats: dict) -> None:
        """Envoie les fichiers en attente (versions de document, versions pour invités des rapports). Un échec réseau
        ou serveur laisse le fichier dans la file ; un refus définitif (empreinte, taille, document supprimé) l'en
        retire, avec un avertissement au journal."""
        from ..models import Report

        pending = [x for x in (self.cfg.get("pending_files") or []) if isinstance(x, list) and len(x) == 2]
        if not pending:
            return
        keep = []
        for i, (entity, oid) in enumerate(pending):
            obj = self.db.get(DocumentVersion if entity == "document_versions" else Report, oid)
            if obj is None or obj.agency_id != self.agency_id:
                continue
            try:
                sent = self._upload_file(obj) if entity == "document_versions" else self._upload_report_file(obj)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (410, 413, 422):
                    log.warning("Fichier %s/%s refusé par le serveur (%s) : retiré de la file.", entity, oid,
                                exc.response.status_code)
                    continue
                keep.append([entity, oid])
                continue
            except (httpx.ConnectError, httpx.TimeoutException, httpx.TransportError):
                keep.extend(pending[i:])  # serveur injoignable : tout le reste attend le cycle suivant
                break
            stats["files" if entity == "document_versions" else "report_files"] = (
                stats.get("files" if entity == "document_versions" else "report_files", 0) + sent)
        self._save_cfg(pending_files=keep)
        stats["files_pending"] = len(keep)
        self.db.commit()

    def _upload_file(self, v: DocumentVersion) -> int:
        if not storage.exists(v.storage_key):
            return 0
        data = storage.path_for(v.storage_key).read_bytes()
        r = self.http.put(self._url(f"/api/sync/files/{v.id}"), headers=self._headers(), content=data)
        r.raise_for_status()
        return 1

    @staticmethod
    def _report_file_key(agency_id: str, rep) -> str | None:
        return storage.guest_report_key(agency_id, rep.params)

    def _upload_report_file(self, rep) -> int:
        """Version pour invités d'un rapport (sans budget initial) : fichier hors versions de document, envoyé après la
        fiche du rapport. Tant qu'il manque au serveur, le rapport n'y est pas montré aux invités."""
        key = self._report_file_key(self.agency_id, rep)
        if not key or not storage.exists(key):
            return 0
        r = self.http.put(self._url(f"/api/sync/report-files/{rep.id}"), headers=self._headers(),
                          content=storage.path_for(key).read_bytes())
        r.raise_for_status()
        return 1

    def _download_report_file(self, report_id: str) -> int:
        from ..models import Report

        rep = self.db.get(Report, report_id)
        key = self._report_file_key(self.agency_id, rep) if rep else None
        if not key or storage.exists(key):
            return 0
        r = self.http.get(self._url(f"/api/sync/report-files/{report_id}"), headers=self._headers())
        if r.status_code != 200 or hashlib.sha256(r.content).hexdigest() != key.rsplit("/", 1)[1]:
            return 0
        storage.store_bytes(self.agency_id, r.content)
        return 1

    def _conflict(self, entity: str, local, remote: dict, remote_version: int) -> None:
        exists = (self.db.query(SyncConflict).filter(SyncConflict.entity_id == local.id, SyncConflict.status == "ouvert").first())
        if exists:
            exists.remote_data, exists.remote_version = jsonable(remote), remote_version
            exists.local_data = jsonable(row_payload(local))
            return
        self.db.add(SyncConflict(agency_id=self.agency_id, entity=entity, entity_id=local.id,
                                 local_data=jsonable(row_payload(local)), remote_data=jsonable(remote),
                                 local_version=local.version, remote_version=remote_version))

    # ------------------------------------------------------------- pull
    def pull(self) -> dict:
        stats = {"received": 0, "applied": 0, "conflicts": 0, "files": 0}
        since = int(self.cfg.get("last_pull_seq") or 0)
        touched_versions, touched_reports = [], []
        while True:
            r = self.http.get(self._url("/api/sync/pull"), headers=self._headers(), params={"since": since})
            if r.status_code == 401:
                raise PermissionError("Session expirée sur le serveur : reconnectez le poste (menu personnel › Synchronisation du poste).")
            r.raise_for_status()
            body = r.json()
            for ch in body["changes"]:
                stats["received"] += 1
                res = self._apply(ch)
                stats[res] = stats.get(res, 0) + 1
                if ch["entity"] == "document_versions" and res == "applied":
                    touched_versions.append(ch["id"])
                elif ch["entity"] == "reports" and res == "applied":
                    touched_reports.append(ch["id"])
            since = body["cursor"]
            self._save_cfg(last_pull_seq=since)
            self.db.commit()
            if not body["more"]:
                break
        # fichiers manquants sur ce poste, reçus à ce tirage ou restés absents d'un précédent (fichier pas encore déposé
        # sur le serveur, coupure) : redemandés à chaque cycle
        from ..models import Report

        touched_versions += [vid for (vid,) in self.db.query(DocumentVersion.id).filter(
            DocumentVersion.agency_id == self.agency_id, DocumentVersion.file_synced.is_(False)) if vid not in touched_versions]
        touched_reports += [r.id for r in self.db.query(Report).filter(Report.agency_id == self.agency_id)
                            if r.id not in touched_reports and (k := self._report_file_key(self.agency_id, r)) and not storage.exists(k)]
        for vid in touched_versions:
            stats["files"] += self._download_file(vid)
        for rid in touched_reports:
            stats["report_files"] = stats.get("report_files", 0) + self._download_report_file(rid)
        self.db.commit()
        return stats

    def _apply(self, ch: dict) -> str:
        model = SYNC_MODELS[ch["entity"]]
        data = _coerce(model, ch["data"])
        data["agency_id"] = self.agency_id
        obj = self.db.get(model, ch["id"])
        if ch["entity"] == "users" and obj is None:
            dup = self.db.query(User).filter(User.email == data.get("email"), User.id != ch["id"]).first()
            if dup:
                merge_user(self.db, dup.id, ch["id"])
        if obj is None:
            obj = model(**data)
            obj.dirty, obj.base_version = False, ch["version"]
            self.db.add(obj)
            self.db.flush()
            return "applied"
        open_conflict = (self.db.query(SyncConflict).filter(SyncConflict.entity_id == obj.id, SyncConflict.status == "ouvert").first())
        if open_conflict:
            # conflit en attente de décision : on met à jour la version serveur connue, sans toucher aux données locales
            open_conflict.remote_data, open_conflict.remote_version = jsonable(ch["data"]), ch["version"]
            return "conflicts"
        if obj.dirty and ch["version"] > obj.base_version:
            self._conflict(ch["entity"], obj, ch["data"], ch["version"])
            obj.dirty = False
            return "conflicts"
        if ch["version"] > obj.base_version or ch["version"] > obj.version:
            for k, v in data.items():
                if k != "id":
                    setattr(obj, k, v)
            obj.version = obj.base_version = ch["version"]
            obj.dirty = False
            return "applied"
        if not obj.dirty and ch["version"] == obj.version:
            # même version, rien en attente sur le poste : le serveur fait foi. Une donnée dérivée y est enregistrée
            # sans changer la version (coordonnées géocodées, revue R05) ; sans cela le poste ne la recevait jamais.
            # comparaison au format du serveur (jsonable des deux côtés) : sinon dates (UTCDateTime, restées en texte
            # après _coerce) et montants (Decimal / float) paraissaient toujours différents (revue indépendante)
            raw = ch["data"]
            diff = {k: v for k, v in data.items() if k not in ("id", "agency_id") and k in raw
                    and jsonable(getattr(obj, k, None)) != jsonable(raw[k])}
            if diff:
                for k, v in diff.items():
                    setattr(obj, k, v)
                obj.base_version = ch["version"]
                return "applied"
        return "skipped"

    def _download_file(self, version_id: str) -> int:
        v = self.db.get(DocumentVersion, version_id)
        if v is None:
            return 0
        local_key = f"{self.agency_id}/{v.sha256[:2]}/{v.sha256}"
        if v.storage_key != local_key:
            v.storage_key = local_key
        if storage.exists(local_key):
            v.file_synced = True
            return 0
        r = self.http.get(self._url(f"/api/sync/files/{version_id}"), headers=self._headers())
        if r.status_code != 200:
            v.file_synced = False
            return 0
        if hashlib.sha256(r.content).hexdigest() != v.sha256:
            log.error("Empreinte invalide pour le fichier %s", version_id)
            v.file_synced = False
            return 0
        storage.store_bytes(self.agency_id, r.content)
        v.file_synced = True
        doc = self.db.get(Document, v.document_id)
        if doc and doc.current_version == v.number:
            from .documents import index_document, run_extraction

            ex = run_extraction(storage.path_for(local_key), v.filename)
            v.text = ex.text or None
            index_document(self.db, doc, v, ex)
        return 1

    def run(self) -> dict:
        if not self.cfg.get("server_url") or not self.cfg.get("token"):
            raise ValueError("Synchronisation non configurée.")
        started = time.time()
        try:
            push = self.push()
            pull = self.pull()
            self._save_cfg(last_sync_at=utcnow().isoformat(), last_error=None)
            self.db.commit()
            return {"ok": True, "push": push, "pull": pull, "duration_s": round(time.time() - started, 2)}
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            self.db.rollback()
            self._save_cfg(last_error="Serveur injoignable : les modifications restent enregistrées sur ce poste "
                                      f"et seront envoyées au retour du réseau ({type(exc).__name__}).")
            self.db.commit()
            raise
        except Exception as exc:
            self.db.rollback()
            self._save_cfg(last_error=str(exc)[:500])
            self.db.commit()
            raise


# =========================================================================== utilitaires
def merge_user(db: Session, old_id: str, new_id: str) -> None:
    """Fusionne un compte local avec le compte serveur de même e-mail (remappe les références)."""
    for model, col in ((Task, "responsible_id"), (Event, "organizer_id"), (Conversation, "user_id")):
        db.query(model).filter(getattr(model, col) == old_id).update({col: new_id}, synchronize_session=False)
    for p in db.query(Project).all():
        if any(m.get("user_id") == old_id for m in p.team or []):
            p.team = [{**m, "user_id": new_id} if m.get("user_id") == old_id else m for m in p.team]
    for e in db.query(Event).all():
        if any(m.get("user_id") == old_id for m in e.participants or []):
            e.participants = [{**m, "user_id": new_id} if m.get("user_id") == old_id else m for m in e.participants]
    db.query(User).filter(User.id == old_id).delete()
    db.flush()


def relink_agency(db: Session, old: str, new: str, name: str) -> str:
    """Rattache les données locales à l'agence du serveur (même identifiant des deux côtés)."""
    old_agency = db.get(Agency, old)
    if db.get(Agency, new) is None:
        db.add(Agency(id=new, name=name, siret=old_agency.siret if old_agency else None,
                      address=old_agency.address if old_agency else None))
        db.flush()
    from ..models import (AuditLog, CalendarAccount, ConnectionLog, DocumentChunk, ErrorLog, GuestSession, Invitation)

    for model in list(SYNC_MODELS.values()) + [Setting, ChangeLog, AuditLog, SyncConflict, DocumentChunk, ConnectionLog, ErrorLog,
                                               Invitation, GuestSession, CalendarAccount]:
        db.query(model).filter(model.agency_id == old).update({"agency_id": new}, synchronize_session=False)
    from .journal import reseal_agency

    reseal_agency(db, new)  # l'identifiant d'agence entre dans l'empreinte du journal chaîné
    for model in SYNC_MODELS.values():
        db.query(model).filter(model.agency_id == new).update({"dirty": True, "base_version": 0}, synchronize_session=False)
    for v in db.query(DocumentVersion).filter(DocumentVersion.agency_id == new):
        if storage.exists(v.storage_key):
            data = storage.path_for(v.storage_key).read_bytes()
            v.storage_key, _ = storage.store_bytes(new, data)
    from ..models import Report

    for rep in db.query(Report).filter(Report.agency_id == new):  # versions pour invités des rapports (sans budget initial)
        key = SyncClient._report_file_key(old, rep)
        if key and storage.exists(key):
            storage.store_bytes(new, storage.path_for(key).read_bytes())
    if old_agency:
        db.delete(old_agency)
    db.flush()
    return new


_thread: threading.Thread | None = None
_stop = threading.Event()


def start_background(interval_seconds: int = 60) -> None:
    """Boucle de synchronisation automatique (mode bureau)."""
    global _thread
    if _thread and _thread.is_alive():
        return

    def loop():
        last_run: dict[str, float] = {}
        while not _stop.wait(interval_seconds):
            db = SessionLocal()
            try:
                for s in db.query(Setting).filter(Setting.key == "sync").all():
                    cfg = settings_store.get(db, s.agency_id, "sync")
                    if not cfg.get("enabled") or not cfg.get("token"):
                        continue
                    every = max(1, int(cfg.get("interval_minutes") or 5)) * 60
                    if time.time() - last_run.get(s.agency_id, 0) < every:
                        continue
                    last_run[s.agency_id] = time.time()
                    try:
                        SyncClient(db, s.agency_id).run()
                    except Exception as exc:  # erreur déjà consignée dans la configuration
                        log.info("Synchronisation automatique non aboutie : %s", exc)
            finally:
                db.close()

    _thread = threading.Thread(target=loop, name="archipel41-sync", daemon=True)
    _thread.start()


def stop_background() -> None:
    _stop.set()
