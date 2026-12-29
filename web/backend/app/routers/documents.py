"""Module 08 – Bibliothèque documentaire."""
from __future__ import annotations

import io
import json
import zipfile
from contextlib import ExitStack
from datetime import date as DateType
from pathlib import Path
from typing import Callable
from urllib.parse import quote as urlquote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import Text, cast, or_, select
from sqlalchemy.orm import Session

from ai.document_analysis.extract import open_zip

from ..crud import audit, create_obj, delete_obj, get_owned, record_change, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import ChangeLog, Document, DocumentAnnotation, DocumentChunk, DocumentVersion, Project, User
from ..schemas import DOC_CATEGORIES, DocumentPatch
from ..security import module_level, require
from ..services import ai as ai_service
from ..services import documents as docsvc
from ..services import courriel, referentiel, storage, viewers

router = APIRouter(prefix="/api/documents", tags=["documents"])


def doc_out(db: Session, d: Document) -> dict:
    out = to_dict(d)
    out["versions_count"] = d.current_version
    out["validity"] = ("obsolete" if d.replaced_by_id else "a_mettre_a_jour" if d.status == "a_corriger"
                       else "valide" if d.status in ("valide", "diffuse") else "en_vigueur")
    return out


@router.get("/categories")
def categories(user: User = Depends(require("read"))):
    return DOC_CATEGORIES


@router.get("")
def list_documents(project_id: str | None = None, category: str | None = None, q: str | None = None,
                   tag: str | None = None, folder: str | None = None, status: str | None = None, limit: int = Query(500, ge=1),
                   doc_kind: str | None = None, kind_pending: bool = False, company_id: str | None = None,
                   lot_id: str | None = None, date_from: DateType | None = None, date_to: DateType | None = None,
                   user: User = Depends(require("read")), db: Session = Depends(get_db)):
    query = scoped_query(db, Document, user)
    if doc_kind:
        query = query.filter(Document.doc_kind == doc_kind)
    if kind_pending:
        query = query.filter(Document.doc_kind_status == "a_valider")
    # audit de mission B14 : dates contrôlées (422 si illisibles) avant d'entrer dans la requête
    if date_from:
        query = query.filter(Document.created_at >= date_from.isoformat())
    if date_to:
        query = query.filter(Document.created_at <= date_to.isoformat() + "T23:59:59")
    if folder == "__none__":
        query = query.filter(or_(Document.folder.is_(None), Document.folder == ""))
    elif folder:
        query = query.filter(or_(Document.folder == folder, Document.folder.like(folder.rstrip("/") + "/%")))
    if status:
        query = query.filter(Document.status == status)
    if project_id == "none":
        query = query.filter(Document.project_id.is_(None))
    elif project_id:
        query = query.filter(Document.project_id == project_id)
    if category:
        query = query.filter(Document.category == category)
    if q:
        like = f"%{q}%"
        ids = [r[0] for r in db.query(DocumentVersion.document_id).filter(
            DocumentVersion.agency_id == user.agency_id, DocumentVersion.text.ilike(like)).limit(500)]
        query = query.filter(or_(Document.name.ilike(like), Document.description.ilike(like), Document.id.in_(ids)))
    # audit de mission B17 : étiquette, entreprise et lot étaient filtrés en Python APRÈS la limite — seuls les 500 documents
    # les plus récents étaient examinés (mesuré : 10 documents rendus sur 400 étiquetés, pour 20 000 documents). Entreprise
    # et lot sont filtrés en SQL (champ JSON « linked », portable SQLite / PostgreSQL) ; l'étiquette est présélectionnée
    # en SQL sur le texte JSON, puis contrôlée exactement, avant la limite.
    if company_id:
        from ..models import Quote

        quote_ids = select(Quote.id).where(Quote.agency_id == user.agency_id, Quote.company_id == company_id)
        query = query.filter(or_(Document.linked["company_id"].as_string() == company_id,
                                 Document.linked["quote_id"].as_string().in_(quote_ids)))
    if lot_id:
        query = query.filter(Document.linked["lot_id"].as_string() == lot_id)
    cap = min(limit, 2000)
    query = query.order_by(Document.updated_at.desc())
    if tag:
        forms = {json.dumps(tag), json.dumps(tag, ensure_ascii=False)}  # élément tel qu'il est écrit dans le JSON
        query = query.filter(or_(*(cast(Document.tags, Text).like("%" + _like_escape(f) + "%", escape="!") for f in forms)))
        rows = [r for r in query.all() if tag in (r.tags or [])][:cap]
    else:
        rows = query.limit(cap).all()
    return [doc_out(db, d) for d in rows]


def _like_escape(s: str) -> str:
    return s.replace("!", "!!").replace("%", "!%").replace("_", "!_")


def _next_revision(rev: str | None) -> str | None:
    """A → B, B → C… ; indice numérique 01 → 02. Sans indice initial, aucun n'est inventé."""
    if not rev:
        return None
    if rev.isdigit():
        return str(int(rev) + 1).zfill(len(rev))
    if len(rev) == 1 and rev.isalpha() and rev.upper() != "Z":
        return chr(ord(rev.upper()) + 1)
    return None


