"""Analyse structurée d'un devis de travaux (méthode déterministe).

Stratégie :
1. tableaux détectés (PDF, Excel, Word) → reconnaissance des colonnes par
   en-têtes (désignation, quantité, unité, PU, montant, TVA) ou par contenu ;
2. à défaut, lecture ligne à ligne du texte (PDF natif ou OCR) ;
3. repérage des totaux déclarés, délais, validité, conditions, exclusions,
   réserves et variantes.

Le statut d'une ligne distingue explicitement « exclu » (mention expresse
« non compris », « hors lot »…) d'une simple absence : une prestation absente
n'est jamais classée comme exclue ici.

Chaque ligne garde sa place dans le document (`location` : page et position, ou feuille et ligne du tableur)
et la provenance de chacune de ses valeurs (`provenance`). Les pages illisibles ne fournissent aucune valeur.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal

from .calc import compute_line
from .extract import ExtractResult
from .numbers import NUMBER_TOKEN, UNIT_PATTERN, fold, normalize_unit, parse_number

NUM = NUMBER_TOKEN
MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
          "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}


@dataclass
class ParsedLine:
    designation: str
    quantity: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    total_ht: float | None = None
    vat_rate: float | None = None
    status: str = "inclus"
    section: str | None = None
    code: str | None = None
    confidence: float = 0.8
    page: int | None = None
    raw: str | None = None
    reading: str | None = None  # « 4 × 890,00 = 3 560,00 ✓ » ou motif d'incertitude
    # Place dans le document : {"page": n, "bbox": [x0, y0, x1, y1]} (fractions 0–1) ou {"feuille": …, "ligne": n}
    location: dict | None = None
    # Provenance de chaque valeur : {"lecture": "tableau"|"texte"|"tableur"|"ocr"|"ia", "champs": {champ: code}}
    # codes : extrait | calcule | ia | confirme | estime | non_disponible (voir ai/analysis/observations.py)
    provenance: dict | None = None


@dataclass
class ParsedQuote:
    company_name: str | None = None
    siret: str | None = None
    reference: str | None = None
    quote_date: str | None = None
    validity_days: int | None = None
    delay_text: str | None = None
    delay_days: int | None = None
    payment_terms: str | None = None
    default_vat: float | None = None
    declared_ht: float | None = None
    declared_tva: float | None = None
    declared_ttc: float | None = None
    conditions: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    reserves: list[str] = field(default_factory=list)
    variants: list[str] = field(default_factory=list)
    lines: list[ParsedLine] = field(default_factory=list)
    method: str = "regles"
    confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)
    clauses: dict = field(default_factory=dict)  # clauses contractuelles sourcées (ai/analysis/clauses.py)
    pages: list[dict] = field(default_factory=list)  # état de chaque page (natif, ocr, illisible…)

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- utilitaires
def _f(v) -> float | None:
    return float(v) if v is not None else None


STATUS_PATTERNS = [
    ("exclu", re.compile(r"\b(non[\s-]compris|non[\s-]inclus|exclu(e|s|es)?|hors[\s-](lot|marche|prestation|offre)|"
                         r"a la charge (du|de la|des) (maitre d'ouvrage|client|moa|autres? lots?)|non chiffre|sans objet)\b")),
    # prestation comprise dans un autre poste de l'offre (ni exclue, ni absente : pas de montant propre)
    ("compris_ailleurs", re.compile(r"\b(compris|inclus|integre)e?s?\s+(dans|au|a|en)\s+(le\s+|la\s+)?(poste|article|prix|ligne)\b|"
                                    r"\bvoir\s+(poste|article|ligne)\b")),
    ("variante", re.compile(r"\bvariantes?\b")),
    ("optionnel", re.compile(r"\b(en option|option(nel(le)?)?|facultati(f|ve)|plus[\s-]value optionnelle)\b")),
    ("a_verifier", re.compile(r"\b(p\.?m\.?|pour memoire|a definir|a preciser|sur devis|selon besoin)\b")),
]


def detect_status(text: str) -> str | None:
    t = fold(text)
    for status, rx in STATUS_PATTERNS:
        if rx.search(t):
            return status
    return None


TOTAL_LINE_RX = re.compile(r"\b(sous[\s-]?total|total|montant\s+(global|total)|net a payer|t\.?v\.?a\.?|t\.?t\.?c\.?|report)\b")


def is_total_label(text: str) -> bool:
    t = fold(text).strip()
    return bool(TOTAL_LINE_RX.match(t)) or t.startswith(("total", "sous-total", "sous total", "tva", "montant ht", "montant ttc", "net a payer"))


def _date_from_text(text: str) -> str | None:
    m = re.search(r"(?:date|le|du|fait le|emis le|établi le|etabli le)\s*:?\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", text, re.I)
    if not m:
        m = re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d{2})\b", text)
    if m:
        dd, mm, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        yy = yy + 2000 if yy < 100 else yy
        try:
            return date(yy, mm, dd).isoformat()
        except ValueError:
            pass
    m = re.search(r"\b(\d{1,2})\s+(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+(20\d{2})", text, re.I)
    if m:
        try:
            return date(int(m.group(3)), MONTHS[fold(m.group(2))], int(m.group(1))).isoformat()
        except (ValueError, KeyError):
            pass
    return None


def _duration_days(n: int, unit: str) -> int:
    u = fold(unit)
    if u.startswith("sem"):
        return n * 7
    if u.startswith("mois"):
        return n * 30
    if "ouvr" in u:
        return round(n * 7 / 5)
    return n


# --------------------------------------------------------------------------- en-tête & pied de devis
def parse_header(text: str, q: ParsedQuote) -> None:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    head = lines[:25]
    legal = re.compile(r"\b(SARL|SAS|SASU|EURL|SA|SCOP|SNC|Entreprise|Ets\.?|[ÉE]tablissements|BTP|B[âa]timent)\b")
    head = [re.split(r"\s[-–]\s*(?:devis\b|document fictif)", ln, flags=re.I)[0].strip() for ln in head
            if not ln.lower().startswith("document fictif") and not ln.startswith("[Feuille") and ln.count(" | ") < 2]
    for ln in head:
        if legal.search(ln) and not re.search(r"devis|client|ma[iî]tre d", ln, re.I) and len(ln) < 90:
            q.company_name = re.split(r"\s[-–|]\s|\s{3,}|,\s*(?:capital|siret|si[eè]ge)", ln, flags=re.I)[0].strip()
            break
    if not q.company_name and head:
        for ln in head[:5]:
            if ln and not re.search(r"devis|page|date|n°", ln, re.I) and re.search(r"[A-Za-z]{3}", ln):
                q.company_name = ln[:120]
                break
    m = re.search(r"SIRE[TN]\s*:?\s*((?:\d[\s.]?){9,14})", text, re.I)
    if m:
        digits = re.sub(r"\D", "", m.group(1))
        q.siret = digits if len(digits) == 14 else None
    # référence de la pièce : devis, et aussi facture, avoir, situation ou bon de commande (pièces orientées vers les finances)
    m = re.search(r"(?:devis|facture|avoir|situation(?:\s+de\s+travaux)?|bon\s+de\s+commande)\s*(?:n[°o.]|num[ée]ro|r[ée]f(?:[ée]rence)?\.?)\s*:?\s*"
                  r"([A-Z0-9][\w\-/.]*\d[\w\-/.]*)", text, re.I)
    if m:
        q.reference = m.group(1).rstrip(".")
    q.quote_date = _date_from_text(text)
    m = re.search(r"validit[ée][^\n\d]{0,50}(\d{1,3})\s*(jours?|mois|semaines?)", text, re.I)
    if m:
        q.validity_days = _duration_days(int(m.group(1)), m.group(2))
    m = re.search(r"(d[ée]lai[^\n:]{0,40}|dur[ée]e (?:des|d'ex[ée]cution des) travaux)\s*:?\s*([^\n]{3,120})", text, re.I)
    if m:
        q.delay_text = (m.group(1) + " : " + m.group(2)).strip()[:300]
        m2 = re.search(r"(\d{1,3})\s*(jours?\s*ouvr[ée]s|jours?|semaines?|mois)", m.group(2), re.I)
        if m2:
            q.delay_days = _duration_days(int(m2.group(1)), m2.group(2))


def _amount_after(label_rx: str, text: str) -> Decimal | None:
    found = None
    for m in re.finditer(label_rx + rf"[^\d\n-]{{0,30}}({NUM})\s*(?:€|eur)?", text, re.I):
        v = parse_number(m.group(m.lastindex))
        if v is not None:
            found = v  # dernière occurrence = total général
    return found


def parse_totals(text: str, q: ParsedQuote) -> None:
    rates = re.findall(r"t\.?v\.?a\.?\s*(?:à|a|au taux de)?\s*\(?\s*(\d{1,2}(?:[.,]\d{1,2})?)\s*%", text, re.I)
    if rates:
        r = parse_number(rates[-1])
        q.default_vat = float(r) if r is not None else None
    ht = _amount_after(r"(?:total|montant)\s*(?:g[ée]n[ée]ral\s*|global\s*|des travaux\s*)?h\.?\s?t\.?(?!\w)", text)
    ttc = _amount_after(r"(?:total|montant|net)\s*(?:g[ée]n[ée]ral\s*|global\s*|[àa] payer\s*)?t\.?\s?t\.?\s?c\.?(?!\w)", text)
    tva = None
    for m in re.finditer(rf"(?:montant\s*(?:de\s*la\s*)?|total\s*)?t\.?v\.?a\.?(?:\s*(?:à|a|au taux de)?\s*\(?\s*\d{{1,2}}(?:[.,]\d{{1,2}})?\s*%\s*\)?)?[^\d\n%-]{{0,15}}({NUM})\s*(?:€|eur)?(?!\s*%)", text, re.I):
        v = parse_number(m.group(1))
        if v is not None and not (q.default_vat and v == Decimal(str(q.default_vat)) and "," not in m.group(1)):
            tva = v
    q.declared_ht, q.declared_tva, q.declared_ttc = _f(ht), _f(tva), _f(ttc)


SECTION_KEYS = {
    "exclusions": re.compile(r"^(exclusions?|prestations? non comprises?|non compris|ne sont pas compris|hors (lot|offre|prestations?))\b"),
    "reserves": re.compile(r"^(r[ée]serves?|sous r[ée]serves?|hypoth[eè]ses?)\b"),
    "conditions": re.compile(r"^(conditions?( g[ée]n[ée]rales| particuli[eè]res| de (paiement|r[eè]glement))?|modalit[ée]s|observations|remarques)\b"),
    "variants": re.compile(r"^(variantes?|options?( propos[ée]es)?)\s*:?\s*$"),
}


def parse_clauses(text: str, q: ParsedQuote) -> None:
    mode = None
    for raw in text.splitlines():
        ln = raw.strip().strip("•·-–*").strip()
        if not ln:
            continue
        f = fold(ln)
        switched = False
        for key, rx in SECTION_KEYS.items():
            if rx.match(f) and (":" in ln[:45] or len(ln.split()) <= 5) and len(ln) < 80:
                mode = key
                switched = True
                rest = ln.split(":", 1)[1].strip() if ":" in ln else ""
                if rest:
                    _add_clause(q, mode, rest)
                break
        if switched:
            continue
        if NUMBER_TAIL.search(ln) and not re.search(r"acompte|%|jours", f):
            mode = None if mode in ("variants",) else mode
        if mode and len(ln) > 3 and not is_total_label(ln):
            if re.match(r"^(total|lot|article|page)\b", f):
                mode = None
                continue
            _add_clause(q, mode, ln)
            continue
        if re.search(r"\b(acompte|conditions? de (paiement|r[eè]glement)|r[eè]glement|paiement|virement|[àa] r[ée]ception de facture|\d+ jours fin de mois)\b", f):
            if not q.payment_terms:
                q.payment_terms = ln[:300]
            elif ln not in q.payment_terms:
                q.payment_terms = (q.payment_terms + " ; " + ln)[:600]
        elif re.search(r"\bsous r[ée]serve\b|\br[ée]serve\b", f) and ln not in q.reserves:
            q.reserves.append(ln[:400])
        elif re.search(r"\b(r[ée]vision|actualisation) des prix\b|\bassurance\b|\bd[ée]cennale\b|\bp[ée]nalit[ée]s?\b", f):
            if ln not in q.conditions:
                q.conditions.append(ln[:400])


def _add_clause(q: ParsedQuote, mode: str, text: str) -> None:
    target = getattr(q, mode)
    text = text[:400]
    if text not in target:
        target.append(text)


# --------------------------------------------------------------------------- lignes (texte)
NUMBER_TAIL = re.compile(rf"({NUM})\s*(?:€|eur)?\s*$", re.I)
LINE_RX = re.compile(
    rf"^(?:(?P<code>(?:[A-Z]{{1,2}}[\s.]?)?\d{{1,2}}(?:\.\d{{1,3}}){{0,4}}\.?)\s+)?"
    rf"(?P<des>.+?)\s+"
    rf"(?:(?P<unit1>{UNIT_PATTERN})\.?\s+(?P<qty1>{NUM})|(?P<qty2>{NUM})\s+(?P<unit2>{UNIT_PATTERN})\.?|(?P<qty3>{NUM}))\s+"
    rf"(?P<pu>{NUM})\s*(?:€|eur)?\s+(?P<tot>{NUM})\s*(?:€|eur)?"
    rf"(?:\s+(?P<tva>\d{{1,2}}(?:[.,]\d{{1,2}})?)\s*%)?\s*$",
    re.I,
)
FORFAIT_RX = re.compile(
    rf"^(?:(?P<code>\d{{1,2}}(?:\.\d{{1,3}}){{0,4}}\.?)\s+)?(?P<des>.+?)\s+"
    rf"(?:(?P<unit>ft|fft|forfait|ens|ensemble|lot)\.?\s+(?:1\s+)?)?(?P<tot>\d{{1,3}}(?:[  .]\d{{3}})*,\d{{2}})\s*(?:€|eur)?\s*$",
    re.I,
)
HEADING_RX = re.compile(r"^(?:(lot|chapitre|titre|partie)\s*[\dA-Z]+\s*[-–:.]?\s*.+|(\d{1,2}(?:\.\d{1,2})?)\.?\s*[-–]?\s*[A-ZÉÈÀÂÎÔÛÇŒ][A-ZÉÈÀÂÎÔÛÇŒ '’/&,-]{3,})$")


_PIECE_RX = re.compile(r"^-?\d+(?:[.,]\d+)?$")
_UNIT_RX = re.compile(rf"^{UNIT_PATTERN}\.?$", re.I)
_NOISE_RX = re.compile(r"\b(siret|siren|capital|rcs|iban|bic|t[ée]l\.?|fax|e-?mail|www\.|code ape|tva intracom)\b|\b\d{5}\s+[A-Z][a-zé]+", re.I)


def _groupings(pieces: list[str], n: int):
    """Toutes les façons de regrouper des morceaux numériques en n nombres
    (un groupe ne peut se poursuivre que par des blocs de 3 chiffres : milliers)."""
    if n == 0:
        if not pieces:
            yield []
        return
    for k in range(1, len(pieces) - n + 2):
        head = pieces[:k]
        if k > 1:
            if not re.fullmatch(r"-?\d{1,3}", head[0]) or not all(re.fullmatch(r"\d{3}(?:[.,]\d+)?", h) for h in head[1:]):
                continue
            if any(re.search(r"[.,]", h) for h in head[1:-1]):
                continue
        for rest in _groupings(pieces[k:], n - 1):
            yield [" ".join(head)] + rest


_VAT_COLUMN = {Decimal("20"), Decimal("10"), Decimal("5.5"), Decimal("2.1")}


def _consistent(qty: Decimal, pu: Decimal, tot: Decimal) -> bool:
    return abs(qty * pu - tot) <= Decimal("0.05") + abs(tot) * Decimal("0.0005")


def split_tail(ln: str):
    """Analyse « désignation [unité] qté [unité] PU total [TVA %] » en gérant les
    espaces séparateurs de milliers. Retourne un dict ou None.

    Garde-fous contre la confusion des nombres :
    - les nombres techniques placés en fin de désignation (Uw 1,3 ; Ø 90 ; EI 30 ;
      année 2024…) sont rendus à la désignation au lieu d'être lus comme quantité ;
    - une dernière colonne égale à un taux de TVA français (20, 10, 5,5, 2,1) sans
      « % » est reconnue comme TVA si cela rend la ligne arithmétiquement cohérente ;
    - on retient en priorité un découpage où quantité × prix unitaire = montant ;
      à défaut la ligne est marquée « lecture incertaine »."""
    ln = re.sub(r"\s*€", "", ln)
    vat = None
    m = re.search(r"\s(\d{1,2}(?:[.,]\d{1,2})?)\s*%\s*$", ln)
    if m:
        vat = parse_number(m.group(1))
        ln = ln[: m.start()]
    toks = ln.split()
    pieces: list[str] = []
    piece_pos: list[int] = []
    unit = None
    unit_idx = None
    i = len(toks) - 1
    while i >= 0:
        t = toks[i]
        if _PIECE_RX.match(t):
            pieces.insert(0, t)
            piece_pos.insert(0, i)
        elif unit is None and _UNIT_RX.match(t) and pieces:
            unit, unit_idx = t, i
        else:
            break
        i -= 1
    first_des = i + 1
    if len(pieces) < 3 or first_des == 0:
        return None
    best = None
    # vat_opts : (pièces utilisées, taux lu en colonne)
    vat_opts = [(pieces, None)]
    if vat is None and len(pieces) >= 4:
        last = parse_number(pieces[-1])
        if last is not None and last in _VAT_COLUMN and "," not in pieces[-1].replace("5,5", "").replace("2,1", ""):
            vat_opts.append((pieces[:-1], last))
    for vi, (pcs, vcol) in enumerate(vat_opts):
        for drop in range(0, len(pcs) - 2):
            for g in _groupings(pcs[drop:], 3):
                qty, pu, tot = (parse_number(x) for x in g)
                if None in (qty, pu, tot) or qty <= 0:
                    continue
                ok = _consistent(qty, pu, tot)
                # priorité : cohérence, puis moins de nombres rendus à la désignation, puis sans TVA déduite
                cand = (ok, -drop, -vi, -len(g[0]), qty, pu, tot, drop, vcol)
                if best is None or cand[:4] > best[:4]:
                    best = cand
    if best is None:
        return None
    ok, _, _, _, qty, pu, tot, drop, vcol = best
    if vcol is not None:
        vat = vcol
    # Désignation = tokens jusqu'au premier nombre retenu (les nombres rendus y restent),
    # en retirant l'unité si elle se trouve dans la partie numérique retenue.
    cut = piece_pos[drop]
    des_toks = [t for k, t in enumerate(toks[:cut]) if k != unit_idx or unit_idx < first_des]
    if unit_idx is not None and unit_idx < cut and unit_idx >= first_des:
        # l'unité est entre un nombre rendu et la quantité : « Ø 90 ml 40 … » → unité conservée, retirée du libellé
        des_toks = [t for k, t in enumerate(toks[:cut]) if k != unit_idx]
    code = None
    if des_toks and re.fullmatch(r"(?:[A-Z]{1,2}[.]?)?\d{1,2}(?:\.\d{1,3}){0,4}\.?", des_toks[0]):
        code = des_toks[0].strip(".")
        des_toks = des_toks[1:]
    des = " ".join(des_toks).strip(" .:-")
    if not re.search(r"[A-Za-zÀ-ÿ]{3}", des):
        return None
    return {"code": code, "des": des, "qty": qty, "pu": pu, "tot": tot, "unit": unit, "vat": vat, "consistent": ok,
            "returned": pieces[:drop]}


def clean_ocr_line(raw: str) -> str:
    """Supprime les artefacts de grille (|, [, ]) et corrige les confusions courantes."""
    ln = re.sub(r"[|¦\[\]{}_]", " ", raw)
    ln = re.sub(r"(?<=\d)[oO](?=[\d,])", "0", ln)          # 1o0 → 100
    ln = re.sub(r"(?<=\d) ?, ?(?=\d{2}\b)", ",", ln)        # 3 900 ,00 → 3 900,00
    ln = re.sub(r"\bou(?=\s+\d+\.?\s+\d)", "u", ln)          # « u » lu « ou »
    ln = re.sub(r"\b(ft|u|ens|m2|m3|ml)\s+[LlI](?=\s+\d)", r"\1 1", ln)  # « 1 » lu « L »
    ln = re.sub(r"(?<=\d)\.(?=\s)", "", ln)                  # « 8. » → « 8 »
    ln = re.sub(r"\bm\s?[2²]\b", "m2", ln)
    ln = re.sub(r"\bm\s?[3³]\b", "m3", ln)
    return ln


def _space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def line_locator(page):
    """Retrouve, dans l'ordre de lecture, la position d'une ligne de texte de la page (deux lignes identiques,
    comme un poste répété, reçoivent chacune la leur)."""
    lines = [(_space(ln.text), ln) for ln in getattr(page, "lines", None) or []]
    cursor = 0

    def locate(raw: str) -> dict | None:
        nonlocal cursor
        key = _space(raw)
        if not key:
            return None
        for k in list(range(cursor, len(lines))) + list(range(0, cursor)):
            if lines[k][0] == key:
                cursor = k + 1
                return {"page": page.number, "bbox": list(lines[k][1].bbox)}
        return None

    return locate


def parse_text_lines(pages: list, ocr: bool) -> list[ParsedLine]:
    out: list[ParsedLine] = []
    section = None
    for page in pages:
        in_clauses = False
        locate = line_locator(page)
        for raw in page.text.splitlines():
            ln = clean_ocr_line(raw) if page.ocr else raw
            ln = re.sub(r"\s+", " ", ln).strip()
            if len(ln) < 4:
                continue
            f = fold(ln)
            if any(rx.match(f) for rx in SECTION_KEYS.values()) and len(ln.split()) <= 5:
                in_clauses = True
                continue
            if is_total_label(ln):
                continue
            if _NOISE_RX.search(ln):
                continue
            sp = split_tail(ln)
            if sp:
                in_clauses = False
                conf = 0.95 if sp["consistent"] else 0.45
                if ocr:
                    conf -= 0.15
                out.append(ParsedLine(
                    designation=sp["des"], quantity=_f(sp["qty"]), unit=normalize_unit(sp["unit"]),
                    unit_price=_f(sp["pu"]), total_ht=_f(sp["tot"]), vat_rate=_f(sp["vat"]),
                    status=detect_status(sp["des"]) or "inclus", section=section, code=sp["code"],
                    confidence=round(conf, 2), page=page.number, raw=raw.strip(), location=locate(raw),
                    reading=reading_trace(sp["qty"], sp["pu"], sp["tot"], sp["consistent"], sp.get("returned"))))
                continue
            m = FORFAIT_RX.match(ln)
            if m and not in_clauses and re.search(r"[A-Za-zÀ-ÿ]{4}", m.group("des")) and not re.search(r"capital|siret|tel|t[ée]l[ée]phone|iban|bic|rcs", f):
                des = m.group("des").strip(" .:-")
                out.append(ParsedLine(
                    designation=des, quantity=1.0 if m.group("unit") else None,
                    unit=normalize_unit(m.group("unit")) if m.group("unit") else None,
                    unit_price=_f(parse_number(m.group("tot"))) if m.group("unit") else None,
                    total_ht=_f(parse_number(m.group("tot"))), status=detect_status(des) or "inclus",
                    section=section, code=(m.group("code") or "").strip(" .") or None,
                    confidence=0.65 if not ocr else 0.5, page=page.number, raw=raw.strip(), location=locate(raw)))
                continue
            st = detect_status(ln)
            if st in ("exclu", "a_verifier", "optionnel", "variante") and not in_clauses and re.search(r"\b(compris|pm|p\.m\.|option|variante|charge)\b", f) and len(ln) < 160:
                # Poste cité sans prix (« Évacuation des gravats : non compris »)
                des = re.split(r"\s*[:\-–]\s*(?=non|pm|p\.m|en option|option|variante|a la charge|à la charge)", ln, maxsplit=1, flags=re.I)[0]
                out.append(ParsedLine(designation=des.strip(" .:-") or ln, status=st, section=section,
                                      confidence=0.6, page=page.number, raw=raw.strip(), location=locate(raw)))
                continue
            if HEADING_RX.match(ln) and len(ln) < 90 and not NUMBER_TAIL.search(ln):
                section = ln.strip(" :")
                in_clauses = False
    return out


# --------------------------------------------------------------------------- lignes (tableaux)
HEADER_KEYS = {
    "designation": ("designation", "libelle", "description", "prestation", "ouvrage", "nature des travaux", "intitule", "detail"),
    "quantity": ("qte", "qt", "quantite", "quant", "nombre"),
    "unit": ("u", "un", "unite", "unit"),
    "unit_price": ("pu", "p.u", "p.u.", "prix unitaire", "pu ht", "p.u. ht", "prix u", "prix unit", "pu h.t."),
    "total_ht": ("montant", "total", "prix total", "montant ht", "total ht", "montant h.t.", "prix ht", "mt ht"),
    "code": ("n°", "no", "ref", "reference", "code", "art", "article", "poste", "item", "num"),
    "vat_rate": ("tva", "taux tva", "% tva"),
}


def _header_map(row: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for idx, cell in enumerate(row):
        c = fold(cell).strip().strip(":").replace("  ", " ")
        if not c:
            continue
        for key, words in HEADER_KEYS.items():
            if key in mapping:
                continue
            if c in words or any(c.startswith(w) and len(w) > 2 for w in words):
                if key == "total_ht" and "unit" in c:
                    continue
                mapping[key] = idx
                break
    return mapping if "designation" in mapping and len(mapping) >= 2 else {}


def parse_tables(tables: list[tuple[int, list[list[str]]]], ocr: bool,
                 places: list[list[dict | None]] | None = None) -> list[ParsedLine]:
    out: list[ParsedLine] = []
    for t_index, (page_no, rows) in enumerate(tables):
        mapping: dict[str, int] = {}
        section = None
        row_places = places[t_index] if places and t_index < len(places) else []
        for r_index, row in enumerate(rows):
            place = row_places[r_index] if r_index < len(row_places) else None
            loc = ({"page": page_no, **place} if place and "bbox" in place else dict(place)) if place else None
            if not mapping:
                mapping = _header_map(row)
                continue
            get = lambda k: row[mapping[k]] if k in mapping and mapping[k] < len(row) else ""  # noqa: E731
            des = get("designation").strip()
            if not des or is_total_label(des):
                continue
            qty, pu, tot = parse_number(get("quantity")), parse_number(get("unit_price")), parse_number(get("total_ht"))
            text_cells = " ".join(c for i, c in enumerate(row) if i != mapping["designation"])
            if qty is None and pu is None and tot is None:
                st = detect_status(des + " " + text_cells)
                if st:
                    out.append(ParsedLine(designation=des, status=st, section=section, confidence=0.7,
                                          page=page_no, raw=" | ".join(row), code=get("code") or None, location=loc))
                elif re.search(r"\bcompris\b|\binclus\b", fold(text_cells)):
                    out.append(ParsedLine(designation=des, status="inclus", section=section, confidence=0.7,
                                          page=page_no, raw=" | ".join(row), code=get("code") or None, location=loc))
                else:
                    section = des[:200]
                continue
            computed, issues = compute_line(qty, pu, tot)
            conf = 0.97 if (qty is not None and pu is not None and tot is not None and not issues) else (0.6 if issues else 0.8)
            if ocr:
                conf -= 0.15
            vat = parse_number(get("vat_rate")) if "vat_rate" in mapping else None
            trace = reading_trace(qty, pu, tot, not issues, None) if None not in (qty, pu, tot) else None
            out.append(ParsedLine(reading=trace,
                designation=des, quantity=_f(qty), unit=normalize_unit(get("unit")), unit_price=_f(pu),
                total_ht=_f(tot), vat_rate=_f(vat), status=detect_status(des + " " + text_cells) or "inclus",
                section=section, code=(get("code") or "").strip() or None, confidence=round(conf, 2),
                page=page_no, raw=" | ".join(row), location=loc))
    return out


def reading_trace(qty, pu, tot, consistent: bool, returned) -> str:
    """Explique comment les nombres de la ligne ont été attribués."""
    from .calc import fr
    txt = f"Quantité {fr(qty, None)} × prix unitaire {fr(pu)} = {fr(qty * pu)} ; montant lu {fr(tot)}"
    txt += " — cohérent." if consistent else " — INCOHÉRENT : vérifier la lecture ou le calcul de l'entreprise."
    if returned:
        txt += " Nombre(s) « " + " ".join(returned) + " »" + " laissé(s) dans la désignation (caractéristique technique), pas lu(s) comme quantité."
    return txt


# --------------------------------------------------------------------------- point d'entrée
VALUE_FIELDS = ("designation", "quantity", "unit", "unit_price", "total_ht", "vat_rate")


def set_provenance(ln: ParsedLine, lecture: str, default_vat_used: bool = False) -> None:
    """Provenance de chaque valeur de la ligne : lue dans le document (« extrait », y compris par OCR, à vérifier
    tant qu'elle n'est pas confirmée), ou absente (« non disponible »). Aucune valeur n'est complétée ici."""
    code = "ia" if lecture == "ia" else "extrait"
    champs = {f: (code if getattr(ln, f) not in (None, "") else "non_disponible") for f in VALUE_FIELDS}
    prov = {"lecture": lecture, "champs": champs}
    if default_vat_used:
        prov["notes"] = {"vat_rate": "taux général lu en pied de devis"}
    if lecture == "ocr":
        prov["a_verifier"] = True
    ln.provenance = prov


