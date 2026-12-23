"""Contrôle du circuit financier d'une opération : marchés, avenants, situations, factures, avoirs, paiements.

Principes :
- chaque pièce garde son identité, sa nature et son montant : rien n'est recalculé « par-dessus » une autre pièce
  (une facture ne modifie pas le devis, un avenant n'écrase pas le montant initial du marché) ;
- les montants sont présentés côte à côte : initial, actualisé (avenants), demandé (factures, situations), avoirs,
  réglé, reste à payer, disponible ;
- les alertes SIGNALENT une anomalie probable sans bloquer l'enregistrement : la décision reste humaine.
"""
from __future__ import annotations

import re
from collections import defaultdict

from ..models import Company, FinanceEntry, Lot, Quote

CONTRACT = ("marche", "bon_commande")
AMENDMENT = ("avenant", "travaux_supp")
BILLED = ("facture", "situation", "acompte", "decompte")
LABELS = {"marche": "Marché", "bon_commande": "Bon de commande", "avenant": "Avenant", "travaux_supp": "Travaux supplémentaires",
          "facture": "Facture", "situation": "Situation de travaux", "acompte": "Acompte", "decompte": "Décompte",
          "avoir": "Avoir", "paiement": "Paiement", "retenue": "Retenue / régularisation", "depense": "Dépense",
          "honoraires": "Honoraires"}


def f(v) -> float:
    return float(v or 0)


def eur(v) -> str:
    """Montant à la française : 1 234,56 €."""
    return f"{float(v):,.2f}".replace(",", "\u202f").replace(".", ",") + " €"


def _ref(s: str | None) -> str:
    return re.sub(r"[^0-9a-z]", "", (s or "").lower())


def _alert(code: str, level: str, message: str, ids: list[str], action: str, suggestion: dict | None = None) -> dict:
    return {"code": code, "level": level, "message": message, "entry_ids": ids, "action": action, "suggestion": suggestion}