def _after_new_version(db: Session, user: User, d: Document, previous: DocumentVersion, revision: str | None) -> None:
    """Nouvelle version : indice, résumé des changements détectables, information des destinataires des transmissions
    antérieures (dont la version est désormais remplacée). L'ancienne version reste consultable."""
    import difflib

    from ..models import Transmittal, TransmittalItem, TransmittalRecipient
    from ..services.collab import notify

    v = docsvc.current_version(db, d)
    rev = revision or _next_revision(d.revision)
    if rev:
        v.revision, d.revision = rev, rev
    if previous.sha256 == v.sha256:
        v.change_summary = "Fichier identique à la version précédente (même empreinte SHA-256)."
    elif previous.text and v.text:
        diff = [ln for ln in difflib.unified_diff(previous.text.splitlines(), v.text.splitlines(), lineterm="", n=0)
                if not ln.startswith(("---", "+++", "@@"))]
        add, rem = len([x for x in diff if x.startswith("+")]), len([x for x in diff if x.startswith("-")])
        v.change_summary = (f"{add} ligne(s) ajoutée(s), {rem} supprimée(s) par rapport à la version {previous.number}."
                            if add or rem else f"Texte identique à la version {previous.number} (changement de mise en page ou d'image ?).")
    else:
        v.change_summary = "Changements non détectables automatiquement (plan, image) : comparez visuellement."
    if d.status in ("valide", "diffuse", "a_corriger", "refuse"):
        d.status = "corrige" if d.status in ("a_corriger", "refuse") else "a_verifier"  # une nouvelle version doit être revérifiée
    tids = {it.transmittal_id for it in db.query(TransmittalItem).filter(TransmittalItem.document_id == d.id, TransmittalItem.deleted.is_(False))}
    users = set()
    for t in db.query(Transmittal).filter(Transmittal.id.in_(tids or {""}), Transmittal.status.notin_(["brouillon", "annule"])):
        users |= {r.user_id for r in db.query(TransmittalRecipient).filter(TransmittalRecipient.transmittal_id == t.id) if r.user_id}
        users.add(t.sender_id)
    if users:
        notify(db, d.agency_id, users, kind="nouvelle_version", title=f"Nouvelle version de « {d.name} » (v{v.number}{' – indice ' + rev if rev else ''})",
               body="Les transmissions antérieures portent sur une version désormais remplacée.", link=f"/documents?doc={d.id}",
               project_id=d.project_id, actor_id=user.id, module="documents", level="action")


