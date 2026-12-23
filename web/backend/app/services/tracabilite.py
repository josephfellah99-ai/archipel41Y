"""Traçabilité bidirectionnelle (phase 5) : ce qui demande la base.

- `proposer` : transforme les constats de l'analyse (anomalies des devis, points à examiner des pièces financières)
  en observations « proposées », chacune avec sa source (document, version, page, position, ligne), et en annotations
  proposées (zone sur la position connue de la ligne, en pointillés). Rien n'est posé définitivement : une personne
  valide ou rejette. Une relance ne recrée pas un constat déjà proposé, même rejeté ou supprimé (empreinte).
- `source` : ce qu'il faut pour ouvrir le document à la bonne version et à la bonne page, avec la zone de la ligne,
  le fil « Lot › Entreprise › p. › l. », et un avertissement quand la version citée n'est plus la dernière.
- `marquer_a_revoir` : une nouvelle version d'un document fait passer ses observations à « à revoir ».
- `lier_annotations` : l'état des annotations proposées suit la décision sur leur observation.

Règles pures : ai/analysis/tracabilite.py et ai/analysis/observations.py. Le document source n'est jamais modifié.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ai.analysis import observations as rules
from ai.analysis import tracabilite as T

from ..crud import create_obj, record_change
from ..models import (AnalysisObservation, Company, Document, DocumentAnnotation, DocumentVersion, FinancePiece,
                      FinancePieceLine, Lot, Quote, QuoteLine, User)


def _version_number(db: Session, doc: Document, version_id: str | None) -> int | None:
    if version_id:
        v = db.get(DocumentVersion, version_id)
        if v is not None and v.document_id == doc.id:
            return v.number
    return doc.current_version


def _company(db: Session, cid: str | None, raw: str | None = None) -> str | None:
    c = db.get(Company, cid) if cid else None
    return c.name if c else raw


def _candidats(db: Session, user: User, project_id: str, lot_id: str | None) -> list[dict]:
    out: list[dict] = []
    # 1. anomalies du contrôle arithmétique des devis
    for q in db.query(Quote).filter(Quote.agency_id == user.agency_id, Quote.project_id == project_id, Quote.deleted.is_(False)):
        if not q.document_id or (lot_id and q.lot_id != lot_id):
            continue
        doc = db.get(Document, q.document_id)
        if doc is None or doc.deleted:
            continue
        lines = {ln.id: {"id": ln.id, "position": ln.position, "location": ln.location, "raw": ln.raw, "designation": ln.designation}
                 for ln in db.query(QuoteLine).filter(QuoteLine.quote_id == q.id, QuoteLine.deleted.is_(False))}
        label = f"devis {q.reference or doc.name}" + (f" ({_company(db, q.company_id, q.company_name_raw)})" if q.company_id or q.company_name_raw else "")
        qd = {"id": q.id, "label": label, "lot_id": q.lot_id, "company_id": q.company_id}
        for a in T.regrouper_totaux(q.anomalies or []):
            o = T.depuis_anomalie_devis(a, quote=qd, line=lines.get(a.get("line_id")), document_id=doc.id, version=doc.current_version)
            if o:
                out.append(o)
    # 2. demandes de précision de l'analyse comparative du lot (phase 3) : dernière comparaison de chaque lot
    from ..models import Comparison

    latest: dict = {}
    for c in db.query(Comparison).filter(Comparison.agency_id == user.agency_id, Comparison.project_id == project_id,
                                         Comparison.deleted.is_(False)).order_by(Comparison.created_at):
        if not lot_id or c.lot_id == lot_id:
            latest[c.lot_id] = c
    for c in latest.values():
        a = (c.result or {}).get("analyse_marche") or {}
        lot = db.get(Lot, c.lot_id) if c.lot_id else None
        for dm in a.get("demandes") or []:
            q = db.get(Quote, dm.get("quote_id"))
            if q is None or q.deleted or not q.document_id:
                continue
            doc = db.get(Document, q.document_id)
            if doc is None or doc.deleted:
                continue
            for dq in dm.get("questions") or []:
                lid = (dq.get("source") or {}).get("line_id")
                ln = db.get(QuoteLine, lid) if lid else None
                line = ({"id": ln.id, "position": ln.position, "location": ln.location, "raw": ln.raw, "designation": ln.designation}
                        if ln is not None and ln.quote_id == q.id and not ln.deleted else None)
                o = T.depuis_demande(dq, entreprise=dm.get("entreprise") or "", lot=f"lot {lot.code}" if lot else None, line=line,
                                     document_id=doc.id, version=doc.current_version, quote_id=q.id)
                o.update(_lot_id=q.lot_id, _company_id=q.company_id)
                out.append(o)
    # 3. points à examiner des pièces financières lues (phase 4)
    from . import pieces as ps

    for p in db.query(FinancePiece).filter(FinancePiece.agency_id == user.agency_id, FinancePiece.project_id == project_id,
                                           FinancePiece.deleted.is_(False), FinancePiece.status != "ecartee"):
        if not p.document_id:
            continue
        doc = db.get(Document, p.document_id)
        if doc is None or doc.deleted:
            continue
        lines = [{"id": ln.id, "position": ln.position, "location": ln.location, "raw": ln.raw, "designation": ln.designation,
                  "lot_id": ln.lot_id} for ln in ps.lignes_of(db, p.id)]
        if lot_id and not any(ln["lot_id"] == lot_id for ln in lines) and p.lot_id != lot_id:
            continue
        company = _company(db, p.company_id, p.company_name_raw)
        pd = {"label": ps.label(p) + (f" ({company})" if company else ""), "lot_id": p.lot_id, "company_id": p.company_id}
        version = _version_number(db, doc, (p.lecture or {}).get("version_id"))
        for al in ps.controles(db, p)["alertes"]:
            for o in T.depuis_alerte_piece(al, piece=pd, lines=lines, document_id=doc.id, version=version):
                if lot_id and o["_lot_id"] not in (None, lot_id):
                    continue
                out.append(o)
    return out


def proposer(db: Session, user: User, project_id: str, lot_id: str | None = None, request=None) -> dict:
    known = {fp for (fp,) in db.query(AnalysisObservation.fingerprint).filter(
        AnalysisObservation.agency_id == user.agency_id, AnalysisObservation.project_id == project_id,
        AnalysisObservation.fingerprint.isnot(None))}  # supprimées et rejetées comprises : jamais reproposées
    creees, annotations, deja = [], 0, 0
    for c in _candidats(db, user, project_id, lot_id):
        if c["_fp"] in known:
            deja += 1
            continue
        known.add(c["_fp"])
        data = rules.normalise({k: v for k, v in c.items() if not k.startswith("_")}, creating=True)
        o = create_obj(db, AnalysisObservation, {**data, "project_id": project_id, "lot_id": c["_lot_id"], "company_id": c["_company_id"],
                                                 "quote_id": c["_quote_id"], "reference": rules.new_reference(), "status": "proposee",
                                                 "author_id": user.id, "fingerprint": c["_fp"]}, user, request)
        creees.append(o.id)
        a = T.annotation_proposee({**c, "sources": data["sources"]})
        if a:
            doc = db.get(Document, a["document_id"])
            ver = a["version_number"] or doc.current_version
            # même ligne déjà annotée par l'analyse : une seule annotation porte les deux observations (pas de cadres empilés)
            meme = next((x for x in annotations_de(db, user.agency_id, document_id=doc.id, version=ver)
                         if x.origin == "regle" and x.page == a["page"] and x.geometry == a["geometry"]), None)
            if meme is not None:
                meme.observation_ids = [*(meme.observation_ids or []), o.id]
                meme.version += 1
                record_change(db, meme, "update", user, {"observation_ajoutee": o.reference})
            else:
                create_obj(db, DocumentAnnotation, {**a, "project_id": doc.project_id, "version_number": ver,
                                                    "observation_ids": [o.id], "author_id": user.id}, user, request)
                db.flush()
            annotations += 1
    db.flush()
    return {"creees": len(creees), "annotations_proposees": annotations, "deja_proposees": deja, "ids": creees}


# --------------------------------------------------------------------------- annotations liées
def annotations_de(db: Session, agency_id: str, *, observation_id: str | None = None, document_id: str | None = None,
                   version: int | None = None, inclure_rejetees: bool = False) -> list[DocumentAnnotation]:
    q = db.query(DocumentAnnotation).filter(DocumentAnnotation.agency_id == agency_id, DocumentAnnotation.deleted.is_(False))
    if document_id:
        q = q.filter(DocumentAnnotation.document_id == document_id)
    if version:
        q = q.filter(DocumentAnnotation.version_number == version)
    rows = [a for a in q.order_by(DocumentAnnotation.page, DocumentAnnotation.created_at) if a.observation_ids]
    if observation_id:
        rows = [a for a in rows if observation_id in (a.observation_ids or [])]
    if not inclure_rejetees:
        rows = [a for a in rows if a.status != "rejetee"]
    return rows


def annotation_out(db: Session, a: DocumentAnnotation) -> dict:
    obs = [db.get(AnalysisObservation, i) for i in a.observation_ids or []]
    t = T.type_info(a.annotation_type)
    return {"id": a.id, "document_id": a.document_id, "version_number": a.version_number, "page": a.page, "kind": a.kind,
            "geometry": a.geometry, "arrow": a.arrow, "text": a.text, "observation_ids": list(a.observation_ids or []), "color": a.color, "status": a.status, "origin": a.origin,
            "annotation_type": a.annotation_type, "type_label": t["label"], "mark": t["mark"], "resolved": a.resolved,
            "version": a.version, "observations": [{"id": o.id, "reference": o.reference, "title": o.title, "status": o.status}
                                                   for o in obs if o is not None and not o.deleted]}


def lier_annotations(db: Session, user: User, obs: AnalysisObservation, new_status: str) -> int:
    """Les annotations proposées par l'analyse suivent la décision sur leur observation : validée -> acceptées, rejetée ->
    rejetées, décision annulée -> de nouveau « à valider ». Une annotation posée par une personne garde son état."""
    depuis = {"validee": ("proposee",), "rejetee": ("proposee", "validee"), "proposee": ("validee", "rejetee")}.get(new_status)
    if not depuis:
        return 0
    n = 0
    for a in annotations_de(db, user.agency_id, observation_id=obs.id, inclure_rejetees=True):
        if a.origin != "regle" or a.status not in depuis:
            continue
        # une annotation liée à plusieurs observations n'est rejetée que si toutes le sont
        if new_status == "rejetee" and any(o is not None and o.id != obs.id and o.status != "rejetee" and not o.deleted
                                           for o in (db.get(AnalysisObservation, i) for i in a.observation_ids or [])):
            continue
        a.status = new_status
        a.version += 1
        a.updated_by = user.id
        record_change(db, a, "update", user, {"status": new_status, "suite_observation": obs.reference})
        n += 1
    return n


# --------------------------------------------------------------------------- navigation vers la source
def source(db: Session, user: User, obs: AnalysisObservation) -> dict:
    lot = db.get(Lot, obs.lot_id) if obs.lot_id else None
    company = _company(db, obs.company_id)
    out = []
    for s in obs.sources or []:
        if s.get("type") != "document":
            continue
        doc = db.get(Document, s["document_id"])
        if doc is None or doc.deleted or doc.agency_id != user.agency_id:
            out.append({"document_id": s["document_id"], "introuvable": True})
            continue
        cited = s.get("version") or doc.current_version
        ligne = _ligne(db, obs, s)
        out.append({
            "document": {"id": doc.id, "name": doc.name, "extension": doc.extension, "current_version": doc.current_version,
                         "page_count": doc.page_count},
            "version": cited, "page": s.get("page"), "bbox": s.get("bbox"), "excerpt": s.get("excerpt"), "ligne": ligne,
            "version_depassee": bool(doc.current_version and cited and doc.current_version > cited),
            "avertissement": (f"Observation établie sur la version {cited} ; une version {doc.current_version} existe."
                              if doc.current_version and cited and doc.current_version > cited else None),
            "position": ("connue" if s.get("bbox") else
                         f"position non disponible ; texte lu : « {s.get('excerpt')} »" if s.get("excerpt") else "position non disponible"),
            "fil": T.fil(lot=f"Lot {lot.code}" if lot else None, entreprise=company, page=s.get("page"), ligne=ligne),
        })
    return {"observation_id": obs.id, "reference": obs.reference, "sources": out,
            "annotations": [annotation_out(db, a) for a in annotations_de(db, user.agency_id, observation_id=obs.id)]}


def _ligne(db: Session, obs: AnalysisObservation, s: dict) -> int | None:
    """Numéro de ligne (1, 2…) : celui de la ligne de devis citée, sinon de la ligne de pièce à cette position."""
    for x in obs.sources or []:
        if x.get("type") == "ligne_devis":
            ln = db.get(QuoteLine, x["quote_line_id"])
            if ln is not None:
                return ln.position + 1
    if s.get("bbox") and s.get("page"):
        for p in db.query(FinancePiece).filter(FinancePiece.document_id == s["document_id"], FinancePiece.deleted.is_(False)):
            for ln in db.query(FinancePieceLine).filter(FinancePieceLine.piece_id == p.id, FinancePieceLine.deleted.is_(False)):
                if T.page_of(ln.location) == s["page"] and T.bbox_of(ln.location) == s["bbox"]:
                    return ln.position + 1
    return None


# --------------------------------------------------------------------------- nouvelle version d'un document
def marquer_a_revoir(db: Session, user: User, doc: Document) -> int:
    """Une nouvelle version du document : les observations qui citent une version antérieure passent « à revoir ».
    Le document n'est jamais remplacé en silence ; les observations résolues ou rejetées ne changent pas."""
    n = 0
    q = db.query(AnalysisObservation).filter(AnalysisObservation.agency_id == doc.agency_id, AnalysisObservation.deleted.is_(False),
                                             AnalysisObservation.status.in_(tuple(rules.TRANSITIONS["source_modifiee"])))
    if doc.project_id:
        q = q.filter(AnalysisObservation.project_id == doc.project_id)
    for o in q:
        cites = [s for s in o.sources or [] if s.get("type") == "document" and s.get("document_id") == doc.id]
        if cites and any((s.get("version") or 0) < (doc.current_version or 0) for s in cites):
            o.status = rules.transition(o.status, "source_modifiee")
            o.version += 1
            o.updated_by = user.id
            record_change(db, o, "update", user, {"status": o.status, "motif": f"nouvelle version {doc.current_version} de {doc.name}"})
            n += 1
    return n