def control(entries: list[FinanceEntry], lots: dict[str, Lot], companies: dict[str, Company], quotes: dict[str, Quote]) -> dict:
    live = [e for e in entries if not e.deleted and e.status != "annule"]
    by_id = {e.id: e for e in live}
    contracts = [e for e in live if e.kind in CONTRACT]
    children: dict[str, list[FinanceEntry]] = defaultdict(list)
    for e in live:
        if e.parent_id:
            children[e.parent_id].append(e)
    name = lambda cid: companies[cid].name if cid in companies else None  # noqa: E731
    lotname = lambda lid: f"Lot {lots[lid].code} {lots[lid].name}" if lid in lots else None  # noqa: E731
    alerts: list[dict] = []
    out_contracts = []
    for c in sorted(contracts, key=lambda x: (lots[x.lot_id].code if x.lot_id in lots else "~", x.entry_date)):
        ch = children.get(c.id, [])
        initial = f(c.amount_ht)
        amend = sum(f(e.amount_ht) for e in ch if e.kind in AMENDMENT)
        updated = initial + amend
        billed = sum(f(e.amount_ht) for e in ch if e.kind in BILLED)
        credits = sum(abs(f(e.amount_ht)) for e in ch if e.kind == "avoir")
        net = billed - credits
        paid = sum(f(e.amount_ttc) for e in ch if e.kind == "paiement")
        billed_ttc = sum(f(e.amount_ttc) for e in ch if e.kind in BILLED) - sum(abs(f(e.amount_ttc)) for e in ch if e.kind == "avoir")
        row = {"id": c.id, "kind": c.kind, "label": c.label, "reference": c.reference, "lot_id": c.lot_id, "lot": lotname(c.lot_id),
               "company_id": c.company_id, "company": name(c.company_id), "initial_ht": round(initial, 2),
               "avenants_ht": round(amend, 2), "actualise_ht": round(updated, 2), "demande_ht": round(billed, 2),
               "avoirs_ht": round(credits, 2), "net_demande_ht": round(net, 2), "net_demande_ttc": round(billed_ttc, 2),
               "regle_ttc": round(paid, 2), "reste_a_payer_ttc": round(billed_ttc - paid, 2),
               "disponible_ht": round(updated - net, 2), "avancement_pct": round(net / updated * 100, 1) if updated else None,
               "pieces": [{"id": e.id, "kind": e.kind, "label": e.label, "reference": e.reference, "date": e.entry_date.isoformat(),
                           "amount_ht": f(e.amount_ht), "amount_ttc": f(e.amount_ttc), "status": e.status}
                          for e in sorted(ch, key=lambda x: x.entry_date)]}
        out_contracts.append(row)
        if net > updated + 0.01:
            alerts.append(_alert("depassement", "haute", f"{LABELS[c.kind]} « {c.label} » : montant demandé net {eur(net)} HT supérieur "
                                 f"au montant contractuel actualisé {eur(updated)} HT (dépassement {eur(net - updated)}).",
                                 [c.id] + [e.id for e in ch if e.kind in BILLED], "Vérifier l'existence d'un avenant ou contester la facture."))
        if paid > billed_ttc + 0.01:
            alerts.append(_alert("paiement_excedentaire", "haute", f"« {c.label} » : réglé {eur(paid)} TTC pour {eur(billed_ttc)} TTC "
                                 "demandés nets d'avoirs.", [c.id], "Vérifier les paiements enregistrés."))
        sits = sorted([e for e in ch if e.kind == "situation" and e.situation_number], key=lambda x: x.situation_number)
        nums = [s.situation_number for s in sits]
        if len(nums) != len(set(nums)):
            alerts.append(_alert("situation_doublon", "haute", f"« {c.label} » : plusieurs situations portent le même numéro.",
                                 [s.id for s in sits], "Vérifier la numérotation des situations."))
        prev = None
        for s in sits:
            if prev is not None and s.progress_percent is not None and prev.progress_percent is not None and s.progress_percent < prev.progress_percent:
                alerts.append(_alert("situation_incoherente", "moyenne", f"« {c.label} » : la situation n°{s.situation_number} "
                                     f"({s.progress_percent:g} %) indique un avancement cumulé inférieur à la n°{prev.situation_number} "
                                     f"({prev.progress_percent:g} %).", [prev.id, s.id], "Vérifier l'avancement cumulé déclaré."))
            prev = s
        if c.quote_id and c.quote_id in quotes:
            q = quotes[c.quote_id]
            ref_ht = f(q.declared_ht) or f((q.computed or {}).get("total_ht"))
            if ref_ht and abs(ref_ht - initial) > 0.01:
                alerts.append(_alert("ecart_devis_marche", "info", f"« {c.label} » : montant initial {eur(initial)} HT différent du devis "
                                     f"retenu {eur(ref_ht)} HT (négociation, option ou erreur de saisie ?).", [c.id],
                                     "Justifier l'écart dans les notes du marché."))
    # pièces non rattachées et incohérences de rattachement
    for e in live:
        parent = by_id.get(e.parent_id) if e.parent_id else None
        if e.parent_id and not parent:
            alerts.append(_alert("rattachement_invalide", "moyenne", f"{LABELS.get(e.kind, e.kind)} « {e.label} » : rattachée à une pièce "
                                 "supprimée ou annulée.", [e.id], "Rattacher la pièce à un marché en vigueur."))
        if parent:
            if e.lot_id and parent.lot_id and e.lot_id != parent.lot_id:
                alerts.append(_alert("lot_different", "haute", f"{LABELS.get(e.kind, e.kind)} « {e.label} » : {lotname(e.lot_id)} alors que "
                                     f"le marché rattaché relève du {lotname(parent.lot_id)}.", [e.id, parent.id], "Corriger le lot ou le rattachement."))
            if e.company_id and parent.company_id and e.company_id != parent.company_id:
                alerts.append(_alert("entreprise_differente", "haute", f"{LABELS.get(e.kind, e.kind)} « {e.label} » émise par "
                                     f"{name(e.company_id)} mais rattachée au marché de {name(parent.company_id)}.", [e.id, parent.id],
                                     "Vérifier l'émetteur (sous-traitance ?) ou le rattachement."))
        if e.kind in BILLED + AMENDMENT + ("paiement",) and not e.parent_id:
            cands = [c for c in contracts if (not e.lot_id or c.lot_id == e.lot_id) and (not e.company_id or c.company_id == e.company_id)]
            sugg = {"parent_id": cands[0].id, "label": cands[0].label} if len(cands) == 1 else None
            alerts.append(_alert("sans_marche", "moyenne" if e.kind != "avenant" else "haute",
                                 f"{LABELS.get(e.kind, e.kind)} « {e.label} » : aucun marché ou bon de commande rattaché.", [e.id],
                                 "Rattacher la pièce au marché correspondant." + (f" Proposition : « {sugg['label']} »." if sugg else ""), sugg))
        if e.kind == "avoir" and not e.parent_id:
            alerts.append(_alert("avoir_non_rapproche", "moyenne", f"Avoir « {e.label} » non rapproché d'un marché ni d'une facture.", [e.id],
                                 "Rattacher l'avoir au marché et citer la facture corrigée dans sa référence ou ses notes."))
        if e.amount_ttc is not None and e.vat_rate is not None:
            expected = round(f(e.amount_ht) * (1 + f(e.vat_rate) / 100), 2)
            if abs(expected - f(e.amount_ttc)) > 0.05 and e.kind != "paiement":
                alerts.append(_alert("ttc_incoherent", "moyenne", f"« {e.label} » : TTC indiqué {eur(f(e.amount_ttc))} ≠ HT × (1 + TVA) = "
                                     f"{eur(expected)}. La valeur de la pièce est conservée.", [e.id],
                                     "Vérifier le taux de TVA ou les montants de la pièce."))
    # doublons de factures : même émetteur et même référence, ou même montant, même date et même émetteur
    seen: dict[tuple, FinanceEntry] = {}
    for e in sorted([x for x in live if x.kind in BILLED + ("avoir",)], key=lambda x: x.created_at):
        keys = []
        if _ref(e.reference):
            keys.append(("ref", e.kind, e.company_id, _ref(e.reference)))
        keys.append(("montant", e.kind, e.company_id, round(f(e.amount_ttc), 2), e.entry_date))
        for k in keys:
            if k in seen:
                first = seen[k]
                # Analyse des marchés, phase 4 : une facture multi-lots est enregistrée en une écriture par lot (même
                # référence, même document) ; ces parts d'une même pièce ne sont pas des doublons entre elles.
                if e.document_id and first.document_id == e.document_id and first.lot_id != e.lot_id:
                    continue
                alerts.append(_alert("doublon", "haute", f"{LABELS.get(e.kind, e.kind)} « {e.label} » : doublon probable de « {first.label} » "
                                     f"({'même référence' if k[0] == 'ref' else 'même montant, même date'}, même émetteur).",
                                     [first.id, e.id], "Vérifier qu'il ne s'agit pas de la même pièce enregistrée deux fois."))
                break
            seen[k] = e
    order = {"haute": 0, "moyenne": 1, "info": 2}
    alerts.sort(key=lambda a: order.get(a["level"], 3))
    unattached = [{"id": e.id, "kind": e.kind, "label": e.label, "amount_ht": f(e.amount_ht), "date": e.entry_date.isoformat()}
                  for e in live if e.kind not in CONTRACT and not e.parent_id and e.kind not in ("depense", "honoraires")]
    return {"contracts": out_contracts, "unattached": unattached, "alerts": alerts}