# ------------------------------------------------------------------ corbeille, restauration, suppression définitive
@router.get("/trash")
def trash(project_id: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Documents supprimés (logiquement) et restaurables, avec l'auteur et la date de la suppression."""
    from ..security import accessible_project_ids

    q = db.query(Document).filter(Document.agency_id == user.agency_id, Document.deleted.is_(True), Document.purged_at.is_(None))
    if project_id:
        q = q.filter(Document.project_id == project_id)
    from ..crud import closed_modules, without_hidden_reports

    q = without_hidden_reports(db, q, Document, user.agency_id, closed_modules(user))  # B41 : rapport d'un module fermé
    allowed = accessible_project_ids(db, user)
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    return [doc_out(db, d) | {"deleted_by": names.get(d.updated_by, "—"), "deleted_at": d.updated_at.isoformat()}
            for d in q.order_by(Document.updated_at.desc()).limit(1000)
            if allowed is None or d.project_id is None or d.project_id in allowed]


@router.post("/{doc_id}/restore")
def restore(doc_id: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user, allow_deleted=True)
    if not d.deleted:
        raise HTTPException(409, "Ce document n'est pas dans la corbeille.")
    if d.purged_at:
        raise HTTPException(410, "Ce document a été supprimé définitivement : son contenu ne peut plus être restauré.")
    d.deleted = False
    d.version += 1
    d.updated_by, d.updated_at = user.id, utcnow()
    record_change(db, d, "update", user, {"deleted": {"avant": True, "apres": False}})
    audit(db, user, "restore", "documents", d.id, f"Restauration de « {d.name} »", request, project_id=d.project_id)
    try:  # réindexation pour la recherche (le texte extrait est conservé avec la version)
        v = docsvc.current_version(db, d)
        if v.text:
            from ai.document_analysis.extract import ExtractResult, Page

            ex = ExtractResult(filename=v.filename, pages=[Page(number=1, text=v.text)])
            docsvc.index_document(db, d, v, ex, ai_service.get_embedder(db, user.agency_id))
    except HTTPException:
        pass
    db.commit()
    return doc_out(db, d)


PURGE_CONFIRM = "SUPPRIMER DÉFINITIVEMENT"
PROTECTED_KINDS = {"facture", "avoir", "situation", "decompte", "marche", "avenant", "bon_commande", "ordre_service",
                   "devis_signe"}


@router.post("/{doc_id}/purge")
def purge(doc_id: str, payload: dict, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """Suppression définitive (administrateur) d'un document déjà placé dans la corbeille : le CONTENU des fichiers est
    effacé ; la fiche, ses métadonnées et son historique restent dans le journal. Motif obligatoire.
    Les pièces contractuelles et financières exigent une confirmation explicite de la politique de conservation de l'agence."""
    d = get_owned(db, Document, doc_id, user, allow_deleted=True)
    if not d.deleted:
        raise HTTPException(409, "Placez d'abord le document dans la corbeille.")
    if d.purged_at:
        raise HTTPException(409, "Document déjà supprimé définitivement.")
    if (payload.get("confirm") or "").strip().upper() != PURGE_CONFIRM:
        raise HTTPException(422, f"Tapez « {PURGE_CONFIRM} » pour confirmer.")
    reason = (payload.get("reason") or "").strip()
    if len(reason) < 10:
        raise HTTPException(422, "Indiquez le motif de la suppression définitive (10 caractères au moins).")
    protected = d.doc_kind in PROTECTED_KINDS or d.category in ("facture", "contrat")
    if protected and not payload.get("retention_checked"):
        raise HTTPException(409, "Pièce contractuelle ou financière : confirmez que la durée de conservation applicable "
                                 "(définie par l'agence) est échue avant de la supprimer définitivement.")
    versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id).all()
    keys = {v.storage_key for v in versions}
    # contenus repris par un autre document (stockage par contenu) : jamais effacés ; un document déjà supprimé
    # définitivement ne protège plus rien (sinon le dernier contenu partagé ne serait jamais effacé)
    purged = [i for (i,) in db.query(Document.id).filter(Document.agency_id == d.agency_id, Document.purged_at.isnot(None))]

    def _autres_versions(cles):
        q = db.query(DocumentVersion.storage_key).filter(DocumentVersion.agency_id == d.agency_id,
                                                         DocumentVersion.document_id != d.id, DocumentVersion.storage_key.in_(cles))
        return {k for (k,) in (q.filter(DocumentVersion.document_id.notin_(purged)) if purged else q)}

    others = _autres_versions(keys)
    erased = 0
    # versions pour invités (sans budget initial) des rapports de ce document : effacées aussi, sauf contenu repris ailleurs
    from ..models import Report

    reps = db.query(Report.document_id, Report.params).filter(Report.agency_id == d.agency_id).all()
    guest_keys = {k for did, prm in reps if did == d.id and (k := storage.guest_report_key(d.agency_id, prm))}
    others |= {k for did, prm in reps if did != d.id and did not in purged
               and (k := storage.guest_report_key(d.agency_id, prm))} & (keys | guest_keys)
    if guest_keys:
        others |= _autres_versions(guest_keys)
    for k in (keys | guest_keys) - others:  # un contenu partagé par un autre document n'est jamais effacé
        try:
            p = storage.path_for(k)
            if p.exists():
                p.unlink()
                erased += 1
        except ValueError:
            pass
    for v in versions:
        v.text = None
    db.query(DocumentChunk).filter(DocumentChunk.document_id == d.id).delete()
    d.purged_at, d.purge_reason = utcnow(), reason
    d.version += 1
    record_change(db, d, "update", user, {"purge": {"motif": reason, "fichiers_effaces": erased}})
    audit(db, user, "purge_document", "documents", d.id, f"Suppression définitive de « {d.name} » – motif : {reason}", request,
          project_id=d.project_id)
    db.commit()
    return {"ok": True, "files_erased": erased, "message": "Contenu effacé ; la fiche et son historique sont conservés."}


@router.post("/upload", status_code=201)
async def upload(request: Request, files: list[UploadFile] = File(...), project_id: str | None = Form(None),
                 category: str | None = Form(None), confidential: bool = Form(False), tags: str | None = Form(None),
                 expand_archives: bool = Form(True), user: User = Depends(require("write")), db: Session = Depends(get_db)):
    with ExitStack() as stack:
        return await _upload(stack, files, project_id, category, confidential, tags, expand_archives, user, db)


async def _upload(stack: ExitStack, files, project_id, category, confidential, tags, expand_archives, user, db):
    created, report = [], []
    tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()]
    # audit de mission B16 : le contenu des fichiers d'une archive est lu à la demande (open_zip), fichier par fichier,
    # au contrôle puis à l'enregistrement, au lieu d'être gardé tout entier en mémoire pendant la requête
    items: list[tuple[str, Callable[[], bytes]]] = []
    for f in files:
        data = await f.read()
        if expand_archives and (f.filename or "").lower().endswith(".zip"):
            tmp = docsvc.temp_copy(data, ".zip")
            stack.callback(tmp.unlink, missing_ok=True)
            del data
            try:
                members = stack.enter_context(open_zip(tmp))
                for m in members:  # revue du cycle 2 : fichier altéré (CRC faux) refusé ici, avant toute lecture ou écriture
                    m.verify()
                items += [(m.name, m.read) for m in members]
            except (zipfile.BadZipFile, ValueError) as exc:
                raise HTTPException(422, f"Archive ZIP « {f.filename} » invalide : {exc}. Aucun fichier n'a été enregistré.")
        else:
            items.append((f.filename or "fichier", (lambda d: lambda: d)(data)))
    # 1.8 : TOUS les fichiers sont contrôlés avant d'en enregistrer un seul — un lot n'est jamais importé à moitié et
    # chaque refus est nommé (auparavant : arrêt au premier fichier refusé, sans son nom, après stockage des précédents)
    refused = []
    for name, read in items:
        try:
            docsvc.check_upload(storage.safe_filename(name), read())
        except HTTPException as exc:
            refused.append((name, exc.status_code, str(exc.detail)))
    if refused:
        if len(items) == 1:
            raise HTTPException(refused[0][1], refused[0][2])
        detail = "; ".join(f"« {n} » : {m}" for n, _, m in refused)
        raise HTTPException(refused[0][1] if len({c for _, c, _ in refused}) == 1 else 422,
                            f"{len(refused)} fichier(s) refusé(s) sur {len(items)} – aucun fichier du lot n'a été enregistré. {detail}")
    for name, read in items:
        content = read()
        dups = _duplicates(db, user, content)
        doc, ex = docsvc.add_document(db, user, name, content, project_id=project_id or None, category=category,
                                      confidential=confidential, tags=tag_list)
        created.append(doc_out(db, doc))
        rep = {"document_id": doc.id, "name": doc.name, **ex.to_dict(), **_advice(db, doc, ex.text), "doublon_de": dups}
        if dups:  # signalé, jamais bloqué ni fusionné : la décision reste à l'utilisateur
            rep["warnings"] = list(rep.get("warnings") or []) + [
                f"Contenu identique à un document déjà présent : « {dups[0]['name']} »" + (f" et {len(dups) - 1} autre(s)" if len(dups) > 1 else "") + "."]
        report.append(rep)
        if doc.extension in ("eml", "msg"):  # 1.10 : courriel conservé tel quel, pièces jointes en documents liés
            pieces, warns = _importer_courriel(db, user, doc, content, tag_list)
            rep["warnings"] = list(rep.get("warnings") or []) + warns
            created[-1] = doc_out(db, doc)
            for d2, ex2 in pieces:
                created.append(doc_out(db, d2))
                report.append({"document_id": d2.id, "name": d2.name, **ex2.to_dict(), **_advice(db, d2, ex2.text),
                               "doublon_de": [], "courriel_id": doc.id})
    db.commit()
    return {"documents": created, "extraction": report}


def _duplicates(db: Session, user: User, content: bytes) -> list[dict]:
    """Documents déjà présents (visibles de l'utilisateur) dont une version a exactement le même contenu (SHA-256)."""
    import hashlib

    from ..models import DocumentVersion

    sha = hashlib.sha256(content).hexdigest()
    ids = {r[0] for r in db.query(DocumentVersion.document_id).filter(DocumentVersion.sha256 == sha)}
    if not ids:
        return []
    docs = scoped_query(db, Document, user).filter(Document.id.in_(ids)).limit(5).all()
    return [{"id": d.id, "name": d.name, "project_id": d.project_id} for d in docs]


