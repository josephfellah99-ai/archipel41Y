"""1.12 — charte commune des exports PDF / Excel / Word, vérifiée sur des documents réels produits par l'application :
rapport de synthèse, comparatif des offres, facture d'honoraires, bordereau de transmission, journal d'activité.

Contrôles : polices intégrées au PDF, pagination « Page n / N », aucun texte superposé dans le pied de page, mots d'en-tête de
tableau jamais coupés, tableau vide signalé ; Excel : montants et pourcentages en nombres, filtres, mise en page d'impression,
aucune formule issue d'un texte saisi ; Word : A4, marges, en-tête et pied de page avec numérotation, styles de titres.
Si A41_EXPORTS_DIR est défini, les fichiers produits y sont déposés (exemples réels à contrôler à l'œil).
"""
import io
import os
import re
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import DEMO, new_agency

OUT = os.environ.get("A41_EXPORTS_DIR")


def keep(name: str, data: bytes) -> bytes:
    if OUT:
        Path(OUT).mkdir(parents=True, exist_ok=True)
        (Path(OUT) / name).write_bytes(data)
    return data


def pdf_checks(data: bytes) -> list[str]:
    """Polices toutes intégrées, pied « Page n / N » sur chaque page ; renvoie le texte des pages."""
    import pdfplumber
    from pypdf import PdfReader

    assert data[:4] == b"%PDF"
    r = PdfReader(io.BytesIO(data))
    for page in r.pages:
        fonts = (page.get("/Resources") or {}).get("/Font") or {}
        for f in fonts.values():
            f = f.get_object()
            desc = f.get("/FontDescriptor")
            if desc is None and f.get("/DescendantFonts"):
                desc = f["/DescendantFonts"][0].get_object().get("/FontDescriptor")
            assert desc is not None and any(k in desc.get_object() for k in ("/FontFile", "/FontFile2", "/FontFile3")), \
                f"police non intégrée : {f.get('/BaseFont')}"
    texts = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        n = len(pdf.pages)
        for i, p in enumerate(pdf.pages, start=1):
            t = p.extract_text() or ""
            assert f"Page {i} / {n}" in t, f"pagination absente page {i}"
            # pied de page : aucune lettre superposée (deux caractères au même endroit)
            foot = [c for c in p.chars if c["top"] > p.height - 14 * 72 / 25.4 and c["text"].strip()]
            seen = set()
            for c in foot:
                k = (round(c["x0"]), round(c["top"]))
                assert k not in seen, f"texte superposé dans le pied de page, page {i}"
                seen.add(k)
            texts.append(t)
    return texts


def setup_operation(client):
    a = new_agency(("admin", "manager", "member"), name="Atelier Charte Essai")
    h = a["admin"]
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue de l'Exemple, 41000 Blois"}, headers=h)
    moa = client.post("/api/clients", json={"name": "Commune de Charte", "kind": "collectivite", "address": "Place de la Mairie"},
                      headers=h).json()
    p = client.post("/api/projects", json={"code": "CH-01", "name": "Groupe scolaire des Tilleuls – extension et réhabilitation",
                                           "client_id": moa["id"], "budget_initial": 2450000}, headers=h).json()
    return a, h, p


def test_rapport_synthese_trois_formats(client):
    a, h, p = setup_operation(client)
    client.post("/api/lots", json={"project_id": p["id"], "code": "02", "name": "Gros œuvre", "budget": 360000}, headers=h)
    out = {}
    for fmt in ("pdf", "xlsx", "docx"):
        r = client.post("/api/reports", json={"kind": "synthese", "fmt": fmt, "project_id": p["id"]}, headers=h)
        assert r.status_code == 201, r.text
        doc = client.get(f"/api/documents/{r.json()['document_id']}", headers=h).json()
        # un rapport édité par l'application n'est jamais proposé comme « facture à confirmer »
        assert doc.get("doc_kind") in (None, "") and doc.get("doc_kind_status") in (None, "")
        out[fmt] = keep(f"rapport_synthese.{fmt}", client.get(r.json()["download_url"], headers=h).content)
    texts = pdf_checks(out["pdf"])
    body = "\n".join(texts)
    assert "terminee" not in body and "a venir" not in body  # libellés, jamais les codes internes
    # Excel : nombres réels, mise en page d'impression
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(out["xlsx"]))
    ws = wb.active
    vals = {ws.cell(r, 1).value: ws.cell(r, 2) for r in range(1, ws.max_row + 1)}
    assert isinstance(vals["Budget initial"].value, (int, float)) and vals["Budget initial"].value == 2450000
    assert "€" in vals["Budget initial"].number_format
    assert ws.page_setup.fitToWidth == 1 and ws.oddFooter.right.text == "Page &P / &N"
    assert ws.auto_filter.ref
    # Word : A4, marges 20 mm, en-tête et pied de page, numérotation par champ, titres stylés
    import docx

    d = docx.Document(io.BytesIO(out["docx"]))
    s = d.sections[0]
    # A4 (paysage ici : le détail par lot compte 9 colonnes de montants, comme le PDF)
    assert sorted((round(s.page_width.mm), round(s.page_height.mm))) == [210, 297] and round(s.left_margin.mm) == 20
    assert "ARCHIPEL41" in s.header.paragraphs[0].text
    xml = zipfile.ZipFile(io.BytesIO(out["docx"])).read("word/footer1.xml").decode() if "word/footer1.xml" in \
        zipfile.ZipFile(io.BytesIO(out["docx"])).namelist() else s.footer._element.xml
    assert "NUMPAGES" in xml and "PAGE" in xml
    assert {"Title", "Heading 1"} <= {p.style.name for p in d.paragraphs}


