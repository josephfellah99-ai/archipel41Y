"""Contrôle d'intégrité des données (lecture seule).

Les références entre tables sont des identifiants (UUID) sans clé étrangère en base, choix imposé par la synchronisation
hors ligne entre postes et serveur. Ce contrôle vérifie donc par programme, pour chaque référence connue :
- qu'elle désigne un objet existant (sinon : référence orpheline) ;
- que cet objet appartient à la même agence (sinon : référence vers une autre agence — anomalie grave) ;
- qu'un objet non supprimé ne s'appuie pas sur un objet supprimé (signalé, sans gravité : corbeille).
Il ne corrige rien : il signale, l'administrateur décide.
"""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import Float, Numeric, String, cast, select
from sqlalchemy.orm import Session

from .. import models as M

# colonne → modèle référencé (les colonnes polymorphes — entity_id, source_id, target_id… — sont exclues)
REFS: dict[str, type] = {
    "project_id": M.Project, "client_id": M.Client, "company_id": M.Company, "lot_id": M.Lot, "document_id": M.Document,
    "responsible_id": M.User, "validator_id": M.User, "creator_id": M.User, "author_id": M.User, "owner_id": M.User,
    "organizer_id": M.User, "user_id": M.User, "contract_id": M.FeeContract, "invoice_id": M.FeeInvoice, "party_id": M.ProjectParty,
    "opportunity_id": M.Opportunity, "quote_id": M.Quote, "transmittal_id": M.Transmittal, "observation_id": M.Observation,
    "action_id": M.Action, "task_id": M.Task, "event_id": M.Event, "credited_invoice_id": M.FeeInvoice, "parent_id": None,
    "replaced_by_id": M.Document, "dpgf_item_id": M.DpgfItem,
}
SKIP = {("notifications", "user_id")}  # destinataire : contrôlé à l'envoi


def check(db: Session, agency_id: str | None = None, limit: int = 200) -> dict:
    findings: dict = defaultdict(list)
    counts: dict = defaultdict(int)
    cache: dict = {}

    def lookup(model, oid):
        k = (model, oid)
        if k not in cache:
            o = db.get(model, oid)
            cache[k] = (o.agency_id, bool(getattr(o, "deleted", False))) if o is not None else None
        return cache[k]

    for name, model in M.SYNC_MODELS.items():
        cols = model.__table__.columns
        refs = [(c.name, REFS[c.name] or model) for c in cols if c.name in REFS and (name, c.name) not in SKIP]
        numeric = [c.name for c in cols if isinstance(c.type, (Numeric, Float))]
        if numeric:
            _non_finite(db, model, name, numeric, agency_id, findings)
        if not refs:
            continue
        q = db.query(model)
        if agency_id:
            q = q.filter(model.agency_id == agency_id)
        for o in q.yield_per(500):
            counts[name] += 1
            for col, target in refs:
                v = getattr(o, col)
                if not v or not isinstance(v, str):
                    continue
                t = lookup(target, v)
                where = {"table": name, "id": o.id, "colonne": col, "reference": v}
                if t is None:
                    findings["orphelines"].append(where)
                elif t[0] != o.agency_id:
                    findings["autre_agence"].append(where)
                elif t[1] and not getattr(o, "deleted", False):
                    findings["vers_supprime"].append(where)
    return {"tables_controlees": len(counts), "lignes_controlees": sum(counts.values()),
            "orphelines": len(findings["orphelines"]), "autre_agence": len(findings["autre_agence"]), "vers_supprime": len(findings["vers_supprime"]),
            "non_finies": len(findings["non_finies"]),
            "details": {k: v[:limit] for k, v in findings.items()},
            "regle": "Aucune référence vers une autre agence n'est acceptable ; une référence orpheline ou vers un élément supprimé est à examiner. "
                     "Une valeur numérique non finie (NaN, Infinity), enregistrée avant le contrôle des saisies, est affichée comme absente : "
                     "à ressaisir."}


def _non_finite(db: Session, model, name: str, numeric: list[str], agency_id: str | None, findings) -> None:
    """Valeurs numériques non finies (NaN, ±Infinity) : signalées, jamais modifiées (audit de mission B01).
    Lecture des seules colonnes numériques, en SQL brut, sans conversion par le pilote."""
    t = model.__table__
    q = select(t.c.id, *[cast(t.c[c], String).label(c) for c in numeric])
    if agency_id and "agency_id" in t.c:
        q = q.where(t.c.agency_id == agency_id)
    for row in db.execute(q):
        for c in numeric:
            v = getattr(row, c)
            if v is not None and str(v).strip().lower().lstrip("+-") in ("inf", "infinity", "nan"):
                findings["non_finies"].append({"table": name, "id": row.id, "colonne": c, "valeur": str(v)})
