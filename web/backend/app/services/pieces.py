"""Pièces financières lues ligne par ligne (phase 4 de l'analyse des marchés) : ce qui demande la base de données.

Le moteur (calculs, rapprochement, situations, retenue, acomptes, doublons, chevauchements, chaîne du lot) est dans
ai/analysis/factures.py. Ici :
- la lecture d'une pièce (à l'import, au reclassement d'un devis, ou à la demande pour un document déjà dans le projet)
  crée une fiche finance_pieces et ses lignes ; le document original n'est jamais modifié ;
- chaque ligne est classée par lot avec le référentiel du projet (services/classement_lots.py) : une ligne incertaine
  attend une personne, comme dans la file « À valider » des devis ;
- les contrôles sont recalculés à chaque lecture de la fiche, avec le contexte du projet : marché et avenants de
  l'entreprise, situations précédentes, acomptes, autres pièces ;
- l'enregistrement crée une écriture du suivi financier par lot et par taux de TVA, rattachée au marché du lot quand il
  n'y en a qu'un ; il se défait (les écritures sont supprimées logiquement, la fiche revient à « lue »).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ai.analysis import factures as F

from ..crud import audit, create_obj, delete_obj, update_obj
from ..db import utcnow
from ..models import (Comparison, Company, Document, DocumentVersion, FinanceEntry, FinancePiece, FinancePieceLine, Lot, Quote,
                      QuoteLine, User)
from . import classement_lots as cl

PIECE_KINDS = set(F.NATURES)
LINE_FIELDS = ("position", "section", "code", "designation", "quantity", "unit", "unit_price", "total_ht", "vat_rate",
               "status", "page", "raw", "location", "provenance")


# --------------------------------------------------------------------------- lecture
def _date(s) -> date | None:
    if not s:
        return None
    if isinstance(s, date):
        return s
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def lire(db: Session, user: User, *, project_id: str, kind: str, document: Document | None, parsed, pages: list[dict],
         lot_id: str | None, company: Company | None, request=None, sha256: str | None = None,
         version_id: str | None = None) -> FinancePiece:
    """Crée la fiche d'une pièce lue et ses lignes, puis classe chaque ligne par lot."""
    mentions = F.lire_mentions(pages)
    ref = parsed.reference or (mentions.get("reference_titre") or {}).get("valeur")
    numero = (mentions.get("numero") if kind == "situation" else mentions.get("avenant_numero") if kind in F.AVENANTS else None)
    piece = create_obj(db, FinancePiece, {
        "project_id": project_id, "document_id": document.id if document else None, "kind": kind,
        "lot_id": lot_id or None, "company_id": company.id if company else None, "company_name_raw": parsed.company_name,
        "reference": (ref or None) and str(ref)[:100], "piece_date": _date(parsed.quote_date),
        "numero": int(numero["valeur"]) if numero else None,
        "declared_ht": parsed.declared_ht, "declared_tva": parsed.declared_tva, "declared_ttc": parsed.declared_ttc,
        "mentions": mentions, "clauses": parsed.clauses or None, "status": "lue", "entries": [],
        "lecture": {"methode": parsed.method, "avertissements": list(parsed.warnings or []), "pages": parsed.pages,
                    "pages_illisibles": [p["page"] for p in parsed.pages or [] if p.get("etat") == "illisible"],
                    "sha256": sha256, "version_id": version_id, "siret": parsed.siret, "lue_le": utcnow().isoformat()},
    }, user, request)
    for i, pl in enumerate(parsed.lines):
        create_obj(db, FinancePieceLine, {"piece_id": piece.id, "position": i, "section": pl.section, "code": pl.code,
                                          "designation": pl.designation, "quantity": pl.quantity, "unit": pl.unit,
                                          "unit_price": pl.unit_price, "total_ht": pl.total_ht, "vat_rate": pl.vat_rate,
                                          "status": pl.status, "page": pl.page, "raw": pl.raw, "location": pl.location,
                                          "provenance": pl.provenance}, user)
    db.flush()
    classer(db, user, piece, request=request)
    audit(db, user, "create", "finance_pieces", piece.id,
          f"{F.LIBELLES.get(kind, kind)} {piece.reference or ''} lue ligne par ligne : {len(parsed.lines)} ligne(s)".strip(),
          request, project_id=project_id, module="devis")
    return piece


