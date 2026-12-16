"""Lot 7 — bibliothèque documentaire : visionneuses, annotations, arborescence ARCHIPEL 41, suggestions, nommage, similaires."""
import hashlib
import io
from pathlib import Path


from conftest import upload

DEMO = Path(__file__).resolve().parents[2] / "database" / "seeds" / "demo_files"


def _up(client, h, tmp_path, name, data, project_id=None, **form):
    p = tmp_path / name
    p.write_bytes(data)
    r = upload(client, h, p, "/api/documents/upload", project_id=project_id, **form)
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------------------------------------ visionneuses
def test_viewer_xlsx_french_numbers(client, agency, project, tmp_path):
    import datetime as dt

    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Synthèse"
    ws.append(["Lot", "Montant HT", "Date"])
    ws.append(["Gros œuvre", 1250.5, dt.date(2026, 11, 27)])
    ws.append(["Charpente", 98000, None])
    buf = io.BytesIO(); wb.save(buf)
    d = _up(client, agency["admin"], tmp_path, "Tableau_lots.xlsx", buf.getvalue(), project["id"])["documents"][0]
    v = client.get(f"/api/documents/{d['id']}/view", headers=agency["viewer"]).json()
    assert v["kind"] == "sheet" and v["sheets"][0]["name"] == "Synthèse"
    rows = v["sheets"][0]["rows"]
    assert rows[1] == ["Gros œuvre", "1 250,5", "27/11/2026"] and rows[2][1] == "98 000"


