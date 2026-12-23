"""Exports PDF / XLSX / DOCX / CSV à partir d'un modèle de document commun — charte graphique 1.12.

Un rapport est une liste de blocs :
  {"type": "h1"|"h2"|"h3"|"p"|"bullets"|"kv"|"table"|"markdown"|"note"|"pagebreak"|"parties"|"totals"|"image", ...}
  image : {"data": PNG, "width_mm", "title" (facultatif, gardé avec l'image), "caption"}

Charte commune aux trois formats (1.12) :
  - encre noire et gris, un seul accent ; aucun aplat de couleur décoratif (économie d'encre) ;
  - typographie Inter intégrée au PDF (police de secours DejaVu Sans pour les rares signes absents) ; Arial en Word et Excel,
    présente sur tous les postes, pour que les documents restent modifiables tels quels ;
  - A4 portrait par défaut ; paysage dès qu'un tableau dépasse 7 colonnes ; A3 paysage au-delà de 12 ;
  - en-tête (marque, agence, mention de démonstration) et pied de page (titre, « Page n / N ») sur chaque page ;
  - tableaux : en-tête répété, filets fins, nombres alignés à droite, largeurs calculées pour ne jamais couper un mot de
    l'en-tête ; un tableau vide affiche « Aucune donnée » ;
  - Excel : montants, pourcentages et dates en vraies valeurs numériques (calculables), filtres, volets figés, mise en page
    d'impression (ajustée à la largeur, lignes de titre répétées, pagination) ; Word : styles de titres, sommaire
    automatique dès quatre titres, A4, marges de 20 mm, en-tête et pied de page.
Blocs « parties » (émetteur / destinataire côte à côte) et « totals » (totaux alignés à droite) : factures et avoirs.
"""
from __future__ import annotations

import csv
import io
import re
from contextvars import ContextVar
from datetime import datetime
from functools import lru_cache
from pathlib import Path

# --------------------------------------------------------------------------- charte
INK = "#1F2124"        # texte et filets forts
TEXT = "#2A2C2F"
MUTED = "#6B6E72"      # libellés, pieds de page
RULE = "#D6D6D2"       # filets fins
ACCENT = "#253A33"     # vert forêt de l'application : un seul accent (titre, filet d'appel)
DEMO = "#A5412F"       # mention « données de démonstration »
# anciens noms conservés (compatibilité des appelants éventuels)
FOREST, SAGE, BEIGE, IVORY, ANTHRACITE = ACCENT, MUTED, RULE, "#F8F7F2", INK
WORD_FONT = "Arial"
FONTS_DIR = Path(__file__).resolve().parent.parent / "data" / "fonts"
BRAND = "ARCHIPEL41"


def eur(v) -> str:
    if v is None or v == "":
        return "—"
    try:
        return f"{float(v):,.2f} €".replace(",", " ").replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def _md_to_blocks(md: str) -> list[dict]:
    blocks, bullets = [], []

    def flush():
        nonlocal bullets
        if bullets:
            blocks.append({"type": "bullets", "items": bullets})
            bullets = []

    for line in (md or "").splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        if s.startswith("### "):
            flush(); blocks.append({"type": "h3", "text": s[4:]})
        elif s.startswith("## "):
            flush(); blocks.append({"type": "h2", "text": s[3:]})
        elif s.startswith("# "):
            flush(); blocks.append({"type": "h2", "text": s[2:]})
        elif s.startswith(("- ", "* ", "• ")):
            bullets.append(s[2:])
        else:
            flush(); blocks.append({"type": "p", "text": s})
    flush()
    return blocks


def expand(blocks: list[dict]) -> list[dict]:
    out = []
    for b in blocks:
        if b["type"] == "markdown":
            out.extend(_md_to_blocks(b["text"]))
        else:
            out.append(b)
    return out


def _plain(v) -> str:
    return re.sub(r"\*\*", "", "" if v is None else str(v))


# --------------------------------------------------------------------------- reconnaissance des nombres (Excel, alignement)
_NUM_TXT = re.compile(r"^\s*([+-]?)\s*(\d{1,3}(?:[  \u202f]\d{3})+|\d+)(?:,(\d+))?\s*(€|%|\s€|\s%)?\s*$")
_DATE_TXT = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_DATETIME_TXT = re.compile(r"^(\d{2})/(\d{2})/(\d{4}) (\d{2}):(\d{2})(?::(\d{2}))?$")
EUR_FMT = '#,##0.00 "€";[Red]-#,##0.00 "€"'
PCT_FMT = '0" %";[Red]-0" %"'
PCT1_FMT = '0.0" %";[Red]-0.0" %"'


def parse_cell(v):
    """Texte affiché (« 26 000 000,00 € », « 65 % », « 03/12/2026 ») → (valeur, format Excel) ; sinon (v, None).
    Les pourcentages restent exprimés en points (65 et non 0,65) : la valeur lue dans la cellule est celle du rapport."""
    if not isinstance(v, str):
        return v, None
    m = _NUM_TXT.match(v)
    if m and not re.match(r"^0\d", v.strip()):  # « 01 », « 05 » : codes (lots, phases), jamais des nombres
        sign, ent, dec, unit = m.groups()
        n = float((sign or "") + re.sub(r"[  \u202f]", "", ent) + ("." + dec if dec else ""))
        unit = (unit or "").strip()
        if unit == "€":
            return n, EUR_FMT
        if unit == "%":
            return n, PCT1_FMT if dec else PCT_FMT
        return (n if dec else int(n)), ("#,##0.00" if dec else "#,##0")
    m = _DATE_TXT.match(v.strip())
    if m:
        try:
            return datetime(int(m[3]), int(m[2]), int(m[1])), "dd/mm/yyyy"
        except ValueError:
            return v, None
    m = _DATETIME_TXT.match(v.strip())  # « 09/12/2026 14:16:19 » (journaux) : une vraie date-heure, triable et filtrable
    if m:
        try:
            return datetime(int(m[3]), int(m[2]), int(m[1]), int(m[4]), int(m[5]), int(m[6] or 0)), \
                ("dd/mm/yyyy hh:mm:ss" if m[6] else "dd/mm/yyyy hh:mm")
        except ValueError:
            return v, None
    return v, None


