"""Audit 1.8 — corrections issues de la simulation d'agence (20 opérations fictives) : statuts suspendu / abandonné et
indicateurs, trace de la version validée, lot de fichiers contrôlé avant enregistrement, catalogue des phases (PCG)."""
import io

from conftest import new_agency


def _project(client, h, code, **kw):
    r = client.post("/api/projects", json={"code": code, "name": f"Opération {code}", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _set_status(client, h, p, status):
    cur = client.get(f"/api/projects/{p['id']}", headers=h).json()
    body = {k: cur[k] for k in ("code", "name")} | {"status": status, "version": cur["version"]}
    r = client.put(f"/api/projects/{p['id']}", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _pdf(text="Pièce de test"):
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(50, 800, text)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_suspended_and_abandoned_statuses_drive_dashboard(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p1, p2, p3, p4 = (_project(client, h, f"S-{i}") for i in range(4))
    _set_status(client, h, p1, "chantier")
    s2 = _set_status(client, h, p2, "suspendu")
    _set_status(client, h, p3, "abandonne")
    _set_status(client, h, p4, "archive")
    assert s2["status"] == "suspendu"
    k = client.get("/api/dashboard", headers=h).json()["kpis"]
    # actifs : ni archivés (livrés) ni abandonnés ; le suspendu reste actif et est compté à part
    assert k["projets_actifs"] == 2 and k["suspendus"] == 1 and k["chantiers"] == 1
    # le changement de statut est tracé
    hist = client.get("/api/history/activity", params={"entity": "projects", "entity_id": p3["id"]}, headers=h)
    assert hist.status_code == 200 and "abandonne" in hist.text
    r = client.put(f"/api/projects/{p1['id']}", json={"code": "S-0", "name": "x", "status": "inconnu",
                                                      "version": client.get(f"/api/projects/{p1['id']}", headers=h).json()["version"]}, headers=h)
    assert r.status_code == 422


def test_last_validated_version_is_kept_after_new_version(client):
    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "V-1")
    r = client.post("/api/documents/upload", data={"project_id": p["id"]}, files=[("files", ("Plan RDC indice A.pdf", _pdf("A")))],
                    headers=a["member"])
    doc = r.json()["documents"][0]
    assert client.get(f"/api/documents/{doc['id']}", headers=a["admin"]).json()["last_validated"] is None
    # un collaborateur ne valide pas ; un administrateur oui
    assert client.put(f"/api/documents/{doc['id']}", json={"status": "valide", "version": doc["version"]}, headers=a["member"]).status_code == 403
    d = client.put(f"/api/documents/{doc['id']}", json={"status": "valide", "version": doc["version"]}, headers=a["admin"])
    assert d.status_code == 200 and d.json()["status"] == "valide"
    r = client.post(f"/api/documents/{doc['id']}/versions", files={"file": ("Plan RDC indice B.pdf", _pdf("B"))}, headers=a["member"])
    assert r.status_code == 201
    full = client.get(f"/api/documents/{doc['id']}", headers=a["admin"]).json()
    assert full["current_version"] == 2 and full["status"] == "a_verifier"
    lv = full["last_validated"]
    assert lv["number"] == 1 and lv["is_current"] is False and lv["by"]
    assert [v["number"] for v in full["versions"]] == [2, 1]  # rien n'est écrasé
    assert client.get(f"/api/documents/{doc['id']}/download?version=1", headers=a["member"]).status_code == 200


def test_batch_upload_is_checked_before_anything_is_stored(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "B-1")
    before = len(client.get("/api/documents", params={"project_id": p["id"]}, headers=a["admin"]).json())
    files = [("files", ("CR reunion 1.pdf", _pdf("CR 1"))), ("files", ("vide.pdf", b"")),
             ("files", ("faux.pdf", b"ceci n'est pas un pdf")), ("files", ("outil.exe", b"MZ\x90\x00"))]
    r = client.post("/api/documents/upload", data={"project_id": p["id"]}, files=files, headers=a["admin"])
    assert r.status_code in (415, 422), r.text
    msg = r.json()["detail"]
    assert "3 fichier(s) refusé(s) sur 4" in msg and "« vide.pdf »" in msg and "« faux.pdf »" in msg and "« outil.exe »" in msg
    assert "aucun fichier du lot n'a été enregistré" in msg
    assert len(client.get("/api/documents", params={"project_id": p["id"]}, headers=a["admin"]).json()) == before
    # le même lot sans les fichiers refusés passe
    r = client.post("/api/documents/upload", data={"project_id": p["id"]}, files=files[:1], headers=a["admin"])
    assert r.status_code == 201 and len(r.json()["documents"]) == 1


def test_special_characters_and_duplicates_are_kept_and_flagged(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "D-1")
    name = "Plan R+1 – façade « sud » #2 (été) n°3.pdf"
    data = _pdf("doublon")
    r1 = client.post("/api/documents/upload", data={"project_id": p["id"]}, files=[("files", (name, data))], headers=a["admin"]).json()
    assert r1["documents"][0]["name"] == name
    r2 = client.post("/api/documents/upload", data={"project_id": p["id"]}, files=[("files", ("copie.pdf", data))], headers=a["admin"]).json()
    ex = r2["extraction"][0]
    assert ex["doublon_de"] and ex["doublon_de"][0]["id"] == r1["documents"][0]["id"]  # signalé, pas fusionné
    assert r2["documents"][0]["id"] != r1["documents"][0]["id"]


def test_phase_catalog_pro_goes_to_pcg(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "C-1")
    phases = {x["code"]: x for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"]}
    assert phases["PRO"]["folder"] == "2-Conception/03_Livrables/05_PCG"
    assert phases["PC"]["folder"] == "3-Autorisation"


def test_demo_environment_refuses_real_agency(client):
    """Environnement de démonstration (marqueur .archipel41-demo) : création d'une agence réelle refusée côté serveur."""
    from app.config import get_settings

    marker = get_settings().data_dir / ".archipel41-demo"
    marker.write_text("{}", encoding="utf-8")
    try:
        st = client.get("/api/setup/status").json()
        assert st["demo_environment"] is True
        r = client.post("/api/setup", json={"agency_name": "Agence réelle", "admin_email": "vrai@agence.fr", "admin_name": "Vrai",
                                            "admin_password": "Vrai#Passe2026"})
        assert r.status_code == 403
        # une agence réelle déguisée (préfixe [DÉMO] mais adresse réelle) est refusée aussi
        r = client.post("/api/setup", json={"agency_name": "[DÉMO] Agence", "admin_email": "vrai@agence.fr", "admin_name": "Vrai",
                                            "admin_password": "Vrai#Passe2026"})
        assert r.status_code == 403
    finally:
        marker.unlink()
    assert client.get("/api/setup/status").json()["demo_environment"] is False