# ------------------------------------------------------------------ 1.10 — courriels (.eml) et pièces jointes
MSG_NON_DISPONIBLE = ("Courriel Outlook (.msg) conservé tel quel : l'extraction des pièces jointes n'est pas disponible "
                      "(aucune bibliothèque de lecture des .msg n'est installée).")


def _doublon_projet(db: Session, user: User, project_id: str | None, data: bytes) -> Document | None:
    """Pièce du même projet (visible de l'utilisateur) dont une version a exactement le même contenu (SHA-256)."""
    sha = courriel.sha256(data)
    q = scoped_query(db, Document, user).join(DocumentVersion, DocumentVersion.document_id == Document.id) \
        .filter(DocumentVersion.sha256 == sha)
    q = q.filter(Document.project_id == project_id) if project_id else q.filter(Document.project_id.is_(None))
    return q.order_by(Document.created_at).first()


def _date_fr(iso: str | None) -> str | None:
    from datetime import datetime

    return datetime.fromisoformat(iso).strftime("%d/%m/%Y") if iso else None


def _piece_jointe(db: Session, user: User, mail: Document, info: dict, nom: str, data: bytes, tags: list[str] | None):
    """Crée une pièce jointe comme document distinct, liée au courriel, ou rend (None, motif | doublon)."""
    nom = storage.safe_filename(nom)
    try:
        docsvc.check_upload(nom, data)
        courriel.controle_archive(nom, data)
    except HTTPException as exc:
        return None, {"refus": str(exc.detail)}
    dup = _doublon_projet(db, user, mail.project_id, data)
    if dup is not None:
        return None, {"doublon": dup}
    objet, date = info.get("objet") or "(sans objet)", _date_fr(info.get("date"))
    d, ex = docsvc.add_document(
        db, user, nom, data, project_id=mail.project_id, confidential=mail.confidential, tags=tags,
        description=f"Pièce jointe du courriel « {objet} »" + (f" du {date}" if date else ""),
        linked={"courriel_id": mail.id, "courriel_objet": info.get("objet"), "courriel_date": info.get("date")})
    d.related_ids = [mail.id]
    return (d, ex), None


def _importer_courriel(db: Session, user: User, mail: Document, data: bytes, tags: list[str] | None) -> tuple[list, list[str]]:
    """Lit un courriel déposé : description (expéditeur, date, objet), texte, pièces jointes. Ne lève jamais : le courriel
    reste enregistré tel quel et chaque échec est rendu avec sa cause. Rend ([(document, extraction)], avertissements)."""
    ext = Path(mail.name).suffix.lower()
    if ext == ".msg":
        mail.linked = {**(mail.linked or {}), "courriel": {"format": "msg", "extraction": "non_disponible"}}
        return [], [MSG_NON_DISPONIBLE]
    c = courriel.lire(data)
    info: dict = {"format": "eml"}
    if c.erreur:
        info["erreur"] = c.erreur
        mail.linked = {**(mail.linked or {}), "courriel": info}
        return [], [f"Courriel enregistré tel quel, mais sa lecture a échoué : {c.erreur}."]
    # l'expéditeur figure dans la description de la fiche (consultable par les seuls ayants droit du projet),
    # jamais dans le journal technique ni dans les traces du serveur
    mail.description = courriel.description(c) if not mail.description else f"{mail.description}\n{courriel.description(c)}"
    if c.texte:
        v = db.query(DocumentVersion).filter(DocumentVersion.document_id == mail.id,
                                             DocumentVersion.number == mail.current_version).first()
        if v is not None and not v.text:
            v.text = c.texte
    info.update(objet=c.objet, date=c.date.isoformat() if c.date else None, hors_profondeur=c.hors_profondeur)
    new, refusees, doublons, warnings = [], [], [], []
    for p in c.pieces:
        res, why = _piece_jointe(db, user, mail, info, p.nom, p.data, tags)
        if res:
            new.append(res)
        elif "refus" in why:
            refusees.append({"nom": p.nom, "motif": why["refus"]})
        else:
            doublons.append({"nom": p.nom, "document_id": why["doublon"].id, "document_nom": why["doublon"].name})
    info.update(pieces_jointes=[d.id for d, _ in new], pieces_jointes_noms=[d.name for d, _ in new], refusees=refusees, doublons=doublons,
                images_signature=[{"index": i, "nom": s.nom, "taille": len(s.data)} for i, s in enumerate(c.signatures)])
    mail.linked = {**(mail.linked or {}), "courriel": info}
    mail.related_ids = list(dict.fromkeys([*(mail.related_ids or []), *(d.id for d, _ in new)]))
    if new:
        warnings.append(f"{len(new)} pièce(s) jointe(s) extraite(s) du courriel, chacune avec sa proposition de classement.")
    warnings += [f"Pièce jointe « {r['nom']} » refusée : {r['motif']}" for r in refusees]
    warnings += [f"Pièce jointe « {x['nom']} » non copiée : contenu identique à « {x['document_nom']} », déjà dans le projet "
                 "(lien proposé dans la fiche du courriel)." for x in doublons]
    if c.signatures:
        warnings.append(f"{len(c.signatures)} image(s) de signature non importée(s) (importables depuis la fiche du courriel).")
    if c.hors_profondeur:
        warnings.append(f"Courriel(s) imbriqué(s) au-delà de {courriel.PROFONDEUR_MAX} niveaux, pièces non extraites : "
                        + ", ".join(f"« {s} »" for s in c.hors_profondeur) + ".")
    return new, warnings


def _courriel_de(db: Session, user: User, did: str) -> tuple[Document, dict]:
    mail = get_owned(db, Document, did, user)
    info = (mail.linked or {}).get("courriel")
    if not info or info.get("format") != "eml" or info.get("erreur"):
        raise HTTPException(422, "Ce document n'est pas un courriel lu par Archipel41.")
    from ..security import check_project_access

    check_project_access(db, user, mail.project_id, write=True)
    return mail, info