def _is_numeric_text(v) -> bool:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return True
    if not isinstance(v, str) or not v.strip():
        return False
    s = re.sub(r"\*\*", "", v).strip()
    if re.match(r"^0\d+$", s):  # code (« 02 », « 007 ») : un texte, aligné à gauche
        return False
    return bool(_NUM_TXT.match(s)) or bool(re.match(r"^[+-]?\d[\d  ,.]*\s?(€|%|j|h|m²|m2)?$", s))


def numeric_columns(rows: list[list], ncols: int) -> list[bool]:
    """Une colonne est numérique si au moins 60 % de ses cellules non vides le sont (« — » compte comme vide)."""
    out = []
    for i in range(ncols):
        vals = [r[i] for r in rows[:400] if i < len(r) and r[i] not in (None, "", "—", "-")]
        out.append(bool(vals) and sum(_is_numeric_text(x) for x in vals) / len(vals) >= 0.6)
    return out


# --------------------------------------------------------------------------- polices PDF
@lru_cache(maxsize=1)
def _fonts() -> dict:
    """Enregistre Inter (latin, latin étendu) et DejaVu Sans ; repli sur Helvetica si un fichier manque."""
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    fams = [("A41", "Inter-latin-400.ttf", "Inter-latin-600.ttf"), ("A41X", "Inter-latin-ext-400.ttf", "Inter-latin-ext-600.ttf"),
            ("A41S", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf")]
    out = {"cover": [], "ok": False}
    try:
        for name, reg, bold in fams:
            r = TTFont(name, str(FONTS_DIR / reg))
            b = TTFont(name + "-Bold", str(FONTS_DIR / bold))
            pdfmetrics.registerFont(r)
            pdfmetrics.registerFont(b)
            for it, bo, fn in ((0, 0, name), (1, 0, name), (0, 1, name + "-Bold"), (1, 1, name + "-Bold")):
                addMapping(name, bo, it, fn)
            out["cover"].append((name, set(r.face.charToGlyph)))
        out["ok"] = True
    except Exception:  # police absente ou illisible : le document reste produit, avec les polices standard
        out["cover"] = []
    return out


def _font(bold: bool = False) -> str:
    if _fonts()["ok"]:
        return "A41-Bold" if bold else "A41"
    return "Helvetica-Bold" if bold else "Helvetica"


def _with_fallback(markup: str) -> str:
    """Entoure les caractères absents d'Inter latin d'une balise de police de secours (aucun glyphe manquant)."""
    cover = _fonts()["cover"]
    if not cover:
        return markup
    base = cover[0][1]
    out = []
    for tok in re.split(r"(<[^>]+>|&[#\w]+;)", markup):
        if not tok or tok.startswith("<") or (tok.startswith("&") and tok.endswith(";")):
            out.append(tok)
            continue
        run, run_font = "", None
        for ch in tok:
            cp = ord(ch)
            f = None if cp in base or cp < 32 else next((n for n, s in cover[1:] if cp in s), None)
            if f != run_font and run:
                out.append(run if run_font is None else f'<font face="{run_font}">{run}</font>')
                run = ""
            run_font = f
            run += ch
        if run:
            out.append(run if run_font is None else f'<font face="{run_font}">{run}</font>')
    return "".join(out)


_LONG = re.compile(r"\S{26,}")


# phase 6 : références cliquables (« A41-OBS-… » -> lien vers l'observation dans l'application), le temps d'un rendu
_LIENS: ContextVar[dict] = ContextVar("liens", default={})
_REF = re.compile(r"A41-OBS-[0-9A-F]{8}")


def _inline_rl(text: str) -> str:
    from xml.sax.saxutils import escape, quoteattr

    s = "" if text is None else str(text)
    # mots très longs (noms de fichiers, identifiants) : points de coupure après _ / . - pour ne jamais déborder
    s = _LONG.sub(lambda m: re.sub(r"([_/.\-])", "\\1\u200b", m.group(0)), s)
    t = escape(s)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![*\w])_(.+?)_(?![\w])", r"<i>\1</i>", t)
    liens = _LIENS.get()
    if liens:
        t = _REF.sub(lambda m: f'<a href={quoteattr(liens[m.group(0)])} color="{ACCENT}">{m.group(0)}</a>' if m.group(0) in liens
                     else m.group(0), t)
    return _with_fallback(t)


# --------------------------------------------------------------------------- PDF
def _page_size(blocks: list[dict], meta: dict):
    from reportlab.lib.pagesizes import A3, A4, landscape

    cols = max([len(b.get("columns") or []) for b in blocks if b["type"] == "table"] or [0])
    if meta.get("page") == "A3" or cols > 12:
        return landscape(A3)
    if meta.get("landscape") or cols > 7:
        return landscape(A4)
    return A4


def _col_widths(cols, rows, avail, given, font, bold, size):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    pad = 9
    n = len(cols)
    if given and len(given) == n and abs(sum(given) - 1) < 0.05:
        return [avail * w for w in given]
    mins, nats = [], []
    for i, c in enumerate(cols):
        words = re.split(r"\s+", _plain(c)) or [""]
        mn = max(stringWidth(w, bold, size) for w in words) + pad
        cells = [_plain(r[i]) for r in rows[:300] if i < len(r)]
        longest = max([stringWidth(x[:70], font, size) for x in cells] + [stringWidth(_plain(c), bold, size)]) + pad
        mins.append(max(mn, 28))
        nats.append(max(longest, mn))
    if sum(nats) <= avail:
        k = avail / sum(nats)
        return [w * k for w in nats]
    if sum(mins) >= avail:
        k = avail / sum(mins)
        return [w * k for w in mins]
    rest = avail - sum(mins)
    extra = [nats[i] - mins[i] for i in range(n)]
    tot = sum(extra) or 1
    return [mins[i] + rest * extra[i] / tot for i in range(n)]


def to_pdf(title: str, blocks: list[dict], meta: dict | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import Image as RLImage
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    meta = meta or {}
    blocks = expand(blocks)
    jeton = _LIENS.set(meta.get("liens") or {})
    size = _page_size(blocks, meta)
    W, H = size
    margin_x = 18 * mm
    avail = W - 2 * margin_x
    buf = io.BytesIO()
    F, FB = _font(), _font(True)
    ink, text, muted, rule, accent = (colors.HexColor(x) for x in (INK, TEXT, MUTED, RULE, ACCENT))
    base = ParagraphStyle("base", fontName=F, fontSize=9, leading=13, textColor=text, alignment=TA_LEFT)
    st = {
        "title": ParagraphStyle("t", parent=base, fontName=FB, fontSize=19, leading=23, textColor=ink, spaceAfter=1.5 * mm),
        "sub": ParagraphStyle("s", parent=base, fontSize=9.5, leading=13, textColor=muted, spaceAfter=0),
        "h1": ParagraphStyle("h1", parent=base, fontName=FB, fontSize=12.5, leading=16, textColor=ink),
        "h2": ParagraphStyle("h2", parent=base, fontName=FB, fontSize=11, leading=14, textColor=ink, spaceBefore=6 * mm,
                             spaceAfter=2 * mm, keepWithNext=1),
        "h3": ParagraphStyle("h3", parent=base, fontName=FB, fontSize=9.5, leading=12.5, textColor=ink, spaceBefore=3.5 * mm,
                             spaceAfter=1.2 * mm, keepWithNext=1),
        "p": ParagraphStyle("p", parent=base, spaceAfter=2 * mm),
        "li": ParagraphStyle("li", parent=base, leftIndent=4.5 * mm, firstLineIndent=-3.5 * mm, spaceAfter=1 * mm),
        "cell": ParagraphStyle("c", parent=base, fontSize=7.9, leading=10.2),
        "cellr": ParagraphStyle("cr", parent=base, fontSize=7.9, leading=10.2, alignment=TA_RIGHT),
        "head": ParagraphStyle("hd", parent=base, fontName=FB, fontSize=7.4, leading=9.4, textColor=ink),
        "headr": ParagraphStyle("hdr", parent=base, fontName=FB, fontSize=7.4, leading=9.4, textColor=ink, alignment=TA_RIGHT),
        "key": ParagraphStyle("k", parent=base, fontSize=7.9, leading=10.4, textColor=muted),
        "val": ParagraphStyle("v", parent=base, fontSize=8.8, leading=11.6, textColor=text),
        "note": ParagraphStyle("n", parent=base, fontSize=8.2, leading=11.4, textColor=muted),
        "empty": ParagraphStyle("e", parent=base, fontSize=8.2, leading=11, textColor=muted, spaceAfter=3 * mm),
        "party_t": ParagraphStyle("pt", parent=base, fontSize=7, leading=9, textColor=muted),
        "party": ParagraphStyle("pp", parent=base, fontSize=9, leading=12.4),
        "tot_k": ParagraphStyle("tk", parent=base, fontSize=8.8, leading=12, alignment=TA_RIGHT, textColor=muted),
        "tot_v": ParagraphStyle("tv", parent=base, fontSize=8.8, leading=12, alignment=TA_RIGHT),
        "tot_kb": ParagraphStyle("tkb", parent=base, fontName=FB, fontSize=10, leading=13, alignment=TA_RIGHT, textColor=ink),
        "tot_vb": ParagraphStyle("tvb", parent=base, fontName=FB, fontSize=10, leading=13, alignment=TA_RIGHT, textColor=ink),
    }
    agency = meta.get("agency") or ""
    stamp = datetime.now().strftime("%d/%m/%Y %H:%M")
    demo = bool(meta.get("demo"))

    def fit(s: str, font: str, size_: float, width: float) -> str:
        s = s or ""
        if stringWidth(s, font, size_) <= width:
            return s
        while s and stringWidth(s + "…", font, size_) > width:
            s = s[:-1]
        return s.rstrip() + "…"

    class NumberedCanvas(Canvas):
        """Pied de page « Page n / N » : le total n'est connu qu'à la fin, les pages sont donc dessinées en dernier."""

        def __init__(self, *a, **k):
            # police de départ du canevas : la nôtre, sinon Helvetica (non intégrée) figure dans chaque page
            # (le gabarit transmet initialFontName=None : setdefault ne suffit pas)
            k["initialFontName"] = k.get("initialFontName") or F
            k["initialFontSize"] = k.get("initialFontSize") or 9
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self.setFont(F, 7)
                self.setFillColor(muted)
                self.drawRightString(W - margin_x, 9 * mm, f"Page {self._pageNumber} / {total}")
                super().showPage()
            super().save()

    def decorate(canvas, doc):
        canvas.saveState()
        top = H - 11 * mm
        canvas.setFont(FB, 7)
        canvas.setFillColor(ink)
        canvas.drawString(margin_x, top, BRAND)
        brand_w = stringWidth(BRAND, FB, 7)
        right = fit(agency, F, 7, avail * 0.45)
        canvas.setFont(F, 7)
        canvas.setFillColor(muted)
        canvas.drawRightString(W - margin_x, top, right)
        if demo:
            canvas.setFont(FB, 6.6)
            canvas.setFillColor(colors.HexColor(DEMO))
            canvas.drawString(margin_x + brand_w + 5 * mm, top, "DONNÉES DE DÉMONSTRATION")
        canvas.setStrokeColor(ink)
        canvas.setLineWidth(0.6)
        canvas.line(margin_x, top - 2.4 * mm, W - margin_x, top - 2.4 * mm)
        # pied : filet fin, titre et date à gauche ; « Page n / N » à droite (NumberedCanvas)
        canvas.setStrokeColor(rule)
        canvas.setLineWidth(0.4)
        canvas.line(margin_x, 12.5 * mm, W - margin_x, 12.5 * mm)
        canvas.setFont(F, 7)
        canvas.setFillColor(muted)
        canvas.drawString(margin_x, 9 * mm, fit(f"{title} · édité le {stamp}", F, 7, avail - 30 * mm))
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=margin_x, rightMargin=margin_x, topMargin=20 * mm,
                            bottomMargin=18 * mm, title=title, author=agency or "Archipel41", creator="Archipel41",
                            subject=meta.get("subtitle") or "")
    el = [Paragraph(_inline_rl(title), st["title"])]
    if meta.get("subtitle"):
        el.append(Paragraph(_inline_rl(meta["subtitle"]), st["sub"]))
    def _ts(cmds):
        """Style de tableau : police de la charte d'abord (une cellule vide garderait sinon Helvetica, non intégrée)."""
        return TableStyle([("FONT", (0, 0), (-1, -1), F, 8.6)] + list(cmds))

    accent_rule = Table([[""]], colWidths=[24 * mm], rowHeights=[1])
    accent_rule.setStyle(_ts([("LINEABOVE", (0, 0), (-1, -1), 1.6, accent)]))
    accent_rule.hAlign = "LEFT"
    el += [Spacer(1, 3 * mm), accent_rule, Spacer(1, 5 * mm)]

    def cell_text(v):
        return "" if v is None else v

    for b in blocks:
        t = b["type"]
        if t == "h1":
            tb = Table([[Paragraph(_inline_rl(b["text"]), st["h1"])]], colWidths=[avail])
            tb.setStyle(_ts([("LINEABOVE", (0, 0), (-1, 0), 0.9, ink), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                    ("TOPPADDING", (0, 0), (-1, -1), 2.2 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 2 * mm)]))
            tb.keepWithNext = True
            el += [Spacer(1, 4 * mm), tb]
        elif t in ("h2", "h3", "p"):
            if str(b.get("text") or "").strip():
                el.append(Paragraph(_inline_rl(b["text"]), st[t]))
        elif t == "note":
            if not str(b.get("text") or "").strip():
                continue
            tb = Table([[Paragraph(_inline_rl(b["text"]), st["note"])]], colWidths=[avail])
            tb.setStyle(_ts([("LINEBEFORE", (0, 0), (0, -1), 1.4, accent), ("LEFTPADDING", (0, 0), (-1, -1), 3.2 * mm),
                                    ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
            el += [Spacer(1, 1.5 * mm), tb, Spacer(1, 3 * mm)]
        elif t == "bullets":
            for it in b["items"]:
                el.append(Paragraph("–&nbsp;&nbsp;" + _inline_rl(it), st["li"]))
        elif t == "kv":
            data = [[Paragraph(_inline_rl(k), st["key"]), Paragraph(_inline_rl(cell_text(v)), st["val"])] for k, v in b["items"]]
            if not data:
                continue
            tb = Table(data, colWidths=[avail * 0.3, avail * 0.7])
            tb.setStyle(_ts([("LINEABOVE", (0, 0), (-1, 0), 0.6, ink), ("LINEBELOW", (0, 0), (-1, -1), 0.25, rule),
                                    ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, -1), 0),
                                    ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6)]))
            el += [tb, Spacer(1, 4 * mm)]
        elif t == "parties":
            cells = []
            for side in ("left", "right"):
                head, lines = b.get(side) or ("", [])
                cells.append([Paragraph(_inline_rl(str(head).upper()), st["party_t"])] +
                             [Paragraph(_inline_rl(x), st["party"]) for x in lines if x])
            tb = Table([cells], colWidths=[avail * 0.5, avail * 0.5])
            tb.setStyle(_ts([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, -1), 0),
                                    ("LINEABOVE", (0, 0), (-1, 0), 0.6, ink), ("TOPPADDING", (0, 0), (-1, -1), 2.6 * mm)]))
            el += [tb, Spacer(1, 6 * mm)]
        elif t == "totals":
            items = b["items"]
            data = []
            for i, (k, v) in enumerate(items):
                strong = i == len(items) - 1
                data.append([Paragraph(_inline_rl(k), st["tot_kb" if strong else "tot_k"]),
                             Paragraph(_inline_rl(cell_text(v)), st["tot_vb" if strong else "tot_v"])])
            tb = Table(data, colWidths=[avail * 0.25, avail * 0.2], hAlign="RIGHT")
            tb.setStyle(_ts([("LINEBELOW", (0, 0), (-1, -2), 0.25, rule), ("LINEABOVE", (0, -1), (-1, -1), 0.9, ink),
                                    ("RIGHTPADDING", (-1, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2.4),
                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4)]))
            el += [Spacer(1, 2 * mm), tb, Spacer(1, 5 * mm)]
        elif t == "table":
            cols = b["columns"]
            rows = b.get("rows")
            if rows is None:
                rows = [[("" if v is None else (eur(v) if isinstance(v, float) else str(v))) for v in r] for r in b.get("raw_rows") or []]
            if not rows:
                # 1.12 : un tableau vide garde ses colonnes (on voit ce qui aurait été listé) et le dit sur une ligne pleine largeur
                cw = _col_widths(cols, [[""] * len(cols)], avail, b.get("widths"), F, FB, 7.9)
                data = [[Paragraph(_inline_rl(c), st["head"]) for c in cols],
                        [Paragraph(_inline_rl(b.get("empty") or "Aucune donnée pour cette rubrique."), st["empty"])] + [""] * (len(cols) - 1)]
                tb = Table(data, colWidths=cw)
                tb.setStyle(_ts([("LINEABOVE", (0, 0), (-1, 0), 0.9, ink), ("LINEBELOW", (0, 0), (-1, 0), 0.6, ink),
                                 ("LINEBELOW", (0, 1), (-1, 1), 0.25, rule), ("SPAN", (0, 1), (-1, 1)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("LEFTPADDING", (0, 0), (0, -1), 0)]))
                el += [tb, Spacer(1, 5 * mm)]
                continue
            num = numeric_columns(rows, len(cols))
            cw = _col_widths(cols, rows, avail, b.get("widths"), F, FB, 7.9)
            data = [[Paragraph(_inline_rl(c), st["headr" if num[i] else "head"]) for i, c in enumerate(cols)]]
            for row in rows:
                data.append([Paragraph(_inline_rl(cell_text(v)), st["cellr" if i < len(num) and num[i] else "cell"])
                             for i, v in enumerate(row)])
            tb = Table(data, colWidths=cw, repeatRows=1)
            style = [("LINEABOVE", (0, 0), (-1, 0), 0.9, ink), ("LINEBELOW", (0, 0), (-1, 0), 0.6, ink),
                     ("LINEBELOW", (0, 1), (-1, -1), 0.25, rule), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                     ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
                     ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                     ("LEFTPADDING", (0, 0), (0, -1), 0)]
            for (r, c, color) in b.get("cell_colors", []):
                style.append(("BACKGROUND", (c, r + 1), (c, r + 1), colors.HexColor(color)))
            tb.setStyle(_ts(style))
            el += [tb, Spacer(1, 5 * mm)]
        elif t == "pagebreak":
            el.append(PageBreak())
        elif t == "image":
            iw, ih = _png_size(b["data"])
            w = min(avail, (b.get("width_mm") or 170) * mm)
            h = w * ih / iw
            if h > H - 70 * mm:
                h = H - 70 * mm
                w = h * iw / ih
            parts = [Paragraph(_inline_rl(b["title"]), st["h3"])] if b.get("title") else []
            parts.append(RLImage(io.BytesIO(b["data"]), width=w, height=h))
            if b.get("caption"):
                parts.append(Paragraph(_inline_rl(b["caption"]), st["note"]))
            el += [KeepTogether(parts), Spacer(1, 4 * mm)]
    try:
        doc.build(el, onFirstPage=decorate, onLaterPages=decorate, canvasmaker=NumberedCanvas)
    finally:
        _LIENS.reset(jeton)
    return buf.getvalue()


def _png_size(data: bytes) -> tuple[int, int]:
    """Largeur et hauteur d'un PNG, lues dans son en-tête (IHDR)."""
    import struct

    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Image PNG attendue.")
    return struct.unpack(">II", data[16:24])


# --------------------------------------------------------------------------- DOCX
def to_docx(title: str, blocks: list[dict], meta: dict | None = None) -> bytes:
    import docx
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    meta = meta or {}
    blocks = expand(blocks)
    rgb = lambda h: RGBColor.from_string(h.lstrip("#"))  # noqa: E731
    d = docx.Document()
    sec = d.sections[0]
    size = _page_size(blocks, meta)
    sec.page_width, sec.page_height = Mm(round(size[0] / 72 * 25.4)), Mm(round(size[1] / 72 * 25.4))
    sec.orientation = WD_ORIENT.LANDSCAPE if size[0] > size[1] else WD_ORIENT.PORTRAIT
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Mm(20))
    sec.top_margin, sec.bottom_margin, sec.header_distance, sec.footer_distance = Mm(22), Mm(20), Mm(10), Mm(10)
    avail_mm = round(size[0] / 72 * 25.4) - 40

    def font(style, size_pt, bold=False, color=TEXT, space_before=0, space_after=4):
        style.font.name = WORD_FONT
        style.element.rPr.rFonts.set(qn("w:eastAsia"), WORD_FONT) if style.element.rPr is not None else None
        style.font.size = Pt(size_pt)
        style.font.bold = bold
        style.font.italic = False
        style.font.color.rgb = rgb(color)
        pf = style.paragraph_format
        pf.space_before, pf.space_after = Pt(space_before), Pt(space_after)

    font(d.styles["Normal"], 10, space_after=5)
    d.styles["Normal"].paragraph_format.line_spacing = 1.15
    font(d.styles["Title"], 22, True, INK, 0, 4)
    font(d.styles["Heading 1"], 15, True, INK, 16, 6)
    font(d.styles["Heading 2"], 12.5, True, INK, 14, 5)
    font(d.styles["Heading 3"], 10.5, True, INK, 10, 3)
    for name in ("Title", "Heading 1", "Heading 2", "Heading 3"):
        d.styles[name].paragraph_format.keep_with_next = True
    # le style Title de Word porte une bordure bleue : retirée
    tppr = d.styles["Title"].element.get_or_add_pPr()
    for bd in tppr.findall(qn("w:pBdr")):
        tppr.remove(bd)

    def field(par, instr):
        for kind, txt in (("begin", None), (None, instr), ("separate", None), (None, "1"), ("end", None)):
            r = par.add_run()
            if kind:
                fc = OxmlElement("w:fldChar")
                fc.set(qn("w:fldCharType"), kind)
                r._r.append(fc)
            elif txt == instr:
                it = OxmlElement("w:instrText")
                it.set(qn("xml:space"), "preserve")
                it.text = f" {instr} "
                r._r.append(it)
            else:
                r.text = txt

    def border(el_pr, tag, sides, sz=4, color=RULE):
        b = OxmlElement(tag)
        for s in sides:
            e = OxmlElement(f"w:{s}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), str(sz))
            e.set(qn("w:space"), "0")
            e.set(qn("w:color"), color.lstrip("#"))
            b.append(e)
        el_pr.append(b)

    def small(par, text_, color=MUTED, bold=False, size_pt=7.5):
        r = par.add_run(text_)
        r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(size_pt), bold, rgb(color), WORD_FONT
        return r

    # en-tête et pied de page
    hp = sec.header.paragraphs[0]
    small(hp, BRAND, INK, True)
    if meta.get("demo"):
        small(hp, "    DONNÉES DE DÉMONSTRATION", DEMO, True)
    hp.add_run("\t")
    small(hp, meta.get("agency") or "")
    hp.paragraph_format.tab_stops.add_tab_stop(Mm(avail_mm), alignment=2)
    border(hp._p.get_or_add_pPr(), "w:pBdr", ["bottom"], 4, INK)
    fp = sec.footer.paragraphs[0]
    small(fp, f"{title} · édité le {datetime.now():%d/%m/%Y}\t")
    fp.paragraph_format.tab_stops.add_tab_stop(Mm(avail_mm), alignment=2)
    small(fp, "Page ")
    field(fp, "PAGE")
    small(fp, " / ")
    field(fp, "NUMPAGES")
    for r in fp.runs:
        r.font.size, r.font.color.rgb, r.font.name = Pt(7.5), rgb(MUTED), WORD_FONT

    d.add_paragraph(title, style="Title")
    if meta.get("subtitle"):
        p = d.add_paragraph()
        small(p, meta["subtitle"], MUTED, size_pt=10)
    headings = [b for b in blocks if b["type"] in ("h1", "h2")]
    if len(headings) >= 4:
        p = d.add_paragraph()
        small(p, "SOMMAIRE", MUTED, True, 8)
        toc = d.add_paragraph()
        field(toc, 'TOC \\o "1-2" \\h \\z \\u')
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        d.settings.element.append(upd)

    def add_runs(par, text_):
        for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", str(text_))):
            run = par.add_run(part)
            run.bold = i % 2 == 1

    def tblpr(tb):
        pr = tb._tbl.tblPr
        for bd in pr.findall(qn("w:tblBorders")):
            pr.remove(bd)
        border(pr, "w:tblBorders", ["insideH", "bottom"], 2, RULE)

    def cell_par(cell, text_, bold=False, right=False, color=TEXT, size_pt=8.5):
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.space_before = Pt(1)
        if right:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = p.add_run(_plain(text_))
        r.font.size, r.font.bold, r.font.color.rgb = Pt(size_pt), bold, rgb(color)

    def shade(cell, hex_color):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), hex_color.lstrip("#"))
        tcPr.append(shd)

    def widths(tb, ws):
        for row in tb.rows:
            for i, w in enumerate(ws):
                row.cells[i].width = Mm(w)

    for b in blocks:
        t = b["type"]
        if t in ("h1", "h2", "h3"):
            d.add_heading(b["text"], {"h1": 1, "h2": 1, "h3": 2}[t] if not any(x["type"] == "h1" for x in blocks) else
                          {"h1": 1, "h2": 2, "h3": 3}[t])
        elif t == "p":
            if str(b.get("text") or "").strip():
                add_runs(d.add_paragraph(), b["text"])
        elif t == "note":
            if not str(b.get("text") or "").strip():
                continue
            p = d.add_paragraph()
            r = p.add_run(_plain(b["text"]))
            r.font.size, r.font.color.rgb = Pt(9), rgb(MUTED)
            p.paragraph_format.left_indent = Mm(3)
            border(p._p.get_or_add_pPr(), "w:pBdr", ["left"], 12, ACCENT)
        elif t == "bullets":
            for it in b["items"]:
                add_runs(d.add_paragraph(style="List Bullet"), it)
        elif t in ("kv", "totals"):
            if not b["items"]:
                continue
            tb = d.add_table(rows=0, cols=2)
            tblpr(tb)
            last = len(b["items"]) - 1
            for i, (k, v) in enumerate(b["items"]):
                cells = tb.add_row().cells
                strong = t == "totals" and i == last
                cell_par(cells[0], k, strong, t == "totals", MUTED if not strong else INK, 8.5)
                cell_par(cells[1], v, strong, t == "totals", TEXT if not strong else INK, 9)
            if t == "totals":
                tb.alignment = WD_TABLE_ALIGNMENT.RIGHT
                widths(tb, [50, 40])
            else:
                widths(tb, [avail_mm * 0.3, avail_mm * 0.7])
            d.add_paragraph()
        elif t == "parties":
            tb = d.add_table(rows=1, cols=2)
            tblpr(tb)
            for i, side in enumerate(("left", "right")):
                head, lines = b.get(side) or ("", [])
                c = tb.rows[0].cells[i]
                cell_par(c, str(head).upper(), True, False, MUTED, 7.5)
                for x in lines:
                    if x:
                        p = c.add_paragraph()
                        r = p.add_run(str(x))
                        r.font.size = Pt(9.5)
            d.add_paragraph()
        elif t == "table":
            cols = b["columns"]
            rows = b.get("rows")
            if rows is None:
                rows = [[("" if v is None else (eur(v) if isinstance(v, float) else str(v))) for v in r] for r in b.get("raw_rows") or []]
            if not rows:  # 1.12 : colonnes conservées, message sur une ligne fusionnée (comme le PDF et l'Excel)
                tb = d.add_table(rows=2, cols=len(cols))
                tblpr(tb)
                for i, c in enumerate(cols):
                    cell_par(tb.rows[0].cells[i], c, True, False, INK, 8)
                    border(tb.rows[0].cells[i]._tc.get_or_add_tcPr(), "w:tcBorders", ["top", "bottom"], 8, INK)
                m = tb.rows[1].cells[0].merge(tb.rows[1].cells[-1]) if len(cols) > 1 else tb.rows[1].cells[0]
                cell_par(m, b.get("empty") or "Aucune donnée pour cette rubrique.", False, False, MUTED, 8)
                d.add_paragraph()
                continue
            num = numeric_columns(rows, len(cols))
            tb = d.add_table(rows=1, cols=len(cols))
            tblpr(tb)
            hdr = tb.rows[0]
            trpr = hdr._tr.get_or_add_trPr()
            th = OxmlElement("w:tblHeader")
            th.set(qn("w:val"), "true")
            trpr.append(th)
            for i, c in enumerate(cols):
                cell_par(hdr.cells[i], c, True, num[i], INK, 8)
                border(hdr.cells[i]._tc.get_or_add_tcPr(), "w:tcBorders", ["top", "bottom"], 8, INK)
            for row in rows:
                cells = tb.add_row().cells
                for i, v in enumerate(row[:len(cols)]):
                    cell_par(cells[i], "" if v is None else v, False, num[i])
            for (r, c, color) in b.get("cell_colors", []):
                if r + 1 < len(tb.rows) and c < len(cols):
                    shade(tb.rows[r + 1].cells[c], color)
            if b.get("widths") and len(b["widths"]) == len(cols):
                widths(tb, [avail_mm * w for w in b["widths"]])
            d.add_paragraph()
        elif t == "pagebreak":
            d.add_page_break()
        elif t == "image":
            if b.get("title"):
                d.add_heading(_plain(b["title"]), 3)
            d.add_picture(io.BytesIO(b["data"]), width=Mm(min(avail_mm, b.get("width_mm") or 170)))
            if b.get("caption"):
                p = d.add_paragraph()
                r = p.add_run(_plain(b["caption"]))
                r.font.size, r.font.color.rgb = Pt(8.5), rgb(MUTED)
    d.core_properties.title = title
    d.core_properties.author = meta.get("agency") or "Archipel41"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- XLSX / CSV
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_NUMBER = re.compile(r"^[+-]?\d[\d\s.,]*(%|€| €)?$")


