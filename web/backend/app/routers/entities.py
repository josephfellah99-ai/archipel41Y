"""Modules 02 (projets, lots, incidents), 05 (tâches), 09 (clients, entreprises), 10 (finances)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ai.document_analysis.calc import ttc_from_ht

from ..crud import crud_router, get_owned, scoped_query, to_dict
from ..db import get_db
from ..models import (BudgetLine, Client, Comparison, Company, Document, DpgfItem, Event, FinanceEntry, Incident, Lot,
                      Project, Quote, Task, User)
from ..schemas import (ACTIVITIES, PHASE_CODES, PHASE_LABELS, BudgetLineIn, ClientIn, CompanyIn, DpgfItemIn,
                       FinanceEntryIn, IncidentIn, LotIn, ProjectIn, TaskIn)
from ..security import require


def default_phases() -> list[dict]:
    return [{"code": c, "label": PHASE_LABELS[c], "enabled": True, "start": None, "end": None, "status": "a_venir", "progress": 0, "fee_share": None} for c in PHASE_CODES]


def _project_defaults(db: Session, p: Project, user: User) -> None:
    from ..services import mission as ms

    if not p.phases:
        # nouvelle opération : phases issues du catalogue de l'agence (arborescence ARCHIPEL 41), liste historique tenue à jour
        rows = ms.ensure_phases(db, p, user)
        ms.sync_legacy(p, rows)
    else:
        ms.from_legacy(db, p, user)  # modification par une version antérieure : report sur les phases de mission
    if not p.current_phase:
        p.current_phase = next((ph["code"] for ph in p.phases if ph.get("enabled", True)), None)


def _finance_ttc(db: Session, e: FinanceEntry, user: User) -> None:
    if e.amount_ttc is None:
        e.amount_ttc = ttc_from_ht(e.amount_ht, e.vat_rate)
    if e.parent_id:
        parent = db.get(FinanceEntry, e.parent_id)
        if not parent or parent.deleted or parent.agency_id != e.agency_id or parent.project_id != e.project_id:
            raise HTTPException(422, "La pièce de rattachement doit être un marché ou un bon de commande du même projet.")
        if parent.kind not in ("marche", "bon_commande") or parent.id == e.id:
            raise HTTPException(422, "Une pièce se rattache à un marché ou à un bon de commande.")
    if e.kind in ("marche", "bon_commande") and e.parent_id:
        raise HTTPException(422, "Un marché ne se rattache pas à un autre marché : enregistrez la modification comme avenant.")
    if e.document_id:
        d = db.get(Document, e.document_id)
        if not d or d.agency_id != e.agency_id:
            raise HTTPException(422, "Pièce justificative introuvable.")


routers = [
    crud_router(Client, "clients", ClientIn, search_fields=("name", "email", "city"), filter_fields=("kind",), order_by="name", tag="clients"),
    crud_router(Company, "companies", CompanyIn, search_fields=("name", "email", "city"), filter_fields=(), order_by="name", tag="entreprises"),
    crud_router(Project, "projects", ProjectIn, search_fields=("name", "code", "city"), filter_fields=("status", "client_id"),
                after_change=_project_defaults, tag="projets"),
    crud_router(Lot, "lots", LotIn, search_fields=("name", "code"), filter_fields=("project_id", "company_id"), order_by="code", tag="projets"),
    crud_router(Incident, "incidents", IncidentIn, search_fields=("title",), filter_fields=("project_id", "status"), tag="projets"),
    crud_router(Task, "tasks", TaskIn, search_fields=("name",), filter_fields=("project_id", "responsible_id"), order_by="start_date", tag="planning"),
    crud_router(BudgetLine, "budget-lines", BudgetLineIn, search_fields=("label",), filter_fields=("project_id", "lot_id"), order_by="label", tag="finances"),
    crud_router(FinanceEntry, "finance-entries", FinanceEntryIn, search_fields=("label", "reference"),
                filter_fields=("project_id", "lot_id", "kind", "company_id"), order_by="entry_date", after_change=_finance_ttc, tag="finances"),
    crud_router(DpgfItem, "dpgf-items", DpgfItemIn, search_fields=("designation",), filter_fields=("project_id", "lot_id"), order_by="position", tag="devis"),
]

extra = APIRouter(prefix="/api", tags=["projets"])


@extra.get("/meta")
def meta(user: User = Depends(require("read"))):
    return {"phases": [{"code": c, "label": PHASE_LABELS[c]} for c in PHASE_CODES], "activities": ACTIVITIES}


@extra.get("/projects/{project_id}/overview")
def overview(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    client = db.get(Client, p.client_id) if p.client_id else None
    companies = {c.id: to_dict(c) for c in scoped_query(db, Company, user)}
    lots = [to_dict(l) | {"company": companies.get(l.company_id, {}).get("name")}
            for l in scoped_query(db, Lot, user).filter(Lot.project_id == p.id).order_by(Lot.code)]
    # audit de mission (revue du cycle 2, même famille que S02) : chaque compteur suit l'autorisation du module dont il
    # relève ; module fermé → None (l'interface n'affiche alors ni le compteur ni le lien)
    from ..security import module_level

    count = lambda m, mod: scoped_query(db, m, user).filter(m.project_id == p.id).count() if module_level(user, mod) != "none" else None  # noqa: E731
    team_ids = [m.get("user_id") for m in p.team or []]
    team = [{"id": u.id, "full_name": u.full_name, "role": next((m.get("role") for m in p.team if m.get("user_id") == u.id), None)}
            for u in db.query(User).filter(User.id.in_(team_ids), User.agency_id == user.agency_id)] if team_ids else []  # mission B15
    # audit de mission T01 : les entreprises lues dans les devis ne sont citées que si le module Devis est ouvert
    quoted = ({q.company_name_raw for q in scoped_query(db, Quote, user).filter(Quote.project_id == p.id) if q.company_name_raw}
              if module_level(user, "devis") != "none" else set())
    involved = sorted({l["company"] for l in lots if l.get("company")} | quoted)
    return {"project": to_dict(p), "client": to_dict(client) if client else None, "lots": lots, "team": team,
            "companies": involved,
            "counts": {"documents": count(Document, "documents"), "quotes": count(Quote, "devis"), "tasks": count(Task, "planning"),
                       "incidents": count(Incident, "projets"), "events": count(Event, "agenda"), "comparisons": count(Comparison, "devis")},
            "incidents": [to_dict(i) for i in scoped_query(db, Incident, user).filter(Incident.project_id == p.id).order_by(Incident.date.desc()).limit(50)]}


def _open_modules(user: User, *modules: str) -> dict[str, bool]:
    from ..security import module_level

    return {m: module_level(user, m) != "none" for m in modules}


@extra.get("/clients/{client_id}/related")
def client_related(client_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Projets, documents et rendez-vous liés à un client. Audit de mission (revue du cycle 2, même famille que S02) :
    chaque section suit l'autorisation de son module — module fermé → section vide (les documents sont lus par
    scoped_query : rapports et factures d'honoraires d'un module fermé exclus, règle B41)."""
    c = get_owned(db, Client, client_id, user)
    see = _open_modules(user, "documents", "agenda")
    projects = scoped_query(db, Project, user).filter(Project.client_id == c.id).all()
    pids = [p.id for p in projects]
    # audit de mission B17 : filtre en SQL (champ JSON « linked », portable SQLite / PostgreSQL) au lieu de charger tous
    # les documents de l'agence (mesuré : 500 ms pour 20 000 documents)
    docs = scoped_query(db, Document, user).filter(Document.linked["client_id"].as_string() == c.id).limit(100).all() if see["documents"] else []
    return {"projects": [to_dict(p) for p in projects],
            "documents": [to_dict(d) for d in docs],
            "events": [to_dict(e) for e in scoped_query(db, Event, user).filter(Event.project_id.in_(pids)).order_by(Event.start.desc()).limit(30)]
            if pids and see["agenda"] else []}


