"""Observation d'analyse : constat sourcé, qualifié et soumis à validation humaine.

Règles appliquées ici, sans base de données :
- une observation sans source n'existe pas (refus explicite) ;
- chaque source dit où se trouve l'information : document (version, page, position sur la page), ligne de devis,
  poste de DPGF, exigence de CCTP ;
- la nature du constat distingue l'erreur certaine de la simple hypothèse ;
- la provenance de chaque valeur citée est l'une des six provenances de l'application ;
- le statut ne change que par une action permise depuis le statut courant.

Le contrôle que les identifiants cités existent dans l'agence est fait par le serveur (routeur `analysis`).
"""
from __future__ import annotations

import re
import uuid
from typing import Any

# --------------------------------------------------------------------------- vocabulaire
NIVEAUX = {1: "documentaire et économique", 2: "technique et constructif", 3: "stratégique, économique et réglementaire"}

NATURES = {
    "erreur_certaine": "Erreur certaine",
    "incoherence_probable": "Incohérence probable",
    "omission_possible": "Omission possible",
    "difference_presentation": "Différence de présentation",
    "hypothese": "Hypothèse",
    "optimisation": "Optimisation possible",
}

PROVENANCES = {
    "extrait": "Extrait du document",
    "calcule": "Calculé par l'application",
    "ia": "Interprété par l'IA",
    "confirme": "Confirmé par un utilisateur",
    "estime": "Estimé",
    "non_disponible": "Non disponible",
}

ORIGINES = {"regle": "Règle de l'application", "ia": "Proposition de l'IA", "utilisateur": "Saisie d'un utilisateur"}

STATUTS = {
    "proposee": "Proposée, à valider",
    "validee": "Validée",
    "rejetee": "Rejetée",
    "a_revoir": "À revoir (source modifiée)",
    "resolue": "Résolue",
}

# action -> {statut de départ: statut d'arrivée}
TRANSITIONS = {
    "valider": {"proposee": "validee", "a_revoir": "validee"},
    "rejeter": {"proposee": "rejetee", "a_revoir": "rejetee"},
    "resoudre": {"validee": "resolue"},
    "rouvrir": {"rejetee": "proposee", "resolue": "validee"},
    "source_modifiee": {"proposee": "a_revoir", "validee": "a_revoir"},
    # phase 5 : retour en arrière immédiat (Ctrl Z dans la file « À valider ») ; la décision annulée reste au journal
    "annuler_decision": {"validee": "proposee", "rejetee": "proposee"},
}
ACTIONS_VALIDATION = {"valider", "rejeter", "rouvrir", "annuler_decision"}  # réservées aux rôles qui valident

SOURCE_TYPES = {
    "document": "Document",
    "ligne_devis": "Ligne de devis",
    "poste_dpgf": "Poste de DPGF",
    "exigence_cctp": "Exigence du CCTP",
}

TEXT_FIELDS = {  # champ -> longueur maximale
    "title": 300, "observation": 4000, "context": 4000, "technical_analysis": 4000, "economic_analysis": 4000,
    "risk": 2000, "recommendation": 2000, "question": 2000, "decision_note": 2000,
}
LIST_FIELDS = ("hypotheses", "missing_info")
MAX_SOURCES = 50
MAX_LIST = 30
_ID = re.compile(r"^[0-9a-fA-F-]{8,36}$")


class ObservationInvalide(ValueError):
    """Message en français, destiné à l'utilisateur."""


class TransitionInterdite(ValueError):
    pass


def new_reference() -> str:
    """Identifiant lisible et unique, sans compteur partagé : sûr même entre postes synchronisés hors ligne."""
    return "A41-OBS-" + uuid.uuid4().hex[:8].upper()


# --------------------------------------------------------------------------- contrôles
def _txt(v: Any, limit: int) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s[:limit] or None


def _ident(v: Any, label: str) -> str:
    if not isinstance(v, str) or not _ID.match(v):
        raise ObservationInvalide(f"Source : {label} manquant ou invalide.")
    return v


def _bbox(v: Any) -> dict | None:
    """Position relative à la page (0 à 1), comme les annotations : indépendante du zoom."""
    if v in (None, {}):
        return None
    try:
        b = {k: float(v[k]) for k in ("x", "y", "w", "h")}
    except (KeyError, TypeError, ValueError):
        raise ObservationInvalide("Source : position sur la page invalide (x, y, w, h attendus).")
    if min(b.values()) < 0 or b["x"] + b["w"] > 1.0001 or b["y"] + b["h"] > 1.0001:
        raise ObservationInvalide("Source : la position doit rester dans les limites de la page.")
    return {k: round(x, 5) for k, x in b.items()}


def clean_source(src: Any) -> dict:
    if not isinstance(src, dict):
        raise ObservationInvalide("Source invalide.")
    t = src.get("type")
    if t not in SOURCE_TYPES:
        raise ObservationInvalide("Type de source inconnu (document, ligne_devis, poste_dpgf, exigence_cctp).")
    out: dict = {"type": t}
    if t == "document":
        out["document_id"] = _ident(src.get("document_id"), "document")
        if src.get("version") is not None:
            out["version"] = _positive(src["version"], "version")
        if src.get("page") is not None:
            out["page"] = _positive(src["page"], "page")
        bbox = _bbox(src.get("bbox"))
        if bbox:
            if "page" not in out:
                raise ObservationInvalide("Source : une position sur la page exige le numéro de page.")
            out["bbox"] = bbox
    elif t == "ligne_devis":
        out["quote_line_id"] = _ident(src.get("quote_line_id"), "ligne de devis")
    elif t == "poste_dpgf":
        out["dpgf_item_id"] = _ident(src.get("dpgf_item_id"), "poste de DPGF")
    else:
        out["cctp_requirement_id"] = _ident(src.get("cctp_requirement_id"), "exigence du CCTP")
    excerpt = _txt(src.get("excerpt"), 1000)
    if excerpt:
        out["excerpt"] = excerpt  # texte lu à cet endroit, tel qu'il figure dans le document
    return out


