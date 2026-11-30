"""Audit 1.6 — imports et exports de fichiers.

FIC-01  chaque format déposé (PDF natif, PDF scanné, image, DOCX, XLSX, CSV, DXF) : original conservé à l'octet près
        (empreinte SHA-256 identique au téléchargement), méthode d'extraction déclarée ;
FIC-02  noms avec caractères spéciaux (accents, °, tiret long, parenthèses) conservés ; en-tête de téléchargement RFC 5987 ;
FIC-03  doublon : signalé à l'utilisateur, jamais bloqué ni fusionné en silence ;
FIC-04  refus explicites : fichier vide, exécutable (extension ou en-tête MZ), faux PDF, taille maximale ;
FIC-05  nouvelle version identique : signalée comme telle (empreinte), l'historique garde les deux versions ;
FIC-06  XML hostile (entités externes, « billion laughs ») dans un KML : refusé proprement, rien n'est lu sur le disque ;
FIC-07  GeoPackage dont le nom de table contient un guillemet : importé (identifiant échappé) ;
FIC-08  exports : comparatif XLSX/CSV/PDF lisibles, couche SIG GeoJSON valide, journal CSV, facture PDF lisible ; format
        inconnu → 422 (jamais 500) ;
FIC-09  import de devis : l'extraction automatique ne remplace jamais l'original (document source conservé à l'identique).
"""
import csv
import hashlib
import io
import json
import sqlite3
from pathlib import Path

import pytest

from conftest import new_agency

DEMO = Path(__file__).resolve().parents[2] / "database" / "seeds" / "demo_files"
sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731


def _setup(client):
    a = new_agency(("admin", "member"))
    p = client.post("/api/projects", json={"code": "FIC", "name": "Fichiers"}, headers=a["admin"]).json()
    return a, p


def _up(client, h, pid, name, data, **form):
    return client.post("/api/documents/upload", files={"files": (name, data)}, data={"project_id": pid, **form}, headers=h)


def _csv():
    return "Lot;Désignation;Montant HT\n02;Gros œuvre – fondations;1 250,50\n05;Menuiseries « alu »;98 000\n".encode("utf-8")


def _dxf():
    return ("0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\n0.0\n20\n0.0\n30\n0.0\n11\n10.0\n21\n5.0\n31\n0.0\n0\nENDSEC\n0\nEOF\n").encode()


FORMATS = [
    ("Devis_BatiOuest_Lot02_GrosOeuvre.pdf", None, "pdf"),
    ("Devis_LeGoff_Lot02_scan.pdf", None, "pdf-scan"),
    ("Devis_LeGoff_Lot02_scan.jpg", None, "image"),
    ("Devis_AluConceptOuest_Lot05.docx", None, "docx"),
    ("Devis_MenuiseriesAtlantique_Lot05.xlsx", None, "xlsx"),
    ("Tableau_lots.csv", _csv, "csv"),
    ("Plan_masse.dxf", _dxf, "dxf"),
]


@pytest.mark.parametrize("name,gen,kind", FORMATS, ids=[f[2] for f in FORMATS])
def test_fic01_original_conserve_a_l_octet(client, name, gen, kind):
    a, p = _setup(client)
    data = gen() if gen else (DEMO / name).read_bytes()
    r = _up(client, a["admin"], p["id"], name, data)
    assert r.status_code == 201, r.text
    ex = r.json()["extraction"][0]
    assert ex["method"], ex  # méthode d'extraction toujours déclarée (pdf-natif, ocr, tableur…)
    doc = r.json()["documents"][0]
    dl = client.get(f"/api/documents/{doc['id']}/download", headers=a["admin"])
    assert dl.status_code == 200 and sha(dl.content) == sha(data)


def test_fic02_caracteres_speciaux(client):
    a, p = _setup(client)
    name = "Devis n°12 – Église (v2) été.pdf"
    r = _up(client, a["admin"], p["id"], name, (DEMO / "Devis_BatiOuest_Lot02_GrosOeuvre.pdf").read_bytes())
    doc = r.json()["documents"][0]
    assert doc["name"] == name
    cd = client.get(f"/api/documents/{doc['id']}/download", headers=a["admin"]).headers["content-disposition"]
    assert "filename*=UTF-8''Devis%20n%C2%B012%20%E2%80%93%20%C3%89glise" in cd