def lignes_of(db: Session, piece_id: str) -> list[FinancePieceLine]:
    return (db.query(FinancePieceLine).filter(FinancePieceLine.piece_id == piece_id, FinancePieceLine.deleted.is_(False))
            .order_by(FinancePieceLine.position).all())


def contexte_lot(db: Session, piece: FinancePiece) -> str | None:
    """Lot de contexte : celui indiqué à l'import ; à défaut, celui du seul marché lu de l'entreprise dans le projet."""
    if piece.lot_id:
        return piece.lot_id
    if not piece.company_id:
        return None
    lots = {p.lot_id for p in _pieces(db, piece.agency_id, piece.project_id) if p.company_id == piece.company_id
            and p.kind in F.CONTRATS and p.lot_id and p.id != piece.id}
    return next(iter(lots)) if len(lots) == 1 else None


def classer(db: Session, user: User, piece: FinancePiece, request=None) -> dict:
    """Classe par lot les lignes qu'aucune personne n'a encore confirmées (mêmes règles que les lignes de devis)."""
    from ai.analysis import lots as engine

    nodes = cl.nodes_of(db, piece.agency_id, piece.project_id)
    refs, seuil = cl.referentiel(db, piece.agency_id, piece.project_id, nodes), cl.seuil_of(nodes)
    learned = cl.appris(db, piece.agency_id, piece.project_id)
    summary = {"classee": 0, "a_valider": 0, "confirmee": 0, "rejetee": 0, "lots": len(refs)}
    if not refs:
        return summary
    ctx = contexte_lot(db, piece)
    for ln in lignes_of(db, piece.id):
        prev = ln.lot_classification or {}
        if (prev.get("validation") or {}).get("etat") in cl.VALIDES:
            summary[prev["validation"]["etat"]] += 1
            continue
        r = engine.classer_ligne(ln.designation, refs, unit=ln.unit, section=ln.section, contexte_lot_id=ctx, appris=learned,
                                 seuil=seuil)
        prop = r["proposition"] or {}
        lot_id = prop.get("lot_id") if r["statut"] == "classee" else None
        # une ligne d'avancement global (« avancement cumulé 70 % du marché ») relève du lot du marché
        if F.ligne_globale(_line_dict(ln)) and ctx and r["statut"] != "classee":
            r = {**r, "statut": "classee", "motif_file": None, "proposition": {"lot_id": ctx, "code": _code(db, ctx)},
                 "confiance": 1.0, "explication": "Ligne d'avancement global de la pièce : elle relève du lot du marché."}
            lot_id = ctx
        r["historique"] = prev.get("historique") or []
        r["classe_le"] = utcnow().isoformat()
        update_obj(db, ln, {"lot_id": lot_id, "lot_node_id": prop.get("noeud_id") if lot_id == prop.get("lot_id") else None,
                            "lot_classification": r}, user, None, request)
        summary[r["statut"]] += 1
    return summary


def _sans_lot(ln) -> bool:
    """Ligne déclarée « sans lot » par une personne (B39) — même règle que factures.sans_lot_confirme."""
    return not ln.lot_id and (ln.lot_classification or {}).get("statut") == "rejetee"


def _code(db: Session, lot_id: str) -> str | None:
    lot = db.get(Lot, lot_id)
    return lot.code if lot else None


# --------------------------------------------------------------------------- données pour le moteur
def _pieces(db: Session, agency_id: str, project_id: str) -> list[FinancePiece]:
    return (db.query(FinancePiece).filter(FinancePiece.agency_id == agency_id, FinancePiece.project_id == project_id,
                                          FinancePiece.deleted.is_(False)).order_by(FinancePiece.created_at).all())


def _line_dict(ln, company_id=None) -> dict:
    d = {k: getattr(ln, k, None) for k in LINE_FIELDS}
    for k in ("quantity", "unit_price", "total_ht", "vat_rate"):
        d[k] = str(d[k]) if d[k] is not None else None
    d.update(id=ln.id, lot_id=getattr(ln, "lot_id", None), classification=getattr(ln, "lot_classification", None) or {},
             company_id=company_id, version=getattr(ln, "version", None))
    return d


def label(p: FinancePiece) -> str:
    base = F.LIBELLES.get(p.kind, p.kind)
    if p.kind == "situation" and p.numero:
        return f"{base} n° {p.numero}" + (f" ({p.reference})" if p.reference else "")
    if p.kind in F.AVENANTS and p.numero:
        return f"{base} n° {p.numero}" + (f" ({p.reference})" if p.reference else "")
    return f"{base} {p.reference}" if p.reference else f"{base} du {p.piece_date.strftime('%d/%m/%Y')}" if p.piece_date else base


