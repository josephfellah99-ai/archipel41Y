"""Extraction de texte et de tableaux depuis les formats bureautiques courants.

Formats : PDF natif, PDF scanné (OCR), JPG/PNG/TIFF/HEIC (OCR), XLSX, XLS, ODS, CSV, DOCX, ODT, RTF,
DOC (via LibreOffice si installé), TXT. Les archives ZIP sont dépliées par `expand_zip` ; les courriels .eml le
sont par le module des courriels (web/backend/app/services/courriel.py, 1.10). Chaque résultat indique la méthode
employée et les avertissements : rien n'est masqué à l'utilisateur.

Positions (analyse des marchés, phase 1) : chaque ligne de texte et chaque ligne de tableau garde sa place
dans le document, pour qu'un constat puisse renvoyer à l'endroit exact.
- PDF natif et OCR : `bbox` = (x0, y0, x1, y1) en fraction de la page, origine en haut à gauche ;
- tableur et CSV : feuille et numéro de ligne.
Chaque page a un état (natif, ocr, illisible, vide, tableur, texte) ; une page illisible est signalée une à une et
aucune valeur n'en est tirée par l'analyse des devis.
"""
from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import tempfile
import zipfile
import zlib
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED_EXT = {
    ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".heic", ".heif",
    ".xlsx", ".xlsm", ".xls", ".ods", ".csv", ".docx", ".doc", ".odt", ".rtf", ".txt", ".md", ".zip",
}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".heic", ".heif"}
# Lisibilité d'une page lue par OCR : en dessous de ce seuil de confiance moyenne des mots (0–1), ou avec moins de
# OCR_MIN_WORDS mots reconnus, la page est déclarée illisible et aucune valeur n'en est tirée.
OCR_MIN_CONFIDENCE = 0.55
OCR_MIN_WORDS = 4
# Formats stockés et prévisualisés mais sans extraction de texte (CAO / BIM)
BINARY_ONLY_EXT = {".dwg", ".dxf", ".ifc", ".pln", ".pla", ".rvt", ".skp", ".3dm"}


@dataclass
class Line:
    """Une ligne de texte et sa place sur la page (fractions 0–1, origine en haut à gauche)."""
    text: str
    bbox: tuple[float, float, float, float]
    confidence: float | None = None  # OCR : confiance moyenne des mots de la ligne (0–1)


@dataclass
class Page:
    number: int
    text: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)
    ocr: bool = False
    lines: list[Line] = field(default_factory=list)
    # Pour chaque tableau, la place de chaque ligne (même ordre que `tables`) : {"bbox": [...]} ou {"feuille": …, "ligne": n}
    table_rows: list[list[dict | None]] = field(default_factory=list)
    state: str = ""  # natif | ocr | illisible | vide | tableur | texte
    ocr_confidence: float | None = None
    note: str | None = None  # motif d'illisibilité

    @property
    def readable(self) -> bool:
        return self.state != "illisible"


@dataclass
class ExtractResult:
    filename: str
    pages: list[Page] = field(default_factory=list)
    method: str = ""
    ocr_used: bool = False
    warnings: list[str] = field(default_factory=list)
    status: str = "ok"  # ok|ocr|vide|non_supporte|erreur

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)

    @property
    def tables(self) -> list[tuple[int, list[list[str]]]]:
        return [(p.number, t) for p in self.pages for t in p.tables]

    @property
    def table_rows(self) -> list[list[dict | None]]:
        """Places des lignes de tableau, dans l'ordre de `tables`."""
        out = []
        for p in self.pages:
            for k in range(len(p.tables)):
                out.append(p.table_rows[k] if k < len(p.table_rows) else [])
        return out

    @property
    def unreadable_pages(self) -> list[int]:
        return [p.number for p in self.pages if p.state == "illisible"]

    def to_dict(self) -> dict:
        return {
            "filename": self.filename,
            "method": self.method,
            "ocr_used": self.ocr_used,
            "warnings": self.warnings,
            "status": self.status,
            "page_count": len(self.pages),
            "table_count": sum(len(p.tables) for p in self.pages),
            "pages": [{"page": p.number, "etat": p.state or None, "confiance_ocr": p.ocr_confidence, "note": p.note}
                      for p in self.pages],
            "pages_illisibles": self.unreadable_pages,
        }


