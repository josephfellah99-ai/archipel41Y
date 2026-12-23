"""Analyse des marchés : observations sourcées.

Les règles de fond (vocabulaire, sources obligatoires, provenance des valeurs, transitions de statut) sont dans
ai/analysis/observations.py. Ce routeur ajoute ce qui demande la base :
- chaque source citée doit exister dans l'agence ET appartenir au projet de l'observation ;
- la version et la page citées doivent exister ;
- valider, rejeter et rouvrir sont réservés aux rôles qui valident ; toute modification du contenu d'une observation
  validée la renvoie en validation ;
- tout changement est tracé dans le journal (create_obj / update_obj).
Phase 2 : référentiel des lots du projet, classement des lignes par lot, file « À valider » (moteur :
ai/analysis/lots.py ; base : services/classement_lots.py). Aucune ligne incertaine n'est rattachée à un lot sans
une personne ; accepter, corriger, rejeter et annuler sont tracés.
Module de droits : « Devis et marchés » (security.PATH_RULES).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ai.analysis import observations as rules

from ..crud import create_obj, delete_obj, get_owned, scoped_query, to_dict, update_obj
from ..db import get_db, utcnow
from ..models import (AnalysisObservation, CctpRequirement, Company, Document, DocumentVersion, DpgfItem, Lot, LotNode,
                      Quote, QuoteLine, User)
from ..security import PERMISSIONS, check_project_access, require

router = APIRouter(prefix="/api/analysis", tags=["analyse des marchés"])

EDITABLE_CONTENT = set(rules.TEXT_FIELDS) - {"decision_note"} | {"level", "nature", "confidence", "values", "hypotheses",
                                                                 "missing_info", "sources", "lot_id", "company_id", "quote_id"}


def _out(o: AnalysisObservation) -> dict:
    d = to_dict(o)
    d.update(nature_label=rules.NATURES.get(o.nature, o.nature), status_label=rules.STATUTS.get(o.status, o.status),
             level_label=rules.NIVEAUX.get(o.level, ""), origin_label=rules.ORIGINES.get(o.origin, o.origin))
    return d


def _same_project(obj, project_id: str, label: str) -> None:
    if obj is None or getattr(obj, "deleted", False):
        raise HTTPException(422, f"Source introuvable : {label}.")
    pid = getattr(obj, "project_id", None)
    if pid and pid != project_id:
        raise HTTPException(422, f"Source d'un autre projet : {label}.")


def _check_sources(db: Session, user: User, project_id: str, sources: list[dict]) -> None:
    """Chaque source doit exister dans l'agence et dans le projet de l'observation."""

    def get(model, oid):
        o = db.get(model, oid)
        return o if o is not None and o.agency_id == user.agency_id else None

    for s in sources:
        t = s["type"]
        if t == "document":
            d = get(Document, s["document_id"])
            _same_project(d, project_id, "document")
            if "version" in s and not db.query(DocumentVersion).filter(
                    DocumentVersion.document_id == d.id, DocumentVersion.number == s["version"], DocumentVersion.deleted.is_(False)).first():
                raise HTTPException(422, f"Source : version {s['version']} du document introuvable.")
            if "page" in s and d.page_count and s["page"] > d.page_count:
                raise HTTPException(422, f"Source : page {s['page']} inexistante (le document compte {d.page_count} page(s)).")
        elif t == "ligne_devis":
            ln = get(QuoteLine, s["quote_line_id"])
            if ln is None or ln.deleted:
                raise HTTPException(422, "Source introuvable : ligne de devis.")
            _same_project(get(Quote, ln.quote_id), project_id, "ligne de devis")
        elif t == "poste_dpgf":
            _same_project(get(DpgfItem, s["dpgf_item_id"]), project_id, "poste de DPGF")
        else:
            _same_project(get(CctpRequirement, s["cctp_requirement_id"]), project_id, "exigence du CCTP")


def _check_links(db: Session, user: User, project_id: str, data: dict) -> None:
    for key, model, label in (("lot_id", Lot, "lot"), ("quote_id", Quote, "devis")):
        if data.get(key):
            o = db.get(model, data[key])
            if o is None or o.agency_id != user.agency_id or o.deleted or o.project_id != project_id:
                raise HTTPException(422, f"Le {label} indiqué n'appartient pas à ce projet.")
    if data.get("company_id"):
        c = db.get(Company, data["company_id"])
        if c is None or c.agency_id != user.agency_id or c.deleted:
            raise HTTPException(422, "Entreprise introuvable.")


def _normalise(payload: dict, creating: bool) -> dict:
    try:
        return rules.normalise(payload, creating=creating)
    except rules.ObservationInvalide as exc:
        raise HTTPException(422, str(exc))


@router.get("/meta")
def meta(user: User = Depends(require("read"))):
    """Vocabulaire de l'analyse, pour les écrans."""
    return {"niveaux": rules.NIVEAUX, "natures": rules.NATURES, "provenances": rules.PROVENANCES, "origines": rules.ORIGINES,
            "statuts": rules.STATUTS, "types_source": rules.SOURCE_TYPES,
            "actions": {a: sorted(t) for a, t in rules.TRANSITIONS.items() if a != "source_modifiee"}}


