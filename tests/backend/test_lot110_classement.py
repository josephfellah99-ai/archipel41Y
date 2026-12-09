"""1.10 — lot 1 : classer plusieurs documents d'un coup.

Vue « À classer » (proposition, certitude, nom conforme, présélection) et classement en lot traité pièce par pièce :
succès, conflit de version (409), droit refusé, pièce introuvable ; journal scellé ; aucune pièce modifiée à moitié."""
import uuid

from conftest import new_agency


def _up(client, h, pid, name, content=b"Texte de la piece."):
    r = client.post("/api/documents/upload", files=[("files", (name, content))], data={"project_id": pid}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["documents"][0]


def _proj(client, h, code=None):
    r = client.post("/api/projects", json={"code": code or f"L1-{uuid.uuid4().hex[:5]}", "name": "Opération lot 1"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _items(client, h, pid):
    r = client.get("/api/documents/a-classer", params={"project_id": pid}, headers=h)
    assert r.status_code == 200, r.text
    return {x["name"]: x for x in r.json()["items"]}


def _doc(client, h, did):
    return client.get(f"/api/documents/{did}", headers=h).json()


def test_a_classer_proposition_certitude_presselection(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    _up(client, h, p["id"], "Avenant n2 signé.txt")                                       # mot-clé dans le nom : Probable
    _up(client, h, p["id"], "Note 12.txt", b"Objet : ordre de service de demarrage des travaux du lot 02.")  # contenu : À confirmer
    _up(client, h, p["id"], "Divers.txt", b"Quelques mots sans rapport.")                  # aucune proposition
    _up(client, h, p["id"], "2026-12-04_Avenant n3.txt")                                   # nom hors convention (date)
    it = _items(client, h, p["id"])
    av = it["Avenant n2 signé.txt"]
    assert av["suggestion"]["certitude"] == "Probable" and av["suggestion"]["folder"].endswith("23_Avenants Marchés")
    assert av["preselection"] is True
    note = it["Note 12.txt"]
    assert note["suggestion"]["certitude"] == "À confirmer" and note["preselection"] is False   # jamais cochée d'office
    assert it["Divers.txt"]["suggestion"] is None and it["Divers.txt"]["preselection"] is False
    nm = it["2026-12-04_Avenant n3.txt"]["nommage"]
    assert nm["conforme"] is False and nm["proposition"] == "261204_Avenant n3.txt"
    # une pièce déjà classée n'est plus « à classer »
    d = av
    assert client.put(f"/api/documents/{d['id']}", json={"folder": "1-Administration/13_Classement", "version": d["version"]},
                      headers=h).status_code == 200
    assert "Avenant n2 signé.txt" not in _items(client, h, p["id"])


def test_classer_lot_resultat_par_piece_sans_modification_partielle(client, agency):
    from app.db import SessionLocal
    from app.models import AuditLog
    from app.services.journal import verify_chain

    h = agency["admin"]
    p = _proj(client, h)
    a = _up(client, h, p["id"], "2026-12-04_Avenant n4.txt")
    b = _up(client, h, p["id"], "Ordre de service n5.txt")
    c = _up(client, h, p["id"], "Divers 2.txt")
    it = _items(client, h, p["id"])
    sa = it[a["name"]]
    r = client.post("/api/documents/classer", json={"items": [
        {"id": a["id"], "folder": sa["suggestion"]["folder"], "version": sa["version"], "name": sa["nommage"]["proposition"]},
        {"id": b["id"], "folder": "5-Réalisation/05_Organisation chantier/64_OS", "version": b["version"] + 7},   # version périmée
        {"id": c["id"], "folder": "  ", "version": c["version"]},                                                # aucun dossier
        {"id": str(uuid.uuid4()), "folder": "1-Administration/13_Classement", "version": 1},                     # introuvable
        {"id": c["id"], "folder": "1-Administration/13_Classement", "version": c["version"], "name": "x" * 400},  # nom trop long
    ]}, headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    st = [x["statut"] for x in out["resultats"]]
    assert st == ["classe", "conflit", "invalide", "introuvable", "invalide"], out
    assert out["classes"] == 1 and out["echecs"] == 4
    assert all(x.get("message") for x in out["resultats"][1:])          # chaque échec est expliqué
    da, db_, dc = _doc(client, h, a["id"]), _doc(client, h, b["id"]), _doc(client, h, c["id"])
    assert da["folder"].endswith("23_Avenants Marchés") and da["name"] == "261204_Avenant n4.txt"
    assert db_["folder"] is None and db_["version"] == b["version"]     # conflit : rien d'écrit
    assert dc["folder"] is None and dc["name"] == "Divers 2.txt" and dc["version"] == c["version"]  # ni dossier ni nom à moitié
    # journal scellé : une entrée pour la pièce classée, avec avant / après du dossier et du nom ; chaîne intacte
    s = SessionLocal()
    try:
        logs = s.query(AuditLog).filter(AuditLog.entity_id == a["id"], AuditLog.action == "update").all()
        assert len(logs) == 1
        ch = logs[0].changes
        assert ch["folder"]["avant"] is None and ch["folder"]["apres"].endswith("23_Avenants Marchés")
        assert ch["name"] == {"avant": "2026-12-04_Avenant n4.txt", "apres": "261204_Avenant n4.txt"}
        assert logs[0].hash and logs[0].prev_hash is not None
        assert s.query(AuditLog).filter(AuditLog.entity_id.in_([b["id"], c["id"]]), AuditLog.action == "update").count() == 0
        assert verify_chain(s, agency["agency_id"])["intact"] is True
    finally:
        s.close()


def test_classer_lot_concurrence_409_rien_ecrase(client, agency):
    h, hm = agency["admin"], agency["member"]
    p = _proj(client, h)
    d = _up(client, h, p["id"], "Avenant n6.txt")
    v = d["version"]
    r1 = client.post("/api/documents/classer", json={"items": [{"id": d["id"], "folder": "5-Réalisation/01_Marchés - OS/23_Avenants Marchés", "version": v}]}, headers=h)
    r2 = client.post("/api/documents/classer", json={"items": [{"id": d["id"], "folder": "1-Administration/13_Classement", "version": v}]}, headers=hm)
    assert r1.json()["resultats"][0]["statut"] == "classe"
    assert r2.json()["resultats"][0]["statut"] == "conflit"
    assert _doc(client, h, d["id"])["folder"] == "5-Réalisation/01_Marchés - OS/23_Avenants Marchés"


def test_classer_lot_droits_verifies_par_le_serveur(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    d = _up(client, h, p["id"], "Avenant n7.txt")
    item = {"items": [{"id": d["id"], "folder": "1-Administration/13_Classement", "version": d["version"]}]}
    # consultation seule (rôle) : refusé d'emblée, rien n'est lu ni écrit
    assert client.post("/api/documents/classer", json=item, headers=agency["viewer"]).status_code == 403
    # invité par code d'accès : aucune route standard
    inv = client.post("/api/invitations", json={"kind": "projet", "label": "Invité lot 1", "project_ids": [p["id"]],
                                                "modules": ["fiche", "documents"], "valid_days": 1}, headers=h).json()
    g = client.post("/api/guest/redeem", json={"code": inv["code"]}).json()
    gh = {"Authorization": f"Bearer {g['token']}"}
    assert client.post("/api/documents/classer", json=item, headers=gh).status_code == 403
    assert client.get("/api/documents/a-classer", params={"project_id": p["id"]}, headers=gh).status_code == 403
    # autre agence : la pièce n'existe pas pour elle (son existence n'est pas révélée)
    other = new_agency(("admin",))
    r = client.post("/api/documents/classer", json=item, headers=other["admin"])
    assert r.status_code == 200 and r.json()["resultats"][0]["statut"] == "introuvable"
    assert client.get("/api/documents/a-classer", params={"project_id": p["id"]}, headers=other["admin"]).status_code == 404
    # collaborateur en consultation seule sur CE projet : droit refusé pièce par pièce
    client.put(f"/api/users/{agency['member_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=h)
    r = client.post("/api/documents/classer", json=item, headers=agency["member"])
    assert r.status_code == 200 and r.json()["resultats"][0]["statut"] == "droit_refuse"
    client.put(f"/api/users/{agency['member_id']}", json={"permissions": {}}, headers=h)
    assert _doc(client, h, d["id"])["folder"] is None      # aucune de ces tentatives n'a rien changé
    # le même collaborateur, avec l'accès en écriture, classe normalement
    r = client.post("/api/documents/classer", json=item, headers=agency["member"])
    assert r.json()["resultats"][0]["statut"] == "classe"


def test_classer_lot_vingt_pieces_et_limites(client, agency):
    h = agency["admin"]
    p = _proj(client, h)
    files = [("files", (f"Avenant n{i}.txt", f"Avenant numero {i}".encode())) for i in range(20)]
    r = client.post("/api/documents/upload", files=files, data={"project_id": p["id"]}, headers=h)
    assert r.status_code == 201 and len(r.json()["documents"]) == 20
    it = _items(client, h, p["id"])
    sel = [{"id": x["id"], "folder": x["suggestion"]["folder"], "version": x["version"]} for x in it.values() if x["preselection"]]
    assert len(sel) == 20
    out = client.post("/api/documents/classer", json={"items": sel}, headers=h).json()
    assert out["classes"] == 20 and out["echecs"] == 0
    assert _items(client, h, p["id"]) == {}
    assert client.post("/api/documents/classer", json={"items": []}, headers=h).status_code == 422
    assert client.post("/api/documents/classer", json={"items": [{"id": "x"}] * 501}, headers=h).status_code == 422
