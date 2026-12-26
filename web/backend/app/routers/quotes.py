"""Module 03 – Devis et comparateur intelligent."""
from __future__ import annotations

import json
import re
import zipfile
from contextlib import ExitStack
from datetime import date

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ai.document_analysis import doc_kind as kinds
from ai.document_analysis.calc import compute_quote
from ai.document_analysis.comparator import STATUS_LABELS, compare, rule_based_conclusion, similarity
from ai.analysis.clauses import analyze_contract
from ai.analysis.decision import analyser as analyser_marche
from ai.document_analysis.extract import open_zip
from ai.document_analysis.quote_parser import VALUE_FIELDS, ParsedLine, ParsedQuote, parse_quote, set_provenance
from ai.document_analysis.specs import parse_cctp, parse_dpgf
from ai.prompts import load as load_prompt

from decimal import Decimal, InvalidOperation
from ..validation import parse_number
from ..crud import audit, create_obj, delete_obj, get_owned, record_change, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import (Agency, CctpRequirement, Company, Comparison, Document, DpgfItem, Lot, Project, Quote, QuoteLine,
                      User)
from ..schemas import QuoteIn
from ..security import check_project_access, require
from ..services import ai as ai_service
from ..services import documents as docsvc
from ..services import exports
from ..services import settings_store

router = APIRouter(prefix="/api", tags=["devis"])


# ------------------------------------------------------------------ utilitaires
def lines_of(db: Session, quote_id: str) -> list[QuoteLine]:
    return (db.query(QuoteLine).filter(QuoteLine.quote_id == quote_id, QuoteLine.deleted.is_(False))
            .order_by(QuoteLine.position).all())


def recompute(db: Session, q: Quote) -> None:
    lines = [to_dict(l) for l in lines_of(db, q.id)]
    default_vat = None
    rates = [l["vat_rate"] for l in lines if l.get("vat_rate") is not None]
    if not rates:
        default_vat = settings_store.get(db, q.agency_id, "agency").get("default_vat", 20)
    computed, anomalies = compute_quote(lines, default_vat=default_vat, declared_ht=q.declared_ht,
                                        declared_tva=q.declared_tva, declared_ttc=q.declared_ttc)
    q.computed = computed
    q.anomalies = anomalies


def quote_out(db: Session, q: Quote, with_lines: bool = True) -> dict:
    d = to_dict(q)
    if q.company_id:
        c = db.get(Company, q.company_id)
        d["company_name"] = c.name if c else q.company_name_raw
    else:
        d["company_name"] = q.company_name_raw
    if with_lines:
        d["lines"] = [to_dict(l) for l in lines_of(db, q.id)]
    return d


def match_company(db: Session, agency_id: str, name: str | None, siret: str | None) -> Company | None:
    rows = db.query(Company).filter(Company.agency_id == agency_id, Company.deleted.is_(False)).all()
    if siret:
        for c in rows:
            if c.siret and c.siret == siret:
                return c
    if name:
        best, score = None, 0.0
        for c in rows:
            s = similarity(name, c.name)
            if s > score:
                best, score = c, s
        if best and score >= 0.62:
            return best
    return None


def llm_extract(db: Session, user: User, text: str, confidential: bool) -> ParsedQuote | None:
    allowed, reason = ai_service.may_send(db, user.agency_id, confidential)
    if not allowed:
        raise HTTPException(409, reason)
    out = ai_service.generate(db, user.agency_id, load_prompt("quote_extraction", text=text[:60000]), confidential,
                              max_tokens=12000, system="Tu es un extracteur de données structurées. Tu réponds uniquement en JSON.")
    if not out:
        raise HTTPException(502, "Le fournisseur d'IA n'a pas répondu.")
    m = re.search(r"\{.*\}", out, re.S)
    try:
        data = json.loads(m.group(0) if m else out)
    except json.JSONDecodeError:
        raise HTTPException(502, "Réponse de l'IA illisible : utilisez l'extraction par règles.")
    q = ParsedQuote(method="ia")
    for k in ("company_name", "reference", "quote_date", "validity_days", "delay_text", "delay_days", "payment_terms",
              "default_vat", "declared_ht", "declared_tva", "declared_ttc"):
        setattr(q, k, data.get(k))
    for k in ("exclusions", "reserves", "conditions", "variants"):
        setattr(q, k, [str(x)[:400] for x in data.get(k) or []])
    allowed_status = {"inclus", "compris_ailleurs", "exclu", "optionnel", "variante", "a_verifier"}
    for ln in data.get("lines") or []:
        if not ln.get("designation"):
            continue
        st = ln.get("status") if ln.get("status") in allowed_status else "a_verifier"
        q.lines.append(ParsedLine(designation=str(ln["designation"])[:1000], quantity=_num(ln.get("quantity")),
                                  unit=ln.get("unit"), unit_price=_num(ln.get("unit_price")), total_ht=_num(ln.get("total_ht")),
                                  vat_rate=_num(ln.get("vat_rate")), status=st, code=ln.get("code"), section=ln.get("section"),
                                  confidence=0.75))
        set_provenance(q.lines[-1], "ia")
    q.confidence = 0.75
    q.warnings.append("Extraction réalisée par l'IA : les montants ont été recalculés par le moteur déterministe ; vérifiez chaque ligne.")
    return q


def complete_from_extraction(parsed: ParsedQuote, ex) -> ParsedQuote:
    """Extraction par l'IA : les clauses et l'état des pages restent lus par le moteur local, sur les pages lisibles."""
    if not parsed.clauses:
        parsed.clauses = analyze_contract(ex.pages)
    if not parsed.pages:
        parsed.pages = ex.to_dict()["pages"]
    return parsed


def _num(v):
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def apply_parsed(db: Session, user: User, q: Quote, parsed: ParsedQuote, replace_lines: bool = True) -> None:
    for ln in lines_of(db, q.id):
        if replace_lines:
            delete_obj(db, ln, user)
    for i, pl in enumerate(parsed.lines):
        create_obj(db, QuoteLine, {"quote_id": q.id, "position": i, "section": pl.section, "code": pl.code,
                                   "designation": pl.designation, "quantity": pl.quantity, "unit": pl.unit,
                                   "unit_price": pl.unit_price, "total_ht": pl.total_ht, "vat_rate": pl.vat_rate,
                                   "status": pl.status, "confidence": pl.confidence, "page": pl.page, "raw": pl.raw,
                                   "location": pl.location, "provenance": pl.provenance, "corrected": False}, user)
    qd = None
    if parsed.quote_date:
        try:
            qd = date.fromisoformat(parsed.quote_date)
        except ValueError:
            qd = None
    company = match_company(db, user.agency_id, parsed.company_name, parsed.siret)
    q.company_id = q.company_id or (company.id if company else None)
    q.company_name_raw = parsed.company_name
    q.reference, q.quote_date, q.validity_days = parsed.reference, qd, parsed.validity_days
    q.delay_text, q.delay_days, q.payment_terms = parsed.delay_text, parsed.delay_days, parsed.payment_terms
    q.conditions, q.exclusions, q.reserves, q.variants = parsed.conditions, parsed.exclusions, parsed.reserves, parsed.variants
    q.declared_ht, q.declared_tva, q.declared_ttc = parsed.declared_ht, parsed.declared_tva, parsed.declared_ttc
    q.clauses = parsed.clauses or None
    q.extraction = {"method": parsed.method, "confidence": parsed.confidence, "warnings": parsed.warnings,
                    "siret": parsed.siret, "company_matched": bool(company), "at": utcnow().isoformat(),
                    "pages": parsed.pages, "pages_illisibles": [p["page"] for p in parsed.pages if p.get("etat") == "illisible"]}
    q.status = "a_verifier"
    db.flush()
    recompute(db, q)
    q.version += 1
    record_change(db, q, "update", user, {"extraction": parsed.method})
    classer(db, user, q)


