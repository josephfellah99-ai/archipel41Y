"""Honoraires et facturation de l'agence : contrats, ventilation, avenants, échéancier, factures et avoirs, encaissements,
coûts externes ; coûts horaires (module « Coûts et rentabilité »).

Droits (vérifiés côté serveur) : module « honoraires » — préparer (modification), signer un contrat ou un avenant,
émettre une facture ou un avoir (gestion complète) ; module « couts » pour les coûts horaires individuels.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..crud import audit, create_obj, delete_obj, get_owned, record_change, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import (Agency, Client, CostRate, Document, ExternalCost, FeeAmendment, FeeBillingItem, FeeContract, FeeContractLine,
                      FeeInvoice, FeePayment, FinanceEntry, MissionPhase, Project, ProjectParty, User)
from ..security import check_project_access, module_level, require
from ..services import exports, settings_store
from ..services import fees as fs
from ..services import mission as ms
from ..validation import parse_number, columns, dict_list, text

router = APIRouter(prefix="/api", tags=["honoraires"])
INVOICE_FOLDER = "1-Administration/10_General/1_Contrat - Factures/Factures"


def _decide(user: User) -> None:
    if not (user.role == "admin" or module_level(user, "honoraires") == "full"):
        raise HTTPException(403, "Signer un contrat ou un avenant, émettre une facture ou un avoir : réservé aux personnes "
                                 "habilitées (gestion complète du module Honoraires).")


def _date(v, label="Date") -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(422, f"{label} invalide.")


def _amount(v, label: str, allow_negative: bool = False) -> Decimal:
    if v in (None, ""):
        return Decimal(0)
    try:
        x = parse_number(v)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, f"{label} : montant attendu.")
    if not x.is_finite():  # « NaN » : la comparaison ci-dessous levait une erreur serveur (audit de mission B08)
        raise HTTPException(422, f"{label} : montant attendu.")
    if not allow_negative and x < 0:
        raise HTTPException(422, f"{label} : montant négatif refusé.")
    if abs(x) > Decimal("1e11"):
        raise HTTPException(422, f"{label} : montant hors limites.")
    return fs.money(x)


def _rate(v, label: str) -> Decimal:
    """Taux en pourcentage (TVA, taux d'honoraires) : 0 à 100 % (audit de mission B09 : 950 % de TVA était accepté)."""
    x = _amount(v, label)
    if x > 100:
        raise HTTPException(422, f"{label} : un taux compris entre 0 et 100 % est attendu.")
    return x


def _days(v) -> int:
    """Délai de paiement en jours (0 à 120) ; une saisie illisible est refusée (422), jamais une erreur serveur."""
    try:
        return max(0, min(int(v or 30), 120))
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(422, "Délai de paiement : nombre de jours attendu.") from None


def _phase_codes(db: Session, pid: str) -> dict:
    return {r.code: r.label for r in db.query(MissionPhase).filter(MissionPhase.project_id == pid, MissionPhase.deleted.is_(False))}


def _check_line_refs(db: Session, project: Project, phase_code, party_id) -> None:
    if phase_code and phase_code not in _phase_codes(db, project.id):
        raise HTTPException(422, f"Phase {phase_code} absente de la mission de cette opération.")
    if party_id:
        x = db.get(ProjectParty, party_id)
        if not x or x.deleted or x.project_id != project.id:
            raise HTTPException(422, "Intervenant introuvable dans cette opération.")


def _check_doc(db: Session, project: Project, doc_id) -> None:
    if doc_id:
        d = db.get(Document, doc_id)
        if not d or d.agency_id != project.agency_id or d.project_id != project.id:
            raise HTTPException(422, "Le document doit appartenir à la même opération.")


# ======================================================================================== RÉGLAGES DE FACTURATION
@router.get("/fees/settings")
def get_billing_settings(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    return fs.billing_settings(db, user.agency_id) | {"modes": fs.MODES, "amendment_kinds": fs.AMENDMENT_KINDS, "cost_kinds": fs.COST_KINDS,
                                                       "invoice_statuses": fs.INVOICE_STATUSES}


@router.put("/fees/settings")
def put_billing_settings(payload: dict, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    keep = {k: str(payload[k])[:600] for k in ("prefix", "iban", "vat_number", "legal_form", "penalty_text", "footer") if k in payload}
    if "payment_days" in payload:
        keep["payment_days"] = _days(payload["payment_days"])
    if "prefix" in keep and not keep["prefix"].strip().replace("-", "").isalnum():
        raise HTTPException(422, "Préfixe de numérotation : lettres et chiffres uniquement.")
    before = settings_store.get_public(db, user.agency_id, "facturation")
    after = settings_store.put(db, user.agency_id, "facturation", keep)
    audit(db, user, "parametre", "settings", None, "Réglages de facturation des honoraires", request, module="parametres",
          changes=settings_store.diff(before, after))
    db.commit()
    return fs.billing_settings(db, user.agency_id)


# ======================================================================================== SYNTHÈSE D'UNE OPÉRATION
def _contract_out(db: Session, c: FeeContract, phases: dict, parties: dict, names: dict) -> dict:
    a = fs.contract_amounts(db, c)
    return to_dict(c) | {
        "mode_label": fs.MODES.get(c.mode, c.mode), "signed_by_name": names.get(c.signed_by),
        "lines": [to_dict(l) | {"phase_label": phases.get(l.phase_code), "party_name": parties.get(l.party_id) or "Notre agence"} for l in a["lines"]],
        "amendments": [to_dict(x) | {"kind_label": fs.AMENDMENT_KINDS.get(x.kind, x.kind), "signed_by_name": names.get(x.signed_by)} for x in a["amendments"]],
        "grid": [r | {"phase_label": phases.get(r["phase_code"]), "party_name": parties.get(r["party_id"]) or "Notre agence"} for r in a["grid"]],
        "initial_ht": a["initial"], "avenants_ht": a["avenants"], "actuel_ht": a["actuel"], "agence_actuel_ht": a["agence_actuel"],
        "billing": [to_dict(b) for b in db.query(FeeBillingItem).filter(FeeBillingItem.contract_id == c.id, FeeBillingItem.deleted.is_(False))
                    .order_by(FeeBillingItem.planned_date)],
    }


def _invoice_out(db: Session, i: FeeInvoice, names: dict) -> dict:
    paid = fs.invoice_paid(db, i)
    return to_dict(i) | {"status_label": fs.INVOICE_STATUSES.get(i.status, i.status), "paid_ttc": fs.f2(paid),
                         "credited_ttc": fs.f2(fs.invoice_credited_ttc(db, i)) if i.kind == "facture" else None,
                         "remaining_ttc": (fs.f2(fs.invoice_net_due(db, i)) if i.kind == "facture" else 0.0) if i.status != "brouillon" else None,
                         "issued_by_name": names.get(i.issued_by),
                         "overdue": bool(i.kind == "facture" and i.status in ("emise", "payee_partiellement") and i.due_date and i.due_date < date.today()
                                         and fs.invoice_net_due(db, i) > 0),
                         "payments": [to_dict(p) for p in db.query(FeePayment).filter(FeePayment.invoice_id == i.id, FeePayment.deleted.is_(False)).order_by(FeePayment.paid_on)]}


@router.get("/projects/{pid}/fees")
def project_fees(pid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, pid, user)
    ms.ensure_phases(db, p, user)
    phases = _phase_codes(db, p.id)
    parties = fs.party_names(db, p.id)
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    contracts = db.query(FeeContract).filter(FeeContract.project_id == p.id, FeeContract.deleted.is_(False)).order_by(FeeContract.created_at).all()
    invoices = db.query(FeeInvoice).filter(FeeInvoice.project_id == p.id, FeeInvoice.deleted.is_(False)).order_by(FeeInvoice.created_at).all()
    legacy = [to_dict(e) for e in db.query(FinanceEntry).filter(FinanceEntry.project_id == p.id, FinanceEntry.kind == "honoraires",
                                                                  FinanceEntry.deleted.is_(False))]
    costs = [to_dict(x) for x in db.query(ExternalCost).filter(ExternalCost.project_id == p.id, ExternalCost.deleted.is_(False)).order_by(ExternalCost.cost_date)]
    db.commit()
    return {"project": {"id": p.id, "code": p.code, "name": p.name, "client_id": p.client_id},
            "phases": [{"code": k, "label": v} for k, v in phases.items()], "parties": [{"id": k, "name": v} for k, v in parties.items()],
            "contracts": [_contract_out(db, c, phases, parties, names) for c in contracts],
            "invoices": [_invoice_out(db, i, names) for i in invoices], "external_costs": costs,
            "summary": fs.project_fee_summary(db, p), "legacy_entries": legacy,
            "legacy_note": "Écritures « honoraires » saisies dans les finances travaux avant la version 1.5 : conservées telles quelles, "
                           "elles ne sont pas comptées ici. Reprenez-les dans un contrat si nécessaire." if legacy else None}


@router.get("/fees/overview")
def fees_overview(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    rows = []
    for p in scoped_query(db, Project, user).filter(Project.status != "archive").order_by(Project.code):
        s = fs.project_fee_summary(db, p)
        if s["contracts"] or s["facture_ht"]:
            rows.append({"project_id": p.id, "project": f"{p.code} – {p.name}"} | s)
    tot = {k: round(sum(r[k] for r in rows), 2) for k in ("actuel_ht", "facture_ht", "encaisse_ttc", "reste_a_facturer_ht", "creances_ttc")}
    return {"rows": rows, "totals": tot}


# ======================================================================================== CONTRATS
CONTRACT_FIELDS = {"title", "reference", "mode", "works_amount_ht", "rate_percent", "hourly_rate", "vat_rate", "payment_days", "client_id",
                   "document_id", "notes", "opportunity_id"}
FROZEN_AFTER_SIGNATURE = {"mode", "works_amount_ht", "rate_percent", "hourly_rate", "vat_rate", "payment_days", "client_id"}


def _clean_contract(db: Session, user: User, p: Project, data: dict) -> dict:
    out = columns(FeeContract, {k: v for k, v in data.items() if k in CONTRACT_FIELDS}, {"title": "Intitulé du contrat", "reference": "Référence"})
    if "title" in out and not str(out["title"] or "").strip():
        raise HTTPException(422, "Intitulé du contrat obligatoire.")
    if "mode" in out and out["mode"] not in fs.MODES:
        raise HTTPException(422, "Mode de rémunération inconnu.")
    for k in ("works_amount_ht", "hourly_rate"):
        if k in out:
            out[k] = None if out[k] in (None, "") else _amount(out[k], k)
    if "rate_percent" in out:
        out["rate_percent"] = None if out["rate_percent"] in (None, "") else float(_rate(out["rate_percent"], "Taux"))
    if "vat_rate" in out:
        out["vat_rate"] = float(_rate(out["vat_rate"] if out["vat_rate"] not in (None, "") else 20, "TVA"))
    if "payment_days" in out:
        out["payment_days"] = _days(out["payment_days"])
    if out.get("client_id"):
        c = db.get(Client, out["client_id"])
        if not c or c.agency_id != user.agency_id:
            raise HTTPException(422, "Client introuvable.")
    _check_doc(db, p, out.get("document_id"))
    return out


def _set_lines(db: Session, user: User, p: Project, c: FeeContract, lines: list, request: Request | None) -> None:
    for old in db.query(FeeContractLine).filter(FeeContractLine.contract_id == c.id, FeeContractLine.deleted.is_(False)):
        delete_obj(db, old, user, request)
    for i, l in enumerate(dict_list(lines, "Ventilation")):
        _check_line_refs(db, p, text(l.get("phase_code"), "Phase", 20), text(l.get("party_id"), "Intervenant", 36))
        l["label"] = text(l.get("label"), f"Ligne {i + 1} : libellé", 300)
        amt = _amount(l.get("amount_ht"), f"Ligne {i + 1}")
        if not l.get("phase_code") and not (l.get("label") or "").strip():
            raise HTTPException(422, f"Ligne {i + 1} : indiquez une phase ou un libellé.")
        create_obj(db, FeeContractLine, {"contract_id": c.id, "project_id": p.id, "phase_code": l.get("phase_code") or None,
                                         "party_id": l.get("party_id") or None, "kind": "complementaire" if l.get("kind") == "complementaire" else "base",
                                         "label": (l.get("label") or None), "amount_ht": amt, "sort_order": i}, user, request)


@router.post("/fee-contracts", status_code=201)
def create_contract(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, payload.get("project_id") or "", user)
    check_project_access(db, user, p.id, write=True)
    ms.ensure_phases(db, p, user)
    data = _clean_contract(db, user, p, {"title": "Contrat de maîtrise d'œuvre", **payload})
    data.setdefault("client_id", p.client_id)
    data.setdefault("payment_days", fs.billing_settings(db, user.agency_id)["payment_days"])
    c = create_obj(db, FeeContract, data | {"project_id": p.id, "status": "brouillon"}, user, request)
    _set_lines(db, user, p, c, payload.get("lines") or [], request)
    db.commit()
    return _contract_out(db, c, _phase_codes(db, p.id), fs.party_names(db, p.id), {})


@router.put("/fee-contracts/{cid}")
def update_contract(cid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    c = get_owned(db, FeeContract, cid, user)
    p = get_owned(db, Project, c.project_id, user)
    data = _clean_contract(db, user, p, payload)
    if c.status != "brouillon":
        frozen = [k for k in FROZEN_AFTER_SIGNATURE if k in data and str(data[k]) != str(getattr(c, k))] + (["lines"] if "lines" in payload else [])
        if frozen:
            raise HTTPException(409, "Contrat signé : le montant initial et ses conditions sont figés. Enregistrez la modification par un avenant.")
    update_obj(db, c, data, user, payload.get("version"), request)
    if "lines" in payload and c.status == "brouillon":
        _set_lines(db, user, p, c, payload["lines"], request)
        c.version += 1
    db.commit()
    return _contract_out(db, c, _phase_codes(db, p.id), fs.party_names(db, p.id), {})


@router.post("/fee-contracts/{cid}/sign")
def sign_contract(cid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Enregistre la signature : le montant initial et sa ventilation sont figés. Les budgets de phase encore vides
    reçoivent la part de l'agence (jamais d'écrasement d'un budget déjà saisi)."""
    _decide(user)
    c = get_owned(db, FeeContract, cid, user)
    p = get_owned(db, Project, c.project_id, user)
    if c.status != "brouillon":
        raise HTTPException(409, "Ce contrat est déjà signé.")
    a = fs.contract_amounts(db, c)
    if a["initial"] <= 0:
        raise HTTPException(422, "Ventilez le montant du contrat (au moins une ligne) avant d'enregistrer sa signature.")
    signed_at = _date(payload.get("signed_at"), "Date de signature") or date.today()
    update_obj(db, c, {"status": "signe", "signed_at": signed_at, "signed_by": user.id}, user, payload.get("version"), request)
    filled = []
    agency_by_phase: dict = {}
    for r in a["grid"]:
        if r["phase_code"] and not r["party_id"]:
            agency_by_phase[r["phase_code"]] = agency_by_phase.get(r["phase_code"], 0) + r["actuel"]
    for ph in db.query(MissionPhase).filter(MissionPhase.project_id == p.id, MissionPhase.deleted.is_(False)):
        if ph.budget_ht is None and ph.code in agency_by_phase:
            update_obj(db, ph, {"budget_ht": agency_by_phase[ph.code]}, user, None, request)
            filled.append(ph.code)
    audit(db, user, "contrat_signe", "fee_contracts", c.id, f"{p.code} – contrat « {c.title} » signé le {signed_at:%d/%m/%Y} : "
          f"{a['initial']:.2f} € HT" + (f" ; budgets de phase renseignés : {', '.join(filled)}" if filled else ""), request,
          project_id=p.id, module="honoraires")
    db.commit()
    return _contract_out(db, c, _phase_codes(db, p.id), fs.party_names(db, p.id), {}) | {"budgets_filled": filled}


@router.post("/fee-contracts/{cid}/close")
def close_contract(cid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    _decide(user)
    c = get_owned(db, FeeContract, cid, user)
    to = payload.get("to")
    reason = (payload.get("reason") or "").strip()
    if to not in ("solde", "resilie") or c.status != "signe":
        raise HTTPException(409, "Seul un contrat signé peut être soldé ou résilié.")
    if not reason:
        raise HTTPException(422, "Motif obligatoire.")
    update_obj(db, c, {"status": to, "notes": ((c.notes or "") + f"\n[{date.today():%d/%m/%Y}] {to} : {reason}").strip()}, user, payload.get("version"), request)
    db.commit()
    return {"ok": True, "status": c.status}


@router.post("/fee-contracts/propose")
def propose_from_document(payload: dict, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Lecture d'un contrat ou d'un avenant d'honoraires déposé dans les documents de l'opération : PROPOSITION de
    ventilation (montants par phase, total, taux, coût des travaux), chaque valeur avec son extrait source."""
    from ai.document_analysis.fee_extract import propose

    from ..models import DocumentVersion

    d = get_owned(db, Document, payload.get("document_id") or "", user)
    if not d.project_id:
        raise HTTPException(422, "Le document doit appartenir à une opération.")
    p = get_owned(db, Project, d.project_id, user)
    v = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == d.current_version).first()
    if not v or not (v.text or "").strip():
        raise HTTPException(422, "Le texte de ce document n'est pas lisible (scan sans reconnaissance de texte ?) : saisissez la ventilation.")
    ms.ensure_phases(db, p, user)
    out = propose([(None, v.text)], list(_phase_codes(db, p.id)))
    db.commit()
    return out | {"document": {"id": d.id, "name": d.name, "version": d.current_version}}


# ======================================================================================== AVENANTS
def _clean_amendment(db: Session, p: Project, payload: dict) -> dict:
    out = {}
    if "title" in payload:
        out["title"] = text(payload["title"], "Intitulé de l'avenant", 300, required=True)
    if "kind" in payload:
        if payload["kind"] not in fs.AMENDMENT_KINDS:
            raise HTTPException(422, "Nature d'avenant inconnue.")
        out["kind"] = payload["kind"]
    if "reason" in payload:
        out["reason"] = text(payload["reason"], "Motif", 20000)
    if "document_id" in payload:
        _check_doc(db, p, payload["document_id"])
        out["document_id"] = payload["document_id"] or None
    if "lines" in payload:
        lines, total = [], Decimal(0)
        for i, l in enumerate(dict_list(payload["lines"], "Variations")):
            _check_line_refs(db, p, text(l.get("phase_code"), "Phase", 20), text(l.get("party_id"), "Intervenant", 36))
            l["label"] = text(l.get("label"), f"Ligne {i + 1} : libellé", 300)
            amt = _amount(l.get("amount_ht"), f"Ligne {i + 1}", allow_negative=True)
            if amt == 0:
                continue
            lines.append({"phase_code": l.get("phase_code") or None, "party_id": l.get("party_id") or None, "label": (l.get("label") or "")[:300],
                          "amount_ht": float(amt)})
            total += amt
        if not lines:
            raise HTTPException(422, "Un avenant comporte au moins une variation de montant (positive ou négative).")
        out["lines"], out["amount_ht"] = lines, total
    return out


@router.post("/fee-contracts/{cid}/amendments", status_code=201)
def create_amendment(cid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    c = get_owned(db, FeeContract, cid, user)
    p = get_owned(db, Project, c.project_id, user)
    if c.status != "signe":
        raise HTTPException(409, "Un avenant porte sur un contrat signé (en brouillon, modifiez directement le contrat).")
    data = _clean_amendment(db, p, {"kind": "avenant", **payload})
    if "lines" not in data:
        raise HTTPException(422, "Indiquez les variations de montant de l'avenant.")
    n = (max([a.number for a in db.query(FeeAmendment).filter(FeeAmendment.contract_id == c.id)] or [0])) + 1
    a = create_obj(db, FeeAmendment, data | {"contract_id": c.id, "project_id": p.id, "number": n, "status": "brouillon",
                                            "title": data.get("title") or f"Avenant n°{n}"}, user, request)
    db.commit()
    return to_dict(a)


@router.put("/fee-amendments/{aid}")
def update_amendment(aid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    a = get_owned(db, FeeAmendment, aid, user)
    p = get_owned(db, Project, a.project_id, user)
    if a.status != "brouillon":
        raise HTTPException(409, "Avenant signé ou annulé : il n'est plus modifiable.")
    update_obj(db, a, _clean_amendment(db, p, payload), user, payload.get("version"), request)
    db.commit()
    return to_dict(a)


@router.post("/fee-amendments/{aid}/{action}")
def decide_amendment(aid: str, action: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    a = get_owned(db, FeeAmendment, aid, user)
    p = get_owned(db, Project, a.project_id, user)
    if action not in ("sign", "cancel"):
        raise HTTPException(404, "Action inconnue.")
    if a.status != "brouillon":
        raise HTTPException(409, "Cet avenant n'est plus en brouillon.")
    if action == "sign":
        _decide(user)
        d = _date(payload.get("signed_at"), "Date de signature") or date.today()
        update_obj(db, a, {"status": "signe", "signed_at": d, "signed_by": user.id}, user, payload.get("version"), request)
        audit(db, user, "avenant_signe", "fee_amendments", a.id, f"{p.code} – avenant n°{a.number} « {a.title} » signé : "
              f"{float(a.amount_ht):+.2f} € HT (le montant initial du contrat est conservé)", request, project_id=p.id, module="honoraires")
    else:
        update_obj(db, a, {"status": "annule"}, user, payload.get("version"), request)
    db.commit()
    return to_dict(a)


# ======================================================================================== ÉCHÉANCIER
@router.put("/fee-contracts/{cid}/billing-plan")
def put_billing_plan(cid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Remplace les échéances non facturées ; les échéances déjà facturées sont conservées telles quelles."""
    c = get_owned(db, FeeContract, cid, user)
    p = get_owned(db, Project, c.project_id, user)
    current = db.query(FeeBillingItem).filter(FeeBillingItem.contract_id == c.id, FeeBillingItem.deleted.is_(False),
                                              FeeBillingItem.invoice_id.is_(None)).all()
    # audit 1.9 : l'échéancier affiché à l'écran (« base » : échéances et versions chargées) doit être celui en base ; sinon une
    # autre personne l'a modifié entre-temps et son travail serait remplacé sans avertissement
    if "base" in payload:
        base = {str(x.get("id")): x.get("version") for x in dict_list(payload.get("base"), "Échéancier chargé")}
        if base != {b.id: b.version for b in current}:
            raise HTTPException(409, {"message": "Conflit de modification : l'échéancier a été modifié entre-temps par une autre "
                                                 "personne, rien n'a été enregistré. Rouvrez-le pour repartir de la version à jour."})
    for b in current:
        delete_obj(db, b, user, request)
    for i, it in enumerate(dict_list(payload.get("items"), "Échéancier")):
        _check_line_refs(db, p, text(it.get("phase_code"), "Phase", 20), None)
        label = text(it.get("label"), f"Échéance {i + 1} : libellé", 300) or "" or (f"Phase {it.get('phase_code')}" if it.get("phase_code") else "")
        if not label:
            raise HTTPException(422, f"Échéance {i + 1} : libellé obligatoire.")
        create_obj(db, FeeBillingItem, {"contract_id": c.id, "project_id": p.id, "phase_code": it.get("phase_code") or None, "label": label[:300],
                                        "planned_date": _date(it.get("planned_date"), "Date prévue"),
                                        "amount_ht": _amount(it.get("amount_ht"), f"Échéance {i + 1}")}, user, request)
    db.commit()
    return {"ok": True}


@router.post("/fee-contracts/{cid}/billing-plan/from-phases")
def billing_from_phases(cid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Proposition d'échéancier : une échéance par phase (part de l'agence, montant actuel) à la date de fin de phase,
    pour les phases qui n'en ont pas encore. Modifiable ensuite."""
    c = get_owned(db, FeeContract, cid, user)
    p = get_owned(db, Project, c.project_id, user)
    a = fs.contract_amounts(db, c)
    existing = {b.phase_code for b in db.query(FeeBillingItem).filter(FeeBillingItem.contract_id == c.id, FeeBillingItem.deleted.is_(False))}
    phases = {r.code: r for r in db.query(MissionPhase).filter(MissionPhase.project_id == p.id, MissionPhase.deleted.is_(False))}
    created = 0
    for r in a["grid"]:
        if r["phase_code"] and not r["party_id"] and r["actuel"] > 0 and r["phase_code"] not in existing:
            ph = phases.get(r["phase_code"])
            create_obj(db, FeeBillingItem, {"contract_id": c.id, "project_id": p.id, "phase_code": r["phase_code"],
                                            "label": f"Phase {r['phase_code']}" + (f" – {ph.label}" if ph else ""),
                                            "planned_date": ph.end_date if ph else None, "amount_ht": r["actuel"]}, user, request)
            created += 1
    db.commit()
    return {"created": created}


# ======================================================================================== FACTURES ET AVOIRS
def _clean_lines(db: Session, p: Project, lines: list, kind: str) -> tuple[list, Decimal]:
    out, total = [], Decimal(0)
    for i, l in enumerate(dict_list(lines, "Lignes de facture")):
        _check_line_refs(db, p, text(l.get("phase_code"), "Phase", 20), None)
        amt = _amount(l.get("amount_ht"), f"Ligne {i + 1}", allow_negative=(kind == "avoir"))
        label = text(l.get("label"), f"Ligne {i + 1} : libellé", 300) or "" or (f"Phase {l.get('phase_code')}" if l.get("phase_code") else "")
        if not label:
            raise HTTPException(422, f"Ligne {i + 1} : libellé obligatoire.")
        if amt == 0:
            continue
        out.append({"phase_code": l.get("phase_code") or None, "label": label[:300], "amount_ht": float(amt),
                    "billing_item_id": l.get("billing_item_id") or None})
        total += amt
    if not out:
        raise HTTPException(422, "La facture doit comporter au moins une ligne non nulle.")
    if kind == "avoir" and total >= 0:
        raise HTTPException(422, "Un avoir a un montant négatif.")
    if kind == "facture" and total <= 0:
        raise HTTPException(422, "Une facture a un montant positif (utilisez un avoir pour annuler).")
    return out, total


def _totals(total_ht: Decimal, vat_rate) -> dict:
    vat = fs.money(total_ht * fs.money(vat_rate) / 100)
    return {"amount_ht": fs.money(total_ht), "vat_amount": vat, "amount_ttc": fs.money(total_ht) + vat}


@router.post("/fee-invoices", status_code=201)
def create_invoice(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, payload.get("project_id") or "", user)
    c = get_owned(db, FeeContract, payload["contract_id"], user) if payload.get("contract_id") else None
    if c and c.project_id != p.id:
        raise HTTPException(422, "Le contrat doit appartenir à la même opération.")
    if c and c.status not in ("signe", "solde"):
        raise HTTPException(409, "On facture un contrat signé.")
    lines, total = _clean_lines(db, p, payload.get("lines"), "facture")
    # taux lu et contrôlé UNE fois, puis utilisé pour la facture et ses totaux (« 20,5 » faisait échouer le calcul : B08)
    vat = _rate(payload.get("vat_rate") if payload.get("vat_rate") not in (None, "") else (c.vat_rate if c else 20), "TVA")
    inv = create_obj(db, FeeInvoice, {"project_id": p.id, "contract_id": c.id if c else None, "kind": "facture", "status": "brouillon",
                                      "lines": lines, "vat_rate": float(vat), "notes": payload.get("notes")} | _totals(total, vat),
                     user, request)
    db.commit()
    return _invoice_out(db, inv, {})


@router.put("/fee-invoices/{iid}")
def update_invoice(iid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    inv = get_owned(db, FeeInvoice, iid, user)
    p = get_owned(db, Project, inv.project_id, user)
    if inv.status != "brouillon":
        raise HTTPException(409, "Une facture émise n'est plus modifiable : établissez un avoir.")
    data = {}
    if "lines" in payload:
        lines, total = _clean_lines(db, p, payload["lines"], inv.kind)
        vat = _rate(payload.get("vat_rate", inv.vat_rate), "TVA")
        data = {"lines": lines, "vat_rate": float(vat)} | _totals(total, vat)
    if "notes" in payload:
        data["notes"] = payload["notes"]
    update_obj(db, inv, data, user, payload.get("version"), request)
    db.commit()
    return _invoice_out(db, inv, {})


@router.delete("/fee-invoices/{iid}")
def delete_draft(iid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    inv = get_owned(db, FeeInvoice, iid, user)
    if inv.status != "brouillon":
        raise HTTPException(409, "Une facture émise ne se supprime jamais : établissez un avoir.")
    delete_obj(db, inv, user, request)
    db.commit()
    return {"ok": True}


def _issuer(db: Session, agency_id: str) -> dict:
    a = db.get(Agency, agency_id)
    s = fs.billing_settings(db, agency_id)
    return {"name": a.name, "address": a.address, "siret": a.siret, "email": a.email, "phone": a.phone, "vat_number": s["vat_number"],
            "legal_form": s["legal_form"], "iban": s["iban"], "penalty_text": s["penalty_text"], "footer": s["footer"], "demo": a.is_demo}


def _customer(db: Session, p: Project, c: FeeContract | None) -> dict:
    cl = db.get(Client, (c.client_id if c else None) or p.client_id) if ((c and c.client_id) or p.client_id) else None
    if not cl:
        return {}
    addr = " ".join(x for x in (cl.address, cl.postal_code, cl.city) if x)
    return {"name": cl.name, "address": addr or None, "siret": cl.siret, "email": cl.email}


def _invoice_pdf(inv: FeeInvoice, p: Project, c: FeeContract | None) -> bytes:
    iss, cus = inv.issuer, inv.customer
    title = f"{'Avoir' if inv.kind == 'avoir' else 'Facture'} n° {inv.number}"
    eur = lambda v: f"{float(v):,.2f} €".replace(",", " ").replace(".", ",")  # noqa: E731
    # 1.12 : mise en page de facture — émetteur et destinataire côte à côte, références, lignes, totaux alignés à droite
    blocks = [{"type": "parties",
               "left": ("Émetteur", [iss.get("name"), iss.get("legal_form"), iss.get("address"),
                                     " · ".join(x for x in (f"SIRET {iss['siret']}" if iss.get("siret") else None,
                                                            f"TVA {iss['vat_number']}" if iss.get("vat_number") else None) if x)
                                     or "SIRET / TVA intracommunautaire non renseignés"]),
               "right": ("Destinataire", [cus.get("name") or "non renseigné", cus.get("address")])},
              {"type": "kv", "items": [
                  ["Opération", f"{p.code} – {p.name}"],
                  ["Contrat", f"{c.title}{' – réf. ' + c.reference if c and c.reference else ''}" if c else "—"],
                  ["Date d'émission", inv.issue_date.strftime("%d/%m/%Y")],
                  ["Échéance de paiement", inv.due_date.strftime("%d/%m/%Y") if inv.due_date else "—"]]}]
    if inv.kind == "avoir" and inv.notes:
        blocks.append({"type": "p", "text": inv.notes})
    blocks.append({"type": "table", "columns": ["Désignation", "Phase", "Montant HT"], "widths": [0.6, 0.15, 0.25],
                   "rows": [[l["label"], l.get("phase_code") or "—", eur(l["amount_ht"])] for l in inv.lines]})
    blocks.append({"type": "totals", "items": [["Total HT", eur(inv.amount_ht)],
                                               [f"TVA {float(inv.vat_rate):g} %".replace(".", ","), eur(inv.vat_amount)],
                                               ["Total TTC", eur(inv.amount_ttc)]]})
    if iss.get("iban"):
        blocks.append({"type": "p", "text": f"Règlement par virement : {iss['iban']}"})
    blocks.append({"type": "note", "text": iss.get("penalty_text") or ""})
    if iss.get("footer"):
        blocks.append({"type": "note", "text": iss["footer"]})
    data, _ = exports.render("pdf", title, blocks, {"agency": iss.get("name") or "", "subtitle": f"{p.code} – {p.name}", "demo": bool(iss.get("demo"))})
    return data


@router.post("/fee-invoices/{iid}/issue")
def issue_invoice(iid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Émission : numéro de série continue, mentions de l'émetteur et du destinataire figées, PDF conservé dans les
    documents de l'opération. Irréversible : une erreur se corrige par un avoir."""
    _decide(user)
    s = get_settings()
    if s.mode == "desktop" and (settings_store.get(db, user.agency_id, "sync") or {}).get("server_url"):
        raise HTTPException(409, "Poste synchronisé : émettez les factures sur le serveur de l'agence, qui garantit une numérotation continue.")
    inv = get_owned(db, FeeInvoice, iid, user)
    p = get_owned(db, Project, inv.project_id, user)
    if inv.status != "brouillon":
        raise HTTPException(409, "Pièce déjà émise.")
    c = db.get(FeeContract, inv.contract_id) if inv.contract_id else None
    issue = _date(payload.get("issue_date"), "Date d'émission") or date.today()
    last = db.query(FeeInvoice).filter(FeeInvoice.agency_id == user.agency_id, FeeInvoice.issue_date.isnot(None)).order_by(FeeInvoice.issue_date.desc()).first()
    if last and issue < last.issue_date:
        raise HTTPException(422, f"Date d'émission antérieure à la dernière pièce émise ({last.number}, {last.issue_date:%d/%m/%Y}) : "
                                 "la numérotation doit rester chronologique.")
    bs = fs.billing_settings(db, user.agency_id)
    issuer, customer = _issuer(db, user.agency_id), _customer(db, p, c)
    warnings = [m for m, ok in (("SIRET de l'agence non renseigné (Administration › Agence).", issuer.get("siret")),
                                ("Adresse de l'agence non renseignée.", issuer.get("address")),
                                ("Destinataire non renseigné : rattachez un client à l'opération ou au contrat.", customer.get("name"))) if not ok]
    if not customer.get("name") and not payload.get("force"):
        raise HTTPException(409, {"message": "Destinataire de la facture inconnu : rattachez le maître d'ouvrage à l'opération ou au contrat.",
                                  "warnings": warnings})
    for attempt in range(3):
        number = fs.next_number(db, user.agency_id, bs["prefix"], issue)
        inv.number = number
        try:
            db.flush()
            break
        except IntegrityError:  # émission simultanée : numéro suivant
            db.rollback()
            inv = get_owned(db, FeeInvoice, iid, user)
    else:
        raise HTTPException(409, "Numérotation concurrente : réessayez.")
    inv.issue_date = issue
    inv.due_date = fs.due_date_for(issue, c.payment_days if c else bs["payment_days"])
    inv.issuer, inv.customer = issuer, customer
    inv.status, inv.issued_by, inv.issued_at = "emise", user.id, utcnow()
    inv.version += 1
    record_change(db, inv, "update", user, {"emission": number})
    from ..services import documents as docsvc

    pdf = _invoice_pdf(inv, p, c)
    doc, _ = docsvc.add_document(db, user, f"{number}.pdf", pdf, project_id=p.id, category="facture",
                                 description=f"{'Avoir' if inv.kind == 'avoir' else 'Facture'} d'honoraires {number} émise par l'agence.",
                                 linked={"fee_invoice_id": inv.id})
    doc.folder, doc.status = INVOICE_FOLDER, "valide"
    inv.document_id = doc.id
    for l in inv.lines:
        if l.get("billing_item_id"):
            b = db.get(FeeBillingItem, l["billing_item_id"])
            if b and b.project_id == p.id and not b.invoice_id:
                b.invoice_id, b.version = inv.id, b.version + 1
    if inv.kind == "avoir" and inv.credited_invoice_id:
        orig = db.get(FeeInvoice, inv.credited_invoice_id)
        db.flush()
        if orig and fs.invoice_net_due(db, orig) <= 0:
            # soldée par l'avoir : annulée si rien n'a été encaissé, payée si l'avoir couvre le solde d'un paiement partiel
            new = "payee" if fs.invoice_paid(db, orig) > 0 else "annulee"
            before = orig.status
            orig.status, orig.version = new, orig.version + 1
            record_change(db, orig, "update", user, {"status": {"avant": before, "apres": new}, "avoir": number})
    over = []
    if c and inv.kind == "facture":
        grid = {r["phase_code"]: r["actuel"] for r in fs.contract_amounts(db, c)["grid"] if not r["party_id"]}
        billed: dict = {}
        for x in db.query(FeeInvoice).filter(FeeInvoice.contract_id == c.id, FeeInvoice.status != "brouillon", FeeInvoice.deleted.is_(False)):
            for l in x.lines or []:
                billed[l.get("phase_code")] = billed.get(l.get("phase_code"), 0) + l["amount_ht"]
        over = [f"Phase {k} : facturé {v:.2f} € HT pour {grid[k]:.2f} € HT contractuels (part agence)" for k, v in billed.items()
                if k in grid and v > grid[k] + 0.005]
    audit(db, user, "facture_emise", "fee_invoices", inv.id, f"{p.code} – {'avoir' if inv.kind == 'avoir' else 'facture'} {number} : "
          f"{float(inv.amount_ttc):.2f} € TTC", request, project_id=p.id, module="honoraires")
    db.commit()
    return _invoice_out(db, inv, {}) | {"warnings": warnings + over}


@router.post("/fee-invoices/{iid}/credit", status_code=201)
def credit_invoice(iid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Prépare un avoir (brouillon) sur une facture émise : totalité du reste dû, ou montant HT indiqué."""
    inv = get_owned(db, FeeInvoice, iid, user)
    p = get_owned(db, Project, inv.project_id, user)
    reason = (payload.get("reason") or "").strip()
    if inv.kind != "facture" or inv.status not in ("emise", "payee_partiellement"):
        raise HTTPException(409, "Un avoir porte sur une facture émise non soldée.")
    if not reason:
        raise HTTPException(422, "Motif de l'avoir obligatoire.")
    creditable = fs.invoice_creditable_ht(db, inv)
    amt = _amount(payload.get("amount_ht"), "Montant") if payload.get("amount_ht") not in (None, "") else creditable
    if amt <= 0 or amt > creditable:
        raise HTTPException(422, f"Montant de l'avoir compris entre 0 et le reste à créditer ({fs.f2(creditable):.2f} € HT, "
                                 "avoirs déjà émis ou en préparation déduits).")
    lines = [{"phase_code": None, "label": f"Avoir sur facture {inv.number} – {reason}"[:300], "amount_ht": float(-amt)}]
    av = create_obj(db, FeeInvoice, {"project_id": p.id, "contract_id": inv.contract_id, "kind": "avoir", "status": "brouillon",
                                     "credited_invoice_id": inv.id, "lines": lines, "vat_rate": float(inv.vat_rate), "notes": f"Avoir sur la facture {inv.number} : {reason}"}
                    | _totals(-amt, inv.vat_rate), user, request)
    db.commit()
    return _invoice_out(db, av, {})


@router.post("/fee-invoices/{iid}/payments", status_code=201)
def add_payment(iid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    inv = get_owned(db, FeeInvoice, iid, user)
    if inv.kind != "facture" or inv.status not in ("emise", "payee_partiellement"):
        raise HTTPException(409, "Encaissement possible sur une facture émise non soldée.")
    amt = _amount(payload.get("amount_ttc"), "Montant encaissé")
    remaining = fs.invoice_net_due(db, inv)  # avoirs émis déduits
    if amt <= 0 or amt > remaining:
        raise HTTPException(422, f"Montant encaissé compris entre 0 et le reste dû ({fs.f2(remaining):.2f} € TTC).")
    paid_on = _date(payload.get("paid_on"), "Date d'encaissement") or date.today()
    create_obj(db, FeePayment, {"invoice_id": inv.id, "project_id": inv.project_id, "paid_on": paid_on, "amount_ttc": amt,
                                "method": (payload.get("method") or None), "reference": (payload.get("reference") or None)}, user, request)
    new_status = "payee" if amt == remaining else "payee_partiellement"
    update_obj(db, inv, {"status": new_status}, user, None, request)
    db.commit()
    return _invoice_out(db, inv, {})


@router.get("/fee-invoices/{iid}/pdf")
def invoice_pdf(iid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """PDF conservé à l'émission (jamais régénéré) ; pour un brouillon, aperçu marqué « BROUILLON »."""
    inv = get_owned(db, FeeInvoice, iid, user)
    p = get_owned(db, Project, inv.project_id, user)
    if inv.document_id:
        from ..models import DocumentVersion
        from ..services import storage

        d = db.get(Document, inv.document_id)
        v = db.query(DocumentVersion).filter(DocumentVersion.document_id == d.id, DocumentVersion.number == 1).first()
        data = storage.path_for(v.storage_key).read_bytes()
        name = f"{inv.number}.pdf"
    else:
        tmp = FeeInvoice(**{k: getattr(inv, k) for k in ("kind", "lines", "amount_ht", "vat_rate", "vat_amount", "amount_ttc", "notes")})
        tmp.number, tmp.issue_date, tmp.due_date = "BROUILLON", date.today(), None
        tmp.issuer, tmp.customer = _issuer(db, user.agency_id), _customer(db, p, db.get(FeeContract, inv.contract_id) if inv.contract_id else None)
        data = _invoice_pdf(tmp, p, db.get(FeeContract, inv.contract_id) if inv.contract_id else None)
        name = "Brouillon_facture.pdf"
    # audit de mission (B33) : le numéro suit un préfixe réglable (lettres accentuées admises) ou vient d'un poste hors ligne ;
    # le nom est assaini puis encodé (RFC 5987), comme au téléchargement d'un document
    from .documents import _disposition
    from ..services import storage as _storage

    return Response(data, media_type="application/pdf", headers={"Content-Disposition": _disposition("attachment", _storage.safe_filename(name.replace("/", "-").replace("\\", "-")))})


# ======================================================================================== COÛTS
@router.get("/cost-rates")
def list_rates(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    names = {u.id: u.full_name for u in db.query(User).filter(User.agency_id == user.agency_id)}
    return [to_dict(r) | {"user": names.get(r.user_id)} for r in db.query(CostRate).filter(CostRate.agency_id == user.agency_id, CostRate.deleted.is_(False))
            .order_by(CostRate.user_id, CostRate.valid_from)]


@router.post("/cost-rates", status_code=201)
def add_rate(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Nouveau coût horaire à partir d'une date : les temps antérieurs gardent le coût en vigueur à leur date."""
    u = db.get(User, payload.get("user_id") or "")
    if not u or u.agency_id != user.agency_id:
        raise HTTPException(422, "Collaborateur introuvable.")
    amt = _amount(payload.get("hourly_cost"), "Coût horaire")
    if amt <= 0:
        raise HTTPException(422, "Coût horaire positif attendu.")
    r = create_obj(db, CostRate, {"user_id": u.id, "hourly_cost": amt, "valid_from": _date(payload.get("valid_from"), "Date d'effet") or date.today(),
                                  "notes": payload.get("notes")}, user, request)
    db.commit()
    return to_dict(r)


@router.delete("/cost-rates/{rid}")
def delete_rate(rid: str, request: Request, user: User = Depends(require("delete")), db: Session = Depends(get_db)):
    r = get_owned(db, CostRate, rid, user)
    delete_obj(db, r, user, request)
    db.commit()
    return {"ok": True}


COST_FIELDS = {"phase_code", "company_id", "kind", "label", "amount_ht", "cost_date", "status", "document_id"}


def _clean_cost(db: Session, p: Project, data: dict) -> dict:
    out = columns(ExternalCost, {k: v for k, v in data.items() if k in COST_FIELDS}, {"label": "Libellé"})
    if "label" in out and not str(out["label"] or "").strip():
        raise HTTPException(422, "Libellé obligatoire.")
    if "kind" in out and out["kind"] not in fs.COST_KINDS:
        raise HTTPException(422, "Nature de coût inconnue.")
    if "status" in out and out["status"] not in ("prevu", "engage", "facture", "paye"):
        raise HTTPException(422, "Statut inconnu.")
    if "amount_ht" in out:
        out["amount_ht"] = _amount(out["amount_ht"], "Montant")
    if "cost_date" in out:
        out["cost_date"] = _date(out["cost_date"])
    if out.get("phase_code"):
        _check_line_refs(db, p, out["phase_code"], None)
    _check_doc(db, p, out.get("document_id"))
    return out


@router.post("/external-costs", status_code=201)
def add_cost(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, payload.get("project_id") or "", user)
    if payload.get("amount_ht") in (None, "") or not text(payload.get("label"), "Libellé", 300):
        raise HTTPException(422, "Libellé et montant HT obligatoires.")
    x = create_obj(db, ExternalCost, _clean_cost(db, p, {"kind": "sous_traitance", **payload}) | {"project_id": p.id}, user, request)
    db.commit()
    return to_dict(x)


@router.put("/external-costs/{xid}")
def update_cost(xid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    x = get_owned(db, ExternalCost, xid, user)
    p = get_owned(db, Project, x.project_id, user)
    update_obj(db, x, _clean_cost(db, p, payload), user, payload.get("version"), request)
    db.commit()
    return to_dict(x)


@router.delete("/external-costs/{xid}")
def delete_cost(xid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    x = get_owned(db, ExternalCost, xid, user)
    delete_obj(db, x, user, request)
    db.commit()
    return {"ok": True}