@router.post("/{did}/courriel/signatures")
def importer_signatures(did: str, payload: dict, request: Request, user: User = Depends(require("write")),
                        db: Session = Depends(get_db)):
    """Importe à la demande des images de signature d'un courriel (relues dans l'original conservé)."""
    mail, info = _courriel_de(db, user, did)
    idx = payload.get("indices")
    sigs = info.get("images_signature") or []
    if not isinstance(idx, list) or not idx or any(not isinstance(i, int) or not 0 <= i < len(sigs) for i in idx):
        raise HTTPException(422, f"Indices d'images invalides (ce courriel en compte {len(sigs)}).")
    v = db.query(DocumentVersion).filter(DocumentVersion.document_id == mail.id, DocumentVersion.number == 1).first()
    c = courriel.lire(storage.path_for(v.storage_key).read_bytes())
    if c.erreur or len(c.signatures) != len(sigs):
        raise HTTPException(409, "L'original du courriel ne correspond plus à la liste de ses images de signature.")
    created, refusees, doublons = [], [], []
    for i in dict.fromkeys(idx):
        s = c.signatures[i]
        res, why = _piece_jointe(db, user, mail, info, s.nom, s.data, None)
        if res:
            created.append(res[0])
        elif "refus" in why:
            refusees.append({"nom": s.nom, "motif": why["refus"]})
        else:
            doublons.append({"nom": s.nom, "document_id": why["doublon"].id, "document_nom": why["doublon"].name})
    if created:
        update_obj(db, mail, {"related_ids": list(dict.fromkeys([*(mail.related_ids or []), *(d.id for d in created)]))},
                   user, mail.version, request)
    db.commit()
    return {"documents": [doc_out(db, d) for d in created], "refusees": refusees, "doublons": doublons}


@router.post("/{did}/courriel/lier")
def lier_piece_existante(did: str, payload: dict, request: Request, user: User = Depends(require("write")),
                         db: Session = Depends(get_db)):
    """Lie au courriel une pièce déjà présente (cas du doublon : rien n'est copié), dans les deux sens."""
    mail, info = _courriel_de(db, user, did)
    other = get_owned(db, Document, str(payload.get("document_id") or ""), user)
    if other.id == mail.id:
        raise HTTPException(422, "Un courriel ne peut pas être lié à lui-même.")
    doublons = [{**x, "lie": True} if x.get("document_id") == other.id else x for x in info.get("doublons") or []]
    update_obj(db, mail, {"related_ids": list(dict.fromkeys([*(mail.related_ids or []), other.id])),
                          "linked": {**(mail.linked or {}), "courriel": {**info, "doublons": doublons}}},
               user, mail.version, request)
    update_obj(db, other, {"related_ids": list(dict.fromkeys([*(other.related_ids or []), mail.id]))},
               user, other.version, request)
    db.commit()
    return {"courriel": doc_out(db, mail), "document": doc_out(db, other)}


@router.get("/search")
def search(q: str, project_id: str | None = None, k: int = 10, user: User = Depends(require("read")),
           db: Session = Depends(get_db)):
    """Recherche sémantique + lexicale (RAG) dans le contenu des documents."""
    return ai_service.retrieve(db, user, q, project_id, k=min(k, 30))


def _advice(db: Session, d: Document, text: str | None = None) -> dict:
    """Suggestion de dossier (jamais appliquée d'office) et contrôle du nom selon les conventions de l'agence."""
    p = db.get(Project, d.project_id) if d.project_id else None
    sug = referentiel.suggest_folder(d.name, d.description, text, d.category, p.status if p else None, d.extension) if p else None
    if sug and (sug["folder"] == (d.folder or "") or sug["folder"] == (d.linked or {}).get("suggestion_refusee")):
        sug = None
    return {"suggestion": sug, "nommage": referentiel.check_name(d.name)}


