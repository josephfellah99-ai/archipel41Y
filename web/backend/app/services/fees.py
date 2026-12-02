"""Honoraires de l'agence : montants contractuels (initial, avenants, actuel), facturation, encaissements, coûts.

Règles :
- le montant initial d'un contrat est figé à la signature ; le montant actuel est CALCULÉ (initial + avenants signés) ;
- une facture émise est immuable (numéro de série continue, mentions figées, PDF conservé) ; on l'annule par un avoir ;
- les montants sont arrondis au centime par le moteur de calcul (jamais par l'IA).
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from ..models import (CostRate, ExternalCost, FeeAmendment, FeeBillingItem, FeeContract, FeeContractLine, FeeInvoice, FeePayment,
                      Project, ProjectParty)
from . import settings_store

MODES = {"forfait": "Forfait", "pourcentage": "Pourcentage du montant des travaux", "regie": "Régie (temps passé)", "mixte": "Mixte"}
AMENDMENT_KINDS = {"avenant": "Avenant", "prestation_supplementaire": "Prestation supplémentaire", "revision": "Révision contractuelle"}
COST_KINDS = {"sous_traitance": "Sous-traitance", "frais": "Frais", "deplacement": "Déplacements", "reprographie": "Reprographie", "autre": "Autre"}
INVOICE_STATUSES = {"brouillon": "Brouillon", "emise": "Émise", "payee_partiellement": "Payée partiellement", "payee": "Payée", "annulee": "Annulée par avoir"}


def money(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def f2(v) -> float:
    return float(money(v))


def billing_settings(db: Session, agency_id: str) -> dict:
    cfg = settings_store.get(db, agency_id, "facturation") or {}
    return {"prefix": (cfg.get("prefix") or "FA").strip()[:10] or "FA", "payment_days": int(cfg.get("payment_days") or 30),
            "iban": cfg.get("iban") or "", "vat_number": cfg.get("vat_number") or "", "legal_form": cfg.get("legal_form") or "",
            "penalty_text": cfg.get("penalty_text") or ("En cas de retard de paiement, pénalités au taux de trois fois le taux d'intérêt légal "
                                                         "et indemnité forfaitaire pour frais de recouvrement de 40 € (art. L441-10 du Code de commerce)."),
            "footer": cfg.get("footer") or ""}


def next_number(db: Session, agency_id: str, prefix: str, on: date) -> str:
    """Série continue par année : PREFIX-AAAA-NNNN (factures et avoirs dans la même série)."""
    year = on.year
    pat = re.compile(rf"^{re.escape(prefix)}-{year}-(\d+)$")
    nums = [int(m.group(1)) for (n,) in db.query(FeeInvoice.number).filter(FeeInvoice.agency_id == agency_id, FeeInvoice.number.isnot(None))
            if n and (m := pat.match(n))]
    return f"{prefix}-{year}-{(max(nums) if nums else 0) + 1:04d}"


def contract_amounts(db: Session, c: FeeContract) -> dict:
    """Montants par (phase, intervenant) : initial, avenants signés, actuel. Ne modifie rien."""
    lines = db.query(FeeContractLine).filter(FeeContractLine.contract_id == c.id, FeeContractLine.deleted.is_(False)).order_by(FeeContractLine.sort_order).all()
    amends = db.query(FeeAmendment).filter(FeeAmendment.contract_id == c.id, FeeAmendment.deleted.is_(False)).order_by(FeeAmendment.number).all()
    grid: dict = defaultdict(lambda: {"initial": Decimal(0), "avenants": Decimal(0)})
    for l in lines:
        grid[(l.phase_code or "", l.party_id or "")]["initial"] += money(l.amount_ht)
    for a in amends:
        if a.status != "signe":
            continue
        for l in a.lines or []:
            grid[(l.get("phase_code") or "", l.get("party_id") or "")]["avenants"] += money(l.get("amount_ht"))
    rows = [{"phase_code": k[0] or None, "party_id": k[1] or None, "initial": f2(v["initial"]), "avenants": f2(v["avenants"]),
             "actuel": f2(v["initial"] + v["avenants"])} for k, v in grid.items()]
    initial = sum(money(l.amount_ht) for l in lines)
    avenants = sum(money(a.amount_ht) for a in amends if a.status == "signe")
    return {"lines": lines, "amendments": amends, "grid": rows, "initial": f2(initial), "avenants": f2(avenants),
            "actuel": f2(initial + avenants),
            "agence_actuel": f2(sum(Decimal(str(r["actuel"])) for r in rows if not r["party_id"])),
            "pending_amendments": [a.id for a in amends if a.status == "brouillon"]}


def invoice_paid(db: Session, inv: FeeInvoice) -> Decimal:
    return sum((money(p.amount_ttc) for p in db.query(FeePayment).filter(FeePayment.invoice_id == inv.id, FeePayment.deleted.is_(False))), Decimal(0))


def _credit_notes(db: Session, inv: FeeInvoice, *, with_drafts: bool = False) -> list[FeeInvoice]:
    q = db.query(FeeInvoice).filter(FeeInvoice.credited_invoice_id == inv.id, FeeInvoice.kind == "avoir", FeeInvoice.deleted.is_(False))
    return [a for a in q if a.status == "emise" or (with_drafts and a.status == "brouillon")]


def invoice_credited_ttc(db: Session, inv: FeeInvoice) -> Decimal:
    """Total TTC (négatif) des avoirs ÉMIS sur cette facture."""
    return sum((money(a.amount_ttc) for a in _credit_notes(db, inv)), Decimal(0))


def invoice_creditable_ht(db: Session, inv: FeeInvoice) -> Decimal:
    """Reste à créditer HT : montant HT de la facture moins les avoirs déjà émis ou en préparation (brouillons)."""
    return money(inv.amount_ht) + sum((money(a.amount_ht) for a in _credit_notes(db, inv, with_drafts=True)), Decimal(0))


def invoice_net_due(db: Session, inv: FeeInvoice) -> Decimal:
    """Reste dû TTC d'une facture = TTC facturé + avoirs émis (négatifs) − encaissements. Un avoir partiel réduit la créance."""
    return money(inv.amount_ttc) + invoice_credited_ttc(db, inv) - invoice_paid(db, inv)


