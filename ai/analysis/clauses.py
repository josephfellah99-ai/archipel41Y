"""Clauses contractuelles d'une offre ou d'un marché : repérage textuel, sourcé à la page et à la ligne.

Porté du module `engine/contract.py` d'Archipel 41 1.1 (mêmes 12 clauses, mêmes expressions), avec deux ajouts :
- chaque clause trouvée cite sa page et, quand le texte le permet, la position de sa ligne ;
- seules les pages lisibles sont lues (une page illisible ne fournit aucune clause).
Trois expressions diffèrent de la 1.1, pour des formulations courantes qu'elle lisait mal :
- « 30 % à la commande » est lu comme un acompte de 30 % (la 1.1 n'acceptait que « acompte de 30 % ») ;
- « règlement par situations » ou « paiement à réception » sont des modalités de paiement ;
- « à réception » seul n'est plus pris pour une condition de réception des travaux (« net à payer à réception »
  parle de la facture, pas de la réception de l'ouvrage).

Le repérage est textuel : il ne vaut pas avis juridique. Une clause non trouvée est signalée « Information non
communiquée » et doit être demandée à l'entreprise ; elle n'est jamais supposée.
"""
from __future__ import annotations

import re
import unicodedata

NC = "Information non communiquée"
AVERTISSEMENT = ("Repérage textuel des clauses : il ne vaut pas avis juridique. Une clause « non communiquée » "
                 "est à demander à l'entreprise.")

CLAUSES = [
    ("validite", "Délai de validité de l'offre"),
    ("delai_execution", "Délai d'exécution"),
    ("paiement", "Modalités de paiement"),
    ("acompte", "Acompte"),
    ("retenue_garantie", "Retenue de garantie"),
    ("assurance_decennale", "Assurance décennale"),
    ("assurance_rc", "Responsabilité civile professionnelle"),
    ("revision_prix", "Révision / actualisation des prix"),
    ("penalites", "Pénalités de retard"),
    ("garanties", "Garanties (parfait achèvement, biennale, fabricant)"),
    ("livraison", "Conditions de livraison"),
    ("reception", "Conditions de réception"),
]