def classer(db: Session, user: User, q: Quote, request: Request | None = None) -> None:
    """Analyse des marchés, phase 2 : lot de chaque ligne (services/classement_lots.py). Une erreur du classement
    n'empêche jamais l'import : elle est signalée dans les avertissements de l'extraction.

    Audit de mission B38 : point de sauvegarde autour du classement. Sans lui, une erreur de base laissait la
    transaction annulée sous PostgreSQL (le commit de l'import échouait : erreur 500), et sous SQLite un classement
    interrompu restait enregistré à moitié."""
    from ..services import classement_lots

    try:
        with db.begin_nested():
            classement_lots.classer_devis(db, user, q, request=request)
    except Exception as exc:  # noqa: BLE001 — l'import reste utilisable, la cause est montrée
        q.extraction = {**(q.extraction or {}), "warnings": list((q.extraction or {}).get("warnings") or [])
                        + [f"Classement des lignes par lot impossible ({type(exc).__name__}) : relancez-le depuis « À valider »."]}


# ------------------------------------------------------------------ devis
@router.get("/quotes")
def list_quotes(project_id: str | None = None, lot_id: str | None = None, status: str | None = None,
                user: User = Depends(require("read")), db: Session = Depends(get_db)):
    q = scoped_query(db, Quote, user)
    if project_id:
        q = q.filter(Quote.project_id == project_id)
    if lot_id:
        q = q.filter(Quote.lot_id == lot_id)
    if status:
        q = q.filter(Quote.status == status)
    return [quote_out(db, x, with_lines=False) for x in q.order_by(Quote.created_at.desc()).all()]


def classification_pending(q: Quote) -> bool:
    """Une pièce n'entre dans une comparaison que si elle est une offre et que sa nature n'est pas en attente de validation."""
    if q.doc_kind not in kinds.OFFER_KINDS:
        return True
    c = q.classification or {}
    return bool(c.get("pending")) and not c.get("validated_by")


def finance_proposal(parsed: ParsedQuote, kind: str, lot_id: str | None, company: Company | None) -> dict:
    """Écriture financière PRÉ-REMPLIE proposée à l'utilisateur (rien n'est enregistré sans sa validation)."""
    fin_kind = {"facture": "facture", "avoir": "avoir", "situation": "situation", "decompte": "decompte",
                "marche": "marche", "avenant": "avenant", "bon_commande": "bon_commande"}.get(kind)
    ht = _num(parsed.declared_ht)
    rate = round(100 * _num(parsed.declared_tva) / ht, 2) if ht and _num(parsed.declared_tva) is not None else parsed.default_vat
    return {"kind": fin_kind, "label": f"{kinds.KINDS.get(kind, kind)} {parsed.reference or ''}".strip(), "reference": parsed.reference,
            "entry_date": parsed.quote_date, "amount_ht": ht, "vat_rate": rate, "amount_ttc": _num(parsed.declared_ttc),
            "lot_id": lot_id, "company_id": company.id if company else None, "company_name": parsed.company_name}


def _previous_offers(db: Session, user: User, q: Quote) -> list[Quote]:
    """Offres antérieures de la même entreprise pour le même projet et le même lot (candidates à être remplacées)."""
    if not (q.company_id or q.company_name_raw):
        return []
    qq = scoped_query(db, Quote, user).filter(Quote.project_id == q.project_id, Quote.id != q.id,
                                               Quote.doc_kind.in_(list(kinds.OFFER_KINDS)))
    qq = qq.filter(Quote.lot_id == q.lot_id) if q.lot_id else qq.filter(Quote.lot_id.is_(None))
    qq = qq.filter(Quote.company_id == q.company_id) if q.company_id else qq.filter(Quote.company_name_raw == q.company_name_raw)
    superseded = {x.supersedes_id for x in scoped_query(db, Quote, user).filter(Quote.supersedes_id.isnot(None))}
    return [x for x in qq.order_by(Quote.created_at).all() if x.id not in superseded]


def _lire_piece(db: Session, user: User, doc: Document, ex, parsed: ParsedQuote, kind: str, lot_id: str | None,
                company: Company | None, project_id: str, request: Request | None) -> dict | None:
    """Analyse des marchés, phase 4 : une pièce financière ou contractuelle reconnue est aussi lue ligne par ligne
    (services/pieces.py), chaque ligne recevant son lot. Le document n'est pas modifié. Une erreur de cette lecture
    n'empêche jamais l'import : elle est signalée et la lecture peut être relancée depuis le suivi des pièces."""
    from ..services import documents as docsvc
    from ..services import pieces as ps

    if kind not in ps.PIECE_KINDS:
        return None
    try:
        with db.begin_nested():
            ver = docsvc.current_version(db, doc)
            p = ps.lire(db, user, project_id=project_id, kind=kind, document=doc, parsed=parsed,
                        pages=[{"number": pg.number, "text": pg.text} for pg in ex.pages], lot_id=lot_id, company=company,
                        request=request, sha256=ver.sha256, version_id=ver.id)
        out = ps.piece_out(db, p, detail=False)
        return {"id": p.id, "label": out["label"], "lignes": len(ps.lignes_of(db, p.id)), "ventilation": out["ventilation"],
                "alertes": out["compteurs"]["alertes"], "lignes_a_valider": out["compteurs"]["lignes_a_valider"]}
    except Exception as exc:  # noqa: BLE001 — l'import reste utilisable, la cause est montrée
        return {"erreur": f"Lecture ligne par ligne impossible ({type(exc).__name__}) : relancez-la depuis le suivi des pièces."}