# --------------------------------------------------------------------------- OCR
def find_tesseract(explicit: str | None = None) -> str | None:
    candidates = [explicit, os.environ.get("TESSERACT_CMD"), shutil.which("tesseract")]
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.environ.get("LOCALAPPDATA", "")):
            if base:
                candidates.append(os.path.join(base, "Tesseract-OCR", "tesseract.exe"))
    for c in candidates:
        if c and Path(c).exists():
            return c
    return None


def ocr_available(tesseract_cmd: str | None = None) -> bool:
    return find_tesseract(tesseract_cmd) is not None


def _ocr_image(img, tesseract_cmd: str | None) -> str:
    return _ocr_page(img, tesseract_cmd)[0]


def _ocr_page(img, tesseract_cmd: str | None) -> tuple[str, list[Line], float | None, int]:
    """OCR en une seule passe de Tesseract : le texte (identique à `image_to_string`, psm 6) et, du même calcul,
    la position et la confiance de chaque mot (sortie TSV), regroupés par ligne.
    Retourne (texte, lignes, confiance moyenne des mots 0–1, nombre de mots reconnus)."""
    import pytesseract
    from pytesseract import pytesseract as pt

    cmd = find_tesseract(tesseract_cmd)
    if not cmd:
        raise RuntimeError("OCR indisponible : Tesseract n'est pas installé sur ce poste.")
    pt.tesseract_cmd = cmd
    try:
        langs = pytesseract.get_languages(config="")
    except Exception:
        langs = []
    lang = "fra" if "fra" in langs else "eng"
    gray = img.convert("L")
    width, height = gray.size
    # psm 6 : bloc de texte uniforme — conserve mieux les lignes de tableaux de devis
    with pt.save(gray) as (temp_name, input_filename):
        pt.run_tesseract(input_filename=input_filename, output_filename_base=temp_name, extension="txt", lang=lang,
                         config="--psm 6 -c tessedit_create_tsv=1")
        text = Path(temp_name + ".txt").read_text(encoding="utf-8", errors="replace")
        tsv = Path(temp_name + ".tsv").read_text(encoding="utf-8", errors="replace")
        for ext in (".txt", ".tsv"):
            Path(temp_name + ext).unlink(missing_ok=True)
    groups: dict[tuple, list] = {}
    confs: list[float] = []
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
            continue
        try:
            left, top, w, h, conf = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9]), float(cols[10])
        except ValueError:
            continue
        groups.setdefault((cols[2], cols[3], cols[4]), []).append((left, top, w, h, conf, cols[11]))
        if conf >= 0:
            confs.append(conf)
    lines = []
    for words in groups.values():  # ordre de lecture de Tesseract (bloc, paragraphe, ligne)
        x0 = min(w[0] for w in words); y0 = min(w[1] for w in words)  # noqa: E702
        x1 = max(w[0] + w[2] for w in words); y1 = max(w[1] + w[3] for w in words)  # noqa: E702
        wc = [w[4] for w in words if w[4] >= 0]
        lines.append(Line(text=" ".join(w[5] for w in words),
                          bbox=(round(x0 / width, 4), round(y0 / height, 4), round(x1 / width, 4), round(y1 / height, 4)),
                          confidence=round(sum(wc) / len(wc) / 100, 3) if wc else None))
    mean = round(sum(confs) / len(confs) / 100, 3) if confs else None
    return text, lines, mean, len(confs)


