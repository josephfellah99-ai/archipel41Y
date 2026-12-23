"""Analyse des marchés, phase 1 : positions, provenance, pages illisibles, clauses et nouveaux formats.

Recette du plan : sur le jeu fictif, chaque ligne extraite retrouve sa position (le texte relu dans la zone
correspond à la ligne) ; aucun montant n'est inventé sur une page vide ou illisible.
"""
import io
import json
import random
import sys
import zipfile
from email.message import EmailMessage
from pathlib import Path

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "database" / "seeds"))
from jeu_analyse_marches import generate  # noqa: E402

from ai.analysis.clauses import NC, analyze_contract  # noqa: E402
from ai.analysis.positions import overlap, verify  # noqa: E402
from ai.document_analysis.extract import extract_document, ocr_available, rtf_to_text  # noqa: E402
from ai.document_analysis.quote_parser import parse_quote  # noqa: E402

REPORT = ROOT / "tests" / "reports" / "positions_jeu_analyse_marches.json"
needs_ocr = pytest.mark.skipif(not ocr_available(), reason="Tesseract absent : lecture des scans impossible")


@pytest.fixture(scope="module")
def jeu(tmp_path_factory):
    out = tmp_path_factory.mktemp("jeu_am_p1")
    return out, generate(out)


def _devis(m):
    return [p for p in m["pieces"] if p["kind"] == "devis"]