def test_comparatif_offres_paysage_et_excel_calculable(client):
    a, h, p = setup_operation(client)
    pid = p["id"]
    lot = client.post("/api/lots", json={"project_id": pid, "code": "02", "name": "Gros œuvre", "budget": 36000}, headers=h).json()
    with open(DEMO / "DPGF_Lot02_GrosOeuvre.xlsx", "rb") as f:
        client.post("/api/dpgf/import", files={"file": ("DPGF.xlsx", f.read())}, data={"project_id": pid, "lot_id": lot["id"]}, headers=h)
    files = [("files", (n, open(DEMO / n, "rb").read())) for n in ("Devis_BatiOuest_Lot02_GrosOeuvre.pdf", "Devis_Durand_Lot02_GrosOeuvre.pdf")]
    quotes = [x["quote"] for x in client.post("/api/quotes/import", files=files, data={"project_id": pid, "lot_id": lot["id"]},
                                              headers=h).json()]
    for q in quotes:
        client.post(f"/api/quotes/{q['id']}/validate", headers=a["manager"])
    cmp = client.post("/api/comparisons", json={"project_id": pid, "lot_id": lot["id"]}, headers=h).json()
    data = {fmt: keep(f"comparatif.{fmt}", client.get(f"/api/comparisons/{cmp['id']}/export?fmt={fmt}", headers=h).content)
            for fmt in ("pdf", "xlsx", "docx")}
    texts = pdf_checks(data["pdf"])
    from pypdf import PdfReader

    w, hh = (float(x) for x in PdfReader(io.BytesIO(data["pdf"])).pages[0].mediabox[2:])
    assert w > hh  # tableau large : paysage
    assert "Synthèse des offres" in "\n".join(texts)
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data["xlsx"]))
    syn = wb["Synthèse"]
    nums = [c.value for row in syn.iter_rows(min_row=2) for c in row[1:3] if isinstance(c.value, (int, float))]
    assert nums, "les montants de la synthèse doivent être des nombres"
    assert syn.freeze_panes and syn.auto_filter.ref and syn.page_setup.orientation == "landscape"
    assert all(c.data_type != "f" for ws in wb for row in ws.iter_rows() for c in row)


def test_facture_honoraires_mise_en_page(client):
    a = new_agency(("admin",), name="Atelier Facture Essai")
    h = a["admin"]
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue de l'Exemple, 41000 Blois"}, headers=h)
    moa = client.post("/api/clients", json={"name": "Commune de Test", "kind": "collectivite", "address": "Place de la Mairie"}, headers=h).json()
    p = client.post("/api/projects", json={"code": "F1", "name": "École", "client_id": moa["id"]}, headers=h).json()
    c = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": "Contrat de maîtrise d'œuvre",
                                                "lines": [{"phase_code": "ESQ", "amount_ht": 4000}, {"phase_code": "APS", "amount_ht": 6000}]},
                    headers=h).json()
    client.post(f"/api/fee-contracts/{c['id']}/sign", json={}, headers=h)
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": c["id"],
                                                 "lines": [{"phase_code": "ESQ", "label": "Esquisse – 100 %", "amount_ht": "4 000"}]},
                      headers=h).json()
    data = keep("facture_honoraires.pdf", client.get(f"/api/fee-invoices/{inv['id']}/pdf", headers=h).content)
    t = pdf_checks(data)[0]
    assert "ÉMETTEUR" in t and "DESTINATAIRE" in t and "Total TTC" in t and "4 800,00 €" in t