def test_fic03_doublon_signale_jamais_bloque(client):
    a, p = _setup(client)
    data = (DEMO / "Devis_Durand_Lot02_GrosOeuvre.pdf").read_bytes()
    first = _up(client, a["admin"], p["id"], "Durand.pdf", data).json()
    assert first["extraction"][0]["doublon_de"] == []
    r = _up(client, a["admin"], p["id"], "Durand (copie).pdf", data)
    assert r.status_code == 201  # jamais bloqué : décision laissée à l'utilisateur
    ex = r.json()["extraction"][0]
    assert ex["doublon_de"][0]["id"] == first["documents"][0]["id"]
    assert any("Contenu identique" in w for w in ex["warnings"])
    # une autre agence ne voit jamais qu'un fichier identique existe ailleurs
    b, pb = _setup(client)
    assert _up(client, b["admin"], pb["id"], "Durand.pdf", data).json()["extraction"][0]["doublon_de"] == []


def test_fic04_refus_explicites(client, monkeypatch):
    a, p = _setup(client)
    h = a["admin"]
    for name, data, code in (("vide.txt", b"", 422), ("vide.pdf", b"", 422), ("outil.exe", b"abc", 415), ("note.txt", b"MZ\x90\x00binaire", 415),
                             ("faux.pdf", b"ceci n'est pas un pdf", 422), ("script.ps1", b"Write-Host", 415)):
        r = _up(client, h, p["id"], name, data)
        assert r.status_code == code, (name, r.status_code, r.text)
        assert r.json()["detail"]  # message explicite
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    r = _up(client, h, p["id"], "gros.txt", b"x" * (1024 * 1024 + 1))
    assert r.status_code == 413 and "1 Mo" in r.json()["detail"]
    assert _up(client, h, p["id"], "juste.txt", b"x" * (1024 * 1024)).status_code == 201


def test_fic05_nouvelle_version_identique(client):
    a, p = _setup(client)
    data = (DEMO / "CCTP_Lot02_GrosOeuvre.pdf").read_bytes()
    d = _up(client, a["admin"], p["id"], "CCTP.pdf", data).json()["documents"][0]
    r = client.post(f"/api/documents/{d['id']}/versions", files={"file": ("CCTP.pdf", data)}, headers=a["admin"])
    assert r.status_code == 201
    vs = client.get(f"/api/documents/{d['id']}", headers=a["admin"]).json()["versions"]
    assert len(vs) == 2
    last = max(vs, key=lambda v: v["number"])
    assert "identique" in (last.get("change_summary") or "") and "SHA-256" in last["change_summary"]


XXE = b"""<?xml version="1.0"?>
<!DOCTYPE kml [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>&xxe;</name>
<Point><coordinates>-1.55,47.21</coordinates></Point></Placemark></Document></kml>"""