# --------------------------------------------------------------------------- recette : positions
@needs_ocr
def test_chaque_ligne_retrouve_sa_position(jeu):
    out, m = jeu
    mesure, ecarts = {}, []
    for p in _devis(m):
        f = out / p["fichier"]
        ex = extract_document(f)
        q = parse_quote(ex)
        assert q.lines, p["fichier"]
        st = mesure.setdefault(p["format"], {"lignes": 0, "positions_verifiees": 0})
        for ln in q.lines:
            st["lignes"] += 1
            ok, score, read = verify(f, f.name, ln.location, ln.raw, ocr=ex.ocr_used)
            if ok:
                st["positions_verifiees"] += 1
            else:
                ecarts.append({"fichier": p["fichier"], "ligne": ln.raw, "position": ln.location, "score": score, "relu": read[:200]})
    REPORT.write_text(json.dumps({"objet": "Contrôle des positions sur le jeu fictif (phase 1) : texte relu dans la zone "
                                           "enregistrée comparé à la ligne extraite.", "mesure": mesure, "ecarts": ecarts},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    assert not ecarts, ecarts[:5]
    assert set(mesure) == {"pdf", "texte", "xlsx", "scan"}


def test_le_controle_de_position_sait_echouer(jeu):
    """Témoin négatif : la position d'une autre ligne est refusée."""
    out, m = jeu
    p = next(x for x in _devis(m) if x["format"] == "pdf")
    f = out / p["fichier"]
    q = parse_quote(extract_document(f))
    a, b = q.lines[0], q.lines[1]
    assert verify(f, f.name, a.location, a.raw)[0]
    assert not verify(f, f.name, b.location, a.raw)[0]
    assert overlap("Cloisons 72/48 BA13", "Faux plafonds BA13") < 0.8


def test_positions_par_format(jeu):
    out, m = jeu
    pdf = next(x for x in _devis(m) if x["format"] == "pdf")
    xl = next(x for x in _devis(m) if x["format"] == "xlsx")
    q = parse_quote(extract_document(out / pdf["fichier"]))
    for ln in q.lines:
        assert ln.location["page"] == 1 and len(ln.location["bbox"]) == 4
        x0, y0, x1, y1 = ln.location["bbox"]
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    q = parse_quote(extract_document(out / xl["fichier"]))
    assert all(set(ln.location) == {"feuille", "ligne"} for ln in q.lines)
    assert q.lines[0].location["ligne"] == 5  # deux lignes d'en-tête, une ligne vide, la ligne des titres de colonnes


def test_lignes_identiques_positions_distinctes(jeu):
    """Le poste en double (anomalie plantée) reçoit deux positions différentes, dans l'ordre de lecture."""
    out, m = jeu
    a = next(x for x in m["anomalies"] if x["type"] == "ligne_en_double")
    q = parse_quote(extract_document(out / a["fichier"]))
    twins = [ln for ln in q.lines if ln.code == a["poste"]]
    assert len(twins) == 2 and twins[0].location != twins[1].location
    assert twins[0].location["bbox"][1] < twins[1].location["bbox"][1]


# --------------------------------------------------------------------------- provenance
def test_provenance_des_valeurs(jeu):
    out, m = jeu
    a = next(x for x in m["anomalies"] if x["type"] == "poste_inclus_non_chiffre")
    q = parse_quote(extract_document(out / a["fichier"]))
    for ln in q.lines:
        assert ln.provenance["lecture"] in ("tableau", "texte", "tableur", "ocr")
        for champ, code in ln.provenance["champs"].items():
            assert code == ("extrait" if getattr(ln, champ) not in (None, "") else "non_disponible"), (ln.code, champ)
    inclus = next(ln for ln in q.lines if ln.code == a["poste"])
    assert inclus.total_ht is None and inclus.provenance["champs"]["total_ht"] == "non_disponible"


@needs_ocr
def test_provenance_ocr_a_verifier(jeu):
    out, m = jeu
    p = next(x for x in _devis(m) if x["format"] == "scan")
    q = parse_quote(extract_document(out / p["fichier"]))
    assert q.lines and all(ln.provenance["lecture"] == "ocr" and ln.provenance["a_verifier"] for ln in q.lines)


# --------------------------------------------------------------------------- pages illisibles et vides
def _noise_pdf(path: Path) -> None:
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    rng = random.Random(4)
    img = Image.new("L", (1700, 2200), 255)
    dr = ImageDraw.Draw(img)
    for _ in range(60000):
        dr.point((rng.randrange(1700), rng.randrange(2200)), fill=rng.choice((0, 60, 120)))
    for _ in range(300):  # chiffres épars : un lecteur naïf y verrait des montants
        dr.text((rng.randrange(1600), rng.randrange(2100)), rng.choice("0123456789,.€ |"), fill=0)
    c = canvas.Canvas(str(path), invariant=1)
    c.drawImage(ImageReader(img), 0, 0, width=595, height=842)
    c.showPage()
    c.showPage()  # page blanche
    c.save()


@needs_ocr
def test_page_illisible_et_page_vide_ne_donnent_aucun_montant(tmp_path):
    f = tmp_path / "scan_rate.pdf"
    _noise_pdf(f)
    ex = extract_document(f)
    etats = {p["page"]: p["etat"] for p in ex.to_dict()["pages"]}
    assert etats == {1: "illisible", 2: "vide"}
    assert ex.to_dict()["pages_illisibles"] == [1]
    assert any(w.startswith("Page 1 illisible") for w in ex.warnings)
    q = parse_quote(ex)
    assert q.lines == [] and q.declared_ht is None and q.declared_tva is None and q.declared_ttc is None
    assert all(v["status"] == "absent" for v in q.clauses["clauses"].values())


@needs_ocr
def test_page_illisible_ignoree_dans_un_devis_lisible(jeu, tmp_path):
    """Un devis lisible suivi d'une page illisible : les lignes du devis sont lues, rien n'est tiré de la page illisible."""
    from pypdf import PdfReader, PdfWriter

    out, m = jeu
    p = next(x for x in _devis(m) if x["format"] == "pdf")
    noise = tmp_path / "bruit.pdf"
    _noise_pdf(noise)
    w = PdfWriter()
    for src in (out / p["fichier"], noise):
        for page in PdfReader(str(src)).pages:
            w.add_page(page)
    f = tmp_path / "devis_plus_bruit.pdf"
    with open(f, "wb") as fh:
        w.write(fh)
    q = parse_quote(extract_document(f))
    assert len(q.lines) == len(p["lines"]) and all(ln.page == 1 for ln in q.lines)
    assert abs(q.declared_ht - float(p["declared_ht"])) < 0.01
    assert q.pages[1]["etat"] == "illisible"


# --------------------------------------------------------------------------- clauses
def test_clauses_portees_de_la_1_1():
    c = analyze_contract("Offre valable 30 jours. Délai d'exécution : 6 semaines. Acompte de 40 % à la commande. "
                         "Prix révisables selon BT01. Non compris : raccordements.")["clauses"]
    assert c["validite"]["days"] == 30 and c["delai_execution"]["days"] == 42 and c["acompte"]["pct"] == 40
    assert c["revision_prix"]["revisable"] is True
    assert c["assurance_decennale"]["status"] == "absent" and c["assurance_decennale"]["value"] == NC
    assert c["assurance_decennale"]["provenance"] == "non_disponible" and len(c) == 12
    # « net à payer à réception » parle de la facture, pas de la réception des travaux
    assert analyze_contract("Net à payer à réception.")["clauses"]["reception"]["status"] == "absent"


def test_clauses_du_jeu_avec_leur_page(jeu):
    out, m = jeu
    marche = parse_quote(extract_document(out / "Marche_Lot02.pdf")).clauses["clauses"]
    assert marche["retenue_garantie"]["value"] == "5 %" and marche["retenue_garantie"]["page"] == 1
    assert marche["revision_prix"]["value"] == "prix fermes"
    assert len(marche["retenue_garantie"]["bbox"]) == 4
    sans = next(x for x in m["anomalies"] if x["type"] == "assurance_non_mentionnee")
    c = parse_quote(extract_document(out / sans["fichier"])).clauses["clauses"]
    assert c["assurance_decennale"]["status"] == "absent" and c["validite"]["days"] == 15
    autre = next(x for x in _devis(m) if x["lot"] == sans["lot"] and x["fichier"] != sans["fichier"] and x["format"] == "pdf")
    c = parse_quote(extract_document(out / autre["fichier"])).clauses["clauses"]
    assert c["assurance_decennale"]["status"] == "ambigu"  # « attestation jointe » : ni assureur ni police
    assert c["acompte"]["pct"] == 30 and c["validite"]["days"] == 90


# --------------------------------------------------------------------------- formats
def test_rtf(tmp_path):
    raw = (r"{\rtf1\ansi\ansicpg1252{\fonttbl{\f0 Arial;}}{\info{\title secret}}\f0 SARL Pl\'e2tre et Fils\par "
           r"Devis n\'b0 R-12 du 05/01/2027\par"
           r"\trowd\intbl D\'e9signation\cell Qt\'e9\cell U\cell PU HT\cell Montant HT\cell\row"
           r"\trowd\intbl Cloisons 72/48\cell 10\cell m2\cell 50,00\cell 500,00\cell\row"
           r"\trowd\intbl Enduit \u233?l\u233?gant\cell 4\cell u\cell 25,00\cell 100,00\cell\row\pard "
           r"Total HT : 600,00 \'80\par Validit\'e9 : 3 mois\par}")
    text, tables = rtf_to_text(raw)
    assert "SARL Plâtre et Fils" in text and "secret" not in text and "Validité : 3 mois" in text
    assert tables[0][2] == ["Enduit élégant", "4", "u", "25,00", "100,00"]
    f = tmp_path / "devis.rtf"
    f.write_bytes(raw.encode("latin-1"))
    q = parse_quote(extract_document(f))
    assert [(ln.designation, ln.total_ht) for ln in q.lines] == [("Cloisons 72/48", 500.0), ("Enduit élégant", 100.0)]
    assert q.declared_ht == 600.0 and q.clauses["clauses"]["validite"]["days"] == 90


def _odf(path: Path, mimetype: str, body: str) -> None:
    content = ('<?xml version="1.0" encoding="UTF-8"?><office:document-content '
               'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
               'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body>' + body +
               '</office:body></office:document-content>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), mimetype)
        zf.writestr("content.xml", content)


def _row(*cells, repeat=None):
    rep = f' table:number-rows-repeated="{repeat}"' if repeat else ""
    out = f"<table:table-row{rep}>"
    for c in cells:
        if isinstance(c, (int, float)):
            out += f'<table:table-cell office:value-type="float" office:value="{c}"/>'
        else:
            out += f"<table:table-cell><text:p>{c}</text:p></table:table-cell>"
    return out + "</table:table-row>"


def test_ods_et_positions(tmp_path):
    f = tmp_path / "devis.ods"
    body = ('<office:spreadsheet><table:table table:name="Offre">'
            + _row("Ets Démo SARL – devis n° O-7") + _row("", repeat=2)
            + _row("N°", "Désignation", "U", "Qté", "PU HT", "Montant HT")
            + _row("1.1", "Peinture des murs", "m2", 120, 11.5, 1380)
            + _row("1.2", "Peinture des plafonds", "m2", 40, 12, 480)
            + '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
            + "</table:table></office:spreadsheet>")
    _odf(f, "application/vnd.oasis.opendocument.spreadsheet", body)
    ex = extract_document(f)
    assert ex.method == "tableur-ods" and ex.pages[0].state == "tableur"
    q = parse_quote(ex)
    assert [(ln.code, ln.quantity, ln.total_ht) for ln in q.lines] == [("1.1", 120.0, 1380.0), ("1.2", 40.0, 480.0)]
    assert q.lines[0].location == {"feuille": "Offre", "ligne": 5}
    assert verify(f, f.name, q.lines[1].location, q.lines[1].raw)[0]


def test_odt(tmp_path):
    f = tmp_path / "devis.odt"
    body = ('<office:text><text:h>Menuiserie Démo SARL</text:h><text:p>Devis n° T-3 – validité<text:s/>: 2 mois</text:p>'
            '<table:table table:name="T">' + _row("Désignation", "Qté", "U", "PU", "Montant")
            + _row("Porte isoplane", 4, "u", 310, 1240) + _row("Plinthes bois", 60, "ml", 9, 540) + "</table:table>"
            '<text:p>Retenue de garantie : 5 %</text:p></office:text>')
    _odf(f, "application/vnd.oasis.opendocument.text", body)
    q = parse_quote(extract_document(f))
    assert [(ln.designation, ln.total_ht) for ln in q.lines] == [("Porte isoplane", 1240.0), ("Plinthes bois", 540.0)]
    assert q.clauses["clauses"]["validite"]["days"] == 60 and q.clauses["clauses"]["retenue_garantie"]["value"] == "5 %"


def _eml(path: Path, attachments: list[tuple[str, bytes]]) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "devis@entreprise-demo.example", "agence@demo.example", "Offre lot 05"
    msg["Date"] = "Tue, 05 Jan 2027 10:00:00 +0100"
    msg.set_content("Bonjour,\nVeuillez trouver notre offre en pièce jointe.\nCordialement")
    for name, data in attachments:
        msg.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    msg.add_attachment(b"MZ...", maintype="application", subtype="octet-stream", filename="outil.exe")
    path.write_bytes(bytes(msg))


def test_heic_message_clair_sans_module(tmp_path):
    from ai.document_analysis.extract import heic_supported

    if heic_supported():
        pytest.skip("pillow-heif installé : le message d'absence ne s'applique pas")
    f = tmp_path / "photo.heic"
    f.write_bytes(b"\x00\x00\x00\x18ftypheic")
    ex = extract_document(f)
    assert ex.status == "erreur" and "pillow-heif" in " ".join(ex.warnings) and "JPEG" in " ".join(ex.warnings)


@needs_ocr
def test_photo_de_telephone_orientee(jeu, tmp_path):
    """Photo prise au téléphone, tenue de travers : l'orientation EXIF est appliquée avant l'OCR."""
    import pypdfium2 as pdfium
    from PIL import Image

    out, m = jeu
    p = next(x for x in _devis(m) if x["format"] == "pdf")
    pdf = pdfium.PdfDocument(str(out / p["fichier"]))
    img = pdf[0].render(scale=200 / 72).to_pil().convert("RGB")
    pdf.close()
    exif = Image.Exif()
    exif[0x0112] = 6  # « tourner de 90° » : l'image est stockée couchée
    f = tmp_path / "photo.jpg"
    img.transpose(Image.Transpose.ROTATE_90).save(f, "JPEG", quality=90, exif=exif)
    ex = extract_document(f)
    q = parse_quote(ex)
    assert ex.pages[0].state == "ocr" and len(q.lines) == len(p["lines"])
    assert all(ln.location and ln.location["page"] == 1 for ln in q.lines)


# --------------------------------------------------------------------------- API
def test_api_import_positions_provenance_clauses(client, agency, project, jeu):
    out, m = jeu
    p = next(x for x in _devis(m) if x["format"] == "pdf")
    with open(out / p["fichier"], "rb") as fh:
        r = client.post("/api/quotes/import", files={"files": (p["fichier"], fh.read())},
                        data={"project_id": project["id"]}, headers=agency["admin"])
    assert r.status_code == 201, r.text
    q = r.json()[0]["quote"]
    assert all(ln["location"]["page"] == 1 and ln["provenance"]["champs"]["total_ht"] == "extrait" for ln in q["lines"])
    assert q["clauses"]["clauses"]["validite"]["days"] == 90
    assert q["extraction"]["pages"][0]["etat"] == "natif" and q["extraction"]["pages_illisibles"] == []
    # correction d'une quantité : seule cette valeur devient « confirmée »
    lines = [dict(ln) for ln in q["lines"]]
    lines[0]["quantity"] = float(lines[0]["quantity"]) + 1
    r = client.put(f"/api/quotes/{q['id']}/lines", json={"lines": lines}, headers=agency["admin"])
    assert r.status_code == 200, r.text
    ln0 = r.json()["lines"][0]
    assert ln0["provenance"]["champs"]["quantity"] == "confirme" and ln0["provenance"]["champs"]["unit_price"] == "extrait"
    assert ln0["provenance"]["confirme_par"] == agency["admin_id"] and ln0["location"]["page"] == 1
    lines.append({"designation": "Ligne ajoutée à la main", "status": "inclus", "quantity": 1, "unit_price": 10, "total_ht": 10})
    r = client.put(f"/api/quotes/{q['id']}/lines", json={"lines": lines}, headers=agency["admin"])
    added = r.json()["lines"][-1]
    assert added["provenance"]["lecture"] == "saisie" and added["provenance"]["champs"]["vat_rate"] == "non_disponible"


def test_api_import_courriel(client, agency, project, jeu, tmp_path):
    out, m = jeu
    p = next(x for x in _devis(m) if x["format"] == "pdf")
    f = tmp_path / "offre.eml"
    _eml(f, [(p["fichier"], (out / p["fichier"]).read_bytes())])
    r = client.post("/api/quotes/import", files={"files": ("offre.eml", f.read_bytes())},
                    data={"project_id": project["id"]}, headers=agency["admin"])
    assert r.status_code == 201, r.text
    res = r.json()
    assert res[0]["email"]["attachments"] == [p["fichier"]] and "1 pièce(s) jointe(s)" in res[0]["message"]
    assert any("outil.exe" in w and "refusée" in w for w in res[0]["warnings"])  # contrôles d'un dépôt normal (1.10)
    assert res[1]["quote"]["lines"] and abs(float(res[1]["quote"]["declared_ht"]) - float(p["declared_ht"])) < 0.01
    docs = client.get(f"/api/documents?project_id={project['id']}", headers=agency["admin"]).json()
    names = {d["name"] for d in (docs["items"] if isinstance(docs, dict) else docs)}
    assert {"offre.eml", p["fichier"]} <= names