def _set_ocr_state(pg: Page, mean: float | None, nwords: int) -> None:
    pg.ocr_confidence = mean
    if not pg.text.strip() or nwords == 0:
        pg.state, pg.note = "vide", "Aucun texte reconnu sur la page."
    elif nwords < OCR_MIN_WORDS or (mean is not None and mean < OCR_MIN_CONFIDENCE):
        pg.state = "illisible"
        pg.note = (f"Lecture trop incertaine (confiance moyenne {round((mean or 0) * 100)} %, {nwords} mot(s)) : "
                   "aucune valeur n'en est tirée. Vérifiez la page à l'écran ou fournissez un document plus net.")
    else:
        pg.state = "ocr"


# --------------------------------------------------------------------------- formats
def _clean_cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace("\n", " ").strip()


def _extract_pdf(path: Path, res: ExtractResult, tesseract_cmd: str | None) -> None:
    import pdfplumber

    res.method = "pdf-natif"
    ocr_pages = 0
    with pdfplumber.open(str(path)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text(layout=False) or ""
            W, H = float(page.width) or 1.0, float(page.height) or 1.0
            x_off, y_off = float(page.bbox[0]), float(page.bbox[1])

            def box(x0, top, x1, bottom):
                return (round((x0 - x_off) / W, 4), round((top - y_off) / H, 4), round((x1 - x_off) / W, 4), round((bottom - y_off) / H, 4))

            tables, table_rows = [], []
            try:
                # identique à page.extract_tables(), en gardant la place de chaque ligne
                for t in page.find_tables():
                    rows, places = [], []
                    for row, rb in zip(t.extract(), t.rows):
                        if row and any(c for c in row):
                            rows.append([_clean_cell(c) for c in row])
                            places.append({"bbox": list(box(*rb.bbox))} if rb.bbox else None)
                    if len(rows) >= 2:
                        tables.append(rows)
                        table_rows.append(places)
            except Exception as exc:  # tableaux mal formés
                res.warnings.append(f"Page {i} : détection de tableau impossible ({exc}).")
            pg = Page(number=i, text=text, tables=tables, table_rows=table_rows, state="natif")
            try:
                pg.lines = [Line(text=ln["text"], bbox=box(ln["x0"], ln["top"], ln["x1"], ln["bottom"]))
                            for ln in page.extract_text_lines(layout=False, strip=True, return_chars=False)]
            except Exception:  # la position n'est qu'un complément : son absence n'empêche pas la lecture
                pg.lines = []
            if len(text.strip()) < 25:
                # Page probablement scannée → OCR
                try:
                    from .pdfium_safe import PDFIUM_LOCK

                    with PDFIUM_LOCK:  # pdfplumber.to_image utilise pdfium : jamais en parallèle
                        img = page.to_image(resolution=300).original
                    pg.text, pg.lines, mean, nwords = _ocr_page(img, tesseract_cmd)
                    pg.ocr = True
                    _set_ocr_state(pg, mean, nwords)
                    ocr_pages += 1
                except Exception as exc:
                    if not text.strip():  # rien à lire, et impossible de savoir si la page est blanche
                        pg.state, pg.note = "illisible", f"Aucun texte natif et OCR impossible : {exc}"
                    res.warnings.append(f"Page {i} : aucun texte natif et OCR impossible — {exc}")
            res.pages.append(pg)
    if ocr_pages:
        res.ocr_used = True
        res.method = "pdf-ocr" if ocr_pages == len(res.pages) else "pdf-mixte"
        res.warnings.append(
            f"{ocr_pages} page(s) traitée(s) par OCR : vérifiez attentivement les montants extraits."
        )


def _extract_image(path: Path, res: ExtractResult, tesseract_cmd: str | None) -> None:
    from PIL import Image, ImageOps

    res.method = "image-ocr"
    if path.suffix.lower() in (".heic", ".heif") or res.filename.lower().endswith((".heic", ".heif")):
        _register_heif()
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)  # photo prise au téléphone : orientation de l'appareil
    if img.width < 1800:  # agrandir les petites images améliore nettement l'OCR
        ratio = 1800 / img.width
        img = img.resize((int(img.width * ratio), int(img.height * ratio)))
    text, lines, mean, nwords = _ocr_page(img, tesseract_cmd)
    pg = Page(number=1, text=text, ocr=True, lines=lines)
    _set_ocr_state(pg, mean, nwords)
    res.pages.append(pg)
    res.ocr_used = True
    res.warnings.append("Document image traité par OCR : vérifiez attentivement les montants extraits.")