def _ht(p: FinancePiece) -> Decimal:
    return F.money(p.declared_ht)


def _lots(db: Session, agency_id: str, project_id: str) -> dict:
    return {lot.id: {"code": lot.code, "name": lot.name} for lot in db.query(Lot).filter(
        Lot.agency_id == agency_id, Lot.project_id == project_id, Lot.deleted.is_(False)).all()}


def _contrat(db: Session, piece: FinancePiece, pieces: list[FinancePiece]) -> tuple[str, list[dict], list[FinancePiece]]:
    """Lignes contractuelles de l'entreprise : marché(s) et avenants lus ; à défaut, ses devis (base « devis »)."""
    contrats = [p for p in pieces if p.company_id and p.company_id == piece.company_id and p.id != piece.id
                and p.status != "ecartee" and p.kind in F.CONTRATS + F.AVENANTS]
    if any(p.kind in F.CONTRATS for p in contrats):
        rows = []
        for p in contrats:
            for ln in lignes_of(db, p.id):
                rows.append({**_line_dict(ln), "piece_id": p.id, "piece": label(p), "kind": p.kind})
        return "marche", rows, contrats
    if not piece.company_id:
        return "aucun", [], []
    rows = []
    for q in db.query(Quote).filter(Quote.agency_id == piece.agency_id, Quote.project_id == piece.project_id,
                                    Quote.company_id == piece.company_id, Quote.deleted.is_(False)).all():
        if q.doc_kind not in ("devis", "devis_rectificatif", "devis_signe"):
            continue
        for ln in db.query(QuoteLine).filter(QuoteLine.quote_id == q.id, QuoteLine.deleted.is_(False)).all():
            rows.append({**_line_dict(ln), "piece_id": q.id, "piece": f"devis {q.reference or q.id[:6]}", "kind": "devis"})
    return ("devis" if rows else "aucun"), rows, []


def _summary(db: Session, p: FinancePiece) -> dict:
    lec = p.lecture or {}
    doc = db.get(Document, p.document_id) if p.document_id else None
    lab = label(p) + (f" (document {doc.name})" if doc else "")
    return {"id": p.id, "kind": p.kind, "label": lab, "company_id": p.company_id, "reference": p.reference,
            "date": p.piece_date.isoformat() if p.piece_date else None, "ttc": str(p.declared_ttc) if p.declared_ttc is not None else None,
            "sha256": lec.get("sha256"), "document_id": p.document_id}