def _positive(v: Any, label: str) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ObservationInvalide(f"Source : {label} invalide.")
    if n < 1:
        raise ObservationInvalide(f"Source : {label} invalide.")
    return n


def clean_value(v: Any) -> dict:
    """Valeur citée par l'observation, avec sa provenance. Une valeur non disponible n'a pas de nombre."""
    if not isinstance(v, dict) or not _txt(v.get("label"), 200):
        raise ObservationInvalide("Valeur citée invalide : un libellé est attendu.")
    prov = v.get("provenance")
    if prov not in PROVENANCES:
        raise ObservationInvalide("Valeur citée : provenance inconnue (" + ", ".join(PROVENANCES) + ").")
    out = {"label": _txt(v["label"], 200), "provenance": prov, "unit": _txt(v.get("unit"), 20)}
    if prov == "non_disponible":
        if v.get("value") not in (None, ""):
            raise ObservationInvalide(f"« {out['label']} » est non disponible : aucune valeur ne doit lui être donnée.")
        out["value"] = None
    else:
        out["value"] = v.get("value")
        if out["value"] in (None, ""):
            raise ObservationInvalide(f"« {out['label']} » : valeur manquante (provenance « non_disponible » sinon).")
    formula = _txt(v.get("formula"), 300)
    if prov == "calcule" and not formula:
        raise ObservationInvalide(f"« {out['label']} » est calculé : indiquez la formule.")
    if formula:
        out["formula"] = formula
    return out


def normalise(payload: dict, *, creating: bool = True) -> dict:
    """Contrôle et normalise une observation reçue. Lève ObservationInvalide avec un message clair."""
    if not isinstance(payload, dict):
        raise ObservationInvalide("Observation invalide.")
    out: dict = {}
    for k, limit in TEXT_FIELDS.items():
        if k in payload:
            out[k] = _txt(payload[k], limit)
    if creating or "level" in payload:
        try:
            level = int(payload.get("level") or 0)
        except (TypeError, ValueError):
            level = 0
        if level not in NIVEAUX:
            raise ObservationInvalide("Niveau d'analyse invalide (1, 2 ou 3).")
        out["level"] = level
    if creating or "nature" in payload:
        if payload.get("nature") not in NATURES:
            raise ObservationInvalide("Nature du constat inconnue (" + ", ".join(NATURES) + ").")
        out["nature"] = payload["nature"]
    if creating or "confidence" in payload:
        try:
            c = float(payload.get("confidence"))
        except (TypeError, ValueError):
            raise ObservationInvalide("Niveau de confiance manquant (nombre entre 0 et 1).")
        if not 0 <= c <= 1:
            raise ObservationInvalide("Le niveau de confiance doit être compris entre 0 et 1.")
        out["confidence"] = round(c, 3)
    if creating or "origin" in payload:
        origin = payload.get("origin") or "utilisateur"
        if origin not in ORIGINES:
            raise ObservationInvalide("Origine inconnue (regle, ia, utilisateur).")
        out["origin"] = origin
    if "rule_id" in payload:
        out["rule_id"] = _txt(payload["rule_id"], 80)
    if creating or "sources" in payload:
        srcs = payload.get("sources")
        if not isinstance(srcs, list) or not srcs:
            raise ObservationInvalide("Une observation doit citer au moins une source (document, ligne, poste ou exigence).")
        if len(srcs) > MAX_SOURCES:
            raise ObservationInvalide(f"Trop de sources (au plus {MAX_SOURCES}).")
        out["sources"] = [clean_source(s) for s in srcs]
    if "values" in payload or creating:
        vals = payload.get("values") or []
        if not isinstance(vals, list) or len(vals) > MAX_LIST:
            raise ObservationInvalide("Valeurs citées invalides.")
        out["values"] = [clean_value(v) for v in vals]
    for k in LIST_FIELDS:
        if k in payload or creating:
            items = payload.get(k) or []
            if not isinstance(items, list) or len(items) > MAX_LIST:
                raise ObservationInvalide("Liste invalide : " + k + ".")
            out[k] = [s for s in (_txt(x, 500) for x in items) if s]
    if creating and not out.get("title"):
        raise ObservationInvalide("Saisissez l'intitulé de l'observation.")
    if creating and not out.get("observation"):
        raise ObservationInvalide("Décrivez le constat (champ « observation »).")
    if creating and out.get("origin") == "ia" and any(v["provenance"] == "confirme" for v in out.get("values", [])):
        raise ObservationInvalide("Une proposition de l'IA ne peut pas contenir de valeur déjà confirmée.")
    return out


def transition(status: str, action: str) -> str:
    allowed = TRANSITIONS.get(action)
    if allowed is None:
        raise TransitionInterdite("Action inconnue.")
    if status not in allowed:
        raise TransitionInterdite(f"Action « {action} » impossible depuis le statut « {STATUTS.get(status, status)} ».")
    return allowed[status]