def _extract_xlsx(path: Path, res: ExtractResult) -> None:
    import openpyxl

    res.method = "tableur-xlsx"
    # lecture en mémoire : le stockage par empreinte n'a pas d'extension de fichier
    wb = openpyxl.load_workbook(io.BytesIO(path.read_bytes()), data_only=True, read_only=True)
    for i, ws in enumerate(wb.worksheets, start=1):
        rows, places = [], []
        # en lecture seule, les lignes vides sont restituées : le rang est donc le numéro de ligne du tableur
        for n, row in enumerate(ws.iter_rows(min_row=1, values_only=True), start=1):
            cells = [_clean_cell(c) for c in row]
            if any(cells):
                rows.append(cells)
                places.append({"feuille": ws.title, "ligne": n})
        _sheet_page(res, i, ws.title, rows, places)
    wb.close()


def _sheet_page(res: ExtractResult, number: int, title: str, rows: list[list[str]], places: list[dict]) -> None:
    text = f"[Feuille : {title}]\n" + "\n".join(" | ".join(c for c in r if c) for r in rows)
    res.pages.append(Page(number=number, text=text, tables=[rows] if rows else [], table_rows=[places] if rows else [],
                          state="tableur"))


def _extract_xls(path: Path, res: ExtractResult) -> None:
    import xlrd

    res.method = "tableur-xls"
    book = xlrd.open_workbook(file_contents=path.read_bytes())
    for i, sh in enumerate(book.sheets(), start=1):
        rows, places = [], []
        for r in range(sh.nrows):
            cells = [_clean_cell(c) for c in sh.row_values(r)]
            if any(cells):
                rows.append(cells)
                places.append({"feuille": sh.name, "ligne": r + 1})
        _sheet_page(res, i, sh.name, rows, places)


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_csv(path: Path, res: ExtractResult) -> None:
    res.method = "csv"
    content = _decode(path.read_bytes())
    sample = content[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = ";" if sample.count(";") >= sample.count(",") else ","
    rows, places = [], []
    for n, r in enumerate(csv.reader(io.StringIO(content), delimiter=delim), start=1):
        cells = [_clean_cell(c) for c in r]
        if any(cells):
            rows.append(cells)
            places.append({"ligne": n})
    res.pages.append(Page(number=1, text="\n".join(" | ".join(r) for r in rows), tables=[rows] if rows else [],
                          table_rows=[places] if rows else [], state="tableur"))


def _extract_docx(path: Path, res: ExtractResult) -> None:
    import docx

    res.method = "docx"
    d = docx.Document(str(path))
    paras = [p.text for p in d.paragraphs if p.text.strip()]
    tables = []
    for t in d.tables:
        rows = []
        for row in t.rows:
            cells = []
            prev = None
            for c in row.cells:  # les cellules fusionnées sont répétées par python-docx
                if c._tc is prev:
                    continue
                prev = c._tc
                cells.append(_clean_cell(c.text))
            if any(cells):
                rows.append(cells)
        if rows:
            tables.append(rows)
    table_text = "\n".join(" | ".join(r) for t in tables for r in t)
    res.pages.append(Page(number=1, text="\n".join(paras) + ("\n" + table_text if table_text else ""), tables=tables,
                          state="texte"))


# --------------------------------------------------------------------------- OpenDocument, RTF, HEIC
_ODF = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
}
_MAX_REPEAT = 200  # une ligne ou une colonne « répétée 1 048 576 fois » ne sert qu'à styler le reste de la feuille


