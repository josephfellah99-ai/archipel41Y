"""Lecture d'un contrat ou d'un avenant d'honoraires : PROPOSITION de montants par phase, de total, de taux et de
coût des travaux, chaque valeur accompagnée de l'extrait et de la page dont elle provient.

Règles : rien n'est validé ni enregistré automatiquement ; une valeur absente n'est jamais devinée ; les montants
sont lus à la française (1 250,50 €) par le même lecteur de nombres que les devis.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from .numbers import parse_number

PHASE_PATTERNS = [
    ("DIAG", r"\bdiag(?:nostic)?s?\b"), ("ESQ", r"\besq\b|\besquisse"), ("APS", r"\baps\b|avant[- ]projet sommaire"),
    ("APD", r"\bapd\b|avant[- ]projet d[ée]finitif"), ("PC", r"\bpc\b|\bpcg\b|permis de construire"),
    ("PRO", r"\bpro\b|\b[ée]tudes? de projet\b"), ("DCE", r"\bdce\b|dossier de consultation"),
    ("ACT", r"\bact\b|assistance (?:pour la passation|aux contrats)"), ("EXE", r"\bexe\b|[ée]tudes? d'ex[ée]cution"),
    ("VISA", r"\bvisa\b"), ("DET", r"\bdet\b|direction de l'ex[ée]cution"), ("OPC", r"\bopc\b|ordonnancement"),
    ("AOR", r"\baor\b|assistance (?:lors des|aux) op[ée]rations de r[ée]ception"),
]
AMOUNT = re.compile(r"(\d{1,3}(?:[   .]\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(?:€|euros?|eur\b)", re.I)
PERCENT = re.compile(r"(\d{1,2}(?:[,.]\d{1,3})?)\s*%")


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def propose(pages: list[tuple[int | None, str]], phase_codes: list[str] | None = None) -> dict:
    allowed = set(phase_codes or [p for p, _ in PHASE_PATTERNS])
    lines, seen, total, rate, works, warnings = [], set(), None, None, None, []
    for page, text in pages:
        for raw in (text or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            low = line.lower()
            amounts = [parse_number(m.group(1)) for m in AMOUNT.finditer(line)]
            amounts = [a for a in amounts if a is not None and a > 0]
            excerpt = line[:200]
            if re.search(r"total|montant (?:global|forfaitaire|de la r[ée]mun[ée]ration)|forfait de r[ée]mun[ée]ration", low) and amounts and total is None:
                total = {"value": float(amounts[-1]), "excerpt": excerpt, "page": page}
                continue
            if re.search(r"co[uû]t (?:pr[ée]visionnel|d'objectif|des travaux)|enveloppe (?:financi[eè]re|travaux)", low) and amounts and works is None:
                works = {"value": float(amounts[-1]), "excerpt": excerpt, "page": page}
                continue
            if re.search(r"taux|forfait de r[ée]mun[ée]ration|pourcentage", low) and rate is None:
                m = PERCENT.search(line)
                if m:
                    rate = {"value": float(Decimal(m.group(1).replace(",", "."))), "excerpt": excerpt, "page": page}
            if not amounts:
                continue
            for code, pat in PHASE_PATTERNS:
                if code in allowed and code not in seen and re.search(pat, low, re.I):
                    lines.append({"phase_code": code, "amount_ht": float(amounts[-1]), "excerpt": excerpt, "page": page})
                    seen.add(code)
                    break
    s = round(sum(l["amount_ht"] for l in lines), 2)
    if total and lines and abs(s - total["value"]) > 0.01:
        warnings.append(f"La somme des phases lues ({s:.2f} €) diffère du total indiqué ({total['value']:.2f} €) : vérifiez HT / TTC et les phases.")
    if not lines:
        warnings.append("Aucun montant par phase n'a été reconnu : saisissez la ventilation à partir du document.")
    if not total:
        warnings.append("Aucun montant total reconnu.")
    return {"lines": lines, "total": total, "rate_percent": rate, "works_amount": works, "warnings": warnings,
            "notice": "Proposition à vérifier sur le document : rien n'est enregistré tant que vous ne l'avez pas reprise dans le contrat."}
