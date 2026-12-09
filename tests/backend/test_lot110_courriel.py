"""1.10 — lot 2 : courriels (.eml) et pièces jointes. Courriels fictifs générés ici (aucun courriel réel)."""
import io
import logging
import uuid
import zipfile
from email.message import EmailMessage

from conftest import new_agency

ADDR = "mo.fictif@exemple.test"


def _pdf(text="Document fictif"):
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(40, 800, text)
    c.showPage()
    c.save()
    return buf.getvalue()


def _docx(text):
    import docx

    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _jpg(size=(900, 700)):
    from PIL import Image

    buf = io.BytesIO()
    Image.effect_noise(size, 64).convert("RGB").save(buf, "JPEG", quality=95)
    return buf.getvalue()


def _png_small():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 20), (20, 80, 60)).save(buf, "PNG")
    return buf.getvalue()


def _msg(subject="Pièces lot 02", date="Thu, 03 Dec 2026 10:15:00 +0100"):
    m = EmailMessage()
    m["From"] = f"Bureau MO fictif <{ADDR}>"
    m["To"] = "agence@exemple.test"
    m["Subject"] = subject
    m["Date"] = date
    m.set_content("Bonjour, veuillez trouver ci-joint les pièces. Message fictif de test.")
    return m


def _proj(client, h):
    r = client.post("/api/projects", json={"code": f"L2-{uuid.uuid4().hex[:5]}", "name": "Opération courriels", "status": "chantier"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _up(client, h, pid, name, data):
    return client.post("/api/documents/upload", files=[("files", (name, data))], data={"project_id": pid}, headers=h)


def _get(client, h, did):
    return client.get(f"/api/documents/{did}", headers=h).json()


def test_courriel_trois_pieces_jointes_liees_et_proposees(client, agency, caplog):
    h = agency["admin"]
    p = _proj(client, h)
    m = _msg()
    m.add_attachment(_pdf("Compte rendu de chantier n4"), maintype="application", subtype="pdf", filename="CR chantier n4.pdf")
    m.add_attachment(_docx("Notice descriptive"), maintype="application",
                     subtype="vnd.openxmlformats-officedocument.wordprocessingml.document", filename="Notice descriptive.docx")
    m.add_attachment(_jpg(), maintype="image", subtype="jpeg", filename="Photo facade.jpg")
    with caplog.at_level(logging.DEBUG):
        r = _up(client, h, p["id"], "Pieces lot 02.eml", bytes(m))
    assert r.status_code == 201, r.text
    out = r.json()
    assert len(out["documents"]) == 4                       # le courriel + 3 pièces jointes
    mail = next(d for d in out["documents"] if d["extension"] == "eml")
    info = _get(client, h, mail["id"])
    c = info["linked"]["courriel"]
    assert c["objet"] == "Pièces lot 02" and c["date"].startswith("2026-12-03") and len(c["pieces_jointes"]) == 3
    assert "De : Bureau MO fictif" in info["description"] and "Objet : Pièces lot 02" in info["description"]
    pieces = [_get(client, h, i) for i in c["pieces_jointes"]]
    assert {x["name"] for x in pieces} == {"CR chantier n4.pdf", "Notice descriptive.docx", "Photo facade.jpg"}
    for x in pieces:   # lien dans les deux sens, date du courriel
        assert x["linked"]["courriel_id"] == mail["id"] and x["linked"]["courriel_date"].startswith("2026-12-03")
        assert mail["id"] in x["related_ids"] and x["id"] in info["related_ids"]
        assert "03/12/2026" in x["description"]
    # chaque pièce jointe a sa proposition de classement, dans « À classer » ; le courriel est proposé dans Courrier
    ac = {x["name"]: x for x in client.get("/api/documents/a-classer", params={"project_id": p["id"]}, headers=h).json()["items"]}
    for n in ("CR chantier n4.pdf", "Notice descriptive.docx", "Photo facade.jpg"):
        assert ac[n]["suggestion"] and ac[n]["suggestion"]["folder"], n
    assert ac["CR chantier n4.pdf"]["suggestion"]["folder"] == "5-Réalisation/09_CR"
    assert ac["Pieces lot 02.eml"]["suggestion"]["folder"] == "1-Administration/11_Correspondances/Courrier"
    assert ac["Pieces lot 02.eml"]["preselection"] is False
    # l'original est conservé intact (même empreinte)
    import hashlib

    v = info["versions"][0]
    assert v["sha256"] == hashlib.sha256(bytes(m)).hexdigest()
    # aucune adresse électronique dans les traces du serveur ni dans le journal technique
    assert ADDR not in caplog.text
    from app.db import SessionLocal
    from app.models import ErrorLog

    s = SessionLocal()
    try:
        assert not [e for e in s.query(ErrorLog).all() if ADDR in (e.message or "") + str(e.context or "")]
    finally:
        s.close()


def test_piece_interdite_refusee_les_autres_importees(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    m = _msg("Envoi avec outil")
    m.add_attachment(_pdf("Avenant n3"), maintype="application", subtype="pdf", filename="Avenant n3.pdf")
    m.add_attachment(b"MZ\x90\x00 programme", maintype="application", subtype="octet-stream", filename="installeur.exe")
    m.add_attachment(b"<html><script>alert(1)</script></html>", maintype="text", subtype="html", filename="page.html")
    r = _up(client, h, p["id"], "Envoi avec outil.eml", bytes(m))
    assert r.status_code == 201, r.text
    docs = r.json()["documents"]
    assert sorted(d["name"] for d in docs) == ["Avenant n3.pdf", "Envoi avec outil.eml"]
    mail = next(d for d in docs if d["extension"] == "eml")
    c = _get(client, h, mail["id"])["linked"]["courriel"]
    refused = {x["nom"]: x["motif"] for x in c["refusees"]}
    assert set(refused) == {"installeur.exe", "page.html"} and all(refused.values())
    rep = next(x for x in r.json()["extraction"] if x["document_id"] == mail["id"])
    assert any("installeur.exe" in w for w in rep["warnings"])          # refus nommé dans le compte rendu d'import


def test_courriel_endommage_conserve_avec_message(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    r = _up(client, h, p["id"], "Message abime.eml", b"\x00\x01\x02 contenu binaire sans en-tete " * 20)
    assert r.status_code == 201, r.text
    d = r.json()["documents"][0]
    rep = r.json()["extraction"][0]
    assert len(r.json()["documents"]) == 1
    assert any("courriel" in w.lower() and "structure" in w for w in rep["warnings"])
    c = _get(client, h, d["id"])["linked"]["courriel"]
    assert c["erreur"] and "structure d'un courriel" in c["erreur"]


def test_doublon_signale_et_lien_propose(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    data = _pdf("Ordre de service n7 fictif")
    first = _up(client, h, p["id"], "OS n7.pdf", data).json()["documents"][0]
    m = _msg("Renvoi OS")
    m.add_attachment(data, maintype="application", subtype="pdf", filename="OS n7 (copie).pdf")
    m.add_attachment(_pdf("Autre"), maintype="application", subtype="pdf", filename="Autre.pdf")
    r = _up(client, h, p["id"], "Renvoi OS.eml", bytes(m))
    names = sorted(d["name"] for d in r.json()["documents"])
    assert names == ["Autre.pdf", "Renvoi OS.eml"]                     # pas de copie silencieuse
    mail = next(d for d in r.json()["documents"] if d["extension"] == "eml")
    c = _get(client, h, mail["id"])["linked"]["courriel"]
    assert c["doublons"] == [{"nom": "OS n7 (copie).pdf", "document_id": first["id"], "document_nom": "OS n7.pdf"}]
    rr = client.post(f"/api/documents/{mail['id']}/courriel/lier", json={"document_id": first["id"]}, headers=h)
    assert rr.status_code == 200, rr.text
    assert first["id"] in _get(client, h, mail["id"])["related_ids"] and mail["id"] in _get(client, h, first["id"])["related_ids"]


def test_images_de_signature_a_la_demande(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    m = _msg("Avec signature")
    m.add_attachment(_pdf("Plan"), maintype="application", subtype="pdf", filename="Plan RDC.pdf")
    sig = EmailMessage()
    sig.set_content(_png_small(), maintype="image", subtype="png", disposition="inline", cid="<logo-fictif>")
    m.attach(sig)
    r = _up(client, h, p["id"], "Avec signature.eml", bytes(m))
    assert sorted(d["name"] for d in r.json()["documents"]) == ["Avec signature.eml", "Plan RDC.pdf"]   # signature non importée
    mail = next(d for d in r.json()["documents"] if d["extension"] == "eml")
    sigs = _get(client, h, mail["id"])["linked"]["courriel"]["images_signature"]
    assert len(sigs) == 1 and sigs[0]["taille"] < 50 * 1024
    # importer à la demande : droits vérifiés par le serveur
    url = f"/api/documents/{mail['id']}/courriel/signatures"
    assert client.post(url, json={"indices": [0]}, headers=agency["viewer"]).status_code == 403
    assert client.post(url, json={"indices": [0]}, headers=new_agency(("admin",))["admin"]).status_code == 404
    rr = client.post(url, json={"indices": [0]}, headers=h)
    assert rr.status_code == 200, rr.text
    new = rr.json()["documents"]
    assert len(new) == 1 and _get(client, h, new[0]["id"])["linked"]["courriel_id"] == mail["id"]
    again = client.post(url, json={"indices": [0]}, headers=h).json()
    assert again["documents"] == [] and again["doublons"]                 # deuxième import : doublon, pas de copie
    assert client.post(url, json={"indices": [5]}, headers=h).status_code == 422


def test_courriels_imbriques_profondeur_3(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    n2 = _msg("Transfert niveau 2")
    n2.add_attachment(_pdf("Avenant transfere"), maintype="application", subtype="pdf", filename="Avenant transfere.pdf")
    n3, n4 = _msg("Transfert niveau 3"), _msg("Transfert niveau 4")
    n3.add_attachment(_pdf("Niveau 3"), maintype="application", subtype="pdf", filename="Niveau 3.pdf")
    n4.add_attachment(_pdf("Trop profond"), maintype="application", subtype="pdf", filename="Trop profond.pdf")
    n3.add_attachment(n4)
    n2.add_attachment(n3)
    m = _msg("Transfert niveau 1")
    m.add_attachment(n2)
    r = _up(client, h, p["id"], "Transferts.eml", bytes(m))
    names = sorted(d["name"] for d in r.json()["documents"])
    assert names == ["Avenant transfere.pdf", "Niveau 3.pdf", "Transferts.eml"]
    mail = next(d for d in r.json()["documents"] if d["extension"] == "eml")
    c = _get(client, h, mail["id"])["linked"]["courriel"]
    assert c["hors_profondeur"] == ["Transfert niveau 4"]


def test_archive_suspecte_refusee_archive_saine_conservee(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("zeros.txt", b"0" * (30 * 1024 * 1024))
    ok = io.BytesIO()
    with zipfile.ZipFile(ok, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("note.txt", "Note fictive")
    m = _msg("Archives")
    m.add_attachment(bomb.getvalue(), maintype="application", subtype="zip", filename="Releves.zip")
    m.add_attachment(ok.getvalue(), maintype="application", subtype="zip", filename="Notes.zip")
    m.add_attachment(b"PK\x03\x04 tronque", maintype="application", subtype="zip", filename="Abime.zip")
    r = _up(client, h, p["id"], "Archives.eml", bytes(m))
    assert sorted(d["name"] for d in r.json()["documents"]) == ["Archives.eml", "Notes.zip"]
    mail = next(d for d in r.json()["documents"] if d["extension"] == "eml")
    refused = {x["nom"]: x["motif"] for x in _get(client, h, mail["id"])["linked"]["courriel"]["refusees"]}
    assert "suspecte" in refused["Releves.zip"] and "illisible" in refused["Abime.zip"]


def test_msg_conserve_tel_quel(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    r = _up(client, h, p["id"], "Message Outlook.msg", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    assert r.status_code == 201 and len(r.json()["documents"]) == 1
    rep = r.json()["extraction"][0]
    assert any("pas disponible" in w for w in rep["warnings"]), str(rep)
    c = _get(client, h, r.json()["documents"][0]["id"])["linked"]["courriel"]
    assert c["format"] == "msg" and c["extraction"] == "non_disponible"


def test_invite_et_lecteur_ne_peuvent_pas_lier(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    m = _msg("Lien")
    m.add_attachment(_pdf("x"), maintype="application", subtype="pdf", filename="X.pdf")
    mail = next(d for d in _up(client, h, p["id"], "Lien.eml", bytes(m)).json()["documents"] if d["extension"] == "eml")
    other = _up(client, h, p["id"], "Y.pdf", _pdf("y")).json()["documents"][0]
    url = f"/api/documents/{mail['id']}/courriel/lier"
    assert client.post(url, json={"document_id": other["id"]}, headers=agency["viewer"]).status_code == 403
    assert client.post(url, json={"document_id": other["id"]}, headers=new_agency(("admin",))["admin"]).status_code == 404
    assert client.post(url, json={"document_id": str(uuid.uuid4())}, headers=h).status_code == 404