def test_viewer_docx_escapes_content(client, agency, project, tmp_path):
    import docx
    d = docx.Document()
    d.add_heading("Article 1 – Objet", level=1)
    d.add_paragraph("Texte avec <script>alert(1)</script> à afficher tel quel.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Lot", "Montant", "02", "12 000 €"
    buf = io.BytesIO(); d.save(buf)
    doc = _up(client, agency["admin"], tmp_path, "Note.docx", buf.getvalue(), project["id"])["documents"][0]
    v = client.get(f"/api/documents/{doc['id']}/view", headers=agency["admin"]).json()
    assert v["kind"] == "html" and "<h2>" in v["html"] and "<table>" in v["html"] and "12 000 €" in v["html"]
    assert "<script>" not in v["html"] and "&lt;script&gt;" in v["html"]


DXF = """0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nMURS\n10\n0.0\n20\n0.0\n11\n10.0\n21\n0.0\n0\nLWPOLYLINE\n8\nMURS\n90\n4\n70\n1\n10\n0\n20\n0\n10\n10\n20\n0\n10\n10\n20\n6\n10\n0\n20\n6\n0\nTEXT\n8\nTEXTES\n10\n2.0\n20\n3.0\n40\n0.5\n1\nSéjour <b>\n0\nCIRCLE\n8\nPOTEAUX\n10\n5\n20\n3\n40\n0.3\n0\nENDSEC\n0\nEOF\n"""


def test_viewer_dxf_svg(client, agency, project, tmp_path):
    doc = _up(client, agency["admin"], tmp_path, "Plan_RDC.dxf", DXF.encode(), project["id"])["documents"][0]
    v = client.get(f"/api/documents/{doc['id']}/view", headers=agency["admin"]).json()
    assert v["kind"] == "svg" and v["svg"].startswith("<svg") and "<polyline" in v["svg"] and "<polygon" in v["svg"]
    assert "Séjour &lt;b&gt;" in v["svg"] and "<b>" not in v["svg"]
    assert {l["name"] for l in v["layers"]} == {"MURS", "TEXTES", "POTEAUX"}
    assert v["extents"] == [0.0, 0.0, 10.0, 6.0]


IFC = """ISO-10303-21;
HEADER;FILE_DESCRIPTION(('ViewDefinition'),'2;1');FILE_NAME('maquette.ifc','2026-11-27T10:00:00',('A41'),('ARCHIPEL 41'),'IFC','ArchiCAD 27','');FILE_SCHEMA(('IFC4'));ENDSEC;
DATA;
#1=IFCPROJECT('0a',#2,'Extension concession',$,$,$,$,$,$);
#10=IFCSITE('0b',#2,'Terrain',$,$,$,$,$,.ELEMENT.,$,$,$,$,$);
#11=IFCBUILDING('0c',#2,'B\\X2\\00E2\\X0\\timent A',$,$,$,$,$,.ELEMENT.,$,$,$);
#20=IFCBUILDINGSTOREY('0d',#2,'R+1',$,$,$,$,$,.ELEMENT.,3.2);
#21=IFCBUILDINGSTOREY('0e',#2,'RDC',$,$,$,$,$,.ELEMENT.,0.);
#30=IFCWALL('1a',#2,'Mur 1',$,$,$,$,$,$);
#31=IFCWALL('1b',#2,'Mur 2',$,$,$,$,$,$);
#32=IFCWALLSTANDARDCASE('1c',#2,'Mur 3',$,$,$,$,$,$);
#40=IFCDOOR('2a',#2,'Porte',$,$,$,$,$,$,$,$,$,$);
#50=IFCSPACE('3a',#2,'Atelier',$,$,$,$,$,.ELEMENT.,.INTERNAL.,$);
ENDSEC;
END-ISO-10303-21;
"""


def test_viewer_ifc_summary(client, agency, project, tmp_path):
    doc = _up(client, agency["admin"], tmp_path, "Maquette.ifc", IFC.encode(), project["id"])["documents"][0]
    v = client.get(f"/api/documents/{doc['id']}/view", headers=agency["admin"]).json()
    s = v["summary"]
    assert v["kind"] == "ifc" and s["schema"] == "IFC4" and s["project"] == "Extension concession"
    assert s["buildings"] == ["Bâtiment A"] and [x["name"] for x in s["storeys"]] == ["RDC", "R+1"]
    assert {e["label"]: e["count"] for e in s["elements"]}["Murs"] == 3 and s["spaces"] == ["Atelier"]


def test_viewer_unsupported_and_invalid(client, agency, project, tmp_path):
    doc = _up(client, agency["admin"], tmp_path, "Plan.dwg", b"AC1032 binaire", project["id"])["documents"][0]
    assert client.get(f"/api/documents/{doc['id']}/view", headers=agency["admin"]).status_code == 415
    bad = _up(client, agency["admin"], tmp_path, "Faux.xlsx", b"pas un classeur", project["id"])["documents"][0]
    r = client.get(f"/api/documents/{bad['id']}/view", headers=agency["admin"])
    assert r.status_code == 422 and "illisible" in r.json()["detail"]


# ------------------------------------------------------------------------------------------------ annotations
def test_annotations_rights_and_original_untouched(client, agency, project, tmp_path):
    pdf = (DEMO / "CCTP_Lot02_GrosOeuvre.pdf").read_bytes()
    doc = _up(client, agency["admin"], tmp_path, "CCTP_Lot02.pdf", pdf, project["id"])["documents"][0]
    url = f"/api/documents/{doc['id']}/annotations"
    body = {"page": 1, "kind": "zone", "geometry": {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.1}, "text": "Vérifier la classe d'exposition du béton"}
    assert client.post(url, json=body, headers=agency["viewer"]).status_code == 403
    assert client.post(url, json={**body, "geometry": {"x": 0.9, "y": 0.2, "w": 0.3, "h": 0.1}}, headers=agency["member"]).status_code == 422
    assert client.post(url, json={**body, "text": "  "}, headers=agency["member"]).status_code == 422
    assert client.post(url, json={**body, "page": 999}, headers=agency["member"]).status_code == 422
    a = client.post(url, json=body, headers=agency["member"])
    assert a.status_code == 201, a.text
    a = a.json()
    assert a["author"] == "Member Test" and a["version_number"] == 1
    lst = client.get(url, headers=agency["viewer"]).json()
    assert len(lst) == 1 and lst[0]["text"].startswith("Vérifier")
    # un lecteur ne modifie pas ; l'auteur oui ; un gestionnaire peut supprimer
    assert client.put(f"/api/documents/annotations/{a['id']}", json={"resolved": True, "version": a["version"]}, headers=agency["viewer"]).status_code == 403
    r = client.put(f"/api/documents/annotations/{a['id']}", json={"resolved": True, "version": a["version"]}, headers=agency["member"])
    assert r.status_code == 200 and r.json()["resolved"] is True
    assert client.delete(f"/api/documents/annotations/{a['id']}", headers=agency["manager"]).status_code == 200
    assert client.get(url, headers=agency["admin"]).json() == []
    # le fichier original n'a pas changé
    dl = client.get(f"/api/documents/{doc['id']}/download", headers=agency["admin"])
    assert hashlib.sha256(dl.content).hexdigest() == hashlib.sha256(pdf).hexdigest()


def test_annotations_follow_version(client, agency, project, tmp_path):
    img = (DEMO / "photo_chantier.jpg") if (DEMO / "photo_chantier.jpg").exists() else None
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (40, 30), "white").save(buf, "PNG")
    doc = _up(client, agency["admin"], tmp_path, "Facade.png", buf.getvalue(), project["id"])["documents"][0]
    url = f"/api/documents/{doc['id']}/annotations"
    assert client.post(url, json={"page": 1, "kind": "repere", "geometry": {"x": 0.5, "y": 0.5}, "text": "Fissure"}, headers=agency["admin"]).status_code == 201
    p = tmp_path / "Facade.png"; Image.new("RGB", (40, 30), "grey").save(p, "PNG")
    with open(p, "rb") as f:
        assert client.post(f"/api/documents/{doc['id']}/versions", files={"file": ("Facade.png", f.read())}, headers=agency["admin"]).status_code == 201
    assert client.get(url, headers=agency["admin"]).json() == []                      # version 2 : pas d'annotation
    assert len(client.get(url + "?version=1", headers=agency["admin"]).json()) == 1     # version 1 : conservée


