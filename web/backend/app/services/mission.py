"""Socle ERP de l'opération : catalogue des phases de mission, phases d'une opération, intervenants, profils.

Principes :
- l'opération reste la table `projects` ; phases et intervenants s'y rattachent (aucune base parallèle) ;
- le catalogue des phases suit l'arborescence ARCHIPEL 41 (2-Conception/03_Livrables, 4-Economie, 5-Réalisation)
  et reste modifiable par l'agence ; chaque opération peut activer, renommer, réordonner ou ajouter ses phases ;
- identifiants des phases déterministes (projet + code) : la reprise de l'existant, faite sur le poste et sur le
  serveur, produit les mêmes lignes et ne crée jamais de doublon à la synchronisation ;
- la liste historique `projects.phases` est tenue à jour en parallèle (compatibilité), sans jamais être la source.
"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.orm import Session

from ..models import MissionPhase, Project, User
from . import settings_store

NS = uuid.UUID("6f1d2c4e-41a4-4b8e-9a41-a41a41a41a41")

DEFAULT_CATALOG = [
    {"code": "DIAG", "label": "Diagnostic", "folder": "2-Conception/03_Livrables/01_DIAG", "default": True},
    {"code": "ESQ", "label": "Esquisse", "folder": "2-Conception/03_Livrables/02_ESQ", "default": True},
    {"code": "APS", "label": "Avant-projet sommaire", "folder": "2-Conception/03_Livrables/03_APS", "default": True},
    {"code": "APD", "label": "Avant-projet définitif", "folder": "2-Conception/03_Livrables/04_APD", "default": True},
    # réponse de l'agence (02/12/2026) : le PRO s'appelle PCG (Plans de Conception Générale) ; le permis relève de 3-Autorisation
    {"code": "PC", "label": "Dossier de permis de construire", "folder": "3-Autorisation", "default": True},
    {"code": "PRO", "label": "Projet (PCG – Plans de Conception Générale)", "folder": "2-Conception/03_Livrables/05_PCG", "default": True},
    {"code": "DCE", "label": "Dossier de consultation des entreprises", "folder": "2-Conception/03_Livrables/07_DCE", "default": True},
    {"code": "ACT", "label": "Assistance aux contrats de travaux", "folder": "4-Economie - Appel Offres/06_Analyse", "default": True},
    {"code": "EXE", "label": "Études d'exécution", "folder": "5-Réalisation/06_EXE entreprises", "default": False},
    {"code": "VISA", "label": "Visa des études d'exécution", "folder": "5-Réalisation/08_Visa", "default": True},
    {"code": "DET", "label": "Direction de l'exécution des travaux", "folder": "5-Réalisation/09_CR", "default": True},
    {"code": "OPC", "label": "Ordonnancement, pilotage et coordination", "folder": "5-Réalisation/02_Planning", "default": False},
    {"code": "AOR", "label": "Assistance aux opérations de réception", "folder": "5-Réalisation/12_OPR-Réception", "default": True},
    {"code": "DOE", "label": "Dossier des ouvrages exécutés", "folder": "2-Conception/03_Livrables/08_DOE", "default": False},
]
LEGACY_CODES = {"EXE/VISA": "VISA"}  # liste historique : « EXE/VISA » devient VISA (libellé d'origine conservé)

PARTY_ROLES = {
    "moa": "Maître d'ouvrage", "amo": "Assistant à maîtrise d'ouvrage", "mandataire": "Mandataire",
    "cotraitant": "Cotraitant", "sous_traitant": "Sous-traitant de la MOE", "bet_structure": "BET structure",
    "bet_fluides": "BET fluides", "bet_thermique": "BET thermique / environnement", "bet_vrd": "BET VRD",
    "economiste": "Économiste", "acousticien": "Acousticien", "paysagiste": "Paysagiste",
    "controle": "Bureau de contrôle", "sps": "Coordonnateur SPS", "opc": "OPC", "geometre": "Géomètre",
    "entreprise": "Entreprise de travaux", "concessionnaire": "Concessionnaire / administration", "autre": "Autre partenaire",
}
COMPANY_CATEGORIES = {
    "entreprise": "Entreprise de travaux", "architecte": "Architecte / maître d'œuvre", "bet": "Bureau d'études",
    "economiste": "Économiste", "controle": "Bureau de contrôle", "sps": "Coordonnateur SPS", "opc": "OPC",
    "geometre": "Géomètre", "fournisseur": "Fournisseur", "autre": "Autre",
}
POSITIONS = {
    "direction": "Direction", "associe": "Associé(e)", "chef_projet": "Chef(fe) de projet", "architecte": "Architecte",
    "assistant": "Assistant(e)", "raf": "Responsable administratif et financier", "externe": "Collaborateur externe",
    "autre": "Autre",
}
PHASE_STATUSES = {"a_venir": "À venir", "en_cours": "En cours", "terminee": "Terminée", "validee": "Validée"}


def phase_id(project_id: str, code: str) -> str:
    return str(uuid.uuid5(NS, f"{project_id}:{code.upper()}"))


def catalog(db: Session, agency_id: str) -> list[dict]:
    items = (settings_store.get(db, agency_id, "mission_catalog") or {}).get("items")
    return items if isinstance(items, list) and items else [dict(x) for x in DEFAULT_CATALOG]


def clean_catalog(items: list) -> list[dict]:
    out, seen = [], set()
    for it in items or []:
        code = str((it or {}).get("code") or "").strip().upper()[:20]
        label = str((it or {}).get("label") or "").strip()[:200]
        if not code or not label or code in seen:
            continue
        seen.add(code)
        out.append({"code": code, "label": label, "folder": (str(it.get("folder") or "").strip()[:300] or None),
                    "default": bool(it.get("default", True))})
    return out[:40]


def _d(v):
    if not v:
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def ensure_phases(db: Session, project: Project, user: User | None = None) -> list[MissionPhase]:
    """Phases de l'opération ; reprise de l'existant (liste historique) ou catalogue par défaut à la première lecture."""
    rows = db.query(MissionPhase).filter(MissionPhase.project_id == project.id, MissionPhase.deleted.is_(False)).all()
    if rows:
        return sorted(rows, key=lambda r: (r.sort_order, r.code))
    cat = {c["code"]: c for c in catalog(db, project.agency_id)}
    legacy = project.phases or []
    seeds = []
    if legacy:
        for i, ph in enumerate(legacy):
            code = LEGACY_CODES.get(ph.get("code"), ph.get("code") or f"P{i + 1}")
            seeds.append({"code": code, "label": ph.get("label") or cat.get(code, {}).get("label") or code,
                          "enabled": ph.get("enabled", True), "start_date": _d(ph.get("start")), "end_date": _d(ph.get("end")),
                          "status": ph.get("status") if ph.get("status") in PHASE_STATUSES else "a_venir",
                          "progress": int(ph.get("progress") or 0), "folder": cat.get(code, {}).get("folder")})
    else:
        seeds = [{"code": c["code"], "label": c["label"], "enabled": c.get("default", True), "folder": c.get("folder")}
                 for c in catalog(db, project.agency_id)]
    out = []
    for i, s in enumerate(seeds):
        pid = phase_id(project.id, s["code"])
        if db.get(MissionPhase, pid):  # déjà créée (synchronisation) : jamais de doublon
            continue
        r = MissionPhase(id=pid, agency_id=project.agency_id, project_id=project.id, sort_order=(i + 1) * 10, version=1,
                         updated_by=getattr(user, "id", None), **s)
        db.add(r)
        out.append(r)
    db.flush()
    return sorted(out, key=lambda r: r.sort_order)


def sync_legacy(project: Project, rows: list[MissionPhase]) -> None:
    """Tient à jour la liste historique `projects.phases` (lecture par les versions antérieures)."""
    project.phases = [{"code": r.code, "label": r.label, "enabled": r.enabled,
                       "start": r.start_date.isoformat() if r.start_date else None, "end": r.end_date.isoformat() if r.end_date else None,
                       "status": "terminee" if r.status == "validee" else r.status, "progress": r.progress,
                       "fee_share": None}
                      for r in sorted(rows, key=lambda x: (x.sort_order, x.code)) if not r.deleted]


def from_legacy(db: Session, project: Project, user: User | None) -> int:
    """Une version antérieure a modifié la liste historique : report des dates, statuts, avancements sur les phases."""
    rows = {r.code: r for r in db.query(MissionPhase).filter(MissionPhase.project_id == project.id, MissionPhase.deleted.is_(False))}
    if not rows:
        return 0
    n = 0
    for ph in project.phases or []:
        r = rows.get(LEGACY_CODES.get(ph.get("code"), ph.get("code")))
        if not r:
            continue
        new = {"enabled": ph.get("enabled", True), "start_date": _d(ph.get("start")), "end_date": _d(ph.get("end")),
               "progress": int(ph.get("progress") or 0)}
        st = ph.get("status")
        if st in ("a_venir", "en_cours") or (st == "terminee" and r.status != "validee"):
            new["status"] = st
        changed = {k: v for k, v in new.items() if getattr(r, k) != v}
        if changed:
            for k, v in changed.items():
                setattr(r, k, v)
            r.version += 1
            r.updated_by = getattr(user, "id", None)
            n += 1
    return n
