"""Audit 2026-11 — cycle de vie documentaire : corbeille, restauration, suppression définitive tracée,
téléchargements journalisés, versions jamais écrasées, filtres et historique sensible."""
from conftest import new_agency


def up(client, h, pid, name, data=b"contenu", **form):
    r = client.post("/api/documents/upload", files={"files": (name, data)}, data={"project_id": pid, **form}, headers=h)
    assert r.status_code == 201, r.text
    body = r.json()
    return (body["documents"] if isinstance(body, dict) else body)[0]


def test_trash_restore_purge(client):
    a = new_agency(("admin", "member", "viewer"))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "D", "name": "Docs"}, headers=h).json()
    d = up(client, h, p["id"], "note.txt", b"texte de la note de chantier")
    assert client.post(f"/api/documents/{d['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "doublon inutile"},
                       headers=h).status_code == 409  # jamais sans passage par la corbeille
    assert client.delete(f"/api/documents/{d['id']}", headers=a["viewer"]).status_code == 403
    assert client.delete(f"/api/documents/{d['id']}", headers=h).status_code == 200
    trash = client.get("/api/documents/trash", params={"project_id": p["id"]}, headers=h).json()
    assert [x["id"] for x in trash] == [d["id"]] and trash[0]["deleted_by"]
    assert client.post(f"/api/documents/{d['id']}/restore", headers=a["viewer"]).status_code == 403
    r = client.post(f"/api/documents/{d['id']}/restore", headers=a["member"])
    assert r.status_code == 200 and not r.json()["deleted"]
    assert client.get(f"/api/documents/{d['id']}/download", headers=h).content == b"texte de la note de chantier"
    # suppression définitive : administrateur, corbeille, confirmation et motif obligatoires
    client.delete(f"/api/documents/{d['id']}", headers=h)
    assert client.post(f"/api/documents/{d['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "doublon inutile"},
                       headers=a["member"]).status_code == 403
    assert client.post(f"/api/documents/{d['id']}/purge", json={"confirm": "oui", "reason": "doublon inutile"}, headers=h).status_code == 422
    assert client.post(f"/api/documents/{d['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "x"}, headers=h).status_code == 422
    r = client.post(f"/api/documents/{d['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "doublon inutile, original au dossier"},
                    headers=h)
    assert r.status_code == 200 and r.json()["files_erased"] == 1
    assert client.post(f"/api/documents/{d['id']}/restore", headers=h).status_code == 410
    assert client.get("/api/documents/trash", params={"project_id": p["id"]}, headers=h).json() == []
    hist = client.get("/api/history/activity", params={"entity_id": d["id"]}, headers=h).json()["items"]
    assert any(x["action"] == "purge_document" and "original au dossier" in x["summary"] for x in hist)
    assert any(x["action"] == "restore" for x in hist)


def test_shared_content_is_never_erased_and_contracts_are_protected(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "S", "name": "Partage"}, headers=h).json()
    d1 = up(client, h, p["id"], "copie1.txt", b"meme contenu")
    d2 = up(client, h, p["id"], "copie2.txt", b"meme contenu")
    client.delete(f"/api/documents/{d1['id']}", headers=h)
    r = client.post(f"/api/documents/{d1['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "copie en double"}, headers=h)
    assert r.json()["files_erased"] == 0  # le même contenu sert encore un autre document
    assert client.get(f"/api/documents/{d2['id']}/download", headers=h).content == b"meme contenu"
    f = up(client, h, p["id"], "facture.txt", b"FACTURE N 12\nNet a payer 1 200,00\nEcheance 01/05/2026", category="facture")
    client.delete(f"/api/documents/{f['id']}", headers=h)
    r = client.post(f"/api/documents/{f['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "erreur d'import"}, headers=h)
    assert r.status_code == 409 and "conservation" in r.json()["detail"]
    r = client.post(f"/api/documents/{f['id']}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT", "reason": "erreur d'import",
                                                             "retention_checked": True}, headers=h)
    assert r.status_code == 200


def test_downloads_are_logged_versions_kept_and_filters(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "V", "name": "Versions"}, headers=h).json()
    d = up(client, h, p["id"], "cr.txt", b"version 1")
    r = client.post(f"/api/documents/{d['id']}/versions", files={"file": ("cr.txt", b"version 2")}, headers=h)
    assert r.status_code == 201
    assert client.get(f"/api/documents/{d['id']}/download", params={"version": 1}, headers=a["member"]).content == b"version 1"
    assert client.get(f"/api/documents/{d['id']}/download", headers=a["member"]).content == b"version 2"
    hist = client.get("/api/history/activity", params={"entity_id": d["id"], "action": "download"}, headers=h).json()["items"]
    assert len(hist) == 2 and "version 1" in hist[-1]["summary"]
    sens = client.get("/api/history/activity", params={"level": "sensible"}, headers=h).json()["items"]
    assert sens and all(x["action"] in ("download", "delete", "validate", "export", "classify", "restore", "purge_document",
                                        "role_change", "sessions_revoked", "login_failed", "password_change", "invitation_creee",
                                        "invitation_revoquee", "parametre", "backup", "totp_disabled", "totp_reset", "purge_journaux")
                        for x in sens)
    f = up(client, h, p["id"], "F12.txt", b"FACTURE N F-12\nDate 01/03/2026\nNet a payer 1 200,00\nEcheance 01/04/2026")
    assert f["doc_kind"] == "facture"
    kinds = client.get("/api/documents", params={"project_id": p["id"], "doc_kind": "facture"}, headers=h).json()
    assert [x["id"] for x in kinds] == [f["id"]]