# ------------------------------------------------------------------------------------------------ référentiel
def test_tree_suggestion_and_naming(client, agency, project, tmp_path):
    h = agency["admin"]
    up = _up(client, h, tmp_path, "261127_A41-XXX-PRJ_ordre de service signe.txt", "Ordre de service n° 3 – démarrage des travaux".encode(), project["id"])
    rep = up["extraction"][0]
    assert rep["suggestion"]["folder"] == "5-Réalisation/05_Organisation chantier/64_OS" and rep["suggestion"]["source"].startswith("R49")
    n = rep["nommage"]
    assert not n["conforme"] and n["proposition"] == "261127_A41_XXX_PRJ_ordre de service signe.txt"
    assert any("« _ »" in i for i in n["issues"]) and not any("Date" in i for i in n["issues"])   # AAMMJJ et « _ » : convention de l'agence
    doc = up["documents"][0]
    assert doc["folder"] is None                                   # rien n'est classé sans accord
    # acceptation de la suggestion
    r = client.put(f"/api/documents/{doc['id']}", json={"folder": "/5-Réalisation/05_Organisation chantier/64_OS/", "version": doc["version"]}, headers=h)
    assert r.status_code == 200 and r.json()["folder"] == "5-Réalisation/05_Organisation chantier/64_OS"
    assert client.get(f"/api/documents/{doc['id']}/advice", headers=h).json()["suggestion"] is None
    # dossier propre au projet + document non classé
    d2 = _up(client, h, tmp_path, "Notes diverses.txt", b"Notes", project["id"])["documents"][0]
    client.put(f"/api/documents/{d2['id']}", json={"folder": "5-Réalisation/Lot 6 - Platrerie (variable)", "version": d2["version"]}, headers=h)
    _up(client, h, tmp_path, "Sans classement.txt", b"x", project["id"])
    t = client.get(f"/api/documents/tree?project_id={project['id']}", headers=agency["viewer"]).json()
    by = {f["path"]: f for f in t["folders"]}
    assert t["name"] == "Arborescence projet ARCHIPEL 41" and len([f for f in t["folders"] if not f.get("custom")]) == 142   # v8 : 06_PRO retiré (gabarit A41_PROJET)
    assert by["5-Réalisation/05_Organisation chantier/64_OS"]["count"] == 1 and by["5-Réalisation"]["total"] == 2
    assert by["5-Réalisation/Lot 6 - Platrerie (variable)"]["custom"] is True
    assert t["unfiled"] == 1 and "Classer ici" in (by["5-Réalisation/05_Organisation chantier/64_OS"]["note"] or "")
    # filtres de la liste
    lst = client.get(f"/api/documents?project_id={project['id']}&folder=5-Réalisation", headers=h).json()
    assert len(lst) == 2
    assert len(client.get(f"/api/documents?project_id={project['id']}&folder=__none__", headers=h).json()) == 1