@extra.get("/companies/{company_id}/related")
def company_related(company_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Devis, lots attribués, marchés, projets et documents d'une entreprise. Audit de mission (revue du cycle 2) : devis
    (module Devis), marchés (Finances) et documents (Documents) suivent l'autorisation de leur module — module fermé →
    section vide ; les lots et les projets relèvent du module Projets (listes de choix communes)."""
    c = get_owned(db, Company, company_id, user)
    see = _open_modules(user, "devis", "finances", "documents")
    quotes = scoped_query(db, Quote, user).filter(Quote.company_id == c.id).all() if see["devis"] else []
    lots = scoped_query(db, Lot, user).filter(Lot.company_id == c.id).all()
    entries = (scoped_query(db, FinanceEntry, user).filter(FinanceEntry.company_id == c.id, FinanceEntry.kind.in_(["marche", "travaux_supp"])).all()
               if see["finances"] else [])
    pids = {q.project_id for q in quotes} | {l.project_id for l in lots}
    projects = {p.id: p for p in scoped_query(db, Project, user).filter(Project.id.in_(pids))} if pids else {}
    # audit de mission B17 : filtre en SQL au lieu de parcourir tous les documents pour chaque devis (850 ms mesurés)
    qdocs = [q.document_id for q in quotes if q.document_id]
    docs = (scoped_query(db, Document, user).filter(or_(Document.linked["company_id"].as_string() == c.id,
                                                        Document.id.in_(qdocs))).limit(100).all() if see["documents"] else [])
    return {"quotes": [to_dict(q) | {"project": projects[q.project_id].name if q.project_id in projects else None} for q in quotes],
            "lots": [to_dict(l) | {"project": projects[l.project_id].name if l.project_id in projects else None} for l in lots],
            "markets": [to_dict(e) for e in entries], "projects": [to_dict(p) for p in projects.values()],
            "documents": [to_dict(d) for d in docs[:100]]}


@extra.get("/projects/{project_id}/operation-summary")
def operation_summary(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Vue synthétique d'une opération : par lot, offres reçues, comparaison, marché, avenants, facturé, réglé ;
    documents récents, alertes et actions en attente. Chaque bloc respecte les autorisations du module concerné."""
    from ..models import Quote
    from ..security import module_level
    from ..services.finance_control import control

    p = get_owned(db, Project, project_id, user)
    see_quotes = module_level(user, "devis") != "none"
    see_fin = module_level(user, "finances") != "none"
    see_docs = module_level(user, "documents") != "none"
    lots = scoped_query(db, Lot, user).filter(Lot.project_id == p.id).order_by(Lot.code).all()
    companies = {c.id: c for c in db.query(Company).filter(Company.agency_id == user.agency_id)}
    quotes = scoped_query(db, Quote, user).filter(Quote.project_id == p.id).all() if see_quotes else []
    cmps = scoped_query(db, Comparison, user).filter(Comparison.project_id == p.id).all() if see_quotes else []
    ctl = None
    if see_fin:
        entries = scoped_query(db, FinanceEntry, user).filter(FinanceEntry.project_id == p.id).all()
        qids = {e.quote_id for e in entries if e.quote_id}
        ctl = control(entries, {l.id: l for l in lots}, companies, {q.id: q for q in quotes if q.id in qids})
    superseded = {q.supersedes_id for q in quotes if q.supersedes_id}
    rows = []
    for lot in lots + [None]:
        lid = lot.id if lot else None
        lq = [q for q in quotes if q.lot_id == lid]
        lc = [c for c in (ctl["contracts"] if ctl else []) if c["lot_id"] == lid]
        if lot is None and not lq and not lc:
            continue
        lcmp = sorted([c for c in cmps if c.lot_id == lid], key=lambda c: c.created_at, reverse=True)
        rows.append({
            "lot_id": lid, "lot": f"Lot {lot.code} – {lot.name}" if lot else "Sans lot",
            "company": companies[lot.company_id].name if lot and lot.company_id in companies else None,
            "offers": len([q for q in lq if q.id not in superseded and q.doc_kind != "a_classer"]),
            "offers_to_check": len([q for q in lq if q.status == "a_verifier"]),
            "comparison": ({"id": lcmp[0].id, "status": lcmp[0].status, "title": lcmp[0].title} if lcmp else None),
            "contract_initial_ht": round(sum(c["initial_ht"] for c in lc), 2) if lc else None,
            "avenants_ht": round(sum(c["avenants_ht"] for c in lc), 2) if lc else None,
            "net_demande_ht": round(sum(c["net_demande_ht"] for c in lc), 2) if lc else None,
            "regle_ttc": round(sum(c["regle_ttc"] for c in lc), 2) if lc else None,
            "reste_a_payer_ttc": round(sum(c["reste_a_payer_ttc"] for c in lc), 2) if lc else None,
        })
    actions = []
    if see_quotes:
        n = len([q for q in quotes if q.doc_kind == "a_classer" or ((q.classification or {}).get("pending") and not (q.classification or {}).get("validated_by"))])
        if n:
            actions.append({"kind": "nature_devis", "count": n, "label": f"{n} pièce(s) du comparateur dont la nature est à confirmer", "link": "/devis"})
        n = len([q for q in quotes if q.status == "a_verifier" and q.doc_kind != "a_classer"])
        if n:
            actions.append({"kind": "devis_a_verifier", "count": n, "label": f"{n} devis à vérifier", "link": "/devis"})
        n = len([c for c in cmps if c.status != "valide"])
        if n:
            actions.append({"kind": "comparaisons", "count": n, "label": f"{n} comparaison(s) provisoire(s) à valider", "link": "/devis"})
    if see_docs:
        n = scoped_query(db, Document, user).filter(Document.project_id == p.id, Document.doc_kind_status == "a_valider").count()
        if n:
            actions.append({"kind": "nature_documents", "count": n, "label": f"{n} document(s) dont la nature est à confirmer", "link": "/documents"})
        n = scoped_query(db, Document, user).filter(Document.project_id == p.id, Document.folder.is_(None)).count()
        if n:
            actions.append({"kind": "non_classes", "count": n, "label": f"{n} document(s) non classé(s) dans l'arborescence", "link": "/documents"})
    if ctl:
        hi = [a for a in ctl["alerts"] if a["level"] == "haute"]
        if hi:
            actions.append({"kind": "alertes_financieres", "count": len(hi), "label": f"{len(hi)} alerte(s) financière(s) importante(s)", "link": "/finances"})
        if ctl["unattached"]:
            actions.append({"kind": "non_rattachees", "count": len(ctl["unattached"]),
                            "label": f"{len(ctl['unattached'])} pièce(s) financière(s) non rattachée(s) à un marché", "link": "/finances"})
    recent = ([{"id": d.id, "name": d.name, "doc_kind": d.doc_kind, "updated_at": d.updated_at.isoformat()}
               for d in scoped_query(db, Document, user).filter(Document.project_id == p.id).order_by(Document.updated_at.desc()).limit(8)]
              if see_docs else [])
    return {"lots": rows, "actions": actions, "recent_documents": recent,
            "alerts": (ctl["alerts"][:8] if ctl else []), "visible": {"devis": see_quotes, "finances": see_fin, "documents": see_docs}}