def controles(db: Session, piece: FinancePiece, *, lots: dict | None = None) -> dict:
    """Tous les contrôles de la pièce, recalculés avec le contexte actuel du projet."""
    pieces = _pieces(db, piece.agency_id, piece.project_id)
    lines = [_line_dict(ln, piece.company_id) for ln in lignes_of(db, piece.id)]
    lots = lots if lots is not None else _lots(db, piece.agency_id, piece.project_id)
    alertes = F.controler_calculs(lines, {"ht": piece.declared_ht, "tva": piece.declared_tva, "ttc": piece.declared_ttc})
    base, contrat, contrats = _contrat(db, piece, pieces)
    rappro = F.rapprocher(lines, contrat) if piece.kind in F.FACTURES + ("avoir",) + F.AVENANTS else []
    if piece.kind in F.FACTURES:
        deja: dict = {}
        for o in pieces:
            if o.id == piece.id or o.status != "enregistree" or o.company_id != piece.company_id or o.kind not in F.FACTURES:
                continue
            for r in F.rapprocher([_line_dict(x) for x in lignes_of(db, o.id)], contrat):
                c = r.get("correspondance")
                if c is not None:
                    ol = next(x for x in lignes_of(db, o.id) if x.position == r["position"])
                    deja[F.cle_contrat(c)] = deja.get(F.cle_contrat(c), Decimal("0")) + (F.D(ol.quantity) or Decimal("0"))
        if base in ("marche", "devis"):
            alertes += F.controler_contrat(lines, rappro, base=base, deja=deja)
        elif lines:
            alertes.append(F.alerte("sans_piece_contractuelle", "moyenne",
                                    "Aucun marché, avenant ni devis de cette entreprise n'est enregistré dans le projet : les prix et "
                                    "les quantités n'ont pas pu être rapprochés. À examiner.",
                                    action="Importer le marché (ou le devis retenu) de l'entreprise."))
    marche = next((p for p in contrats if p.kind in F.CONTRATS and (not piece.lot_id or p.lot_id in (None, piece.lot_id))), None)
    actualise = None
    if marche is not None:
        actualise = _ht(marche) + sum((_ht(p) for p in contrats if p.kind in F.AVENANTS), Decimal("0"))
    if piece.kind == "situation":
        sits = sorted([o for o in pieces if o.kind == "situation" and o.company_id == piece.company_id and o.id != piece.id
                       and o.status != "ecartee" and o.numero is not None], key=lambda o: o.numero)
        alertes += F.controler_situation(
            {"id": piece.id, "numero": piece.numero, "label": label(piece), "mentions": piece.mentions, "ht": piece.declared_ht},
            [{"id": o.id, "numero": o.numero, "label": label(o), "mentions": o.mentions, "ht": o.declared_ht} for o in sits], actualise)
    if marche is not None and piece.kind in F.FACTURES:
        taux = F.mention(marche.mentions, "retenue_garantie_pct")
        if taux is None and (marche.clauses or {}).get("retenue_garantie", {}).get("valeur"):
            taux = F.D(str(marche.clauses["retenue_garantie"]["valeur"]).replace("%", "").replace(",", ".").strip() or None)
        src = (marche.mentions or {}).get("retenue_garantie_pct") or {}
        alertes += F.retenue({"kind": piece.kind, "mentions": piece.mentions, "ht": piece.declared_ht}, taux,
                             {"piece": label(marche), "page": src.get("page"), "piece_id": marche.id} if taux is not None else None)
        acpt = sum((_ht(o) for o in pieces if o.kind == "acompte" and o.company_id == piece.company_id and o.id != piece.id
                    and o.status == "enregistree"), Decimal("0"))
        alertes += F.acomptes({"kind": piece.kind, "mentions": piece.mentions}, acpt)
    autres = [o for o in pieces if o.id != piece.id and o.status != "ecartee"]
    dbl = F.doublons(_summary(db, piece), [_summary(db, o) for o in autres])
    alertes += dbl
    doublon_ids = {i for a in dbl for i in a["pieces"]}
    autres_lignes = []
    for o in autres:
        if o.id in doublon_ids or o.kind not in F.FACTURES:
            continue
        for ln in lignes_of(db, o.id):
            autres_lignes.append({**_line_dict(ln, o.company_id), "piece_id": o.id, "piece": label(o)})
    alertes += F.chevauchements(lines, autres_lignes, lots)
    ventil = F.ventiler(lines, lots)
    if ventil["multi_lots"]:
        alertes.append(F.alerte("multi_lots", "info",
                                f"Pièce répartie sur {ventil['nombre_lots']} lots : "
                                + " ; ".join(f"{p['lot'] or 'lot ?'} {F.fr(p['ht'])} HT (lignes {', '.join(str(x + 1) for x in p['lignes'])})"
                                             for p in ventil["par_lot"])
                                + ". Elle sera enregistrée en une écriture par lot."))
    return {"alertes": F.trier(alertes), "ventilation": ventil, "base_contractuelle": base,
            "rapprochement": rappro, "marche_id": marche.id if marche else None,
            "actualise_ht": str(actualise) if actualise is not None else None, "doublon_de": sorted(doublon_ids)}