def project_fee_summary(db: Session, project: Project) -> dict:
    """Synthèse d'honoraires d'une opération : contractuel, facturé, encaissé, reste à facturer, créances, retards."""
    contracts = db.query(FeeContract).filter(FeeContract.project_id == project.id, FeeContract.deleted.is_(False)).all()
    invs = db.query(FeeInvoice).filter(FeeInvoice.project_id == project.id, FeeInvoice.deleted.is_(False), FeeInvoice.status != "brouillon").all()
    today = date.today()
    signed = [c for c in contracts if c.status in ("signe", "solde")]
    amounts = [contract_amounts(db, c) for c in signed]
    initial = sum(Decimal(str(a["initial"])) for a in amounts)
    avenants = sum(Decimal(str(a["avenants"])) for a in amounts)
    actuel = initial + avenants
    agence = sum(Decimal(str(a["agence_actuel"])) for a in amounts)
    billed_ht = sum((money(i.amount_ht) for i in invs), Decimal(0))  # avoirs négatifs inclus
    billed_ttc = sum((money(i.amount_ttc) for i in invs), Decimal(0))
    paid = sum((invoice_paid(db, i) for i in invs), Decimal(0))
    overdue = [i for i in invs if i.kind == "facture" and i.status in ("emise", "payee_partiellement") and i.due_date and i.due_date < today
               and invoice_net_due(db, i) > 0]
    items = db.query(FeeBillingItem).filter(FeeBillingItem.project_id == project.id, FeeBillingItem.deleted.is_(False)).all()
    late_billing = [b for b in items if not b.invoice_id and b.planned_date and b.planned_date < today]
    return {"contracts": len(contracts), "signed": len(signed), "initial_ht": f2(initial), "avenants_ht": f2(avenants), "actuel_ht": f2(actuel),
            "agence_ht": f2(agence), "facture_ht": f2(billed_ht), "facture_ttc": f2(billed_ttc), "encaisse_ttc": f2(paid),
            "reste_a_facturer_ht": f2(actuel - billed_ht), "creances_ttc": f2(billed_ttc - paid),
            "factures_en_retard": [{"id": i.id, "number": i.number, "due_date": i.due_date.isoformat(), "reste_ttc": f2(invoice_net_due(db, i))}
                                   for i in overdue],
            "facturation_en_retard": [{"id": b.id, "label": b.label, "planned_date": b.planned_date.isoformat(), "amount_ht": f2(b.amount_ht)}
                                      for b in late_billing]}


def rate_on(rates: list[CostRate], day: date) -> Decimal | None:
    """Coût horaire en vigueur à une date (le plus récent dont la date d'effet est antérieure ou égale)."""
    best = None
    for r in rates:
        if r.valid_from <= day and (best is None or r.valid_from > best.valid_from):
            best = r
    return money(best.hourly_cost) if best else None


def external_costs_total(db: Session, project_id: str) -> float:
    return f2(sum((money(x.amount_ht) for x in db.query(ExternalCost).filter(ExternalCost.project_id == project_id, ExternalCost.deleted.is_(False))), Decimal(0)))


def party_names(db: Session, project_id: str) -> dict:
    return {p.id: p.name for p in db.query(ProjectParty).filter(ProjectParty.project_id == project_id, ProjectParty.deleted.is_(False))}


def due_date_for(issue: date, days: int) -> date:
    return issue + timedelta(days=max(0, min(days, 120)))