def test_suggestion_refused_is_not_repeated(client, agency, project, tmp_path):
    h = agency["admin"]
    doc = _up(client, h, tmp_path, "CCTP lot 4 couverture.txt", b"Cahier des clauses techniques particulieres", project["id"])["documents"][0]
    adv = client.get(f"/api/documents/{doc['id']}/advice", headers=h).json()
    assert adv["suggestion"]["folder"] == "4-Economie - Appel Offres/03_CCTP"
    client.put(f"/api/documents/{doc['id']}", json={"linked": {"suggestion_refusee": adv["suggestion"]["folder"]}, "version": doc["version"]}, headers=h)
    assert client.get(f"/api/documents/{doc['id']}/advice", headers=h).json()["suggestion"] is None


def test_naming_rules_unit():
    from app.services.referentiel import check_name, suggest_folder
    # réponses de l'agence du 02/12/2026 : dates AAMMJJ, séparateur « _ », « MO » et « MOA » acceptés
    assert check_name("261202_A41_XXX_XXX_PHA_CRR_MOA_001.docx")["conforme"]
    assert check_name("261202_A41_XXX_XXX_PHA_CRR_MO_001.docx")["conforme"]
    r = check_name("2026-11-27-A41-XXX-PHA-CRR-MO-001.docx")
    assert not r["conforme"] and r["proposition"] == "261127_A41_XXX_PHA_CRR_MO_001.docx" and "AAMMJJ" in r["issues"][0]
    r = check_name("27.11.2026_A41_CR.pdf")
    assert r["proposition"] == "261127_A41_CR.pdf" and len(r["issues"]) == 1
    r = check_name("261202_A41_PRJ_plan sous-sol N-1.pdf")       # tirets hors du début codifié : intacts
    assert r["conforme"]
    assert check_name("2026-13-45-note.txt")["conforme"]          # pas une date : rien à redire
    assert check_name("Photo chantier.jpg")["conforme"]          # pas de composantes codifiées : rien à redire
    assert suggest_folder("APS_indice_B_plans.pdf")["folder"] == "2-Conception/03_Livrables/03_APS"
    assert suggest_folder("CR chantier 12.pdf", project_status="chantier")["folder"] == "5-Réalisation/09_CR"
    assert suggest_folder("Compte rendu réunion MOA.pdf", project_status="etude")["folder"] == "1-Administration/12_Comptes-rendus"
    assert suggest_folder("IMG_2041.jpg", extension="jpg", project_status="chantier")["folder"] == "5-Réalisation/10_Photos"
    assert suggest_folder("zzz.bin") is None
    # v5 : le PRO s'appelle PCG, le CCTC est un CCAP, courriers LRAR et mails dans Courrier
    s = suggest_folder("PRO indice A plans.pdf")
    assert s["folder"] == "2-Conception/03_Livrables/05_PCG" and "PCG" in s["reason"]
    assert suggest_folder("CCTC lot 02.pdf")["folder"] == "4-Economie - Appel Offres/02_CCAG-CCAP"
    assert suggest_folder("CCTP lot 02.pdf")["folder"] == "4-Economie - Appel Offres/03_CCTP"
    assert suggest_folder("LRAR mise en demeure.pdf")["folder"] == "1-Administration/11_Correspondances/Courrier"
    assert suggest_folder("Re réunion.eml", extension="eml")["folder"] == "1-Administration/11_Correspondances/Courrier"
    assert suggest_folder("Facture honoraires 3.pdf")["folder"].endswith("/Factures")
    assert suggest_folder("Guide pedagogique CCTC.pdf")["folder"] == "4-Economie - Appel Offres/02_CCAG-CCAP"