def _norm(s: str) -> str:
    """Minuscules, sans accents, ponctuation réduite (identique à la 1.1)."""
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("œ", "oe")
    s = re.sub(r"[^a-z0-9%/²³.,+\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _to_days(n: float, unit: str) -> float:
    u = unit.lower()
    return n * (30 if u.startswith("mois") else 7 if u.startswith("sem") else 1)


def _sentence(text: str, start: int, end: int) -> str:
    a = max(text.rfind("\n", 0, start), text.rfind(". ", 0, start))
    b_candidates = [i for i in (text.find("\n", end), text.find(". ", end)) if i != -1]
    b = min(b_candidates) if b_candidates else len(text)
    return text[a + 1:b + 1].strip(" .\n") or text[start:end]


def _space(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def analyze_contract(pages) -> dict:
    """`pages` : liste de pages d'extraction (attributs number, text, lines, state) ou une simple chaîne.

    Retourne {"clauses": {clé: {label, value, text, status, page?, bbox?, ...}}, "avertissement": …}.
    status : present | ambigu | absent."""
    if isinstance(pages, str):
        pages = [_TextPage(pages)]
    pages = [p for p in pages if getattr(p, "state", "") != "illisible" and (p.text or "").strip()]
    t, offsets, pos = "", [], 0
    for p in pages:
        offsets.append((pos, p))
        t += p.text + "\n\n"
        pos = len(t)
    n = _norm(t)
    out: dict[str, dict] = {}

    def source(start: int, matched: str) -> dict:
        page = None
        for off, p in offsets:
            if off <= start:
                page = p
        if page is None or getattr(page, "number", None) is None:
            return {}
        src = {"page": page.number}
        needle = _space(matched)
        for ln in getattr(page, "lines", None) or []:
            if needle and needle in _space(ln.text):
                src["bbox"] = list(ln.bbox)
                break
        return src

    def found(key, value, m, status="present", extra=None):
        d = {"value": value, "text": _sentence(t, m.start(), m.end()) if m is not None else "", "status": status}
        if m is not None:
            d.update(source(m.start(), m.group(0)))
        if extra:
            d.update(extra)
        out[key] = d

    m = re.search(r"(?i)(?:valable|validit[ée](?: de l'offre| du devis)?\s*:?)\s*(?:pendant\s*|de\s*)?(\d+|un|une|deux|trois|six)\s*(jours?|mois|semaines?)", t)
    if m:
        num = {"un": 1, "une": 1, "deux": 2, "trois": 3, "six": 6}.get(m.group(1).lower(), None) or float(m.group(1))
        found("validite", f"{m.group(1)} {m.group(2)}", m, extra={"days": _to_days(float(num), m.group(2))})
    m = re.search(r"(?i)d[ée]lai(?:\s+d'ex[ée]cution|\s+de\s+r[ée]alisation|\s+des\s+travaux)?\s*:?\s*(?:de\s*)?(\d+)\s*(semaines?|jours?|mois)", t)
    if m:
        found("delai_execution", f"{m.group(1)} {m.group(2)}", m, extra={"days": _to_days(float(m.group(1)), m.group(2))})
    m = re.search(r"(?i)acompte\s*(?:de\s*)?(\d{1,3}(?:[.,]\d+)?)\s*%", t) or re.search(r"(?i)(\d{1,3}(?:[.,]\d+)?)\s*%\s*(?:d'acompte|à la commande|a la commande)", t)
    if m:
        found("acompte", f"{m.group(1)} %", m, extra={"pct": float(m.group(1).replace(",", "."))})
    elif re.search(r"\bacompte\b", n):
        mm = re.search(r"(?i)acompte", t)
        found("acompte", "mentionné sans pourcentage", mm, status="ambigu")
    m = re.search(r"(?i)(paiement|r[èe]glement)[^.\n]{0,60}?(\d+)\s*jours|(paiement|r[èe]glement)\s+(comptant|[àa] r[ée]ception|[àa] la livraison|fin de mois)|(paiement comptant)|(paiement|r[èe]glement)[^.\n]{0,40}(situations?|[àa] r[ée]ception)", t)
    if m:
        found("paiement", m.group(0).strip(), m)
    m = re.search(r"(?i)retenue de garantie\s*:?\s*(?:de\s*)?(\d+(?:[.,]\d+)?)?\s*%?", t)
    if m:
        found("retenue_garantie", (m.group(1) + " %") if m.group(1) else "mentionnée", m,
              status="present" if m.group(1) else "ambigu")
    m = re.search(r"(?i)d[ée]cennale", t)
    if m:
        sent = _sentence(t, m.start(), m.end())
        police = re.search(r"(?i)police\s*n?[°o]?\s*:?\s*([\w\-/]+)", sent)
        insurer = re.search(r"\b(AXA|MAAF|MMA|SMABTP|Allianz|Groupama|MAIF|Generali|AVIVA|Abeille|L'Auxiliaire|MACIF|Hiscox|QBE|CNA)\b", sent, re.I)
        status = "present" if (police or insurer) else "ambigu"
        found("assurance_decennale", (insurer.group(1) if insurer else "mentionnée") + (f", police {police.group(1)}" if police else ""),
              m, status=status)
    m = re.search(r"(?i)responsabilit[ée] civile|\bRC\s?pro", t)
    if m and "decennale" not in _norm(_sentence(t, m.start(), m.end())):
        found("assurance_rc", "mentionnée", m)
    m = re.search(r"(?i)prix\s+(fermes?)(?:\s+et\s+non\s+r[ée]visables?)?|non\s+r[ée]visables?|prix\s+r[ée]visables?|r[ée]vision\s+des\s+prix|actualisation|indice\s+BT\s?\d+|\bBT\s?\d{2}\b", t)
    if m:
        s = _norm(m.group(0))
        if "ferme" in s or "non revis" in s:
            found("revision_prix", "prix fermes", m)
        else:
            idx = re.search(r"BT\s?\d{2}|TP\s?\d{2}", _sentence(t, m.start(), m.end()))
            found("revision_prix", "prix révisables" + (f" ({idx.group(0)})" if idx else ""), m, extra={"revisable": True})
    m = re.search(r"(?i)p[ée]nalit[ée]s?", t)
    if m:
        found("penalites", "mentionnées", m)
    gs = list(re.finditer(r"(?i)(garantie de parfait ach[èe]vement[^.\n]*|garantie biennale[^.\n]*|garantie (?:de )?(?:reprise|fabricant)[^.\n]*|garantie\s+\d+\s+ans?)", t))
    if gs:
        out["garanties"] = {"value": "; ".join(g.group(0).strip() for g in gs[:4]), "text": "; ".join(g.group(0) for g in gs[:4]),
                            "status": "present", **source(gs[0].start(), gs[0].group(0))}
    m = re.search(r"(?i)livraison[^.\n]{0,80}", t)
    if m:
        found("livraison", m.group(0).strip(), m)
    m = re.search(r"(?i)r[ée]ception (des travaux|de chantier|contradictoire)[^.\n]*", t)
    if m:
        found("reception", m.group(0).strip(), m)

    for key, label in CLAUSES:
        if key not in out:
            out[key] = {"value": NC, "text": "", "status": "absent"}
        out[key]["label"] = label
        out[key]["provenance"] = "extrait" if out[key]["status"] != "absent" else "non_disponible"
    return {"clauses": out, "avertissement": AVERTISSEMENT}


class _TextPage:
    def __init__(self, text: str):
        self.number, self.text, self.lines, self.state = None, text, [], "texte"