def _odf_content(path: Path):
    from defusedxml.ElementTree import fromstring  # XML venu de l'extérieur : entités externes refusées

    with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as zf:
        return fromstring(zf.read("content.xml"))


def _odf_text(el) -> str:
    """Texte d'un élément ODF : paragraphes, espaces (<text:s c="n"/>), tabulations et sauts de ligne compris."""
    t, tx = "{%s}" % _ODF["text"], _ODF["text"]
    out = [el.text or ""]
    for child in el:
        tag = child.tag
        if tag == t + "s":
            out.append(" " * int(child.get("{%s}c" % tx, "1")))
        elif tag == t + "tab":
            out.append("\t")
        elif tag == t + "line-break":
            out.append("\n")
        else:
            out.append(_odf_text(child))
        out.append(child.tail or "")
    return "".join(out)


def _odf_rows(table) -> tuple[list[list[str]], list[int]]:
    tb = "{%s}" % _ODF["table"]
    rows, numbers, n = [], [], 0
    for row in table.iter(tb + "table-row"):
        rrep = min(int(row.get(tb + "number-rows-repeated", "1")), _MAX_REPEAT)
        cells = []
        for cell in row:
            if cell.tag not in (tb + "table-cell", tb + "covered-table-cell"):
                continue
            crep = min(int(cell.get(tb + "number-columns-repeated", "1")), _MAX_REPEAT)
            value = " ".join(_odf_text(p) for p in cell if p.tag.endswith("}p") or p.tag.endswith("}h"))
            if not value.strip():  # valeur numérique sans texte affiché : on lit l'attribut office:value
                value = cell.get("{%s}value" % _ODF["office"], "") or ""
            cells.extend([_clean_cell(value)] * crep)
        while cells and not cells[-1]:
            cells.pop()
        for _ in range(rrep):
            n += 1
            if any(cells):
                rows.append(list(cells))
                numbers.append(n)
    return rows, numbers


def _extract_ods(path: Path, res: ExtractResult) -> None:
    res.method = "tableur-ods"
    root = _odf_content(path)
    tb = "{%s}" % _ODF["table"]
    for i, table in enumerate(root.iter(tb + "table"), start=1):
        title = table.get(tb + "name", f"Feuille {i}")
        rows, numbers = _odf_rows(table)
        _sheet_page(res, i, title, rows, [{"feuille": title, "ligne": n} for n in numbers])


def _extract_odt(path: Path, res: ExtractResult) -> None:
    res.method = "odt"
    root = _odf_content(path)
    t, tb = "{%s}" % _ODF["text"], "{%s}" % _ODF["table"]
    paras, tables = [], []
    in_table = {id(c) for tbl in root.iter(tb + "table") for c in tbl.iter()}
    for el in root.iter():
        if el.tag in (t + "p", t + "h") and id(el) not in in_table:
            txt = _odf_text(el).strip()
            if txt:
                paras.append(txt)
    for tbl in root.iter(tb + "table"):
        rows, _ = _odf_rows(tbl)
        if rows:
            tables.append(rows)
    table_text = "\n".join(" | ".join(r) for tb_ in tables for r in tb_)
    res.pages.append(Page(number=1, text="\n".join(paras) + ("\n" + table_text if table_text else ""), tables=tables,
                          state="texte"))


_RTF_SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer", "headerl", "headerr", "footerl",
             "footerr", "listtable", "listoverridetable", "rsidtbl", "generator", "themedata", "colorschememapping",
             "datastore", "latentstyles", "xmlnstbl", "mmathPr", "fldinst", "object", "bkmkstart", "bkmkend"}