def piece_out(db: Session, piece: FinancePiece, *, detail: bool = True) -> dict:
    lots = _lots(db, piece.agency_id, piece.project_id)
    company = db.get(Company, piece.company_id) if piece.company_id else None
    out = {"id": piece.id, "project_id": piece.project_id, "document_id": piece.document_id, "kind": piece.kind,
           "kind_label": F.LIBELLES.get(piece.kind, piece.kind), "label": label(piece), "lot_id": piece.lot_id,
           "company_id": piece.company_id, "company": company.name if company else piece.company_name_raw,
           "reference": piece.reference, "date": piece.piece_date.isoformat() if piece.piece_date else None, "numero": piece.numero,
           "declared_ht": str(piece.declared_ht) if piece.declared_ht is not None else None,
           "declared_tva": str(piece.declared_tva) if piece.declared_tva is not None else None,
           "declared_ttc": str(piece.declared_ttc) if piece.declared_ttc is not None else None,
           "status": piece.status, "entries": piece.entries or [], "recorded_by": piece.recorded_by,
           "recorded_at": piece.recorded_at.isoformat() if piece.recorded_at else None, "version": piece.version,
           "mentions": piece.mentions or {}, "lecture": piece.lecture or {}, "notes": piece.notes}
    if piece.document_id:
        doc = db.get(Document, piece.document_id)
        out["document"] = {"id": doc.id, "name": doc.name} if doc and not doc.deleted else None
    ctrl = controles(db, piece, lots=lots)
    rappro = {r["position"]: r for r in ctrl["rapprochement"]}
    if detail:
        out["lignes"] = []
        for ln in lignes_of(db, piece.id):
            d = _line_dict(ln)
            r = rappro.get(ln.position) or {}
            c = r.get("correspondance")
            d["lot"] = F._lotname(lots, ln.lot_id)
            d["contrat"] = ({"piece": c.get("piece"), "code": c.get("code"), "designation": c.get("designation"),
                             "quantity": c.get("quantity"), "unit_price": c.get("unit_price"), "methode": r.get("methode")}
                            if c else None)
            d["globale"] = bool(r.get("globale"))
            d["alertes"] = [a["code"] for a in ctrl["alertes"] if ln.position in a["lignes"]]
            out["lignes"].append(d)
    out.update(alertes=ctrl["alertes"], ventilation=ctrl["ventilation"], base_contractuelle=ctrl["base_contractuelle"],
               marche_id=ctrl["marche_id"], actualise_ht=ctrl["actualise_ht"], doublon_de=ctrl["doublon_de"])
    out["compteurs"] = {"alertes": len(ctrl["alertes"]), "hautes": sum(a["niveau"] == "haute" for a in ctrl["alertes"]),
                        "lignes_a_valider": sum(1 for ln in lignes_of(db, piece.id)
                                                if (ln.lot_classification or {}).get("statut") == "a_valider"
                                                or (not ln.lot_id and not _sans_lot(ln)))}
    return out


# --------------------------------------------------------------------------- enregistrement au suivi financier
FIN_KIND = {"facture": "facture", "situation": "situation", "acompte": "acompte", "decompte": "decompte", "avoir": "avoir",
            "avenant": "avenant", "travaux_supp": "travaux_supp", "marche": "marche", "bon_commande": "bon_commande"}


