"""1.10 — courriels de test FICTIFS (.eml), générés à la demande : aucun courriel réel n'est utilisé ni conservé.

    python tests/scenarios/courriels_fictifs.py DOSSIER   → écrit les .eml dans DOSSIER et affiche leur liste (JSON)

Utilisé par le parcours navigateur (tests/e2e/lot110.cjs) et les scénarios agence. Adresses en exemple.test (RFC 2606).
"""
from __future__ import annotations

import io
import json
import sys
from email.message import EmailMessage
from pathlib import Path

EXPEDITEUR = "Bureau MO fictif <mo.fictif@exemple.test>"


def _pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(40, 800, text)
    c.showPage()
    c.save()
    return buf.getvalue()


def _docx(text: str) -> bytes:
    import docx

    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _image(fmt: str, size: tuple[int, int], photo: bool) -> bytes:
    from PIL import Image

    if photo:  # « photographie » : dégradé lisse (un bruit aléatoire ferait lire des caractères parasites à l'OCR)
        img = Image.linear_gradient("L").resize(size).convert("RGB")
    else:
        img = Image.new("RGB", size, (20, 80, 60))
    buf = io.BytesIO()
    img.save(buf, fmt, **({"quality": 95} if fmt == "JPEG" else {}))
    return buf.getvalue()


def _message(subject: str, date: str = "Thu, 03 Dec 2026 10:15:00 +0100") -> EmailMessage:
    m = EmailMessage()
    m["From"] = EXPEDITEUR
    m["To"] = "agence@exemple.test"
    m["Subject"] = subject
    m["Date"] = date
    m.set_content("Bonjour,\nVeuillez trouver ci-joint les pièces.\nMessage fictif généré pour les tests d'Archipel41.")
    return m


def courriels() -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    # 1. trois pièces jointes (PDF, DOCX, JPG) + une image de signature incluse dans le corps
    m = _message("Pieces marche lot 02")
    m.add_attachment(_pdf("Compte rendu de chantier n4 (fictif)"), maintype="application", subtype="pdf", filename="CR chantier n4.pdf")
    m.add_attachment(_docx("Notice descriptive (fictive)"), maintype="application",
                     subtype="vnd.openxmlformats-officedocument.wordprocessingml.document", filename="Notice descriptive.docx")
    m.add_attachment(_image("JPEG", (900, 700), True), maintype="image", subtype="jpeg", filename="Photo facade.jpg")
    sig = EmailMessage()
    sig.set_content(_image("PNG", (40, 20), False), maintype="image", subtype="png", disposition="inline", cid="<logo-fictif>")
    m.attach(sig)
    out["Pieces marche lot 02.eml"] = bytes(m)
    # 2. une pièce autorisée, une pièce interdite (exécutable)
    m = _message("Envoi avec outil")
    m.add_attachment(_pdf("Avenant n3 (fictif)"), maintype="application", subtype="pdf", filename="Avenant n3 courriel.pdf")
    m.add_attachment(b"MZ\x90\x00 programme fictif", maintype="application", subtype="octet-stream", filename="installeur.exe")
    out["Envoi avec outil.eml"] = bytes(m)
    # 3. fichier endommagé (aucune structure de courriel)
    out["Message abime.eml"] = b"\x00\x01\x02 contenu binaire sans en-tete " * 20
    return out


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=True)
    noms = []
    for nom, data in courriels().items():
        (dest / nom).write_bytes(data)
        noms.append(nom)
    print(json.dumps(noms))
