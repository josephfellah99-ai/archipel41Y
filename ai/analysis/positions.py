"""Contrôle des positions : le texte lu DANS la zone enregistrée correspond-il à la ligne extraite ?

Sert à la recette de la phase 1 et, plus tard, à vérifier une source avant de la montrer surlignée. La relecture est
indépendante de l'extraction :
- PDF natif : texte des caractères compris dans la zone (pdfplumber, recadrage) ;
- page scannée ou photo : nouvel OCR de la seule zone découpée dans l'image de la page ;
- tableur : cellules de la ligne indiquée de la feuille indiquée.
La correspondance se mesure en mots : part des mots de la ligne extraite retrouvés dans la zone relue.
"""
from __future__ import annotations

import io
import re
import unicodedata
from pathlib import Path

MARGIN = 0.004  # marge autour de la zone (fraction de page), pour les caractères posés sur le bord


def _words(text: str) -> list[str]:
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return [w for w in re.split(r"[^a-z0-9]+", t) if w]


def overlap(expected: str, read: str) -> float:
    """Part des mots attendus présents dans le texte relu (0–1)."""
    exp, got = _words(expected), set(_words(read))
    if not exp:
        return 0.0
    return sum(1 for w in exp if w in got) / len(exp)


def read_zone(path: str | Path, filename: str, location: dict, *, ocr: bool = False, tesseract_cmd: str | None = None) -> str:
    """Texte présent à l'endroit indiqué par `location` ({"page", "bbox"} ou {"feuille", "ligne"})."""
    path = Path(path)
    ext = Path(filename).suffix.lower()
    if "feuille" in location or ("ligne" in location and "bbox" not in location):
        return _read_sheet_row(path, ext, location)
    page_no, (x0, y0, x1, y1) = int(location["page"]), location["bbox"]
    box = (max(0.0, x0 - MARGIN), max(0.0, y0 - MARGIN), min(1.0, x1 + MARGIN), min(1.0, y1 + MARGIN))
    if ext == ".pdf":
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            page = pdf.pages[page_no - 1]
            if not ocr:
                W, H = float(page.width), float(page.height)
                ox, oy = float(page.bbox[0]), float(page.bbox[1])
                crop = page.crop((ox + box[0] * W, oy + box[1] * H, ox + box[2] * W, oy + box[3] * H), strict=False)
                return crop.extract_text() or ""
            from ai.document_analysis.pdfium_safe import PDFIUM_LOCK

            with PDFIUM_LOCK:
                img = page.to_image(resolution=300).original
    else:
        from PIL import Image, ImageOps

        img = ImageOps.exif_transpose(Image.open(path))
        if img.width < 1800:
            ratio = 1800 / img.width
            img = img.resize((int(img.width * ratio), int(img.height * ratio)))
    from ai.document_analysis.extract import _ocr_page

    w, h = img.size
    zone = img.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))
    return _ocr_page(zone, tesseract_cmd)[0]


def _read_sheet_row(path: Path, ext: str, location: dict) -> str:
    n = int(location["ligne"])
    if ext in (".xlsx", ".xlsm"):
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(path.read_bytes()), data_only=True, read_only=True)
        try:
            ws = wb[location["feuille"]]
            row = next(ws.iter_rows(min_row=n, max_row=n, values_only=True), ())
        finally:
            wb.close()
        return " ".join(str(c) for c in row if c is not None)
    if ext == ".csv":
        from ai.document_analysis.extract import _decode

        lines = _decode(path.read_bytes()).splitlines()
        return lines[n - 1] if 0 < n <= len(lines) else ""
    if ext == ".ods":
        from ai.document_analysis.extract import _ODF, _odf_content, _odf_rows

        tb = "{%s}" % _ODF["table"]
        for table in _odf_content(path).iter(tb + "table"):
            if table.get(tb + "name") == location.get("feuille"):
                rows, numbers = _odf_rows(table)
                return " ".join(rows[numbers.index(n)]) if n in numbers else ""
        return ""
    raise ValueError(f"Relecture d'une ligne de tableur non prévue pour le format {ext}.")


def verify(path: str | Path, filename: str, location: dict | None, expected: str, *, ocr: bool = False,
           threshold: float = 0.8) -> tuple[bool, float, str]:
    """(conforme, taux de mots retrouvés, texte relu) pour une ligne extraite et sa position."""
    if not location:
        return False, 0.0, ""
    read = read_zone(path, filename, location, ocr=ocr)
    score = overlap(expected, read)
    return score >= threshold, round(score, 3), read