def test_template_v8_keeps_every_v4_folder():
    """La v8 garde tous les dossiers de la v4, renumérotations mises à part. Par rapport à la v5 (réponses du 04/12/2026) :
    13_Données-Projet supprimé, 14_Classement renuméroté 13, 15_Communication renuméroté 14, Existant-Relevé ajouté
    (migrations 0012 et 0013). v8 (16/12/2026, migration 0015) : retour au gabarit A41_PROJET pour 03_Livrables
    (05_PCG, 06_DCE, 07_DOE, sans 06_PRO) et 12_Comptes-rendus/MO-MOE."""
    import json
    from app.services.referentiel import DATA, folder_paths, template
    hist = DATA.parent / "historique"
    v = {n: json.loads((hist / f"arborescence_a41_v{n}.json").read_text(encoding="utf-8")) for n in (4, 5, 6, 7)}
    paths = folder_paths()
    L, CR = "2-Conception/03_Livrables", "1-Administration/12_Comptes-rendus"
    v8_changes_old = {f"{L}/06_PRO", f"{L}/07_DCE", f"{L}/08_DOE", f"{CR}/MOA-MOE"}
    v8_changes_new = {f"{L}/06_DCE", f"{L}/07_DOE", f"{CR}/MO-MOE"}
    assert {d["path"] for d in v[4]["dossiers"]} - paths == {"1-Administration/15_Communication"} | v8_changes_old
    assert {d["path"] for d in v[5]["dossiers"]} - paths == {"1-Administration/13_Données-Projet", "1-Administration/14_Classement",
                                                           "1-Administration/15_Communication"} | v8_changes_old
    assert paths - {d["path"] for d in v[5]["dossiers"]} == {"1-Administration/13_Classement", "1-Administration/14_Communication",
                                                           "2-Conception/01_Données d'entrée/Existant-Relevé"} | v8_changes_new
    assert {d["path"] for d in v[6]["dossiers"]} ^ paths == {"1-Administration/15_Communication", "1-Administration/14_Communication"} \
        | v8_changes_old | v8_changes_new
    assert {d["path"] for d in v[7]["dossiers"]} ^ paths == v8_changes_old | v8_changes_new
    order = [d["path"] for d in template()["dossiers"]]
    assert order.index("1-Administration/12_Comptes-rendus") < order.index("1-Administration/13_Classement") \
        < order.index("1-Administration/14_Communication")
    # numérotation continue dans 1-Administration (arbitrage A6) : 10, 11, 12, 13, 14
    adm = [p.split("/")[1] for p in order if p.count("/") == 1 and p.startswith("1-Administration/")]
    assert [int(x.split("_")[0]) for x in adm] == [10, 11, 12, 13, 14]
    assert order.index("2-Conception/01_Données d'entrée/Contexte-Existant/Plan parcellaire") \
        < order.index("2-Conception/01_Données d'entrée/Existant-Relevé")
    t = template()
    assert t["version"].startswith("modèles v8") and t["conventions"]["date"] == "AAMMJJ"
    assert {s["sigle"] for s in t["sigles"]} >= {"MAT", "SHE", "VBI", "PCG", "CCTC"}
    assert all("AAAA" not in (d.get("gabarit_sous_dossier") or "") for d in t["dossiers"])


def test_template_follows_initial_a41_projet_gabarit():
    """Arborescence de référence = gabarit A41_PROJET fourni par l'agence (27/11/2026). Les seuls écarts sont ceux que
    l'agence a demandés : 13_Classement et 14_Communication (02/12 et 04/12), Existant-Relevé (04/12) ; les sous-dossiers
    modèles datés du gabarit (DATE-PHASE-INDICE, AAMMJJ-DESTINATAIRE-CONTENU, XXXX-XX-XX) sont portés par
    « gabarit_sous_dossier » au format AAMMJJ_… demandé le 02/12."""
    from app.services.referentiel import folder_paths, template
    L = "2-Conception/03_Livrables"
    livrables = [d["path"].rsplit("/", 1)[1] for d in template()["dossiers"] if d["path"].startswith(L + "/") and d["path"].count("/") == 2]
    assert livrables == ["01_DIAG", "02_ESQ", "03_APS", "04_APD", "05_PCG", "06_DCE", "07_DOE"]
    paths = folder_paths()
    assert "1-Administration/12_Comptes-rendus/MO-MOE" in paths and "1-Administration/12_Comptes-rendus/MOA-MOE" not in paths
    assert {p.split("/")[0] for p in paths} == {"1-Administration", "2-Conception", "3-Autorisation", "4-Economie - Appel Offres",
                                               "5-Réalisation", "6-Archivage phases"}
    gab = {d["path"]: d.get("gabarit_sous_dossier") for d in template()["dossiers"]}
    assert all(gab[f"{L}/{x}"] == "AAMMJJ_PHASE_INDICE" for x in livrables)