@router.post("/quotes/import", status_code=201)
async def import_quotes(request: Request, files: list[UploadFile] = File(...), project_id: str = Form(...),
                        lot_id: str | None = Form(None), method: str = Form("regles"),
                        user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Import de pièces au comparateur. Chaque pièce est d'abord IDENTIFIÉE (devis, facture, avoir, situation…) :
    - offre (devis, devis rectificatif) : devis créé, à vérifier ;
    - pièce financière ou contractuelle reconnue : AUCUN devis n'est créé, la pièce est orientée vers le suivi financier
      avec une écriture pré-remplie à valider ;
    - nature incertaine : devis créé « à classer », exclu des comparaisons jusqu'à la décision d'un utilisateur."""
    check_project_access(db, user, project_id, write=True)
    project = db.get(Project, project_id)
    results = []
    with ExitStack() as stack:
        for f in files:
            await _import_one(stack, f, results, project, project_id, lot_id, method, request, user, db)
    db.commit()
    return results


async def _import_one(stack: ExitStack, f: UploadFile, results: list, project: Project, project_id: str, lot_id: str | None,
                      method: str, request: Request, user: User, db: Session) -> None:
    data = await f.read()
    items = [(f.filename or "devis", (lambda d: lambda: d)(data))]
    if (f.filename or "").lower().endswith(".zip"):
        # audit de mission B16 : fichiers de l'archive lus à la demande, un par un (open_zip), au lieu d'être tous
        # gardés en mémoire pendant l'import
        tmp = docsvc.temp_copy(data, ".zip")
        stack.callback(tmp.unlink, missing_ok=True)
        del data
        try:
            members = stack.enter_context(open_zip(tmp))
            # revue du cycle 2 : chaque fichier est contrôlé (CRC) avant le premier enregistrement — un fichier altéré
            # découvert en cours d'import répondait par une erreur 500 après l'enregistrement des précédents
            for m in members:
                m.verify()
            items = [(m.name, m.read) for m in members]
        except (zipfile.BadZipFile, ValueError) as exc:
            raise HTTPException(422, f"Archive ZIP invalide : {exc}")
    if (f.filename or "").lower().endswith(".eml"):
        # Courriel (module 1.10) : le message est conservé tel quel dans les documents du projet ; chaque pièce jointe
        # devient un document lié, puis suit le chemin d'une pièce déposée ici (doublons et refus signalés)
        from .documents import _importer_courriel

        mail, _ = docsvc.add_document(db, user, f.filename, data, project_id=project_id, category=None,
                                      confidential=project.confidential, linked={"lot_id": lot_id})
        pairs, warns = _importer_courriel(db, user, mail, data, None)
        for d, _ in pairs:
            d.linked = {**(d.linked or {}), "lot_id": lot_id}
        results.append({"email": {"id": mail.id, "name": mail.name, "attachments": [d.name for d, _ in pairs]},
                        "message": f"Courriel « {mail.name} » conservé dans les documents du projet ; "
                                   f"{len(pairs)} pièce(s) jointe(s) analysée(s) ici.",
                        "warnings": warns})
    else:
        pairs = (docsvc.add_document(db, user, name, read(), project_id=project_id, category=None,
                                     confidential=project.confidential, linked={"lot_id": lot_id}) for name, read in items)
    for doc, ex in pairs:
        cls = doc.classification or {}
        kind = doc.doc_kind or "a_classer"
        pending = bool(doc.doc_kind_status == "a_valider" or kind == "a_classer")
        offer_possible = kind in kinds.OFFER_KINDS or any(a.get("kind") in kinds.OFFER_KINDS for a in cls.get("alternatives", []))
        if not pending and kind not in kinds.OFFER_KINDS:
            # Pièce financière ou contractuelle : jamais dans le tableau de comparaison des offres
            parsed = parse_quote(ex)
            company = match_company(db, user.agency_id, parsed.company_name, parsed.siret)
            doc.linked = {**(doc.linked or {}), **({"company_id": company.id} if company else {})}
            audit(db, user, "classify", "documents", doc.id, f"{doc.name} : {kinds.KINDS.get(kind, kind)} – orienté vers le suivi financier",
                  request, project_id=project_id)
            piece = _lire_piece(db, user, doc, ex, parsed, kind, lot_id, company, project_id, request)
            results.append({"redirected": "finances", "document": {"id": doc.id, "name": doc.name, "doc_kind": kind,
                                                                      "doc_kind_label": kinds.KINDS.get(kind, kind)},
                            "classification": cls, "finance_proposal": {**finance_proposal(parsed, kind, lot_id, company), "document_id": doc.id},
                            "message": f"« {doc.name} » est identifié comme {kinds.KINDS.get(kind, kind).lower()} : il n'entre pas "
                                       "dans la comparaison des offres. Vérifiez puis enregistrez-le dans le suivi financier.",
                            "piece": piece, "extraction": ex.to_dict()})
            continue
        q = create_obj(db, Quote, {"project_id": project_id, "lot_id": lot_id or None, "document_id": doc.id,
                                   "doc_kind": kind if kind in kinds.OFFER_KINDS and offer_possible else "a_classer",
                                   "classification": {**cls, "pending": pending}}, user, request)
        parsed = None
        if method == "ia":
            parsed = llm_extract(db, user, ex.text, project.confidential or doc.confidential)
            if parsed is not None:
                complete_from_extraction(parsed, ex)
        if parsed is None:
            parsed = parse_quote(ex)
        apply_parsed(db, user, q, parsed)
        doc.linked = {**(doc.linked or {}), "quote_id": q.id}
        notice = None
        previous = _previous_offers(db, user, q)
        if previous:
            if q.doc_kind == "devis_rectificatif" and len(previous) == 1 and not pending:
                q.supersedes_id = previous[0].id
                notice = (f"Devis rectificatif : il remplace l'offre {previous[0].reference or previous[0].id[:6]} de la même entreprise, "
                          "qui reste consultable mais n'est plus comparée par défaut. Vous pouvez défaire ce lien.")
                record_change(db, q, "update", user, {"supersedes_id": previous[0].id})
            else:
                q.classification = {**(q.classification or {}), "previous_candidates": [
                    {"id": x.id, "reference": x.reference, "date": x.quote_date.isoformat() if x.quote_date else None} for x in previous]}
                notice = ("Une offre antérieure de la même entreprise existe pour ce lot : indiquez si ce devis la remplace "
                          "(devis rectificatif) ou s'il s'agit d'une offre distincte (variante).")
        results.append({"quote": quote_out(db, q), "classification": q.classification, "notice": notice,
                        "pending_classification": pending, "extraction": ex.to_dict()})


@router.post("/quotes/{quote_id}/classify")
def classify_quote(quote_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                   db: Session = Depends(get_db)):
    """Décision humaine sur la nature d'une pièce importée au comparateur.
    - offre (devis, devis rectificatif, devis signé) : la pièce peut entrer dans une comparaison ;
    - autre nature (facture, avoir, situation…) : le devis est retiré du comparateur (tracé), le document est conservé
      et une écriture financière pré-remplie est proposée."""
    q = get_owned(db, Quote, quote_id, user)
    check_project_access(db, user, q.project_id, write=True)  # audit de mission B04 : consultation seule sur le projet
    kind = payload.get("doc_kind")
    if kind not in kinds.KINDS or kind == "a_classer":
        raise HTTPException(422, "Nature de pièce inconnue.")
    reason = (payload.get("reason") or "").strip() or None
    doc = db.get(Document, q.document_id) if q.document_id else None
    before = q.doc_kind
    if doc:
        doc.doc_kind, doc.doc_kind_status = kind, "valide"
        doc.classification = {**(doc.classification or {}), "validated_by": user.id, "validated_at": utcnow().isoformat()}
        doc.version += 1
        record_change(db, doc, "update", user, {"doc_kind": {"avant": before, "apres": kind}})
    audit(db, user, "classify", "quotes", q.id, f"Nature : {kinds.KINDS.get(before, before)} → {kinds.KINDS[kind]}"
          + (f" – motif : {reason}" if reason else ""), request, project_id=q.project_id)
    if kind in kinds.OFFER_KINDS:
        q.doc_kind = kind
        q.classification = {**(q.classification or {}), "pending": False, "validated_by": user.id,
                            "validated_at": utcnow().isoformat(), "reason": reason}
        q.version += 1
        record_change(db, q, "update", user, {"doc_kind": {"avant": before, "apres": kind}})
        db.commit()
        return {"quote": quote_out(db, q)}
    if q.status in ("valide", "retenu"):
        raise HTTPException(409, "Ce devis a déjà été validé : annulez d'abord sa validation avant de le reclasser.")
    parsed = ParsedQuote(company_name=q.company_name_raw, reference=q.reference,
                         quote_date=q.quote_date.isoformat() if q.quote_date else None, declared_ht=_num(q.declared_ht),
                         declared_tva=_num(q.declared_tva), declared_ttc=_num(q.declared_ttc))
    company = db.get(Company, q.company_id) if q.company_id else None
    proposal = {**finance_proposal(parsed, kind, q.lot_id, company), "document_id": q.document_id}
    piece = None
    if doc is not None:
        # Analyse des marchés, phase 4 : les lignes déjà lues sont reprises dans la fiche de la pièce financière
        from ai.document_analysis.quote_parser import ParsedLine

        parsed.lines = [ParsedLine(designation=ln.designation, quantity=_num(ln.quantity), unit=ln.unit, unit_price=_num(ln.unit_price),
                                   total_ht=_num(ln.total_ht), vat_rate=_num(ln.vat_rate), status=ln.status, section=ln.section,
                                   code=ln.code, page=ln.page, raw=ln.raw, location=ln.location, provenance=ln.provenance)
                        for ln in lines_of(db, q.id)]
        parsed.company_name, parsed.clauses = q.company_name_raw, q.clauses or {}
        parsed.pages, parsed.method = (q.extraction or {}).get("pages") or [], (q.extraction or {}).get("method") or "regles"
        from ..services import documents as docsvc

        ver = docsvc.current_version(db, doc)

        class _Ex:  # texte conservé de la version : les mentions financières sont relues sans refaire l'extraction
            pages = [type("P", (), {"number": 1, "text": ver.text or ""})()]
        piece = _lire_piece(db, user, doc, _Ex, parsed, kind, q.lot_id, company, q.project_id, request)
    for ln in lines_of(db, q.id):
        delete_obj(db, ln, user)
    delete_obj(db, q, user, request)  # suppression logique : la fiche et son historique restent consultables
    db.commit()
    return {"redirected": "finances", "finance_proposal": proposal, "piece": piece,
            "document": {"id": doc.id, "name": doc.name, "doc_kind": kind} if doc else None,
            "message": f"Pièce reclassée en {kinds.KINDS[kind].lower()} : elle est retirée du comparateur, le document est conservé."}


@router.get("/quotes/meta/kinds")
def quote_kinds(user: User = Depends(require("read"))):
    return {"kinds": kinds.KINDS, "offer": sorted(kinds.OFFER_KINDS), "financial": sorted(kinds.FINANCIAL_KINDS),
            "contract": sorted(kinds.CONTRACT_KINDS)}


@router.get("/quotes/{quote_id}")
def get_quote(quote_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    return quote_out(db, get_owned(db, Quote, quote_id, user))


@router.post("/quotes", status_code=201)
def create_quote(payload: QuoteIn, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    q = create_obj(db, Quote, payload.model_dump(), user, request)
    recompute(db, q)
    db.commit()
    return quote_out(db, q)


@router.put("/quotes/{quote_id}")
def update_quote(quote_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                 db: Session = Depends(get_db)):
    q = get_owned(db, Quote, quote_id, user)
    version = payload.pop("version", None)
    if "doc_kind" in payload and payload["doc_kind"] != q.doc_kind:
        raise HTTPException(422, "La nature d'une pièce se modifie par « Confirmer la nature » (décision tracée).")
    if payload.get("supersedes_id"):
        prev = get_owned(db, Quote, payload["supersedes_id"], user)
        if prev.id == q.id or prev.project_id != q.project_id:
            raise HTTPException(422, "Le devis remplacé doit appartenir au même projet.")
    if payload.get("status") in ("valide", "retenu") and classification_pending(q):
        raise HTTPException(409, "La nature de cette pièce doit d'abord être confirmée avant sa validation.")
    if payload.get("status") in ("valide", "retenu", "rejete") and user.role not in ("admin", "manager"):
        raise HTTPException(403, "La validation d'un devis est réservée aux chefs de projet et administrateurs.")
    current = {k: v for k, v in to_dict(q).items() if k in QuoteIn.model_fields}
    current.update({k: v for k, v in payload.items() if k in QuoteIn.model_fields})
    lot_before = q.lot_id
    update_obj(db, q, QuoteIn.model_validate(current).model_dump(), user, version, request)
    recompute(db, q)
    if q.lot_id != lot_before:  # le lot déclaré est un indice du classement des lignes
        classer(db, user, q, request)
    db.commit()
    return quote_out(db, q)


@router.delete("/quotes/{quote_id}")
def delete_quote(quote_id: str, request: Request, user: User = Depends(require("delete")), db: Session = Depends(get_db)):
    q = get_owned(db, Quote, quote_id, user)
    for ln in lines_of(db, q.id):
        delete_obj(db, ln, user)
    delete_obj(db, q, user, request)
    db.commit()
    return {"ok": True}


LINE_LIMITS = {"quantity": Decimal("1e11"), "unit_price": Decimal("1e10"), "total_ht": Decimal("1e12"), "vat_rate": Decimal("1e3")}


@router.put("/quotes/{quote_id}/lines")
def replace_lines(quote_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                  db: Session = Depends(get_db)):
    """Enregistre les corrections de l'éditeur de lignes (ajouts, modifications, suppressions)."""
    q = get_owned(db, Quote, quote_id, user)
    check_project_access(db, user, q.project_id, write=True)  # audit de mission B04 : consultation seule sur le projet
    # audit de mission B12 : verrou optimiste. Si l'éditeur envoie la version du devis qu'il a lue, une modification
    # intervenue entre-temps est signalée (409) au lieu d'être écrasée en silence.
    if payload.get("version") is not None:
        from ..validation import integer

        if integer(payload.get("version"), "Version") != q.version:
            raise HTTPException(409, "Ce devis a été modifié entre-temps par une autre personne : rechargez-le avant d'enregistrer vos corrections.")
    existing = {l.id: l for l in lines_of(db, q.id)}
    keep = set()
    allowed = {"inclus", "compris_ailleurs", "exclu", "optionnel", "variante", "a_verifier"}
    fields = ("position", "section", "code", "designation", "quantity", "unit", "unit_price", "total_ht", "vat_rate",
              "status", "dpgf_item_id")
    from ..validation import dict_list

    for i, row in enumerate(dict_list(payload.get("lines"), "Lignes", max_items=5000)):  # mission B08 : ligne non-objet → 422
        if not str(row.get("designation") or "").strip():
            raise HTTPException(422, f"Ligne {i + 1} : la désignation est obligatoire.")
        if row.get("status") not in allowed:
            raise HTTPException(422, f"Ligne {i + 1} : statut invalide.")
        data = {k: row.get(k) for k in fields}
        data["position"] = i
        for k in ("quantity", "unit_price", "total_ht", "vat_rate"):
            if data[k] in ("", None):
                data[k] = None
            else:
                try:
                    d = parse_number(data[k])
                    # capacité des colonnes : quantité Numeric(14,3), prix unitaire Numeric(14,4), total Numeric(14,2)
                    if not d.is_finite() or abs(d) >= LINE_LIMITS[k]:
                        raise InvalidOperation(data[k])
                    data[k] = float(d)
                except (InvalidOperation, ValueError):
                    raise HTTPException(422, f"Ligne {i + 1} : valeur numérique invalide ({k}).")
        if data["vat_rate"] is not None and not 0 <= data["vat_rate"] <= 100:
            raise HTTPException(422, f"Ligne {i + 1} : le taux de TVA doit être compris entre 0 et 100 %.")
        lid = row.get("id")
        if lid and lid in existing:
            ln = existing[lid]
            before = {k: to_dict(ln).get(k) for k in fields}
            update_obj(db, ln, data, user, None, request)
            after = to_dict(ln)
            changed = [k for k in fields if k != "position" and before[k] != after.get(k)]
            if changed:
                ln.corrected = True
                ln.confidence = 1.0
                # une valeur corrigée par une personne devient « confirmée » ; les autres gardent leur provenance
                prov = dict(ln.provenance or {"lecture": "inconnue", "champs": {}})
                champs = dict(prov.get("champs") or {})
                for k in changed:
                    if k in VALUE_FIELDS:
                        champs[k] = "confirme" if after.get(k) not in (None, "") else "non_disponible"
                prov.update(champs=champs, confirme_par=user.id, confirme_le=utcnow().isoformat())
                ln.provenance = prov
            keep.add(lid)
        else:
            prov = {"lecture": "saisie", "champs": {k: ("confirme" if data.get(k) not in (None, "") else "non_disponible")
                                                    for k in VALUE_FIELDS},
                    "confirme_par": user.id, "confirme_le": utcnow().isoformat()}
            ln = create_obj(db, QuoteLine, {**data, "quote_id": q.id, "corrected": True, "confidence": 1.0, "provenance": prov},
                            user, request)
            keep.add(ln.id)
    for lid, ln in existing.items():
        if lid not in keep:
            delete_obj(db, ln, user, request)
    db.flush()
    recompute(db, q)
    q.version += 1
    record_change(db, q, "update", user, {"lignes": "corrigées"})
    classer(db, user, q, request)
    db.commit()
    return quote_out(db, q)


@router.post("/quotes/{quote_id}/reextract")
def reextract(quote_id: str, method: str = "regles", user: User = Depends(require("write")), db: Session = Depends(get_db)):
    q = get_owned(db, Quote, quote_id, user)
    check_project_access(db, user, q.project_id, write=True)  # audit de mission B04 : consultation seule sur le projet
    if not q.document_id:
        raise HTTPException(409, "Ce devis n'est rattaché à aucun document source.")
    doc = get_owned(db, Document, q.document_id, user)
    ex = docsvc.extract_from_version(docsvc.current_version(db, doc))
    project = db.get(Project, q.project_id)
    parsed = (complete_from_extraction(llm_extract(db, user, ex.text, project.confidential or doc.confidential), ex)
              if method == "ia" else parse_quote(ex))
    apply_parsed(db, user, q, parsed)
    db.commit()
    return quote_out(db, q)


@router.post("/quotes/{quote_id}/validate")
def validate_quote(quote_id: str, request: Request, user: User = Depends(require("validate")), db: Session = Depends(get_db)):
    q = get_owned(db, Quote, quote_id, user)
    check_project_access(db, user, q.project_id, write=True)  # audit de mission B04 : consultation seule sur le projet
    if classification_pending(q):
        raise HTTPException(409, "La nature de cette pièce doit d'abord être confirmée (devis, facture, avoir…) avant sa validation.")
    recompute(db, q)
    q.status = "valide"
    q.validated_by, q.validated_at = user.id, utcnow()
    q.version += 1
    record_change(db, q, "update", user, {"status": "valide"})
    audit(db, user, "validate", "quotes", q.id, q.reference, request)
    db.commit()
    return quote_out(db, q)


@router.post("/quotes/{quote_id}/create-company")
def create_company_from_quote(quote_id: str, request: Request, user: User = Depends(require("write")),
                              db: Session = Depends(get_db)):
    q = get_owned(db, Quote, quote_id, user)
    check_project_access(db, user, q.project_id, write=True)  # audit de mission B04 : consultation seule sur le projet
    if not q.company_name_raw:
        raise HTTPException(422, "Nom d'entreprise non détecté : créez la fiche manuellement.")
    siret = (q.extraction or {}).get("siret")
    c = create_obj(db, Company, {"name": q.company_name_raw, "siret": siret, "notes": "Fiche créée depuis un devis importé."},
                   user, request)
    q.company_id = c.id
    q.version += 1
    record_change(db, q, "update", user, {"company_id": c.id})
    db.commit()
    return quote_out(db, q)


# ------------------------------------------------------------------ DPGF / CCTP
@router.post("/dpgf/import", status_code=201)
async def import_dpgf(file: UploadFile = File(...), project_id: str = Form(...), lot_id: str | None = Form(None),
                      replace: bool = Form(True), user: User = Depends(require("write")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id, write=True)
    data = await file.read()
    doc, ex = docsvc.add_document(db, user, file.filename or "DPGF", data, project_id=project_id, category="dpgf")
    items = parse_dpgf(ex)
    if not items:
        raise HTTPException(422, "Aucune ligne de DPGF reconnue (colonnes attendues : désignation, unité, quantité).")
    if replace:
        q = db.query(DpgfItem).filter(DpgfItem.project_id == project_id, DpgfItem.deleted.is_(False))
        q = q.filter(DpgfItem.lot_id == lot_id) if lot_id else q.filter(DpgfItem.lot_id.is_(None))
        for it in q.all():
            delete_obj(db, it, user)
    for it in items:
        create_obj(db, DpgfItem, {**it, "project_id": project_id, "lot_id": lot_id or None, "source_document_id": doc.id}, user)
    db.commit()
    return {"count": len(items), "document_id": doc.id}


@router.post("/cctp/import", status_code=201)
async def import_cctp(file: UploadFile = File(...), project_id: str = Form(...), lot_id: str | None = Form(None),
                      user: User = Depends(require("write")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id, write=True)
    data = await file.read()
    doc, ex = docsvc.add_document(db, user, file.filename or "CCTP", data, project_id=project_id, category="cctp")
    reqs = parse_cctp(ex)
    q = db.query(CctpRequirement).filter(CctpRequirement.project_id == project_id, CctpRequirement.deleted.is_(False))
    q = q.filter(CctpRequirement.lot_id == lot_id) if lot_id else q.filter(CctpRequirement.lot_id.is_(None))
    for r in q.all():
        delete_obj(db, r, user)
    for r in reqs:
        create_obj(db, CctpRequirement, {**r, "project_id": project_id, "lot_id": lot_id or None, "document_id": doc.id}, user)
    db.commit()
    return {"count": len(reqs), "document_id": doc.id, "warnings": ex.warnings}


@router.get("/cctp")
def list_cctp(project_id: str, lot_id: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    q = scoped_query(db, CctpRequirement, user).filter(CctpRequirement.project_id == project_id)
    if lot_id:
        q = q.filter(CctpRequirement.lot_id == lot_id)
    return [to_dict(r) for r in q.order_by(CctpRequirement.article).all()]


# ------------------------------------------------------------------ comparaison
def _quote_payload(db: Session, q: Quote, lot_id: str | None = None) -> dict:
    out = quote_out(db, q)
    payload = {"id": q.id, "company": out["company_name"] or f"Devis {q.reference or q.id[:6]}", "computed": q.computed or {},
               "anomalies": q.anomalies or [], "exclusions": q.exclusions or [], "reserves": q.reserves or [],
               "delay_days": q.delay_days, "delay_text": q.delay_text, "validity_days": q.validity_days, "lines": out["lines"],
               "declared_ht": _num(q.declared_ht), "declared_ttc": _num(q.declared_ttc),
               "quote_date": q.quote_date.isoformat() if q.quote_date else None}
    return _part_du_lot(db, q, payload, lot_id) if lot_id else payload


def _part_du_lot(db: Session, q: Quote, payload: dict, lot_id: str) -> dict:
    """Comparatif d'un lot : un devis multi-lots (TCE) n'y entre que pour ses lignes du lot (phase 2), jamais en entier.
    Un devis du lot garde ses lignes, sauf celles qu'une personne ou le classement a rattachées à un autre lot."""
    lines = payload["lines"]
    autres = [ln for ln in lines if ln.get("lot_id") and ln["lot_id"] != lot_id]
    multi = q.lot_id != lot_id
    if not autres and not multi:
        return payload
    keep = [ln for ln in lines if ln.get("lot_id") == lot_id] if multi else [ln for ln in lines if ln not in autres]
    sans_lot = sum(1 for ln in lines if not ln.get("lot_id")) if multi else 0
    rates = [ln["vat_rate"] for ln in keep if ln.get("vat_rate") is not None]
    default_vat = None if rates else settings_store.get(db, q.agency_id, "agency").get("default_vat", 20)
    computed, anomalies = compute_quote(keep, default_vat=default_vat)
    note = (f"{len(lines) - len(keep)} ligne(s) de ce devis relèvent d'autres lots ou n'ont pas de lot validé"
            + (f" (dont {sans_lot} sans lot : voir la file « À valider »)" if sans_lot else "")
            + " : seules les lignes du lot sont comparées, et le total est recalculé sur cette part.")
    return {**payload, "lines": keep, "computed": computed, "anomalies": anomalies, "declared_ht": None, "declared_ttc": None,
            "part_du_lot": {"lignes_retenues": len(keep), "lignes_ecartees": len(lines) - len(keep), "sans_lot": sans_lot,
                            "note": note}}


@router.post("/comparisons", status_code=201)
def run_comparison(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    project_id = payload.get("project_id")
    if not project_id or not isinstance(project_id, str):  # audit de mission B03 : sans projet, erreur serveur
        raise HTTPException(422, "Précisez le projet de la comparaison.")
    check_project_access(db, user, project_id, write=True)  # audit 1.9 : refus avant tout calcul ou appel externe
    lot_id = payload.get("lot_id") or None
    ids = payload.get("quote_ids") or []
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise HTTPException(422, "quote_ids : liste d'identifiants de devis attendue.")
    ids = list(dict.fromkeys(ids))  # un devis cité deux fois ne compte qu'une fois
    superseded = {x.supersedes_id for x in scoped_query(db, Quote, user).filter(Quote.project_id == project_id,
                                                                                  Quote.supersedes_id.isnot(None))}
    if not ids:
        # Sélection automatique : offres du lot, hors offres rejetées, remplacées par un rectificatif ou de nature non confirmée
        q = scoped_query(db, Quote, user).filter(Quote.project_id == project_id, Quote.status != "rejete")
        q = q.filter(Quote.lot_id == lot_id) if lot_id else q
        ids = [x.id for x in q.all() if x.id not in superseded and not classification_pending(x)]
    if len(ids) < 2:
        raise HTTPException(422, "Sélectionnez au moins deux devis à comparer.")
    quotes = [get_owned(db, Quote, i, user) for i in ids]
    # audit de mission B03 : la comparaison est lisible par tous ceux qui voient son projet ; un devis d'un autre projet
    # (confidentiel, par exemple) y serait divulgué
    foreign = [q for q in quotes if q.project_id != project_id]
    if foreign:
        raise HTTPException(422, "Seuls les devis du projet de la comparaison peuvent être comparés : "
                                 + ", ".join(q.company_name_raw or q.reference or q.id[:6] for q in foreign) + " relève(nt) d'un autre projet.")
    refused = [q for q in quotes if classification_pending(q)]
    if refused:
        names = ", ".join(f"{q.company_name_raw or q.reference or q.id[:6]} ({kinds.KINDS.get(q.doc_kind, q.doc_kind)})" for q in refused)
        raise HTTPException(422, f"Ces pièces ne peuvent pas être comparées tant que leur nature n'est pas confirmée comme offre : {names}.")
    warnings = []
    for q in quotes:
        if q.id in superseded:
            warnings.append(f"L'offre {q.company_name_raw or q.reference or q.id[:6]} a été remplacée par un devis rectificatif : "
                            "elle est comparée à votre demande, mais n'est plus l'offre en vigueur.")
        if q.status == "a_verifier":
            warnings.append(f"L'offre {q.company_name_raw or q.reference or q.id[:6]} n'a pas encore été vérifiée : "
                            "la comparaison reste provisoire.")
    lots_of = {q.lot_id for q in quotes}
    record_lot = lot_id
    if len(lots_of) > 1:
        warnings.append("Les offres comparées relèvent de lots différents : la comparaison n'est pas strictement équivalente.")
    elif not lot_id and lots_of != {None}:
        record_lot = next(iter(lots_of))  # toutes les offres relèvent du même lot : la comparaison lui est rattachée
    for q in quotes:
        recompute(db, q)
    ref_q = db.query(DpgfItem).filter(DpgfItem.project_id == project_id, DpgfItem.deleted.is_(False))
    ref_q = ref_q.filter(DpgfItem.lot_id == lot_id) if lot_id else ref_q
    reference = [to_dict(x) for x in ref_q.order_by(DpgfItem.position).all()] if payload.get("use_dpgf", True) else []
    cq = db.query(CctpRequirement).filter(CctpRequirement.project_id == project_id, CctpRequirement.deleted.is_(False))
    cq = cq.filter(CctpRequirement.lot_id == lot_id) if lot_id else cq
    cctp = [to_dict(x) for x in cq.all()] if payload.get("use_cctp", True) else []
    payloads = [_quote_payload(db, q, record_lot) for q in quotes]
    for pl in payloads:
        if pl.get("part_du_lot"):
            warnings.append(f"{pl['company']} : {pl['part_du_lot']['note']}")
    result = compare(payloads, reference, cctp)
    lot = db.get(Lot, record_lot) if record_lot else None
    lot_label = f"Lot {lot.code} {lot.name}" if lot else None
    # Phase 3 : comparabilité technique, CCTP, croisé des métrés, cinq lectures, décision proposée (moteur déterministe)
    from ..services import classement_lots as cl
    try:
        result["analyse_marche"] = analyser_marche(result, payloads, cctp, lot_label=lot_label,
                                                   a_valider=cl.a_valider_du_lot(db, user.agency_id, project_id, record_lot))
    except Exception as exc:  # l'analyse complémentaire ne doit jamais empêcher le comparatif existant
        warnings.append(f"Vue de décision indisponible pour ce comparatif ({type(exc).__name__}) : le tableau comparatif reste valable.")
    conclusion = rule_based_conclusion(result, lot_label)
    source = "moteur_regles"
    if payload.get("use_ai"):
        project = db.get(Project, project_id)
        facts = {"lot": lot_label, "summaries": [{k: v for k, v in s.items() if k != "anomaly_details"} for s in result["summaries"]],
                 "ranking": result["ranking"], "cctp": result["cctp"][:20],
                 "rows": [{"designation": r["designation"], "cells": {result_s["company"]: {"statut": STATUS_LABELS[r["cells"][result_s["quote_id"]]["status"]],
                           "montant": r["cells"][result_s["quote_id"]]["amount"], "ecart": r["cells"][result_s["quote_id"]].get("deviation")}
                           for result_s in result["summaries"]}} for r in result["rows"][:120]]}
        text = ai_service.generate(db, user.agency_id, load_prompt("comparison_conclusion", facts=json.dumps(facts, ensure_ascii=False)),
                                   bool(project.confidential), max_tokens=3000)
        if text:
            conclusion = text + "\n\n---\n\n" + conclusion
            source = "ia+moteur_regles"
    title = payload.get("title") or f"Comparatif {lot_label or 'des offres'} – {date.today():%d/%m/%Y}"
    # Traçabilité : versions exactes des devis et des documents sources ayant servi à l'analyse
    sources = []
    for q in quotes:
        doc = db.get(Document, q.document_id) if q.document_id else None
        sources.append({"quote_id": q.id, "quote_version": q.version, "lines_lots": lines_lots_digest(db, q), "company": next(p["company"] for p in payloads if p["id"] == q.id),
                        "reference": q.reference, "doc_kind": q.doc_kind, "status": q.status,
                        "declared_ht": _num(q.declared_ht), "computed_ht": (q.computed or {}).get("total_ht"),
                        "document_id": q.document_id, "document_name": doc.name if doc else None,
                        "document_version": doc.current_version if doc else None,
                        "validated_by": q.validated_by, "validated_at": q.validated_at.isoformat() if q.validated_at else None})
    result = {**result, "sources": sources, "warnings": warnings, "generated_at": utcnow().isoformat(), "generated_by": user.id}
    cmp = create_obj(db, Comparison, {"project_id": project_id, "lot_id": record_lot, "title": title, "quote_ids": ids,
                                      "result": result, "conclusion": conclusion, "conclusion_source": source}, user, request)
    db.commit()
    return to_dict(cmp)


@router.get("/comparisons")
def list_comparisons(project_id: str | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    q = scoped_query(db, Comparison, user)
    if project_id:
        q = q.filter(Comparison.project_id == project_id)
    return [{k: v for k, v in to_dict(c).items() if k != "result"} | {"companies": [s["company"] for s in (c.result or {}).get("summaries", [])]}
            for c in q.order_by(Comparison.created_at.desc()).all()]


def lines_lots_digest(db: Session, q: Quote) -> str:
    """Empreinte du lot de chaque ligne d'un devis (audit de mission B40). Accepter ou corriger le lot d'une ligne
    change QuoteLine.lot_id sans changer la version du devis ; la part d'un lot comparée, elle, change."""
    import hashlib

    rows = (db.query(QuoteLine.id, QuoteLine.lot_id).filter(QuoteLine.quote_id == q.id, QuoteLine.deleted.is_(False))
            .order_by(QuoteLine.id).all())
    return hashlib.sha256(";".join(f"{i}={l or ''}" for i, l in rows).encode()).hexdigest()[:32]


def comparison_staleness(db: Session, cmp: Comparison) -> list[str]:
    """Devis modifiés, reclassés ou supprimés depuis l'analyse : la comparaison ne reflète plus les pièces actuelles."""
    out = []
    for src in (cmp.result or {}).get("sources", []):
        q = db.get(Quote, src["quote_id"])
        if not q or q.deleted:
            out.append(f"{src.get('company')} : devis supprimé ou reclassé depuis l'analyse.")
        elif q.version != src.get("quote_version"):
            out.append(f"{src.get('company')} : devis modifié depuis l'analyse (version {src.get('quote_version')} → {q.version}).")
        elif src.get("lines_lots") and src["lines_lots"] != lines_lots_digest(db, q):
            # comparaisons antérieures à la correction : sans empreinte, seule la version du devis est contrôlée
            out.append(f"{src.get('company')} : le lot d'une ou plusieurs lignes a changé depuis l'analyse "
                       "(ligne acceptée, corrigée ou rejetée dans la file « À valider »).")
    return out


@router.get("/comparisons/{cmp_id}")
def get_comparison(cmp_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    cmp = get_owned(db, Comparison, cmp_id, user)
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    from .analysis import pieces_apres_decision
    return to_dict(cmp) | {"stale": comparison_staleness(db, cmp), "apres_decision": pieces_apres_decision(db, cmp),
                           "validated_by_name": names.get(cmp.validated_by),
                           "created_by_name": names.get((cmp.result or {}).get("generated_by"))}


@router.post("/comparisons/{cmp_id}/validate")
def validate_comparison(cmp_id: str, request: Request, payload: dict = Body(default={}), user: User = Depends(require("validate")),
                        db: Session = Depends(get_db)):
    """Validation de l'analyse par un responsable : fige l'analyse (qui, quand, sur quelles versions). Ce n'est PAS
    l'attribution du marché : le choix de l'entreprise reste une décision distincte de l'équipe."""
    cmp = get_owned(db, Comparison, cmp_id, user)
    check_project_access(db, user, cmp.project_id, write=True)  # audit de mission B04
    stale = comparison_staleness(db, cmp)
    if stale:
        raise HTTPException(409, "Des devis ont changé depuis l'analyse : relancez la comparaison avant de la valider. " + " ".join(stale))
    if cmp.status == "valide":
        raise HTTPException(409, "Cette comparaison est déjà validée.")
    cmp.status, cmp.validated_by, cmp.validated_at = "valide", user.id, utcnow()
    comment = ((payload or {}).get("comment") or "").strip()
    if comment:
        cmp.result = {**(cmp.result or {}), "validation_comment": comment}
    cmp.version += 1
    record_change(db, cmp, "update", user, {"status": "valide"})
    audit(db, user, "validate", "comparisons", cmp.id, cmp.title + (f" – {comment}" if comment else ""), request, project_id=cmp.project_id)
    db.commit()
    return to_dict(cmp)


@router.delete("/comparisons/{cmp_id}")
def delete_comparison(cmp_id: str, request: Request, user: User = Depends(require("delete")), db: Session = Depends(get_db)):
    cmp = get_owned(db, Comparison, cmp_id, user)
    if cmp.status == "valide" and user.role != "admin":
        raise HTTPException(403, "Une comparaison validée ne peut être supprimée que par un administrateur.")
    delete_obj(db, cmp, user, request)
    db.commit()
    return {"ok": True}


STATUS_COLORS = {"inclus": "#DCE8DF", "non_inclus": "#F4D9D2", "non_renseigne": "#F3E9C9", "optionnel": "#DDE5F0",
                 "compris_ailleurs": "#E8EFE4",
                 "variante": "#E6DDF0", "non_comparable": "#E4E4E4", "a_verifier": "#F6E2C6"}


def _source_text(src: dict) -> str:
    parts = [str(src[k]) for k in ("entreprise", "poste") if src.get(k)]
    if src.get("page"):
        parts.append(f"page {src['page']}")
    return " · ".join(parts)


def comparison_blocks(db: Session, cmp: Comparison) -> tuple[list[dict], dict]:
    r = cmp.result
    summaries = r["summaries"]
    qids = [s["quote_id"] for s in summaries]
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == cmp.agency_id)}
    gen = r.get("generated_at") or cmp.created_at.isoformat()
    status_txt = (f"VALIDÉE par {names.get(cmp.validated_by, '—')} le {cmp.validated_at:%d/%m/%Y à %H:%M}" if cmp.status == "valide"
                  else "PROVISOIRE (non validée)")
    blocks: list[dict] = [{"type": "note", "text": f"Analyse générée le {gen[:10][8:10]}/{gen[5:7]}/{gen[:4]} par "
                                                   f"{names.get(r.get('generated_by'), '—')} · Statut : {status_txt}. "
                                                   + (r.get("disclaimer") or "")}]
    stale = comparison_staleness(db, cmp)
    for w in (r.get("warnings") or []) + [f"Pièce modifiée depuis l'analyse — {x}" for x in stale]:
        blocks.append({"type": "note", "text": "Attention : " + w})
    if r.get("sources"):
        blocks.append({"type": "h2", "text": "Documents analysés (versions)"})
        rows = [[x.get("company") or "", x.get("reference") or "", x.get("document_name") or "", f"v{x.get('document_version') or '—'}",
                 f"{x.get('quote_version')}", {"devis": "Devis", "devis_rectificatif": "Devis rectificatif", "devis_signe": "Devis signé"}.get(
                     x.get("doc_kind"), x.get("doc_kind") or ""), {"a_verifier": "À vérifier", "valide": "Vérifié", "retenu": "Retenu",
                                                                   "rejete": "Rejeté"}.get(x.get("status"), x.get("status") or "")]
                for x in r["sources"]]
        blocks.append({"type": "table", "sheet": "Sources", "columns": ["Entreprise", "Référence", "Document", "Version du document",
                                                                       "Version du devis", "Nature", "Statut"], "rows": rows, "raw_rows": rows})
    blocks.append({"type": "h2", "text": "Synthèse des offres"})
    blocks.append({"type": "table", "sheet": "Synthèse",
                   "columns": ["Entreprise", "Total HT annoncé", "Total HT recalculé", "Total TTC recalculé", "Périmètre comparable HT",
                               "Inclus", "Non renseignés", "Exclus", "Options", "Variantes", "À vérifier", "Délai (j)", "Anomalies",
                               "Score", "Rang"],
                   "rows": [], "raw_rows": []})
    rank = {x["quote_id"]: x for x in r["ranking"]}
    for s in summaries:
        c = s["counts"]
        row = [s["company"], s.get("declared_ht"), s["total_ht"], s["total_ttc"], s["adjusted_ht"], c["inclus"], c["non_renseigne"],
               c["non_inclus"], c["optionnel"], c["variante"], c["a_verifier"] + c["non_comparable"], s["delay_days"], s["anomalies"],
               rank[s["quote_id"]]["score"], rank[s["quote_id"]]["rank"]]
        blocks[-1]["raw_rows"].append(row)
        blocks[-1]["rows"].append([row[0]] + [exports.eur(v) for v in row[1:5]] + [("" if v is None else str(v)) for v in row[5:]])
    blocks[-1]["number_formats"] = [None, "#,##0.00 €", "#,##0.00 €", "#,##0.00 €", "#,##0.00 €"]
    blocks.append({"type": "note", "text": "Le total ANNONCÉ est celui du devis ; le total RECALCULÉ est obtenu par l'application à partir "
                                           "des lignes. Une différence est signalée, jamais corrigée : la valeur de l'entreprise est conservée. "
                                           "Le score est un indicateur d'aide à la lecture, non une décision d'attribution."})
    cols = ["Code", "Désignation", "Unité", "Qté réf."]
    for s in summaries:
        cols += [f"{s['company'][:22]} – statut", f"{s['company'][:22]} – montant HT", f"{s['company'][:22]} – écart"]
    cols += ["Médiane HT"]
    table = {"type": "table", "sheet": "Comparatif détaillé", "columns": cols, "rows": [], "raw_rows": [], "cell_colors": []}
    for i, row in enumerate(r["rows"]):
        raw = [row.get("code") or "", row["designation"], row.get("unit") or "", row.get("quantity")]
        for j, qid in enumerate(qids):
            c = row["cells"][qid]
            raw += [STATUS_LABELS[c["status"]], c["amount"], (round(c["deviation"] * 100, 1) if c.get("deviation") is not None else None)]
            table["cell_colors"].append((i, 4 + j * 3, STATUS_COLORS[c["status"]]))
            if c.get("flag"):
                table["cell_colors"].append((i, 6 + j * 3, "#F4D9D2"))
        raw.append(row.get("median"))
        table["raw_rows"].append(raw)
        disp = []
        for k, v in enumerate(raw):
            if v is None:
                disp.append("")
            elif k >= 4 and (k == len(raw) - 1 or (k - 4) % 3 == 1):
                disp.append(exports.eur(v))
            elif k >= 4 and (k - 4) % 3 == 2:
                disp.append(f"{v:+.0f} %")
            elif isinstance(v, float):
                disp.append(f"{v:g}".replace(".", ","))
            else:
                disp.append(str(v))
        table["rows"].append(disp)
    blocks += [{"type": "h2", "text": "Tableau comparatif détaillé"},
               {"type": "note", "text": "Légende : Inclus · Non inclus (exclu expressément par l'entreprise) · Non renseigné "
                                        "(absent de l'offre, sans mention d'exclusion — jamais compté comme un prix nul) · Compris dans "
                                        "un autre poste · Optionnel · Variante · Non comparable · À vérifier. Écart en % par rapport à la "
                                        "médiane des offres incluses."}, table]
    if r.get("cctp"):
        blocks.append({"type": "h2", "text": "Contrôle des exigences du CCTP"})
        blocks.append({"type": "table", "sheet": "CCTP", "columns": ["Article", "Intitulé"] + [s["company"][:25] for s in summaries],
                       "rows": [[c["article"], c["title"]] + [c["quotes"][q]["message"] for q in qids] for c in r["cctp"]]})
    opt = r.get("optimization")
    if opt:
        blocks.append({"type": "h2", "text": "Coût réel probable et optimisation à qualité constante"})
        cols = ["Entreprise", "Total HT annoncé", "Coûts cachés HT", "Coût réel probable HT", "Économies négociables HT",
                "Objectif HT", "Écarts de qualité"]
        raw = [[o["company"], o["total_ht"], o["hidden_costs_ht"], o["probable_cost_ht"], o["negotiable_ht"], o["target_cost_ht"],
                o["quality_issues"]] for o in opt["offers"]]
        blocks.append({"type": "table", "sheet": "Optimisation", "columns": cols, "raw_rows": raw,
                       "number_formats": [None] + ["#,##0.00 €"] * 5,
                       "rows": [[x[0]] + [exports.eur(v) for v in x[1:6]] + [str(x[6])] for x in raw]})
        lev = [[o["company"], lv["designation"], lv["amount_ht"], lv["target_ht"], lv["saving_ht"], lv["text"]]
               for o in opt["offers"] for lv in o["levers"]]
        if lev:
            blocks.append({"type": "table", "sheet": "Leviers de négociation",
                           "columns": ["Entreprise", "Poste", "Montant HT", "Cible HT", "Économie HT", "Motif"], "raw_rows": lev,
                           "number_formats": [None, None, "#,##0.00 €", "#,##0.00 €", "#,##0.00 €"],
                           "rows": [[x[0], x[1], exports.eur(x[2]), exports.eur(x[3]), exports.eur(x[4]), x[5]] for x in lev]})
        sev = {"haute": "Haute", "moyenne": "Moyenne", "info": "Info"}
        cat = {"qualite": "Qualité", "quantite": "Quantité", "prix": "Prix", "perimetre": "Périmètre",
               "conditions": "Conditions", "calcul": "Calcul"}
        rem = [[sev[x["severity"]], cat.get(x["category"], x["category"]), x["company"] or "Toutes", x["designation"] or "",
                x["message"], x["action"]] for x in opt["remarks"]]
        if rem:
            blocks.append({"type": "h2", "text": "Remarques techniques"})
            blocks.append({"type": "table", "sheet": "Remarques techniques",
                           "columns": ["Gravité", "Thème", "Entreprise", "Poste", "Constat", "Action recommandée"],
                           "rows": rem, "raw_rows": rem})
    recs = r.get("recommendations") or []
    if recs:
        blocks.append({"type": "h2", "text": "Points à éclaircir et recommandations"})
        conf = {"élevée": "Élevée", "moyenne": "Moyenne", "faible": "Faible"}
        rows = [[x["id"], {"haute": "Haute", "moyenne": "Moyenne", "info": "Info"}.get(x["gravite"], x["gravite"]), x["constat"],
                 _source_text(x.get("source") or {}),
                 x["risque"], x["action"], conf.get(x["confiance"], x["confiance"]) + (" · interprétation" if x.get("nature") == "interprétation" else "")]
                for x in recs]
        blocks.append({"type": "table", "sheet": "Recommandations", "columns": ["N°", "Gravité", "Constat", "Source", "Incidence possible",
                                                                              "Action recommandée", "Confiance"], "rows": rows, "raw_rows": rows})
    blocks += [{"type": "h2", "text": "Conclusion provisoire" if cmp.status != "valide" else "Conclusion"},
               {"type": "markdown", "text": cmp.conclusion or ""}]
    if r.get("validation_comment"):
        blocks.append({"type": "note", "text": f"Commentaire de validation : {r['validation_comment']}"})
    agency = db.get(Agency, cmp.agency_id)
    project = db.get(Project, cmp.project_id)
    meta = {"agency": agency.name if agency else "", "landscape": True, "demo": bool(agency and agency.is_demo),
            "subtitle": f"Projet {project.code} – {project.name}" if project else None}
    return blocks, meta


@router.get("/comparisons/{cmp_id}/export")
def export_comparison(cmp_id: str, fmt: str = "xlsx", user: User = Depends(require("read")), db: Session = Depends(get_db)):
    cmp = get_owned(db, Comparison, cmp_id, user)
    blocks, meta = comparison_blocks(db, cmp)
    data, mime = exports.render(fmt, cmp.title, blocks, meta)
    name = re.sub(r"[^\w-]+", "_", cmp.title)[:80] + "." + fmt
    from .documents import _disposition

    return Response(data, media_type=mime, headers={"Content-Disposition": _disposition("attachment", name)})


# ------------------------------------------------------------------ retour utilisateur sur l'analyse
FEEDBACK_KINDS = {"extraction": "Erreur d'extraction", "classement": "Nature de pièce erronée", "analyse": "Analyse ou recommandation incorrecte"}


@router.post("/quotes/feedback", status_code=201)
def analysis_feedback(payload: dict, request: Request, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Signalement d'une mauvaise extraction, d'une nature erronée ou d'une analyse incorrecte (devis ou comparaison).
    Tracé dans l'historique (opération « Signalement ») et notifié aux administrateurs ; rien n'est modifié automatiquement."""
    from ..services.collab import notify

    entity = payload.get("entity")
    kind = payload.get("kind")
    message = (payload.get("message") or "").strip()
    if entity not in ("quotes", "comparisons") or kind not in FEEDBACK_KINDS or not 5 <= len(message) <= 2000:
        raise HTTPException(422, "Signalement incomplet : précisez la nature du problème et décrivez-le (5 caractères au moins).")
    obj = get_owned(db, Quote if entity == "quotes" else Comparison, str(payload.get("entity_id")), user)
    audit(db, user, "signalement", entity, obj.id, f"{FEEDBACK_KINDS[kind]} : {message}", request, project_id=obj.project_id, module="devis")
    admins = [u.id for u in db.query(User).filter(User.agency_id == user.agency_id, User.role.in_(["admin", "manager"]),
                                                   User.active.is_(True), User.deleted.is_(False))]
    link = f"/devis/{obj.id}" if entity == "quotes" else f"/comparatifs/{obj.id}"
    notify(db, user.agency_id, admins, kind="signalement", title=f"{FEEDBACK_KINDS[kind]} signalée par {user.full_name}", body=message,
           link=link, project_id=obj.project_id, actor_id=user.id, module="devis")
    db.commit()
    return {"ok": True, "message": "Signalement enregistré et transmis aux responsables. Merci."}