def rtf_to_text(raw: str) -> tuple[str, list[list[list[str]]]]:
    """Texte et tableaux d'un document RTF (lecteur minimal sans dépendance : paragraphes, tabulations,
    caractères accentués \\'xx et \\uN, cellules \\cell et lignes \\row)."""
    import re as _re

    tok = _re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}\r\n]+)|[\r\n]+")
    stack: list[tuple[bool, int, str]] = []
    skip, uc, codepage = False, 1, "cp1252"
    out: list[str] = []
    cell: list[str] = []
    row: list[str] = []
    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    pending_skip = 0  # caractères de repli à ignorer après \uN
    in_row = False
    for m in tok.finditer(raw):
        word, arg, hexa, sym, brace, text = m.groups()
        if brace == "{":
            stack.append((skip, uc, codepage))
            continue
        if brace == "}":
            if stack:
                skip, uc, codepage = stack.pop()
            continue
        if sym == "*":
            skip = True
            continue
        if skip:
            continue
        target = cell if in_row else out
        if word:
            if word in _RTF_SKIP:
                skip = True
            elif word == "ansicpg" and arg:
                codepage = f"cp{arg}"
            elif word == "uc" and arg:
                uc = int(arg)
            elif word == "u" and arg:
                n = int(arg)
                target.append(chr(n + 65536 if n < 0 else n))
                pending_skip = uc
            elif word in ("par", "line"):
                if in_row:
                    cell.append(" ")
                else:
                    out.append("\n")
            elif word == "tab":
                target.append("\t")
            elif word == "intbl":
                in_row = True
            elif word == "cell":
                row.append(_clean_cell("".join(cell)))
                cell = []
            elif word == "row":
                if any(row):
                    current.append(row)
                row, cell, in_row = [], [], False
            elif word == "pard" and not row and current:
                tables.append(current)
                current = []
            elif word in ("emdash", "endash"):
                target.append("—" if word == "emdash" else "–")
            elif word in ("lquote", "rquote"):
                target.append("’")
            elif word in ("ldblquote", "rdblquote"):
                target.append("« " if word == "ldblquote" else " »")
            elif word == "bullet":
                target.append("•")
            continue
        if hexa:
            if pending_skip:
                pending_skip -= 1
                continue
            target.append(bytes([int(hexa, 16)]).decode(codepage, errors="replace"))
            continue
        if sym:
            if sym in "\\{}":
                target.append(sym)
            elif sym == "~":
                target.append("\u00a0")
            elif sym == "-":
                pass
            continue
        if text:
            if pending_skip:
                drop = min(pending_skip, len(text))
                text, pending_skip = text[drop:], pending_skip - drop
            target.append(text)
    if current:
        tables.append(current)
    body = "".join(out)
    body = "\n".join(ln.rstrip() for ln in body.splitlines())
    return body.strip(), tables


def _extract_rtf(path: Path, res: ExtractResult) -> None:
    res.method = "rtf"
    raw = path.read_bytes().decode("latin-1")  # RTF est en ASCII 7 bits ; les accents passent par \\'xx
    if not raw.lstrip().startswith("{\\rtf"):
        raise ValueError("Le fichier ne commence pas par l'en-tête RTF.")
    text, tables = rtf_to_text(raw)
    table_text = "\n".join(" | ".join(r) for t in tables for r in t)
    res.pages.append(Page(number=1, text=text + ("\n" + table_text if table_text else ""), tables=tables, state="texte"))


def heic_supported() -> bool:
    try:
        import pillow_heif  # noqa: F401
    except ImportError:
        return False
    return True


def _register_heif() -> None:
    """Les photos HEIC (iPhone) se lisent avec le module optionnel pillow-heif, s'il est installé sur le poste."""
    try:
        import pillow_heif
    except ImportError:
        raise RuntimeError("Photo HEIC : la lecture de ce format demande le module complémentaire pillow-heif, absent "
                           "de ce poste. Enregistrez la photo en JPEG (réglage « Le plus compatible » de l'iPhone) "
                           "ou faites installer pillow-heif.")
    pillow_heif.register_heif_opener()


def find_libreoffice(explicit: str | None = None) -> str | None:
    candidates = [explicit, shutil.which("soffice"), shutil.which("libreoffice")]
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            candidates.append(os.path.join(base, "LibreOffice", "program", "soffice.exe"))
    for c in candidates:
        if c and Path(c).exists():
            return c
    return None


