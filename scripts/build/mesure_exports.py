"""1.12 — relevé objectif des exports produits (PDF, Excel, Word) : format de page, pagination, polices intégrées,
en-têtes et pieds, nombres réels dans Excel. Lecture seule.
    .venv/bin/python -I scripts/build/mesure_exports.py DOSSIER [DOSSIER…] > tests/reports/exports_charte_1.12.json"""
import io
import json
import re
import sys
import zipfile
from pathlib import Path


def pdf(p: Path) -> dict:
    from pypdf import PdfReader
    import pdfplumber

    r = PdfReader(str(p))
    fonts, non_emb = set(), set()
    for page in r.pages:
        for f in ((page.get("/Resources") or {}).get("/Font") or {}).values():
            f = f.get_object()
            name = str(f.get("/BaseFont"))
            fonts.add(name.split("+")[-1])
            d = f.get("/FontDescriptor")
            if d is None and f.get("/DescendantFonts"):
                d = f["/DescendantFonts"][0].get_object().get("/FontDescriptor")
            if d is None or not any(k in d.get_object() for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                non_emb.add(name)
    w, h = (float(x) for x in r.pages[0].mediabox[2:])
    fmt = {(595, 842): "A4", (842, 1191): "A3"}.get(tuple(sorted((round(w), round(h)))), f"{round(w)}×{round(h)} pt")
    with pdfplumber.open(str(p)) as doc:
        n = len(doc.pages)
        numerotees = sum(1 for i, pg in enumerate(doc.pages, 1) if f"Page {i} / {n}" in (pg.extract_text() or ""))
        hors_marge = sum(1 for pg in doc.pages for c in pg.chars if c["x1"] > pg.width - 10 or c["x0"] < 10)
    return {"format": fmt, "orientation": "paysage" if w > h else "portrait", "pages": n, "pages_numerotees": numerotees,
            "polices": sorted(fonts), "polices_non_integrees": sorted(non_emb), "caracteres_hors_marges": hors_marge}


def xlsx(p: Path) -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(str(p))
    out = []
    for ws in wb.worksheets:
        nums = sum(1 for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float)) and not isinstance(c.value, bool))
        euros = sum(1 for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float)) and "€" in (c.number_format or ""))
        textes_montants = sum(1 for row in ws.iter_rows() for c in row if isinstance(c.value, str) and re.match(r"^-?[\d  ]+,\d\d €$", c.value))
        out.append({"feuille": ws.title, "nombres": nums, "montants_formatés_€": euros, "montants_restés_texte": textes_montants,
                    "filtre": ws.auto_filter.ref or None, "volets_figés": ws.freeze_panes, "orientation": ws.page_setup.orientation,
                    "ajusté_largeur": ws.page_setup.fitToWidth == 1, "pied": ws.oddFooter.right.text or None})
    return {"feuilles": out}


def docx(p: Path) -> dict:
    import docx as d

    doc = d.Document(str(p))
    s = doc.sections[0]
    z = zipfile.ZipFile(str(p))
    pieds = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("word/footer"))
    return {"page_mm": [round(s.page_width.mm), round(s.page_height.mm)], "marges_mm": [round(s.left_margin.mm), round(s.right_margin.mm)],
            "en_tete": s.header.paragraphs[0].text if s.header.paragraphs else "", "numerotation": "NUMPAGES" in pieds,
            "styles_titres": sorted({p.style.name for p in doc.paragraphs if p.style.name.startswith(("Heading", "Title"))}),
            "sommaire": "TOC" in z.read("word/document.xml").decode()}


res = {}
for folder in sys.argv[1:]:
    for f in sorted(Path(folder).iterdir()):
        fn = {".pdf": pdf, ".xlsx": xlsx, ".docx": docx}.get(f.suffix)
        if fn:
            try:
                res[f"{Path(folder).name}/{f.name}"] = fn(f)
            except Exception as e:  # un fichier illisible est un résultat, pas une exception masquée
                res[f"{Path(folder).name}/{f.name}"] = {"erreur": f"{type(e).__name__}: {e}"}
json.dump(res, sys.stdout, ensure_ascii=False, indent=1)