def test_bordereau_et_journal(client):
    a, h, p = setup_operation(client)
    r = client.post("/api/documents/upload", files={"files": ("PLAN-RDC_indice_A_tres_long_nom_de_fichier_sans_espaces_v3.pdf", b"%PDF-1.4\n%%EOF")},
                    data={"project_id": p["id"]}, headers=h)
    doc = r.json()["documents"][0]
    t = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "Plans pour vérification",
                                               "due_date": str(date.today() + timedelta(days=5)),
                                               "items": [{"document_id": doc["id"], "purpose": "verification"}],
                                               "recipients": [{"name": "BET Structure", "email": "bet@exemple.test"}]}, headers=h).json()
    pdf_checks(keep("bordereau.pdf", client.get(f"/api/transmittals/{t['id']}/pdf", headers=h).content))
    j = client.get("/api/history/activity/export?fmt=pdf", headers=h)
    assert j.status_code == 200
    pdf_checks(keep("journal_activite.pdf", j.content))
    x = client.get("/api/history/activity/export?fmt=xlsx", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    keep("journal_activite.xlsx", x.content)
    import openpyxl
    from datetime import datetime

    ws = openpyxl.load_workbook(io.BytesIO(x.content)).worksheets[0]
    entete = next(r for r in ws.iter_rows() if r[0].value == "Date et heure")
    premiere = ws.cell(row=entete[0].row + 1, column=1)
    # une date-heure réelle (triable, filtrable), et non un texte ; opérations et résultats en clair
    assert isinstance(premiere.value, datetime) and premiere.number_format.startswith("dd/mm/yyyy")
    valeurs = {c.value for row in ws.iter_rows(min_row=entete[0].row + 1) for c in row}
    assert "transmission_emise" not in valeurs and "succes" not in valeurs and "Bordereau émis" in valeurs


def test_liste_observations_vide_garde_ses_colonnes(client):
    """Une liste vide n'est pas un document sans tableau : colonnes présentes et message explicite, en PDF comme en Excel."""
    import openpyxl
    import pdfplumber

    a, h, p = setup_operation(client)
    r = client.get(f"/api/observations/export/xlsx?project_id={p['id']}", headers=h)
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(keep("observations_vide.xlsx", r.content))).worksheets[0]
    valeurs = [c.value for row in ws.iter_rows() for c in row if c.value]
    assert "Constat" in valeurs and "Statut" in valeurs and "Aucune observation pour ce filtre." in valeurs
    r = client.get(f"/api/observations/export/pdf?project_id={p['id']}", headers=h)
    texts = pdf_checks(keep("observations_vide.pdf", r.content))
    assert "Aucune observation pour ce filtre." in " ".join(texts) and "Constat" in " ".join(texts)


def test_tableau_vide_et_mots_longs():
    """Un tableau vide est annoncé ; l'en-tête « Avancement » n'est jamais coupé ; un nom de fichier sans espace ne déborde pas."""
    import pdfplumber

    from app.services.exports import parse_cell, to_pdf

    data = to_pdf("Essai", [{"type": "h2", "text": "Détail par lot"},
                            {"type": "table", "columns": ["Lot", "Entreprise", "Budget"], "rows": []},
                            {"type": "table", "columns": ["Tâche", "Début", "Fin", "Durée (j)", "Avancement", "Attendu", "État"],
                             "rows": [["Rapport_financier_DEMO-20_DÉMO_Îlot_Démo_logements_et_commerces_version_finale.pdf",
                                       "21/11/2026", "30/11/2026", "10", "0 %", "100 %", "En retard"]]}],
                  {"demo": True, "agency": "Agence au nom particulièrement long pour vérifier la coupure propre de l'en-tête"})
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[0]
        txt = page.extract_text()
        assert "Aucune donnée pour cette rubrique." in txt
        assert "Avancement" in txt.replace("\n", " ")
        assert all(c["x1"] <= page.width - 17 * 72 / 25.4 for c in page.chars)  # rien ne sort de la marge droite
    assert parse_cell("26 000 000,00 €") == (26000000.0, '#,##0.00 "€";[Red]-#,##0.00 "€"')
    assert parse_cell("65 %")[0] == 65 and parse_cell("02")[0] == "02" and parse_cell("03/12/2026")[0].day == 3
    assert parse_cell("Lot 02") == ("Lot 02", None)