@router.get("/observations")
def list_observations(project_id: str, lot_id: str | None = None, quote_id: str | None = None, status: str | None = None,
                      level: int | None = None, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id)
    q = scoped_query(db, AnalysisObservation, user).filter(AnalysisObservation.project_id == project_id)
    for col, v in ((AnalysisObservation.lot_id, lot_id), (AnalysisObservation.quote_id, quote_id),
                   (AnalysisObservation.status, status), (AnalysisObservation.level, level)):
        if v is not None:
            q = q.filter(col == v)
    return [_out(o) for o in q.order_by(AnalysisObservation.created_at)]


@router.get("/observations/{oid}")
def get_observation(oid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    return _out(get_owned(db, AnalysisObservation, oid, user))


@router.post("/observations", status_code=201)
def create_observation(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise HTTPException(422, "Indiquez le projet de l'observation.")
    check_project_access(db, user, project_id, write=True)
    data = _normalise(payload, creating=True)
    links = {k: payload.get(k) or None for k in ("lot_id", "company_id", "quote_id")}
    _check_links(db, user, project_id, links)
    _check_sources(db, user, project_id, data["sources"])
    o = create_obj(db, AnalysisObservation, {**data, **links, "project_id": project_id, "reference": rules.new_reference(),
                                             "status": "proposee", "author_id": user.id}, user, request)
    db.commit()
    return _out(o)


@router.put("/observations/{oid}")
def update_observation(oid: str, payload: dict, request: Request, user: User = Depends(require("write")),
                       db: Session = Depends(get_db)):
    o = get_owned(db, AnalysisObservation, oid, user)
    data = _normalise(payload, creating=False)
    links = {k: payload[k] or None for k in ("lot_id", "company_id", "quote_id") if k in payload}
    _check_links(db, user, o.project_id, links)
    if "sources" in data:
        _check_sources(db, user, o.project_id, data["sources"])
    data.update(links)
    if o.status == "resolue":
        raise HTTPException(409, "Observation résolue : rouvrez-la avant de la modifier.")
    changed = {k for k, v in data.items() if k in EDITABLE_CONTENT and getattr(o, k) != v}
    if o.status == "validee" and changed:
        # une observation validée dont le contenu change n'est plus validée : elle repasse par la validation
        data.update(status="proposee", validated_by=None, validated_at=None)
    o = update_obj(db, o, data, user, payload.get("version"), request)
    db.commit()
    return _out(o)


@router.post("/observations/{oid}/{action}")
def act_on_observation(oid: str, action: str, request: Request, payload: dict | None = None,
                       user: User = Depends(require("write")), db: Session = Depends(get_db)):
    payload = payload or {}
    if action not in rules.TRANSITIONS or action == "source_modifiee":
        raise HTTPException(404, "Action inconnue.")
    if action in rules.ACTIONS_VALIDATION and user.role not in PERMISSIONS["validate"]:
        raise HTTPException(403, "Valider, rejeter ou rouvrir une observation est réservé aux gestionnaires et administrateurs.")
    o = get_owned(db, AnalysisObservation, oid, user)
    try:
        new = rules.transition(o.status, action)
    except rules.TransitionInterdite as exc:
        raise HTTPException(409, str(exc))
    note = (payload.get("note") or "").strip()[:2000] or None
    if action in ("rejeter", "rouvrir") and not note:
        raise HTTPException(422, "Indiquez le motif.")
    data = {"status": new, "decision_note": note if note else o.decision_note}
    if new == "validee" and action == "valider":
        data.update(validated_by=user.id, validated_at=utcnow())
    o = update_obj(db, o, data, user, payload.get("version"), request)
    db.commit()
    return _out(o)


@router.delete("/observations/{oid}")
def delete_observation(oid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    o = get_owned(db, AnalysisObservation, oid, user)
    if o.status not in ("proposee", "rejetee"):
        raise HTTPException(409, "Seule une observation proposée ou rejetée peut être supprimée ; une observation validée se résout.")
    if o.author_id != user.id and user.role not in PERMISSIONS["validate"]:
        raise HTTPException(403, "Seuls l'auteur, les gestionnaires et les administrateurs peuvent supprimer cette observation.")
    delete_obj(db, o, user, request)
    db.commit()
    return {"ok": True}


# =========================================================================== phase 2 : lots
from ai.analysis import lexique as lex  # noqa: E402
from ai.analysis import lots as lots_engine  # noqa: E402

from ..services import classement_lots as cl  # noqa: E402

NIVEAUX_NOEUD = {"projet": "Projet", "lot": "Lot", "sous_lot": "Sous-lot", "poste": "Poste", "sous_poste": "Sous-poste",
                 "prestation": "Prestation"}
ENFANTS = {"projet": ("lot",), "lot": ("sous_lot", "poste"), "sous_lot": ("poste",), "poste": ("sous_poste", "prestation"),
           "sous_poste": ("prestation",), "prestation": ()}


def _clean_list(v, label: str, n: int = 50) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
        raise HTTPException(422, f"{label} : une liste de textes est attendue.")
    out = list(dict.fromkeys(x.strip()[:80] for x in v if x.strip()))
    if len(out) > n:
        raise HTTPException(422, f"{label} : {n} éléments au plus.")
    return out


def _referentiel_out(db: Session, user: User, project_id: str) -> dict:
    nodes = cl.nodes_of(db, user.agency_id, project_id)
    refs = cl.referentiel(db, user.agency_id, project_id, nodes)
    return {"seuil": cl.seuil_of(nodes), "seuil_min": lots_engine.SEUIL_MIN, "seuil_max": lots_engine.SEUIL_MAX,
            "noeuds": [to_dict(n) for n in nodes], "niveaux": NIVEAUX_NOEUD, "categories": lex.LOT_CATEGORIES,
            "lots": [{"id": r.id, "code": r.code, "name": r.name, "categories": r.categories, "noeud_id": r.noeud_id,
                      "categories_postes": sorted(r.categories_postes, key=lambda c: -r.categories_postes[c]), "postes": len(r.postes)} for r in refs],
            "statuts": lots_engine.STATUTS, "motifs": lots_engine.MOTIFS_FILE, "version": lots_engine.VERSION}


@router.get("/referentiel-lots")
def get_referentiel(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Référentiel des lots du projet, catégories effectivement retenues pour chaque lot, seuil de confiance."""
    check_project_access(db, user, project_id)
    return _referentiel_out(db, user, project_id)


@router.post("/referentiel-lots/generer")
def generer_referentiel(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Crée ce qui manque (lots du projet, postes de la DPGF) ; ne modifie aucun nœud existant."""
    project_id = payload.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise HTTPException(422, "Indiquez le projet.")
    check_project_access(db, user, project_id, write=True)
    created = cl.generer_referentiel(db, user, project_id, request)
    db.commit()
    return {"crees": created, **_referentiel_out(db, user, project_id)}


@router.post("/referentiel-lots/noeuds", status_code=201)
def create_node(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    parent = get_owned(db, LotNode, payload.get("parent_id") or "", user)
    check_project_access(db, user, parent.project_id, write=True)
    level = payload.get("level")
    if level not in ENFANTS.get(parent.level, ()) or level == "lot":
        raise HTTPException(422, f"Sous un nœud « {NIVEAUX_NOEUD[parent.level]} », niveaux possibles : "
                            + (", ".join(NIVEAUX_NOEUD[x] for x in ENFANTS[parent.level] if x != "lot") or "aucun")
                            + ". Les lots se créent dans le projet, puis « Compléter le référentiel ».")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(422, "L'intitulé est obligatoire.")
    n = create_obj(db, LotNode, {"project_id": parent.project_id, "parent_id": parent.id, "level": level, "name": name[:300],
                                 "code": (str(payload.get("code") or "").strip()[:40] or None),
                                 "unit": (str(payload.get("unit") or "").strip()[:20] or None),
                                 "keywords": _clean_list(payload.get("keywords"), "Mots-clés"),
                                 "exclusions": _clean_list(payload.get("exclusions"), "Exclusions"), "source": "saisie",
                                 "position": int(payload.get("position") or 0)}, user, request)
    db.commit()
    return to_dict(n)


@router.put("/referentiel-lots/noeuds/{nid}")
def update_node(nid: str, payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    n = get_owned(db, LotNode, nid, user)
    data = {}
    if "categories" in payload:
        cats = _clean_list(payload["categories"], "Catégories")
        unknown = [c for c in cats if c not in lex.LOT_CATEGORIES]
        if unknown:
            raise HTTPException(422, f"Catégories inconnues : {', '.join(unknown)}.")
        if n.level != "lot":
            raise HTTPException(422, "Les catégories se règlent au niveau d'un lot.")
        data["categories"] = cats
    for k, label in (("keywords", "Mots-clés"), ("exclusions", "Exclusions")):
        if k in payload:
            data[k] = _clean_list(payload[k], label)
    for k, size in (("name", 300), ("code", 40), ("unit", 20)):
        if k in payload:
            if n.level in ("projet", "lot"):
                raise HTTPException(422, "L'intitulé et le code d'un lot se modifient dans la liste des lots du projet.")
            v = str(payload[k] or "").strip()[:size]
            if k == "name" and not v:
                raise HTTPException(422, "L'intitulé est obligatoire.")
            data[k] = v or None
    if "seuil_confiance" in payload:
        if n.level != "projet":
            raise HTTPException(422, "Le seuil de confiance se règle au niveau du projet.")
        try:
            v = float(payload["seuil_confiance"])
        except (TypeError, ValueError):
            raise HTTPException(422, "Seuil de confiance invalide.")
        if not lots_engine.SEUIL_MIN <= v <= lots_engine.SEUIL_MAX:
            raise HTTPException(422, f"Le seuil doit être compris entre {round(lots_engine.SEUIL_MIN * 100)} % "
                                     f"et {round(lots_engine.SEUIL_MAX * 100)} %.")
        data["settings"] = {**(n.settings or {}), "seuil_confiance": round(v, 2)}
    n = update_obj(db, n, data, user, payload.get("version"), request)
    db.commit()
    return to_dict(n)


@router.delete("/referentiel-lots/noeuds/{nid}")
def delete_node(nid: str, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    n = get_owned(db, LotNode, nid, user)
    if n.level == "projet":
        raise HTTPException(409, "Le nœud du projet porte le seuil de confiance : il ne se supprime pas.")
    if db.query(LotNode).filter(LotNode.parent_id == n.id, LotNode.deleted.is_(False)).first():
        raise HTTPException(409, "Ce nœud a des éléments rattachés : supprimez-les d'abord.")
    delete_obj(db, n, user, request)
    db.commit()
    return {"ok": True}


@router.post("/classer")
def classer(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """(Re)classe les lignes d'une pièce ou de toutes les pièces d'un projet. Les classements confirmés ou rejetés par une
    personne ne sont pas touchés."""
    if payload.get("quote_id"):
        quotes = [get_owned(db, Quote, payload["quote_id"], user)]
        project_id = quotes[0].project_id
    else:
        project_id = payload.get("project_id")
        if not isinstance(project_id, str) or not project_id:
            raise HTTPException(422, "Indiquez le projet ou la pièce.")
        quotes = scoped_query(db, Quote, user).filter(Quote.project_id == project_id).all()
    check_project_access(db, user, project_id, write=True)
    nodes = cl.nodes_of(db, user.agency_id, project_id)
    refs, seuil = cl.referentiel(db, user.agency_id, project_id, nodes), cl.seuil_of(nodes)
    if not refs:
        raise HTTPException(409, "Ce projet n'a aucun lot : créez les lots avant de classer les lignes.")
    learned = cl.appris(db, user.agency_id, project_id)
    total = {"pieces": 0, "classee": 0, "a_valider": 0, "confirmee": 0, "rejetee": 0}
    for q in quotes:
        r = cl.classer_devis(db, user, q, request=request, refs=refs, learned=learned, seuil=seuil)
        total["pieces"] += 1
        for k in ("classee", "a_valider", "confirmee", "rejetee"):
            total[k] += r[k]
    db.commit()
    return {**total, "seuil": seuil}


def _item(ln: QuoteLine, q: Quote, companies: dict) -> dict:
    c = ln.lot_classification or {}
    return {"line_id": ln.id, "version": ln.version, "quote_id": q.id, "quote_reference": q.reference, "quote_lot_id": q.lot_id,
            "company": companies.get(q.company_id) or q.company_name_raw, "document_id": q.document_id, "doc_kind": q.doc_kind,
            "code": ln.code, "designation": ln.designation, "unit": ln.unit, "quantity": ln.quantity, "total_ht": ln.total_ht,
            "page": ln.page, "location": ln.location, "raw": ln.raw, "provenance": ln.provenance, "lot_id": ln.lot_id,
            "classement": {k: c.get(k) for k in ("statut", "motif_file", "motif_libelle", "proposition", "confiance", "seuil",
                                                  "candidats", "famille", "perimetre_libelle", "ambiguite", "explication",
                                                  "validation", "concordance_dpgf")},
            "annulable": bool(c.get("historique"))}


def _queue(db: Session, user: User, project_id: str) -> list[tuple[QuoteLine, Quote]]:
    rows = cl.project_lines(db, user.agency_id, project_id)
    return [(ln, q) for ln, q in rows if (ln.lot_classification or {}).get("statut") == "a_valider"]


def _in_lot(ln: QuoteLine, q: Quote, lot_id: str | None) -> bool:
    if not lot_id:
        return True
    prop = ((ln.lot_classification or {}).get("proposition") or {}).get("lot_id")
    if lot_id == "aucun":
        return prop is None
    return prop == lot_id or (prop is None and q.lot_id == lot_id)


@router.get("/a-valider")
def a_valider(project_id: str, lot_id: str | None = None, motif: str | None = None, user: User = Depends(require("read")),
              db: Session = Depends(get_db)):
    """File « À valider » : lignes dont le lot attend une personne, avec la proposition, la confiance, les indices et la
    place de la ligne dans le document source (page, position, texte lu)."""
    check_project_access(db, user, project_id)
    rows = [(ln, q) for ln, q in _queue(db, user, project_id) if _in_lot(ln, q, lot_id)
            and (not motif or (ln.lot_classification or {}).get("motif_file") == motif)]
    ids = {q.company_id for _, q in rows if q.company_id}
    companies = {c.id: c.name for c in db.query(Company).filter(Company.id.in_(ids)).all()} if ids else {}
    rows.sort(key=lambda r: (r[1].created_at, r[0].position))
    return [_item(ln, q, companies) for ln, q in rows]


@router.get("/a-valider/compteurs")
def compteurs(project_id: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    check_project_access(db, user, project_id)
    par_lot: dict[str, int] = {}
    aucun = 0
    rows = _queue(db, user, project_id)
    for ln, q in rows:
        prop = ((ln.lot_classification or {}).get("proposition") or {}).get("lot_id") or q.lot_id
        if prop:
            par_lot[prop] = par_lot.get(prop, 0) + 1
        else:
            aucun += 1
    return {"total": len(rows), "par_lot": par_lot, "sans_proposition": aucun}


@router.post("/lignes/{line_id}/lot")
def decide_line(line_id: str, payload: dict, request: Request, user: User = Depends(require("write")),
                db: Session = Depends(get_db)):
    """accepter la proposition, corriger (choisir le lot), rejeter (la ligne ne relève d'aucun lot), annuler."""
    ln = get_owned(db, QuoteLine, line_id, user)
    q = get_owned(db, Quote, ln.quote_id, user)
    check_project_access(db, user, q.project_id, write=True)
    action = payload.get("action")
    if action not in ("accepter", "corriger", "rejeter", "annuler"):
        raise HTTPException(422, "Action attendue : accepter, corriger, rejeter ou annuler.")
    if payload.get("version") is not None and payload["version"] != ln.version:
        raise HTTPException(409, {"message": "Cette ligne a été modifiée entre-temps : rechargez la file.", "current": to_dict(ln)})
    lot_id, node_id = payload.get("lot_id") or None, payload.get("lot_node_id") or None
    if action == "corriger":
        lot = db.get(Lot, lot_id) if lot_id else None
        if lot is None or lot.agency_id != user.agency_id or lot.deleted or lot.project_id != q.project_id:
            raise HTTPException(422, "Le lot choisi n'appartient pas au projet de la pièce.")
        if node_id:
            node = db.get(LotNode, node_id)
            if node is None or node.agency_id != user.agency_id or node.deleted or node.project_id != q.project_id:
                raise HTTPException(422, "Le poste choisi n'appartient pas au référentiel du projet.")
    try:
        cl.decider(db, user, ln, action, lot_id=lot_id, lot_node_id=node_id,
                   note=(str(payload.get("note") or "").strip()[:500] or None), request=request)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    db.commit()
    ids = {q.company_id} if q.company_id else set()
    companies = {c.id: c.name for c in db.query(Company).filter(Company.id.in_(ids)).all()} if ids else {}
    return _item(ln, q, companies)


@router.post("/a-valider/accepter-en-lot")
def accept_batch(payload: dict, request: Request, user: User = Depends(require("write")), db: Session = Depends(get_db)):
    """Validation en lot : seulement des lignes de même nature (motif « confiance inférieure au seuil », même lot
    proposé) au-dessus d'une confiance choisie. Avec « apercu », rend le nombre sans rien changer. Jamais pour une
    description ambiguë, une prestation commune, une ligne sans lot ou d'un autre lot que celui de la pièce."""
    project_id, lot_id = payload.get("project_id"), payload.get("lot_id")
    if not isinstance(project_id, str) or not isinstance(lot_id, str) or not project_id or not lot_id:
        raise HTTPException(422, "Indiquez le projet et le lot proposé.")
    check_project_access(db, user, project_id, write=not payload.get("apercu"))
    try:
        mini = float(payload.get("confiance_min", 0.9))
    except (TypeError, ValueError):
        raise HTTPException(422, "Confiance minimale invalide.")
    if not lots_engine.SEUIL_MIN <= mini <= 1:
        raise HTTPException(422, f"La confiance minimale doit être d'au moins {round(lots_engine.SEUIL_MIN * 100)} %.")
    rows = [(ln, q) for ln, q in _queue(db, user, project_id)
            if (ln.lot_classification or {}).get("motif_file") == "confiance_insuffisante"
            and ((ln.lot_classification or {}).get("proposition") or {}).get("lot_id") == lot_id
            and float((ln.lot_classification or {}).get("confiance") or 0) >= mini]
    lot = db.get(Lot, lot_id)
    label = f"Lot {lot.code}" if lot is not None and lot.agency_id == user.agency_id else "ce lot"
    if payload.get("apercu"):
        return {"nombre": len(rows), "message": f"Accepter les {len(rows)} ligne(s) classée(s) en {label} "
                                                 f"(confiance ≥ {round(mini * 100)} %)."}
    for ln, _ in rows:
        cl.decider(db, user, ln, "accepter", request=request)
    db.commit()
    return {"nombre": len(rows), "ids": [ln.id for ln, _ in rows]}