def enregistrer(db: Session, user: User, piece: FinancePiece, *, motif_doublon: str | None = None, request=None) -> list[FinanceEntry]:
    if piece.status == "enregistree":
        raise HTTPException(409, "Cette pièce est déjà enregistrée dans le suivi financier.")
    if piece.status == "ecartee":
        raise HTTPException(409, "Cette pièce a été écartée : rétablissez-la avant de l'enregistrer.")
    lines = lignes_of(db, piece.id)
    if not lines:
        raise HTTPException(422, "Aucune ligne n'a été lue sur cette pièce : elle ne peut pas être ventilée par lot. "
                                 "Saisissez l'écriture directement dans le suivi financier.")
    # audit de mission B39 : une ligne déclarée « sans lot » par une personne (rejetée) a été examinée — elle ne bloque
    # plus l'enregistrement ; son montant forme une écriture à part, sans lot (jamais versée dans un lot)
    pending = [ln.position + 1 for ln in lines if not ln.lot_id and not _sans_lot(ln)]
    if pending:
        raise HTTPException(422, {"message": f"Rattachez d'abord chaque ligne à son lot (ligne(s) {', '.join(map(str, pending))}) : "
                                             "une pièce n'est jamais affectée en entier à un seul lot sans examen de ses lignes.",
                                  "lignes": pending})
    ctrl = controles(db, piece)
    if ctrl["doublon_de"] and not (motif_doublon or "").strip():
        raise HTTPException(422, {"message": "Cette pièce ressemble à une pièce déjà lue (doublon probable). Écartez-la, ou "
                                             "indiquez pourquoi il ne s'agit pas d'un doublon.", "doublon_de": ctrl["doublon_de"]})
    lots = _lots(db, piece.agency_id, piece.project_id)
    groups: dict[tuple, dict] = {}
    for ln in lines:
        key = (ln.lot_id, str(F.D(ln.vat_rate)) if ln.vat_rate is not None else None)
        g = groups.setdefault(key, {"ht": Decimal("0"), "lignes": []})
        g["ht"] += F.money(ln.total_ht)
        g["lignes"].append(ln.position + 1)
    multi = len({k[0] for k in groups}) > 1
    sans_lot_seul = set(groups) and all(k[0] is None for k in groups)
    kind = FIN_KIND[piece.kind]
    created = []
    when = piece.piece_date or utcnow().date()
    for (lot_id, rate), g in sorted(groups.items(), key=lambda kv: ((lots.get(kv[0][0]) or {}).get("code") or "~", kv[0][1] or "")):
        vat = F.D(rate) if rate is not None else (F.D(piece.declared_tva) / F.D(piece.declared_ht) * 100
                                                  if piece.declared_tva is not None and piece.declared_ht else Decimal("20"))
        vat = vat.quantize(Decimal("0.01"))
        ht = F.money(g["ht"])
        if kind == "avoir":
            ht = -abs(ht)
        parent = None
        if kind not in F.CONTRATS and lot_id is not None:
            cands = (db.query(FinanceEntry).filter(FinanceEntry.agency_id == piece.agency_id, FinanceEntry.project_id == piece.project_id,
                                                   FinanceEntry.deleted.is_(False), FinanceEntry.status != "annule",
                                                   FinanceEntry.kind.in_(F.CONTRATS), FinanceEntry.lot_id == lot_id,
                                                   FinanceEntry.company_id == piece.company_id).all()) if piece.company_id else []
            parent = cands[0] if len(cands) == 1 else None
        lot = lots.get(lot_id) or {}
        part = ((" – part sans lot" if multi or sans_lot_seul else "") if lot_id is None
                else f" – part du lot {lot.get('code')}" if multi else "")
        e = create_obj(db, FinanceEntry, {
            "project_id": piece.project_id, "lot_id": lot_id, "company_id": piece.company_id, "kind": kind,
            "label": (label(piece) + part)[:200], "reference": piece.reference, "entry_date": when,
            "amount_ht": ht, "vat_rate": vat, "amount_ttc": F.money(ht * (1 + vat / 100)), "status": "emis",
            "situation_number": piece.numero if kind == "situation" else None,
            "progress_percent": float(F.mention(piece.mentions, "avancement_pct")) if kind == "situation" and F.mention(piece.mentions, "avancement_pct") is not None else None,
            "parent_id": parent.id if parent else None, "document_id": piece.document_id,
            "notes": (f"Ventilation de la pièce lue : lignes {', '.join(map(str, g['lignes']))} ({F.fr(ht)} HT, TVA {F._num(vat)} %)."
                      + (" Lignes déclarées sans lot lors de la validation du classement." if lot_id is None else "")
                      + (f" Enregistrée malgré un doublon probable : {motif_doublon.strip()}" if motif_doublon else "")),
        }, user, request)
        created.append(e)
    piece.status, piece.entries = "enregistree", [e.id for e in created]
    piece.recorded_by, piece.recorded_at = user.id, utcnow()
    piece.version += 1
    db.flush()
    audit(db, user, "record", "finance_pieces", piece.id,
          f"{label(piece)} enregistrée au suivi financier : {len(created)} écriture(s) "
          + ", ".join(f"lot {(lots.get(e.lot_id) or {}).get('code', '?')} {F.fr(e.amount_ht)} HT" for e in created),
          request, project_id=piece.project_id, module="finances")
    return created


def annuler_enregistrement(db: Session, user: User, piece: FinancePiece, motif: str, request=None) -> None:
    if piece.status != "enregistree":
        raise HTTPException(409, "Cette pièce n'est pas enregistrée dans le suivi financier.")
    entries = [db.get(FinanceEntry, i) for i in piece.entries or []]
    bloquees = [e for e in entries if e is not None and not e.deleted and e.status in ("valide", "paye")]
    if bloquees:
        raise HTTPException(409, "Une écriture issue de cette pièce est déjà validée ou payée : modifiez-la dans le suivi financier.")
    for e in entries:
        if e is not None and not e.deleted:
            delete_obj(db, e, user, request)
    piece.status, piece.entries, piece.recorded_by, piece.recorded_at = "lue", [], None, None
    piece.version += 1
    audit(db, user, "unrecord", "finance_pieces", piece.id, f"{label(piece)} : enregistrement annulé – motif : {motif}",
          request, project_id=piece.project_id, module="finances")


