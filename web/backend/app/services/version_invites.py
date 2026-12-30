"""Version sans budget initial des rapports de chantier et des synthèses, pour qui est hors de l'agence : invités du
portail et destinataires externes d'un bordereau (décisions du propriétaire « Masquer pour invités » et « Bordereaux
sans budget »)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Report
from . import storage


def versions_invites(db: Session, agency_id: str, docs) -> dict:
    """Décision « Masquer pour invités » : pour chaque document qui est un rapport de chantier ou une synthèse (fiche du
    rapport, cherchée par document et non par projet, ou marque portée par le document), sa version sans budget
    initial {"key", "pages", "size"} — ou None, et le document n'est pas servi aux invités : rapport édité avant la
    règle, nouvelle version déposée depuis (contenu inconnu), fiche ou fichier pas encore reçus par synchronisation.
    `docs` : [(id, numéro de la version à servir, classification)] ; les autres documents sont absents du résultat."""
    from ..routers.reports import RAPPORTS_VERSION_INVITES

    docs = list(docs)
    if not docs:
        return {}
    vis = {}
    for did, params in (db.query(Report.document_id, Report.params)
                        .filter(Report.agency_id == agency_id, Report.kind.in_(RAPPORTS_VERSION_INVITES),
                                Report.document_id.in_([d[0] for d in docs]))):
        key = storage.guest_report_key(agency_id, params)
        if key or did not in vis:
            vis[did] = (key, params["version_invites"]) if key else None
    out = {}
    for did, current, classification in docs:
        marque = isinstance(classification, dict) and classification.get("rapport_invites") in RAPPORTS_VERSION_INVITES
        if did not in vis and not marque:
            continue
        key, v = vis.get(did) or (None, {})
        out[did] = ({"key": key, "pages": v.get("pages"), "size": v.get("size")}
                    if key and (current or 1) == 1 and storage.exists(key) else None)
    return out