def safe_cell(v):
    """Audit 1.9 — injection de formules : un texte saisi par un utilisateur (« =HYPERLINK(…) », « +cmd… ») ne doit pas devenir
    une formule à l'ouverture dans Excel. Il est précédé d'une apostrophe, comme le recommande l'OWASP ; les nombres
    (« -12,5 », « +3 % ») restent intacts. Les valeurs numériques Python ne sont pas concernées."""
    if isinstance(v, str) and v.startswith(_FORMULA_START) and not _NUMBER.match(v):
        return "'" + v
    return v


def to_xlsx(title: str, blocks: list[dict], meta: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties

    meta = meta or {}
    blocks = expand(blocks)
    wb = Workbook()
    ws = wb.active
    ws.title = "Rapport"
    thin, strong = Side(style="thin", color=RULE.lstrip("#")), Side(style="medium", color=INK.lstrip("#"))
    f_title = Font(name=WORD_FONT, bold=True, size=15, color=INK.lstrip("#"))
    f_head = Font(name=WORD_FONT, bold=True, size=10, color=INK.lstrip("#"))
    f_body = Font(name=WORD_FONT, size=10, color=TEXT.lstrip("#"))
    f_muted = Font(name=WORD_FONT, size=9, color=MUTED.lstrip("#"))
    f_h = Font(name=WORD_FONT, bold=True, size=12, color=INK.lstrip("#"))
    head_fill = PatternFill("solid", fgColor="F2F1EC")  # très clair : en-tête repérable à l'écran, quasi sans encre
    tables_on: dict[str, list[tuple[int, int, int]]] = {}  # feuille → [(ligne d'en-tête, dernière ligne, nb colonnes)]
    formulas: list = []

    def head_block(sheet):
        sheet.append([title])
        sheet.cell(sheet.max_row, 1).font = f_title
        if meta.get("subtitle"):
            sheet.append([meta["subtitle"]])
            sheet.cell(sheet.max_row, 1).font = f_muted
        if meta.get("demo"):
            sheet.append(["DONNÉES DE DÉMONSTRATION"])
            sheet.cell(sheet.max_row, 1).font = Font(name=WORD_FONT, bold=True, size=9, color=DEMO.lstrip("#"))

    def put(sheet, values, font=f_body):
        sheet.append([safe_cell(v) for v in values])
        r = sheet.max_row
        for i, v in enumerate(values, start=1):
            c = sheet.cell(r, i)
            c.font = font
            val, fmt = parse_cell(c.value) if isinstance(c.value, str) and not str(c.value).startswith("'") else (c.value, None)
            if fmt:
                c.value, c.number_format = val, fmt
                c.alignment = Alignment(horizontal="right", vertical="top")
            else:
                c.alignment = Alignment(vertical="top", wrap_text=isinstance(c.value, str) and len(c.value) > 40)
            if liens and isinstance(c.value, str) and c.value in liens:  # phase 6 : référence d'observation cliquable
                c.hyperlink = liens[c.value]
                c.font = Font(name=WORD_FONT, size=10, color=ACCENT.lstrip("#"), underline="single")
        return r

    liens = meta.get("liens") or {}
    head_block(ws)
    tables = [b for b in blocks if b["type"] == "table"]
    for b in blocks:
        if b["type"] == "table" and len(tables) > 1 and b.get("sheet"):
            ws = wb.create_sheet(re.sub(r"[\[\]:*?/\\]", " ", b["sheet"])[:30])
        if b["type"] in ("h1", "h2", "h3"):
            ws.append([])
            ws.append([b["text"]])
            ws.cell(ws.max_row, 1).font = f_h
        elif b["type"] in ("p", "note"):
            if str(b.get("text") or "").strip():
                ws.append([safe_cell(_plain(b["text"]))])
                ws.cell(ws.max_row, 1).font = f_muted if b["type"] == "note" else f_body
        elif b["type"] == "bullets":
            for it in b["items"]:
                ws.append(["• " + _plain(it)])
                ws.cell(ws.max_row, 1).font = f_body
        elif b["type"] in ("kv", "totals"):
            for k, v in b["items"]:
                r = put(ws, [_plain(k), _plain(v)])
                ws.cell(r, 1).font = f_muted
        elif b["type"] == "parties":
            for side in ("left", "right"):
                head, lines = b.get(side) or ("", [])
                put(ws, [head, " · ".join(x for x in lines if x)])
        elif b["type"] == "image":
            from openpyxl.drawing.image import Image as XLImage

            if b.get("title"):
                ws.append([safe_cell(_plain(b["title"]))])
                ws.cell(ws._current_row, 1).font = f_head
            img = XLImage(io.BytesIO(b["data"]))
            k = min(1.0, 900 / img.width)
            img.width, img.height = int(img.width * k), int(img.height * k)
            ws.append([None])
            ws.add_image(img, f"A{ws._current_row + 1}")
            for _ in range(img.height // 20 + 2):  # lignes de 20 px réservées sous l'image
                ws.append([None])
            if b.get("caption"):
                ws.append([safe_cell(_plain(b["caption"]))])
                ws.cell(ws._current_row, 1).font = f_muted
        elif b["type"] == "table":
            ws.append([])
            cols = b["columns"]
            ws.append([_plain(c) for c in cols])
            hr = ws.max_row
            raw = b.get("raw_rows") or b.get("rows") or []
            num = numeric_columns(b.get("rows") or raw, len(cols))
            for i in range(1, len(cols) + 1):
                c = ws.cell(hr, i)
                c.font, c.fill = f_head, head_fill
                c.border = Border(top=strong, bottom=strong)
                c.alignment = Alignment(wrap_text=True, vertical="bottom", horizontal="right" if num[i - 1] else "left")
            if not raw:
                ws.append([b.get("empty") or "Aucune donnée pour cette rubrique."])
                ws.cell(ws.max_row, 1).font = f_muted
                continue
            for row in raw:
                r = put(ws, [_plain(v) if isinstance(v, str) else v for v in row])
                for i in range(1, len(cols) + 1):
                    ws.cell(r, i).border = Border(bottom=thin)
            last = ws.max_row
            for (r, ci, color) in b.get("cell_colors", []):
                ws.cell(hr + 1 + r, ci + 1).fill = PatternFill("solid", fgColor=color.lstrip("#"))
            for i, fmt in enumerate(b.get("number_formats") or []):
                if fmt:
                    fmt = EUR_FMT if "€" in fmt else fmt
                    for r in range(hr + 1, last + 1):
                        ws.cell(r, i + 1).number_format = fmt
                        ws.cell(r, i + 1).alignment = Alignment(horizontal="right", vertical="top")
            if b.get("total_row"):
                ws.append(["Total"])
                tr = ws.max_row
                ws.cell(tr, 1).font = f_head
                for i in range(2, len(cols) + 1):
                    if num[i - 1]:
                        col = get_column_letter(i)
                        formulas.append((ws, tr, i, f"=SUM({col}{hr + 1}:{col}{last})", ws.cell(last, i).number_format))
                    ws.cell(tr, i).border = Border(top=strong)
                ws.cell(tr, 1).border = Border(top=strong)
            tables_on.setdefault(ws.title, []).append((hr, last, len(cols)))

    for sheet in wb.worksheets:
        # audit 1.9 : aucun export ne produit de formule à partir d'un texte saisi ; un « = » saisi reste du texte
        for row in sheet.iter_rows():
            for c in row:
                if c.data_type == "f":
                    c.data_type = "s"
        # largeurs : d'après le contenu (titres de feuille exclus), bornées
        for col in range(1, sheet.max_column + 1):
            L = get_column_letter(col)
            lens = [len(str(c.value)) if not isinstance(c.value, (int, float)) else 14 for c in sheet[L][3:] if c.value is not None]
            w = max(lens or [10])
            sheet.column_dimensions[L].width = min(55, max(10, w * 1.05 + 2))
        tl = tables_on.get(sheet.title) or []
        if tl:
            hr, last, n = max(tl, key=lambda x: x[1] - x[0])
            sheet.auto_filter.ref = f"A{hr}:{get_column_letter(n)}{last}"
            if len(tl) == 1:
                sheet.freeze_panes = sheet.cell(hr + 1, 1)
                sheet.print_title_rows = f"{hr}:{hr}"
        ncols = sheet.max_column
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A3 if ncols > 12 else sheet.PAPERSIZE_A4
        sheet.page_setup.orientation = "landscape" if ncols > 6 else "portrait"
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.page_margins.left = sheet.page_margins.right = 0.6
        sheet.page_margins.top = sheet.page_margins.bottom = 0.75
        sheet.print_options.horizontalCentered = False
        sheet.oddHeader.left.text = BRAND + (" · DONNÉES DE DÉMONSTRATION" if meta.get("demo") else "")
        sheet.oddHeader.right.text = (meta.get("agency") or "")[:80]
        sheet.oddFooter.left.text = title[:100]
        sheet.oddFooter.right.text = "Page &P / &N"
        for hf in (sheet.oddHeader.left, sheet.oddHeader.right, sheet.oddFooter.left, sheet.oddFooter.right):
            hf.size, hf.font = 8, "Arial"
        sheet.sheet_view.showGridLines = False
    # formules de total : posées après le contrôle anti-injection, références contrôlées par l'application
    for sheet, r, ci, f, fmt in formulas:
        c = sheet.cell(r, ci)
        c.value, c.number_format, c.font = f, fmt or "#,##0.00", f_head
        c.alignment = Alignment(horizontal="right")
    wb.properties.title = title
    wb.properties.creator = meta.get("agency") or "Archipel41"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(title: str, blocks: list[dict], meta: dict | None = None) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    tables = [b for b in expand(blocks) if b["type"] == "table"]
    if not tables:
        w.writerow([safe_cell(title)])
        for b in expand(blocks):
            if b["type"] in ("p", "h2", "h3"):
                w.writerow([safe_cell(b["text"])])
    for b in tables:
        w.writerow([safe_cell(c) for c in b["columns"]])
        for row in b.get("raw_rows") or b.get("rows") or []:
            w.writerow([("" if v is None else (f"{v}".replace(".", ",") if isinstance(v, float) else safe_cell(re.sub(r"\*\*", "", str(v))))) for v in row])
        w.writerow([])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM : ouverture correcte dans Excel


RENDERERS = {"pdf": (to_pdf, "application/pdf"),
             "docx": (to_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
             "xlsx": (to_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
             "csv": (to_csv, "text/csv; charset=utf-8")}


class UnsupportedFormat(ValueError):
    """Format d'export demandé inconnu : erreur de saisie (422), jamais une erreur serveur."""


def render(fmt: str, title: str, blocks: list[dict], meta: dict | None = None) -> tuple[bytes, str]:
    if fmt not in RENDERERS:
        raise UnsupportedFormat(f"Format d'export non pris en charge : {str(fmt)[:20]} (formats : {', '.join(sorted(RENDERERS))}).")
    fn, mime = RENDERERS[fmt]
    return fn(title, blocks, meta), mime