# --------------------------------------------------------------------------- chaîne du lot
def offre_retenue(db: Session, agency_id: str, project_id: str, lot_id: str) -> tuple[Quote | None, str | None]:
    """Offre retenue du lot : décision validée de la phase 3 (Retenir, Retenir sous réserve), à défaut devis « retenu »."""
    for c in (db.query(Comparison).filter(Comparison.agency_id == agency_id, Comparison.project_id == project_id,
                                          Comparison.lot_id == lot_id, Comparison.deleted.is_(False))
              .order_by(Comparison.updated_at.desc()).all()):
        d = (c.result or {}).get("decision") or {}
        if d.get("etat") == "validee" and d.get("quote_id"):
            q = db.get(Quote, d["quote_id"])
            if q and not q.deleted:
                return q, f"décision validée du comparatif « {c.title} »"
    q = (db.query(Quote).filter(Quote.agency_id == agency_id, Quote.project_id == project_id, Quote.lot_id == lot_id,
                                Quote.status == "retenu", Quote.deleted.is_(False)).first())
    return (q, "devis marqué « retenu »") if q else (None, None)


def chaine_lot(db: Session, agency_id: str, project_id: str, lot_id: str) -> dict:
    lots = _lots(db, agency_id, project_id)
    pieces = [p for p in _pieces(db, agency_id, project_id) if p.status != "ecartee"]
    offre, offre_src = offre_retenue(db, agency_id, project_id, lot_id)

    def part(p: FinancePiece) -> dict | None:
        lines = [_line_dict(ln) for ln in lignes_of(db, p.id) if ln.lot_id == lot_id]
        in_lot = bool(lines) or (p.lot_id == lot_id and not lignes_of(db, p.id))
        if not in_lot:
            return None
        ht = sum((F.money(ln["total_ht"]) for ln in lines), Decimal("0")) if lines else _ht(p)
        if lines and len(lines) == len(lignes_of(db, p.id)):
            ht = _ht(p) or ht
        return {"id": p.id, "label": label(p), "kind": p.kind, "ht": str(ht), "lignes": lines, "mentions": p.mentions,
                "numero": p.numero, "company_id": p.company_id, "status": p.status}

    parts = [x for x in (part(p) for p in pieces) if x]
    companies = {x["company_id"] for x in parts if x["company_id"]} | ({offre.company_id} if offre and offre.company_id else set())
    out = []
    for cid in sorted(companies, key=lambda c: (c != (offre.company_id if offre else None), c)):
        mine = [x for x in parts if x["company_id"] == cid]
        marche = next((x for x in mine if x["kind"] in F.CONTRATS), None)
        src_q, src_txt = (offre, offre_src) if offre and offre.company_id == cid else (None, None)
        if src_q is None and marche is not None:
            # à défaut de décision, l'offre que le marché cite comme offre de référence (« Offre de référence : devis … »)
            ref = (marche.get("mentions") or {}).get("offre_reference") or {}
            if ref.get("valeur"):
                src_q = next((q for q in db.query(Quote).filter(Quote.agency_id == agency_id, Quote.project_id == project_id,
                                                                Quote.company_id == cid, Quote.deleted.is_(False)).all()
                              if F._ref(q.reference) == F._ref(ref["valeur"])), None)
                src_txt = f"offre de référence citée par le marché, page {ref.get('page')}" if src_q else None
        o = None
        if src_q is not None:
            o = {"id": src_q.id, "label": f"Devis {src_q.reference or src_q.id[:6]} ({src_txt})",
                 "ht": str(F.money(src_q.declared_ht or (src_q.computed or {}).get("total_ht"))),
                 "lignes": [_line_dict(ln) for ln in db.query(QuoteLine).filter(QuoteLine.quote_id == src_q.id, QuoteLine.deleted.is_(False)).order_by(QuoteLine.position).all()]}
        ch = F.chaine(offre=o, marche=marche, avenants=[x for x in mine if x["kind"] in F.AVENANTS],
                      facturees=[x for x in mine if x["kind"] in F.FACTURES], avoirs=[x for x in mine if x["kind"] == "avoir"])
        c = db.get(Company, cid)
        out.append({"company_id": cid, "company": c.name if c else None, **ch})
    lot = lots.get(lot_id) or {}
    return {"lot_id": lot_id, "lot": F._lotname(lots, lot_id), "code": lot.get("code"),
            "offre_retenue": {"id": offre.id, "source": offre_src} if offre else None, "entreprises": out}