def test_phase_folders_follow_gabarit():
    from app.services.mission import DEFAULT_CATALOG
    from app.services.referentiel import PHASES, folder_paths
    paths = folder_paths()
    assert all(c["folder"] in paths for c in DEFAULT_CATALOG if c["folder"])
    f = {c["code"]: c["folder"] for c in DEFAULT_CATALOG}
    assert f["PRO"].endswith("/05_PCG") and f["DCE"].endswith("/06_DCE") and f["DOE"].endswith("/07_DOE")
    assert PHASES["dce"] == "06_DCE" and PHASES["pro"] == PHASES["pcg"] == "05_PCG"


def test_similar_documents(client, agency, project, tmp_path):
    h = agency["admin"]
    a = _up(client, h, tmp_path, "CCTP beton A.txt", "Béton armé classe d'exposition XC4, enrobage 30 mm, ciment CEM II, dalle de compression.".encode(), project["id"])["documents"][0]
    _up(client, h, tmp_path, "CCTP beton B.txt", "Dalle en béton armé : classe d'exposition XC4, enrobage des armatures 30 mm.".encode(), project["id"])
    _up(client, h, tmp_path, "Planning visite.txt", "Visite du site le mardi matin avec les entreprises candidates.".encode(), project["id"])
    sim = client.get(f"/api/documents/{a['id']}/similar", headers=h).json()
    assert sim and sim[0]["name"] == "CCTP beton B.txt" and all(s["id"] != a["id"] for s in sim)


# ------------------------------------------------------------------------------------------------ noms de fichiers
def test_accented_names_preserved(client, agency, project, tmp_path):
    """Les noms d'origine sont conservés, accents compris (« Pièces écrites – Réunion n°2 ») ;
    seuls les caractères interdits par Windows sont remplacés."""
    up = _up(client, agency["admin"], tmp_path, "Pièces écrites – Réunion n°2.txt", "Compte rendu".encode(), project["id"])
    assert up["documents"][0]["name"] == "Pièces écrites – Réunion n°2.txt"
    from app.services.storage import safe_filename
    assert safe_filename("a<b>c?.txt") == "a_b_c_.txt" and safe_filename("../../etc/passwd") == "passwd" and safe_filename("CON.txt") == "_CON.txt"


def test_zip_names_from_windows_are_decoded(client, agency, project, tmp_path):
    """Archive créée par l'Explorateur Windows (noms en CP850, sans drapeau UTF-8) : les accents sont restitués."""
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Pieces ecrites.txt", "contenu")      # nom ASCII de même longueur, sans drapeau UTF-8
    # remplacer le nom par son encodage OEM (CP850, 18 octets) dans l'en-tête local et le répertoire central
    raw = buf.getvalue().replace(b"Pieces ecrites.txt", "Pièces écrites.txt".encode("cp850"))
    assert zipfile.ZipFile(io.BytesIO(raw)).testzip() is None
    up = _up(client, agency["admin"], tmp_path, "Envoi.zip", raw, project["id"])
    assert [d["name"] for d in up["documents"]] == ["Pièces écrites.txt"]


def test_classement_classeurs_13():
    """Réponses de l'agence (02/12 et 04/12/2026) : classeurs dans 13_Classement (ex-14) ; 13_Données-Projet supprimé."""
    from app.services.referentiel import suggest_folder, template as load_template

    for n in ("Etiquettes classeurs DEMO-01.docx", "Dos de classeur chantier.pdf", "Intercalaires DCE.docx"):
        assert suggest_folder(n, extension=n.rsplit(".", 1)[1])["folder"] == "1-Administration/13_Classement"
    # « classeur » seul désigne aussi un fichier Excel : pas de classement dans 13 sur ce seul mot
    assert (suggest_folder("Classeur des surfaces.xlsx", extension="xlsx") or {}).get("folder") != "1-Administration/13_Classement"
    tpl = load_template()
    paths = {x["path"] for x in tpl["dossiers"]}
    assert "1-Administration/13_Données-Projet" not in paths and "1-Administration/14_Classement" not in paths
    assert not any(a["objet"] == "1-Administration/13_Données-Projet" for a in tpl["a_mettre_a_jour"])
    # arbitrage A6 (04/12/2026) : 15_Communication renuméroté 14 ; la question n'est plus en attente
    assert "1-Administration/14_Communication" in paths and "1-Administration/15_Communication" not in paths
    assert not any("Communication" in a["objet"] for a in tpl["a_mettre_a_jour"])
    assert suggest_folder("Communiqué de presse.pdf", extension="pdf")["folder"] == "1-Administration/14_Communication"