def parse_quote(ex: ExtractResult) -> ParsedQuote:
    q = ParsedQuote()
    readable = [p for p in ex.pages if p.readable]
    # une page illisible ne fournit aucune valeur : ni ligne, ni total, ni clause
    text = "\n\n".join(p.text for p in readable if p.text) if len(readable) != len(ex.pages) else ex.text
    q.warnings.extend(ex.warnings)
    parse_header(text, q)
    parse_totals(text, q)
    parse_clauses(text, q)
    tables = [(p.number, t) for p in readable for t in p.tables]
    places = [(p.table_rows[k] if k < len(p.table_rows) else []) for p in readable for k in range(len(p.tables))]
    table_lines = parse_tables(tables, ex.ocr_used, places) if tables else []
    text_lines = parse_text_lines(readable, ex.ocr_used)
    # On retient la source la plus riche (tableaux structurés si disponibles). Un devis d'une seule ligne lue dans un
    # tableau (classeur d'une ligne) garde cette ligne quand le texte n'en donne pas davantage.
    if table_lines and len(table_lines) >= max(2 if len(text_lines) >= 2 else 1, int(len(text_lines) * 0.6)):
        q.lines, q.method = table_lines, "regles-tableaux"
    else:
        q.lines, q.method = text_lines, "regles-texte"
    if ex.ocr_used:
        q.method += "+ocr"
    if not q.lines:
        q.warnings.append("Aucune ligne de prix n'a été reconnue : saisissez ou corrigez les lignes manuellement, "
                          "ou relancez l'extraction avec l'assistant IA si un fournisseur est configuré.")
    if q.lines:
        q.confidence = round(sum(ln.confidence for ln in q.lines) / len(q.lines), 2)
    sheet = any(p.state == "tableur" for p in readable)
    for ln in q.lines:
        page = next((p for p in readable if p.number == ln.page), None)
        lecture = "ocr" if page is not None and page.ocr else ("tableur" if sheet else
                                                                 "tableau" if q.method.startswith("regles-tableaux") else "texte")
        used_default = ln.vat_rate is None and q.default_vat is not None
        if used_default:
            ln.vat_rate = q.default_vat
        set_provenance(ln, lecture, used_default)
    from ..analysis.clauses import analyze_contract

    q.clauses = analyze_contract(readable)
    q.pages = ex.to_dict()["pages"]
    if ex.unreadable_pages and not readable:
        q.warnings.append("Aucune page lisible : aucune valeur n'a été tirée de ce document.")
    return q