BOMB = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>&lol3;</name>
<Point><coordinates>-1.55,47.21</coordinates></Point></Placemark></Document></kml>"""


@pytest.mark.parametrize("payload", [XXE, BOMB], ids=["entite_externe", "billion_laughs"])
def test_fic06_xml_hostile_refuse(client, payload):
    a, p = _setup(client)
    r = client.post(f"/api/projects/{p['id']}/geo/import", files={"files": ("piege.kml", payload)}, headers=a["admin"])
    assert r.status_code == 422, r.text
    assert "root:" not in r.text and "lollol" not in r.text


def test_fic07_geopackage_nom_de_table_avec_guillemet(client, tmp_path):
    a, p = _setup(client)
    f = tmp_path / "t.gpkg"
    con = sqlite3.connect(f)
    t = 'parcelles "test"'
    con.executescript('''CREATE TABLE gpkg_contents (table_name TEXT, data_type TEXT, srs_id INTEGER);
                         CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, srs_id INTEGER);''')
    con.execute("INSERT INTO gpkg_contents VALUES (?, 'features', 4326)", (t,))
    con.execute("INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', 4326)", (t,))
    con.execute(f'CREATE TABLE "{t.replace(chr(34), chr(34) * 2)}" (fid INTEGER, nom TEXT, geom BLOB)')
    import struct

    wkb = struct.pack("<BIdd", 1, 1, -1.55, 47.21)
    gp = b"GP" + bytes([0, 0b00000001]) + struct.pack("<i", 4326) + wkb  # en-tête GeoPackage sans enveloppe
    con.execute(f'INSERT INTO "{t.replace(chr(34), chr(34) * 2)}" VALUES (1, \'P1\', ?)', (gp,))
    con.commit(); con.close()
    r = client.post(f"/api/projects/{p['id']}/geo/import", files={"files": ("t.gpkg", f.read_bytes())}, headers=a["admin"])
    assert r.status_code == 201, r.text


def test_fic08_exports_valides(client):
    a, p = _setup(client)
    h = a["admin"]
    # couche SIG → GeoJSON
    gj = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"nom": "Parcelle « A »"},
                                                      "geometry": {"type": "Point", "coordinates": [-1.55, 47.21]}}]}
    assert client.post(f"/api/projects/{p['id']}/geo/import", files={"files": ("a.geojson", json.dumps(gj).encode())}, headers=h).status_code == 201
    e = client.get(f"/api/projects/{p['id']}/geo/export?fmt=geojson", headers=h)
    assert e.status_code == 200 and json.loads(e.content)["features"][0]["properties"]["nom"] == "Parcelle « A »"
    assert client.get(f"/api/projects/{p['id']}/geo/export?fmt=xyz", headers=h).status_code == 422
    # journal d'activité → CSV lisible
    j = client.get("/api/history/activity/export?fmt=csv", headers=h)
    assert j.status_code == 200
    rows = list(csv.reader(io.StringIO(j.content.decode("utf-8-sig")), delimiter=";"))
    assert len(rows) >= 2
    assert client.get("/api/history/activity/export?fmt=xyz", headers=h).status_code == 422
    # facture d'honoraires → PDF lisible
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue X"}, headers=h)
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1000}]}, headers=h).json()
    client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h)
    cl = client.post("/api/clients", json={"name": "MOA"}, headers=h).json()
    client.put(f"/api/projects/{p['id']}", json={"client_id": cl["id"], "version": client.get(f"/api/projects/{p['id']}", headers=h).json()["version"]}, headers=h)
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1000}]}, headers=h).json()
    pdf = client.get(f"/api/fee-invoices/{inv['id']}/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    from pypdf import PdfReader

    assert "BROUILLON" in "".join(pg.extract_text() or "" for pg in PdfReader(io.BytesIO(pdf.content)).pages).upper()


def test_fic08b_comparatif_tous_formats(client):
    a, p = _setup(client)
    h = a["admin"]
    ids = []
    for n in ("Devis_BatiOuest_Lot02_GrosOeuvre.pdf", "Devis_Durand_Lot02_GrosOeuvre.pdf"):
        r = client.post("/api/quotes/import", files={"files": (n, (DEMO / n).read_bytes())}, data={"project_id": p["id"]}, headers=h)
        assert r.status_code == 201, r.text
        ids.append(r.json()[0]["quote"]["id"])
    c = client.post("/api/comparisons", json={"project_id": p["id"], "title": "Lot 02 – comparatif", "quote_ids": ids}, headers=h)
    assert c.status_code in (200, 201), c.text
    cid = c.json()["id"]
    for fmt, magic in (("xlsx", b"PK"), ("pdf", b"%PDF"), ("csv", None), ("docx", b"PK")):
        e = client.get(f"/api/comparisons/{cid}/export?fmt={fmt}", headers=h)
        assert e.status_code == 200, (fmt, e.text[:200])
        if magic:
            assert e.content.startswith(magic), fmt
        else:
            assert len(list(csv.reader(io.StringIO(e.content.decode("utf-8-sig")), delimiter=";"))) > 2
    assert client.get(f"/api/comparisons/{cid}/export?fmt=exe", headers=h).status_code == 422


def test_fic09_extraction_ne_remplace_jamais_l_original(client):
    a, p = _setup(client)
    data = (DEMO / "Devis_BatiOuest_Lot02_GrosOeuvre.pdf").read_bytes()
    r = client.post("/api/quotes/import", files={"files": ("Devis_BatiOuest.pdf", data)}, data={"project_id": p["id"]}, headers=a["admin"])
    assert r.status_code == 201, r.text
    q = r.json()[0]["quote"]
    did = q.get("document_id")
    assert did, q
    dl = client.get(f"/api/documents/{did}/download", headers=a["admin"])
    assert sha(dl.content) == sha(data)  # l'original reste la référence ; les montants extraits sont une proposition