def _extract_doc(path: Path, res: ExtractResult, libreoffice_cmd: str | None) -> None:
    soffice = find_libreoffice(libreoffice_cmd)
    if not soffice:
        res.status = "non_supporte"
        res.method = "doc"
        res.warnings.append(
            "Format Word 97-2003 (.doc) : installez LibreOffice sur ce poste ou enregistrez le fichier "
            "au format .docx pour permettre l'extraction."
        )
        return
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [soffice, "--headless", "--convert-to", "docx", "--outdir", tmp, str(path)],
            check=True, capture_output=True, timeout=180,
        )
        out = Path(tmp) / (path.stem + ".docx")
        _extract_docx(out, res)
    res.method = "doc-libreoffice"


def extract_document(path: str | Path, filename: str | None = None, *,
                     tesseract_cmd: str | None = None, libreoffice_cmd: str | None = None) -> ExtractResult:
    path = Path(path)
    filename = filename or path.name
    ext = Path(filename).suffix.lower()
    res = ExtractResult(filename=filename)
    try:
        if ext == ".pdf":
            _extract_pdf(path, res, tesseract_cmd)
        elif ext in IMAGE_EXT:
            _extract_image(path, res, tesseract_cmd)
        elif ext in (".xlsx", ".xlsm"):
            _extract_xlsx(path, res)
        elif ext == ".xls":
            _extract_xls(path, res)
        elif ext == ".ods":
            _extract_ods(path, res)
        elif ext == ".odt":
            _extract_odt(path, res)
        elif ext == ".rtf":
            _extract_rtf(path, res)
        elif ext == ".csv":
            _extract_csv(path, res)
        elif ext == ".docx":
            _extract_docx(path, res)
        elif ext == ".doc":
            _extract_doc(path, res, libreoffice_cmd)
        elif ext in (".txt", ".md"):
            res.method = "texte"
            res.pages.append(Page(number=1, text=_decode(path.read_bytes()), state="texte"))
        elif ext in BINARY_ONLY_EXT:
            res.method = "binaire"
            res.status = "non_supporte"
            res.warnings.append("Fichier CAO/BIM conservé et versionné ; pas d'extraction de texte pour ce format.")
            return res
        else:
            res.status = "non_supporte"
            res.warnings.append(f"Format {ext or 'inconnu'} non pris en charge pour l'extraction.")
            return res
    except RuntimeError as exc:
        res.status = "erreur"
        res.warnings.append(str(exc))
        return res
    except Exception as exc:
        res.status = "erreur"
        res.warnings.append(f"Erreur de lecture du fichier : {type(exc).__name__}: {exc}")
        return res
    for pg in res.pages:  # pages illisibles : signalées une à une
        if pg.state == "illisible" and pg.note and not any(w.startswith(f"Page {pg.number} illisible") for w in res.warnings):
            res.warnings.append(f"Page {pg.number} illisible : {pg.note}")
    if res.status == "ok":
        if not res.text.strip():
            res.status = "vide"
            res.warnings.append("Aucun texte exploitable n'a été trouvé dans ce document.")
        elif res.ocr_used:
            res.status = "ocr"
    return res


