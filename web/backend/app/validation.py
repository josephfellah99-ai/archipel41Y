"""Validation des corps de requête libres (routes qui reçoivent un dictionnaire) : une saisie invalide reçoit toujours
un message clair (422), jamais une erreur serveur. Utilisé par les routes de coordination, honoraires, commercial, mission."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException


def text(v: Any, label: str, max_len: int = 300, required: bool = False) -> str | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        if required:
            raise HTTPException(422, f"{label} : champ obligatoire.")
        return None if v is None else v.strip() or None
    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
        raise HTTPException(422, f"{label} : texte attendu.")
    s = str(v).strip()
    if len(s) > max_len:
        raise HTTPException(422, f"{label} : {max_len} caractères au plus ({len(s)} saisis).")
    return s


def dict_list(v: Any, label: str, max_items: int = 500) -> list[dict]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
        raise HTTPException(422, f"{label} : liste d'éléments attendue.")
    if len(v) > max_items:
        raise HTTPException(422, f"{label} : {max_items} éléments au plus.")
    return v


def str_list(v: Any, label: str, max_items: int = 1000) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise HTTPException(422, f"{label} : liste d'identifiants attendue.")
    return v[:max_items]


_THOUSANDS_DOT = re.compile(r"^[-+]?\d{1,3}(\.\d{3})+,\d+$")


def parse_number(v: Any) -> Decimal:
    """Lit un nombre saisi « à la française » sans jamais deviner : espaces (y compris insécables) ignorés ;
    virgule décimale ; « 1.250,50 » accepté (point = séparateur de milliers) ; « 12,3,4 » ou « 1.2.3,4 » refusés.
    Lève InvalidOperation si la saisie est ambiguë ou invalide."""
    t = str(v).strip()
    for sp in (" ", "\xa0", "\u202f", "\u2009"):
        t = t.replace(sp, "")
    if "," in t:
        if t.count(",") > 1:
            raise InvalidOperation(t)
        if "." in t:
            if not _THOUSANDS_DOT.match(t):
                raise InvalidOperation(t)
            t = t.replace(".", "")
        t = t.replace(",", ".")
    return Decimal(t)


def decimal(v: Any, label: str, *, allow_negative: bool = False, limit: Decimal = Decimal("1e11")) -> Decimal | None:
    if v in (None, ""):
        return None
    if isinstance(v, bool) or not isinstance(v, (str, int, float, Decimal)):
        raise HTTPException(422, f"{label} : nombre attendu.")
    try:
        x = parse_number(v)
    except (InvalidOperation, ValueError):
        raise HTTPException(422, f"{label} : nombre attendu (ex. 1 250,50).") from None
    if not x.is_finite() or abs(x) >= limit:
        raise HTTPException(422, f"{label} : valeur hors limites.")
    if x < 0 and not allow_negative:
        raise HTTPException(422, f"{label} : valeur négative refusée.")
    return x


def columns(model, data: dict, labels: dict | None = None) -> dict:
    """Contrôle les champs texte d'après le modèle : type (texte attendu) et longueur (celle de la colonne, ou 20 000 pour
    un texte long). Les autres champs sont laissés aux contrôles métier de la route."""
    from sqlalchemy import String, Text

    labels = labels or {}
    cols = model.__table__.columns
    out = dict(data)
    for k, v in data.items():
        if k not in cols or v is None:
            continue
        t = cols[k].type
        if isinstance(t, Text):
            out[k] = text(v, labels.get(k, k), max_len=20000)
        elif isinstance(t, String):
            out[k] = text(v, labels.get(k, k), max_len=t.length or 300)
    return out


def integer(v: Any, label: str, default: int | None = None, *, minimum: int | None = None, maximum: int | None = None) -> int | None:
    """Entier saisi dans un corps libre : absent → valeur par défaut ; illisible ou hors bornes → 422 (audit de mission B08 :
    `int(...)` sur une saisie erronée renvoyait une erreur serveur)."""
    if v in (None, ""):
        return default
    if isinstance(v, bool):
        raise HTTPException(422, f"{label} : nombre entier attendu.")
    try:
        if isinstance(v, float):
            if v != v or v in (float("inf"), float("-inf")) or v != int(v):
                raise ValueError(v)
            n = int(v)
        else:
            n = int(str(v).strip())
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(422, f"{label} : nombre entier attendu.") from None
    if (minimum is not None and n < minimum) or (maximum is not None and n > maximum):
        raise HTTPException(422, f"{label} : valeur hors limites.")
    return n