@router.get("/tree")
def tree(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Arborescence type ARCHIPEL 41 du projet, avec le nombre de documents par dossier."""
    from ..security import check_project_access

    check_project_access(db, user, project_id)
    docs = scoped_query(db, Document, user).filter(Document.project_id == project_id).with_entities(Document.folder).all()
    counts: dict[str, int] = {}
    unfiled = 0
    for (f,) in docs:
        if not f:
            unfiled += 1
            continue
        counts[f] = counts.get(f, 0) + 1
    tpl = referentiel.template()
    known = referentiel.folder_paths()
    out = [{**x, "count": counts.get(x["path"], 0),
            "total": sum(n for k, n in counts.items() if k == x["path"] or k.startswith(x["path"] + "/"))} for x in tpl["dossiers"]]
    custom = [{"path": k, "label": k.split("/")[-1], "fonction": "Dossier propre à ce projet", "note": None, "count": n, "total": n,
               "custom": True} for k, n in sorted(counts.items()) if k not in known]
    return {"name": tpl["nom"], "version": tpl["version"], "conventions": tpl["conventions"], "folders": out + custom,
            "unfiled": unfiled, "total": len(docs)}


A_CLASSER_MAX = 500  # au-delà, la liste indique le nombre restant (les pièces suivantes apparaissent après classement)


@router.get("/a-classer")
def a_classer(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """1.10 — pièces sans dossier d'un projet, chacune avec sa proposition de classement et le contrôle de son nom.

    Conseils uniquement (rien n'est déplacé ici) ; « coché par défaut » ne vaut que pour une proposition « Probable »."""
    from sqlalchemy import func

    from ..security import check_project_access

    check_project_access(db, user, project_id)
    base = scoped_query(db, Document, user).filter(Document.project_id == project_id,
                                                   or_(Document.folder.is_(None), Document.folder == ""))
    total = base.count()
    rows = base.order_by(Document.created_at.desc()).limit(A_CLASSER_MAX).all()
    texts: dict[str, str | None] = {}
    if rows:  # texte de la version en vigueur, limité à ce que lit la proposition de classement (1 500 caractères)
        texts = dict(db.query(DocumentVersion.document_id, func.substr(DocumentVersion.text, 1, 1500))
                     .join(Document, Document.id == DocumentVersion.document_id)
                     .filter(DocumentVersion.document_id.in_([d.id for d in rows]),
                             DocumentVersion.number == Document.current_version).all())
    items = []
    for d in rows:
        adv = _advice(db, d, texts.get(d.id))
        sug = adv["suggestion"]
        items.append({"id": d.id, "name": d.name, "extension": d.extension, "created_at": d.created_at, "version": d.version,
                      "suggestion": sug, "nommage": adv["nommage"],
                      "preselection": bool(sug and sug.get("folder") and sug.get("certitude") == "Probable")})
    return {"items": items, "total": total, "affiches": len(items)}


# Résultats possibles d'une pièce dans un classement en lot (codes stables, testés)
_LOT_STATUTS = {404: "introuvable", 403: "droit_refuse", 409: "conflit", 422: "invalide"}


@router.post("/classer")
def classer_lot(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """1.10 — classement en lot. Chaque pièce est traitée SEULE (validée ou annulée entièrement, jamais à moitié) :
    une pièce en échec n'empêche pas les autres. Contrôle de version (409), droits sur le projet et journal scellé
    (avant / après) sont ceux de la modification unitaire (update_obj)."""
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise HTTPException(422, "Aucune pièce à classer.")
    if len(items) > A_CLASSER_MAX:
        raise HTTPException(422, f"{len(items)} pièces envoyées : {A_CLASSER_MAX} au plus par classement.")
    results = []
    for it in items:
        it = it if isinstance(it, dict) else {}
        doc_id = str(it.get("id") or "")
        res = {"id": doc_id, "name": None}
        try:
            folder = str(it.get("folder") or "").strip().strip("/")
            if not folder:
                raise HTTPException(422, "Aucun dossier choisi pour cette pièce.")
            version = it.get("version")
            if not isinstance(version, int) or isinstance(version, bool):
                raise HTTPException(422, "Version attendue manquante : rechargez la liste.")
            d = get_owned(db, Document, doc_id, user)
            res["name"] = d.name
            data = DocumentPatch.model_validate({"folder": folder, **({"name": it["name"].strip()} if (it.get("name") or "").strip() else {})}
                                                ).model_dump(exclude_unset=True)
            update_obj(db, d, data, user, version, request)
            db.commit()
            res.update(statut="classe", folder=d.folder, nom=d.name, version=d.version)
        except HTTPException as exc:
            db.rollback()
            detail = exc.detail.get("message") if isinstance(exc.detail, dict) else str(exc.detail)
            res.update(statut=_LOT_STATUTS.get(exc.status_code, "erreur"), message=detail)
        except ValueError as exc:  # validation du nom (longueur…)
            db.rollback()
            res.update(statut="invalide", message=str(exc).splitlines()[-1] if str(exc) else "Valeur refusée.")
        results.append(res)
    ok = sum(1 for r in results if r["statut"] == "classe")
    return {"classes": ok, "echecs": len(results) - ok, "resultats": results}


@router.put("/annotations/{aid}")
def update_annotation(aid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    a = get_owned(db, DocumentAnnotation, aid, user)
    _can_edit_annotation(user, a)
    data = {k: v for k, v in payload.items() if k in ("text", "resolved", "geometry", "color", "kind")}
    if "geometry" in data:
        data["geometry"] = _geometry(data["geometry"])
    if "text" in data:
        data["text"] = (data["text"] or "").strip()[:2000] or None
    update_obj(db, a, data, user, payload.get("version"), request)
    db.commit()
    return _annotation_out(db, a)


@router.delete("/annotations/{aid}")
def delete_annotation(aid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    a = get_owned(db, DocumentAnnotation, aid, user)
    _can_edit_annotation(user, a)
    delete_obj(db, a, user, request)
    db.commit()
    return {"ok": True}


def _can_edit_annotation(user: User, a: DocumentAnnotation) -> None:
    if a.author_id != user.id and module_level(user, "documents") != "full":
        raise HTTPException(403, "Seuls l'auteur de l'annotation, les gestionnaires et les administrateurs peuvent la modifier.")


def _geometry(g) -> dict:
    try:
        out = {k: float(g[k]) for k in ("x", "y") }
        out["w"], out["h"] = float(g.get("w", 0) or 0), float(g.get("h", 0) or 0)
    except (TypeError, KeyError, ValueError):
        raise HTTPException(422, "Position de l'annotation invalide.")
    if not all(0 <= out[k] <= 1 for k in ("x", "y")) or not (0 <= out["w"] <= 1 and 0 <= out["h"] <= 1) \
            or out["x"] + out["w"] > 1.0001 or out["y"] + out["h"] > 1.0001:
        raise HTTPException(422, "L'annotation doit rester dans les limites de la page.")
    return out


def _annotation_out(db: Session, a: DocumentAnnotation) -> dict:
    out = to_dict(a)
    u = db.get(User, a.author_id) if a.author_id else None
    out["author"] = u.full_name if u else "—"
    if a.annotation_type:  # annotation d'analyse (phase 5) : type métier et observations liées
        from ai.analysis.tracabilite import type_info

        t = type_info(a.annotation_type)
        out.update(type_label=t["label"], mark=t["mark"])
    return out


@router.get("/{doc_id}")
def get_document(doc_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    out = doc_out(db, d)
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    out["versions"] = [to_dict(v) | {"text": None, "has_file": storage.exists(v.storage_key),
                                     "validated_by_name": names.get(v.validated_by) if v.validated_by else None} for v in
                       db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.deleted.is_(False))
                       .order_by(DocumentVersion.number.desc())]
    last = next((v for v in out["versions"] if v.get("validated_at")), None)
    out["last_validated"] = ({"number": last["number"], "revision": last.get("revision"), "at": last["validated_at"],
                              "by": last["validated_by_name"], "is_current": last["number"] == d.current_version} if last else None)
    return out


@router.put("/{doc_id}")
def patch_document(doc_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                   db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    version = payload.pop("version", None)
    data = DocumentPatch.model_validate({k: v for k, v in payload.items() if k != "reason"}).model_dump(exclude_unset=True)
    if "status" in data and data["status"] != d.status:
        from ..services.coordination import DOC_DECISION_STATUSES, DOC_STATUSES

        if data["status"] in DOC_DECISION_STATUSES and module_level(user, "documents") != "full":
            raise HTTPException(403, "La validation, le refus, la diffusion et l'archivage d'un document sont réservés aux gestionnaires "
                                     "et administrateurs.")
        if data["status"] == "refuse" and not (payload.get("reason") or "").strip():
            raise HTTPException(422, "Indiquez le motif du refus.")
        if data["status"] == "valide":  # la version EN VIGUEUR est celle qui est validée (trace conservée après une nouvelle version)
            cur = docsvc.current_version(db, d)
            cur.validated_at, cur.validated_by = utcnow(), user.id
        audit(db, user, "document_status", "documents", d.id, f"{d.name} : {DOC_STATUSES.get(d.status, d.status)} → "
              f"{DOC_STATUSES.get(data['status'])}" + (f" – {payload['reason']}" if payload.get("reason") else ""), request,
              project_id=d.project_id, module="documents")
    if "folder" in data:
        data["folder"] = (data["folder"] or "").strip().strip("/") or None
    if "project_id" in data and data["project_id"] != d.project_id:
        # jamais de mélange entre opérations : une pièce rattachée à un devis reste dans son projet
        if (d.linked or {}).get("quote_id"):
            raise HTTPException(409, "Ce document est la source d'un devis : il ne peut pas être déplacé vers une autre opération.")
        if data["project_id"]:
            from ..security import check_project_access

            check_project_access(db, user, data["project_id"], write=True)
    if "doc_kind" in data:
        if data["doc_kind"] != d.doc_kind:
            audit(db, user, "classify", "documents", d.id, f"Nature de « {d.name} » : {d.doc_kind or 'non déterminée'} → {data['doc_kind']}",
                  request, project_id=d.project_id)
        data["doc_kind_status"] = "valide"
        d.classification = {**(d.classification or {}), "validated_by": user.id, "validated_at": utcnow().isoformat()}
    if data.get("related_ids"):
        ok = {x.id for x in db.query(Document).filter(Document.id.in_(data["related_ids"]), Document.agency_id == user.agency_id,
                                                      Document.deleted.is_(False))}
        data["related_ids"] = [x for x in data["related_ids"] if x in ok and x != d.id]
    update_obj(db, d, data, user, version, request)
    if "confidential" in data or "project_id" in data:
        from ..models import DocumentChunk

        db.query(DocumentChunk).filter(DocumentChunk.document_id == d.id).update(
            {"confidential": d.confidential, "project_id": d.project_id})
    db.commit()
    return doc_out(db, d)


@router.delete("/{doc_id}")
def delete_document(doc_id: str, request: Request, user: User = Depends(require("delete")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    delete_obj(db, d, user, request)
    from ..models import DocumentChunk

    db.query(DocumentChunk).filter(DocumentChunk.document_id == d.id).delete()
    db.commit()
    return {"ok": True}


@router.post("/{doc_id}/versions", status_code=201)
async def new_version(doc_id: str, file: UploadFile = File(...), comment: str | None = Form(None), revision: str | None = Form(None),
                      user: User = Depends(require("write")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    data = await file.read()
    if Path(file.filename or "").suffix.lower() != Path(d.name).suffix.lower():
        raise HTTPException(422, "La nouvelle version doit avoir le même format que le document d'origine.")
    previous = docsvc.current_version(db, d)
    doc, ex = docsvc.add_document(db, user, file.filename or d.name, data, existing=d, comment=comment)
    _after_new_version(db, user, d, previous, (revision or "").strip() or None)
    db.commit()
    return {"document": doc_out(db, doc), "extraction": ex.to_dict()}


def _version(db: Session, d: Document, number: int | None) -> DocumentVersion:
    q = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.deleted.is_(False))
    v = q.filter(DocumentVersion.number == (number or d.current_version)).first()
    if not v:
        raise HTTPException(404, "Version introuvable.")
    if d.purged_at:
        raise HTTPException(410, "Document supprimé définitivement : son contenu n'est plus disponible.")
    if not storage.exists(v.storage_key):
        raise HTTPException(409, "Fichier non encore synchronisé sur cet appareil.")
    return v


def _disposition(kind: str, filename: str) -> str:
    ascii_name = filename.encode("ascii", "ignore").decode() or "document"
    return f'{kind}; filename="{ascii_name}"; filename*=UTF-8\'\'{urlquote(filename)}'


@router.get("/{doc_id}/download")
def download(doc_id: str, request: Request, version: int | None = None, inline: bool = False, user: User = Depends(require("read")),
             db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    v = _version(db, d, version)
    if not inline:  # téléchargement tracé (les aperçus à l'écran ne le sont pas)
        audit(db, user, "download", "documents", d.id, f"Téléchargement de « {v.filename} » (version {v.number})", request,
              project_id=d.project_id)
        db.commit()
    return FileResponse(storage.path_for(v.storage_key), media_type=d.mime or "application/octet-stream",
                        headers={"Content-Disposition": _disposition("inline" if inline else "attachment", v.filename),
                                 "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"})


@router.get("/{doc_id}/pages")
def page_count(doc_id: str, version: int | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    v = _version(db, d, version)
    if (d.extension or "").lower() != "pdf":
        return {"pages": 0}
    from ai.document_analysis.pdfium_safe import page_count as _count

    return {"pages": _count(storage.path_for(v.storage_key))}


@router.get("/{doc_id}/page/{n}")
def page_image(doc_id: str, n: int, version: int | None = None, scale: float = 1.6, user: User = Depends(require("read")),
               db: Session = Depends(get_db)):
    """Aperçu d'une page PDF rendue en image côté serveur (fiable sans visionneuse PDF)."""
    d = get_owned(db, Document, doc_id, user)
    v = _version(db, d, version)
    from ai.document_analysis.pdfium_safe import render_png

    try:
        png = render_png(storage.path_for(v.storage_key), n, scale)
    except IndexError:
        raise HTTPException(404, "Page inexistante.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{doc_id}/text")
def text(doc_id: str, version: int | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    q = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id,
                                         DocumentVersion.number == (version or d.current_version))
    v = q.first()
    return {"text": (v.text if v else None) or "", "status": d.text_status}


@router.post("/{doc_id}/reindex")
def reindex(doc_id: str, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    v = _version(db, d, None)
    ex = docsvc.extract_from_version(v)
    v.text = ex.text or None
    d.text_status = ex.status
    n = docsvc.index_document(db, d, v, ex, ai_service.get_embedder(db, user.agency_id))
    db.commit()
    return {"chunks": n, **ex.to_dict()}


@router.get("/{doc_id}/history")
def history(doc_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user, allow_deleted=True)
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    rows = db.query(ChangeLog).filter(ChangeLog.entity_id == d.id).order_by(ChangeLog.seq.desc()).limit(100)
    return [{"op": r.op, "at": r.at.isoformat(), "user": names.get(r.user_id, "—"), "changes": r.changes} for r in rows]


@router.post("/export")
def export_zip(payload: dict, request: Request, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Export groupé (ZIP) d'une sélection de documents."""
    ids = payload.get("ids") or []
    if not ids or len(ids) > 500:
        raise HTTPException(422, "Sélectionnez entre 1 et 500 documents.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        used = set()
        for i in ids:
            d = get_owned(db, Document, i, user)
            v = _version(db, d, None)
            name = v.filename
            while name in used:
                name = f"{Path(name).stem}_{d.id[:4]}{Path(name).suffix}"
            used.add(name)
            zf.write(storage.path_for(v.storage_key), name)
    audit(db, user, "export", "documents", None, f"Export groupé de {len(ids)} document(s)", request,
          changes={"documents": ids[:500]})
    db.commit()
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="documents_archipel41.zip"'})


@router.get("/{doc_id}/view")
def view(doc_id: str, version: int | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Visionneuse structurée (tableur, Word, plan DXF, maquette IFC) — lecture seule, l'original n'est pas modifié."""
    d = get_owned(db, Document, doc_id, user)
    ext = (d.extension or "").lower()
    if ext not in viewers.VIEWABLE:
        raise HTTPException(415, f"Pas de visionneuse intégrée pour le format .{ext}.")
    v = _version(db, d, version)
    data = Path(storage.path_for(v.storage_key)).read_bytes()
    if len(data) > 60 * 1024 * 1024:
        raise HTTPException(413, "Fichier trop volumineux pour l'aperçu intégré : téléchargez-le pour l'ouvrir.")
    try:
        return viewers.view(ext, data)
    except viewers.ViewError as exc:
        raise HTTPException(422, str(exc))


@router.get("/{doc_id}/advice")
def advice(doc_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Suggestion de classement et contrôle du nom (conseils : rien n'est déplacé ni renommé automatiquement)."""
    d = get_owned(db, Document, doc_id, user)
    v = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == d.current_version).first()
    return _advice(db, d, v.text if v else None)


@router.get("/{doc_id}/annotations")
def list_annotations(doc_id: str, version: int | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    rows = (db.query(DocumentAnnotation).filter(DocumentAnnotation.agency_id == user.agency_id, DocumentAnnotation.document_id == d.id,
                                                DocumentAnnotation.version_number == (version or d.current_version),
                                                DocumentAnnotation.deleted.is_(False),
                                                DocumentAnnotation.status != "rejetee")  # une proposition rejetée n'est plus affichée
            .order_by(DocumentAnnotation.page, DocumentAnnotation.created_at))
    return [_annotation_out(db, a) for a in rows]


@router.post("/{doc_id}/annotations", status_code=201)
def add_annotation(doc_id: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    d = get_owned(db, Document, doc_id, user)
    from ..validation import integer, text as _text

    ver = integer(payload.get("version_number"), "Version", d.current_version)  # audit de mission B08 : 422, jamais 500
    if not db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == ver,
                                            DocumentVersion.deleted.is_(False)).first():
        raise HTTPException(404, "Version introuvable.")
    page = integer(payload.get("page"), "Page", 1)
    if page < 1 or (d.page_count and page > d.page_count):
        raise HTTPException(422, "Page inexistante.")
    kind = payload.get("kind") or "zone"
    if kind not in ("zone", "repere", "note"):
        raise HTTPException(422, "Type d'annotation inconnu.")
    text = (_text(payload.get("text"), "Texte de l'annotation", max_len=100000) or "")[:2000]
    if not text:
        raise HTTPException(422, "Saisissez le texte de l'annotation.")
    a = create_obj(db, DocumentAnnotation, {"document_id": d.id, "project_id": d.project_id, "version_number": ver, "page": page,
                                             "kind": kind, "geometry": _geometry(payload.get("geometry") or {}), "text": text,
                                             "color": (payload.get("color") or "#D52B1E")[:20], "author_id": user.id}, user, request)
    db.commit()
    return _annotation_out(db, a)


@router.get("/{doc_id}/similar")
def similar(doc_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Documents au contenu proche (même recherche hybride que la recherche documentaire)."""
    d = get_owned(db, Document, doc_id, user)
    chunks = (db.query(DocumentChunk.text).filter(DocumentChunk.agency_id == user.agency_id, DocumentChunk.document_id == d.id)
              .order_by(DocumentChunk.chunk_index).limit(3).all())
    query = " ".join(c[0] for c in chunks)[:1500] or d.name
    hits = ai_service.retrieve(db, user, query, None, k=30)
    best: dict[str, dict] = {}
    for h in hits:
        if h["document_id"] == d.id:
            continue
        if h["document_id"] not in best or h["score"] > best[h["document_id"]]["score"]:
            best[h["document_id"]] = {"id": h["document_id"], "name": h["document"], "score": h["score"], "page": h.get("page"),
                                      "excerpt": (h.get("text") or "")[:240]}
    out = sorted(best.values(), key=lambda x: -x["score"])[:6]
    docs = {x.id: x for x in scoped_query(db, Document, user).filter(Document.id.in_([o["id"] for o in out]))}
    for o in out:
        x = docs.get(o["id"])
        o.update({"project_id": x.project_id if x else None, "category": x.category if x else None, "extension": x.extension if x else None})
    return out