def _zip_name(info: zipfile.ZipInfo) -> str:
    """Nom d'une entrée ZIP : UTF-8 si l'archive le déclare, sinon encodage OEM de Windows (CP850 en France, puis CP437)."""
    if info.flag_bits & 0x800:
        return info.filename
    raw = info.filename.encode("cp437", "replace")
    for enc in ("utf-8", "cp850"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return info.filename


@dataclass
class ZipMember:
    """Fichier d'une archive dépliée par `open_zip`, lu seulement à la demande (`read`)."""

    name: str
    size: int
    _zf: zipfile.ZipFile = field(repr=False)
    _info: zipfile.ZipInfo = field(repr=False)

    def read(self) -> bytes:
        return self._zf.read(self._info)

    def verify(self) -> None:
        """Lit le fichier par blocs, sans le garder en mémoire, pour contrôler son intégrité (somme CRC-32, données
        compressées) : lève zipfile.BadZipFile si le fichier est altéré. Audit de mission (revue du cycle 2) : un fichier
        altéré n'était découvert qu'à sa lecture, après le contrôle de l'archive, et répondait par une erreur 500."""
        try:
            with _open_member(self._zf, self._info, self.name) as fh:
                while fh.read(1024 * 1024):
                    pass
        except (zlib.error, EOFError) as exc:
            raise zipfile.BadZipFile(f"données compressées illisibles pour « {self.name} » ({exc})") from exc


def _open_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, name: str):
    """Ouvre un fichier de l'archive ; un fichier chiffré (RuntimeError) ou compressé par une méthode non gérée
    (NotImplementedError) devient zipfile.BadZipFile, refusé par une 422 comme toute archive illisible (revue
    indépendante, phase 2 : ces deux cas répondaient par une erreur 500)."""
    try:
        return zf.open(info)
    except RuntimeError as exc:
        raise zipfile.BadZipFile(f"« {name} » est protégé par un mot de passe : archive non lisible") from exc
    except NotImplementedError as exc:
        raise zipfile.BadZipFile(f"« {name} » utilise une méthode de compression non gérée ({exc})") from exc


@contextmanager
def open_zip(path: str | Path, max_files: int = 200, max_total_mb: int = 500):
    """Déplie une archive ZIP (récursivement, deux niveaux) en protégeant contre les « zip bombs » et les chemins
    malveillants. Rend la liste des fichiers retenus, SANS lire leur contenu : chacun est lu à la demande, tant que le
    bloc `with` est ouvert (une archive incluse est recopiée sur disque temporaire, jamais gardée en mémoire).

    Audit de mission B16 : `expand_zip` gardait tous les contenus en mémoire ; une archive de quelques Mo très
    compressible occupait jusqu'à `max_total_mb` par envoi. Mêmes fichiers, même ordre et mêmes limites qu'avant."""
    members: list[ZipMember] = []
    total = 0
    limit = max_total_mb * 1024 * 1024
    with ExitStack() as stack:
        tmpdir = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="a41zip_")))

        def walk(zf: zipfile.ZipFile, prefix: str, depth: int):
            nonlocal total
            for info in zf.infolist():
                if info.is_dir():
                    continue
                name = _zip_name(info).replace("\\", "/")
                if name.startswith("__MACOSX/") or Path(name).name.startswith("."):
                    continue
                base = Path(name).name  # on ignore toute arborescence (pas de « ../ »)
                if info.file_size > limit:
                    continue
                total += info.file_size
                if total > limit or len(members) >= max_files:
                    raise ValueError("Archive trop volumineuse ou contenant trop de fichiers.")
                ext = Path(base).suffix.lower()
                if ext == ".zip" and depth < 2:
                    inner = tmpdir / f"{len(list(tmpdir.iterdir()))}.zip"
                    with _open_member(zf, info, prefix + base) as src, open(inner, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
                    walk(stack.enter_context(zipfile.ZipFile(inner)), prefix + Path(base).stem + "/", depth + 1)
                elif ext in SUPPORTED_EXT | BINARY_ONLY_EXT:
                    members.append(ZipMember(prefix + base, info.file_size, zf, info))

        walk(stack.enter_context(zipfile.ZipFile(str(path))), "", 0)
        yield members


def expand_zip(path: str | Path, max_files: int = 200, max_total_mb: int = 500) -> list[tuple[str, bytes]]:
    """Déplie une archive ZIP et rend [(nom, contenu)], tout en mémoire. Préférer `open_zip` (lecture à la demande)."""
    with open_zip(path, max_files, max_total_mb) as members:
        return [(m.name, m.read()) for m in members]