def test_referentiel_v6_notices_visites_releves():
    """Réponse de l'agence (04/12/2026) : notices → Études / Pièces écrites ; rapports de visite, relevés et existant →
    Données d'entrée / Existant-Relevé. Les relevés du géomètre et les notices thématiques gardent leur dossier."""
    from app.services.referentiel import suggest_folder
    ER = "2-Conception/01_Données d'entrée/Existant-Relevé"
    f = lambda n, **k: (suggest_folder(n, extension=n.rsplit(".", 1)[1], **k) or {})
    assert f("Notice descriptive APD.docx")["folder"] == "2-Conception/02_Etudes/01_Pièces écrites"
    assert f("Notice architecturale.docx")["certitude"] == "Probable"
    assert f("Notice sécurité incendie.pdf")["folder"].endswith("20_Securite incendie")
    assert f("Notice acoustique.pdf")["folder"].endswith("60_Acoustique")
    for n in ("Rapport de visite 241203.pdf", "Compte rendu de visite du site.docx", "Relevé des existants RDC.dwg",
              "Plan de l'existant R+1.pdf", "Etat des lieux avant travaux.pdf"):
        assert f(n)["folder"] == ER, n
    # visite de chantier : comptes rendus de chantier, confirmé par l'agence (arbitrage A7)
    for n in ("Rapport de visite de chantier n4.pdf", "Visite de chantier 241204.pdf"):
        v = f(n, project_status="chantier")
        assert v["folder"] == "5-Réalisation/09_CR" and v["certitude"] == "Probable", n
    # un relevé peut venir d'une visite de l'agence ou d'un document reçu (arbitrage A7)
    for n in ("Plans existants reçus du MO.pdf", "Documents de l'existant ancien architecte.pdf", "Visite de l'existant 241204.pdf"):
        assert f(n)["folder"] == ER and f(n)["certitude"] == "Probable", n
    assert f("Relevé topographique géomètre.pdf")["folder"].endswith("Contexte-Existant/Géometre")
    d = f("Diagnostic amiante.pdf")
    assert d["folder"] == "2-Conception/01_Données d'entrée/Contexte-Existant" and d["certitude"] == "Probable"
    # photos : routage inchangé (non visé par la réponse de l'agence)
    assert f("Photos existant façade.jpg")["folder"].endswith("Contexte-Existant/Photos")
    assert f("Relevé bancaire.pdf").get("folder") != ER
    # un CR de réunion d'études reste dans 12_Comptes-rendus
    assert f("Compte rendu réunion 12.pdf")["folder"] == "1-Administration/12_Comptes-rendus"


def test_name_keywords_win_over_content_and_photo_ocr_noise():
    """Audit 1.8 : un mot-clé du NOM l'emporte sur un mot-clé du contenu ; le bruit OCR d'une photo ne classe pas."""
    from app.services.referentiel import suggest_folder

    r = suggest_folder("261001_A41_PRJ_ADM_Contrat-MOE.pdf", text="Contrat de maîtrise d'œuvre. Honoraires 120 000 € HT.", extension="pdf")
    assert r["folder"] == "1-Administration/10_General/1_Contrat - Factures/Contrat" and r["certitude"] == "Probable"
    r = suggest_folder("Photo site existant.jpg", text="l En\nCr\nFICTIF\n", extension="jpg", project_status="etude")
    assert r["folder"] == "2-Conception/01_Données d'entrée/Contexte-Existant/Photos" and r["certitude"] == "À confirmer"
    long_text = ("Compte rendu de chantier numero quatre. Presents entreprise gros oeuvre maitre ouvrage architecte. "
                 "Avancement des travaux conforme au planning general, observations sur les reservations.")
    r = suggest_folder("IMG_2041.jpg", text=long_text, extension="jpg", project_status="chantier")
    assert r["folder"] == "5-Réalisation/09_CR" and r["certitude"] == "À confirmer"  # photo d'un vrai document : lue, mais à confirmer
