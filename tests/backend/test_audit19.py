"""Audit 1.9 — sécurisation : chaque test reproduit l'attaque constatée avant correction.

SEC-01  rejeu hors ligne (X-Client-Id) : l'identifiant d'un événement d'une AUTRE agence ne renvoie plus son contenu ;
SEC-02  conflits de synchronisation : empreintes de mots de passe jamais renvoyées ; un conflit n'est visible / tranchable que
        par qui a les droits sur l'élément ; élément absent → refus explicite ; résolution inscrite au journal scellé ;
SEC-03  service WFS : le serveur n'interroge ni sa propre machine, ni les métadonnées cloud ; réseau interne réservé à
        l'administrateur ; aucune requête n'est émise pour une adresse refusée ;
SEC-04  fichiers actifs (SVG, HTML) servis par l'API : isolés (CSP sandbox) ; photos de réserve : images seulement, lot
        contrôlé en entier ;
SEC-05  exports CSV / XLSX : un libellé « =… » ne devient pas une formule (injection de formules).
INT-01  échéancier d'honoraires enregistré « en bloc » : deux personnes l'éditent en même temps, la seconde ne remplace
        plus en silence le travail de la première (409, rien d'enregistré) ;
INT-02  réglages financiers (IBAN, n° de TVA, numérotation) : chaque changement est inscrit au journal avec l'avant / après,
        les clés d'API n'y apparaissent jamais ; une saisie non numérique est refusée (422) au lieu d'une erreur 500 ;
INT-03  restauration : la sauvegarde d'une autre agence du même serveur est refusée AVANT toute suppression (auparavant :
        erreur 500 en cours de restauration) ; un échec de base en cours de restauration annule tout (409 explicite) ;
SEC-06  envoi démesuré : refusé (413) sur la taille annoncée, avant toute lecture en mémoire ; restauration exclue ;
SEC-07  opération ouverte en CONSULTATION seule : import de devis / DPGF / CCTP, comparaison et analyse urbanisme refusés
        (auparavant : la pièce importée était ajoutée aux documents de l'opération).
"""
import csv
import io
import uuid
from datetime import datetime, timedelta, timezone

from conftest import new_agency


# ------------------------------------------------------------------ SEC-01
def test_sec01_client_id_replay_cannot_read_other_agency_event(client, agency):
    start = datetime.now(timezone.utc) + timedelta(days=2)
    ev = {"title": "Comité confidentiel agence A", "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(),
          "location": "Salle secrète", "participants": []}
    a = client.post("/api/events", json=ev, headers=agency["admin"]).json()["event"]
    other = new_agency(("admin",))
    r = client.post("/api/events", json={**ev, "title": "Mon rendez-vous"}, headers={**other["admin"], "X-Client-Id": a["id"]})
    assert r.status_code == 404 and "Comité confidentiel" not in r.text and "Salle secrète" not in r.text
    # le rejeu légitime (même agence, même identifiant) renvoie toujours l'événement sans le dupliquer
    cid = str(uuid.uuid4())
    r1 = client.post("/api/events", json=ev, headers={**agency["admin"], "X-Client-Id": cid})
    r2 = client.post("/api/events", json=ev, headers={**agency["member"], "X-Client-Id": cid})
    assert r1.status_code == 201 and r2.status_code == 201 and r1.json()["event"]["id"] == r2.json()["event"]["id"] == cid


# ------------------------------------------------------------------ SEC-02
def _conflict(agency_id, entity, entity_id, local, remote):
    from app.db import SessionLocal
    from app.models import SyncConflict

    db = SessionLocal()
    c = SyncConflict(agency_id=agency_id, entity=entity, entity_id=entity_id, local_data=local, remote_data=remote,
                     local_version=2, remote_version=3)
    db.add(c)
    db.commit()
    cid = c.id
    db.close()
    return cid


def test_sec02_sync_conflicts_hide_secrets_and_respect_rights(client, agency):
    h_admin, h_viewer, h_member = agency["admin"], agency["viewer"], agency["member"]
    conf = client.post("/api/projects", json={"code": "C-19", "name": "Opération confidentielle", "confidential": True}, headers=h_admin).json()
    uid = agency["member_id"]
    c_user = _conflict(agency["agency_id"], "users", uid, {"id": uid, "full_name": "X", "password_hash": "pbkdf2_sha256$1$aa$bb"},
                       {"id": uid, "full_name": "Y", "password_hash": "pbkdf2_sha256$1$cc$dd", "totp_secret": "S3CR3T"})
    c_conf = _conflict(agency["agency_id"], "projects", conf["id"], {"id": conf["id"], "name": "A"}, {"id": conf["id"], "name": "B"})
    c_gone = _conflict(agency["agency_id"], "lots", str(uuid.uuid4()), {"name": "lot local"}, {"name": "lot serveur"})

    seen_viewer = {c["id"] for c in client.get("/api/sync/conflicts", headers=h_viewer).json()}
    assert c_user not in seen_viewer and c_conf not in seen_viewer  # comptes et opération confidentielle : invisibles
    adm = client.get("/api/sync/conflicts", headers=h_admin)
    assert adm.status_code == 200 and "password_hash" not in adm.text and "S3CR3T" not in adm.text and "pbkdf2" not in adm.text
    assert c_user in {c["id"] for c in adm.json()}
    # un collaborateur ne tranche pas un conflit sur un compte (même le sien) ni sur une opération qui ne lui est pas ouverte
    assert client.post(f"/api/sync/conflicts/{c_user}/resolve", json={"keep": "local"}, headers=h_member).status_code == 404
    assert client.post(f"/api/sync/conflicts/{c_conf}/resolve", json={"keep": "local"}, headers=h_member).status_code == 404
    # élément absent de ce poste : refus explicite (auparavant : erreur 500)
    r = client.post(f"/api/sync/conflicts/{c_gone}/resolve", json={"keep": "remote"}, headers=h_admin)
    assert r.status_code == 409 and "n'existe plus" in r.json()["detail"]
    # résolution légitime : inscrite au journal scellé
    assert client.post(f"/api/sync/conflicts/{c_conf}/resolve", json={"keep": "remote"}, headers=h_admin).status_code == 200
    from app.db import SessionLocal
    from app.models import AuditLog

    db = SessionLocal()
    e = db.query(AuditLog).filter(AuditLog.action == "sync_resolve", AuditLog.entity_id == conf["id"]).one()
    assert e.hash and e.agency_id == agency["agency_id"]
    db.close()
    assert client.get("/api/history/integrity", headers=h_admin).json().get("intact", True) is True


# ------------------------------------------------------------------ SEC-03
def test_sec03_wfs_refuses_internal_addresses(client, agency, monkeypatch):
    import httpx

    p = client.post("/api/projects", json={"code": "W-19", "name": "Terrain WFS"}, headers=agency["admin"]).json()
    calls = []
    real = httpx.Client

    def fake_client(*args, **kw):
        def handler(req):
            calls.append(str(req.url))
            return httpx.Response(200, json={"type": "FeatureCollection", "features": [
                {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-1.55, 47.22]}, "properties": {"id": 1}}]})
        kw["transport"] = httpx.MockTransport(handler)
        return real(*args, **kw)

    monkeypatch.setattr("app.routers.geo.httpx.Client", fake_client)
    url = f"/api/projects/{p['id']}/geo/service"
    for bad in ("http://127.0.0.1:8000/api/system/info", "http://169.254.169.254/latest/meta-data/", "http://localhost/wfs",
                "http://[::1]/wfs", "http://0.0.0.0/wfs", "http://2130706433/", "http://user:pw@wxs.example.fr/wfs"):
        r = client.post(url, json={"kind": "wfs", "url": bad, "layers": "x"}, headers=agency["admin"])
        assert r.status_code == 422, (bad, r.text)
    r = client.post(url, json={"kind": "wfs", "url": "http://10.20.30.40/geoserver/wfs", "layers": "x"}, headers=agency["member"])
    assert r.status_code == 403 and "administrateur" in r.json()["detail"]
    assert calls == []  # aucune requête émise pour une adresse refusée
    # serveur cartographique de l'intranet déclaré par un administrateur : accepté
    r = client.post(url, json={"kind": "wfs", "url": "http://10.20.30.40/geoserver/wfs", "layers": "x"}, headers=agency["admin"])
    assert r.status_code == 201 and len(calls) == 1


# ------------------------------------------------------------------ SEC-04
def test_sec04_active_files_are_sandboxed_by_the_api():
    from fastapi import FastAPI
    from fastapi.responses import Response
    from fastapi.testclient import TestClient

    from app.main import SecurityHeaders

    app = FastAPI()
    app.add_middleware(SecurityHeaders)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    app.get("/api/x.svg")(lambda: Response(svg, media_type="image/svg+xml"))
    app.get("/api/x.html")(lambda: Response(b"<script>1</script>", media_type="text/html"))
    app.get("/api/x.png")(lambda: Response(b"\x89PNG", media_type="image/png"))
    with TestClient(app) as c:
        for path in ("/api/x.svg", "/api/x.html"):
            h = c.get(path).headers
            assert h["content-security-policy"].startswith("sandbox") and h["x-content-type-options"] == "nosniff"
        assert "content-security-policy" not in c.get("/api/x.png").headers


def test_sec04_observation_photos_are_images_only(client, agency):
    h = agency["admin"]
    p = client.post("/api/projects", json={"code": "R-19", "name": "Réserves"}, headers=h).json()
    o = client.post("/api/observations", json={"project_id": p["id"], "title": "Fissure"}, headers=h).json()
    before = client.get("/api/documents", params={"project_id": p["id"]}, headers=h).json()
    n_before = len(before["items"] if isinstance(before, dict) else before)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'
    jpg = b"\xff\xd8\xff\xe0" + b"0" * 64
    r = client.post(f"/api/observations/{o['id']}/photos", files=[("files", ("ok.jpg", jpg)), ("files", ("piege.svg", svg))], headers=h)
    assert r.status_code == 415 and "piege.svg" in r.json()["detail"]
    after = client.get("/api/documents", params={"project_id": p["id"]}, headers=h).json()
    assert len(after["items"] if isinstance(after, dict) else after) == n_before  # lot refusé en entier, rien d'enregistré
    assert client.post(f"/api/observations/{o['id']}/photos", files=[("files", ("ok.jpg", jpg))], headers=h).status_code == 201


# ------------------------------------------------------------------ SEC-05
def test_sec05_exports_do_not_create_formulas(client, agency):
    import openpyxl

    from app.services.exports import safe_cell, to_csv, to_xlsx

    assert safe_cell("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")" and safe_cell("@SUM(A1)").startswith("'")
    assert safe_cell("-12,5") == "-12,5" and safe_cell(-3) == -3 and safe_cell("Lot 02") == "Lot 02"
    x = to_xlsx("Rapport", [{"type": "table", "columns": ["Poste"], "rows": [["=1+1"], ["=cmd|' /C calc'!A0"]]}])
    ws = openpyxl.load_workbook(io.BytesIO(x)).active
    assert all(c.data_type != "f" for r in ws.iter_rows() for c in r)
    rows = list(csv.reader(io.StringIO(to_csv("t", [{"type": "table", "columns": ["a"], "rows": [["=1+1"]]}]).decode("utf-8-sig")), delimiter=";"))
    assert rows[1] == ["'=1+1"]
    # bout en bout : un nom d'opération piégé, puis export du journal d'activité
    h = agency["admin"]
    client.post("/api/projects", json={"code": "X-19", "name": "=HYPERLINK(\"http://pirate\",\"clic\")"}, headers=h)
    j = client.get("/api/history/activity/export?fmt=csv", headers=h)
    cells = [c for row in csv.reader(io.StringIO(j.content.decode("utf-8-sig")), delimiter=";") for c in row]
    assert not any(c.startswith(("=", "@")) for c in cells)


# ------------------------------------------------------------------ INT-01
def test_int01_billing_plan_concurrent_edit_409(client):
    from test_erp_honoraires import setup

    a, p, _ = setup(client)
    c = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": "Contrat", "lines": [{"phase_code": "ESQ", "amount_ht": 4000},
                                                                                                    {"phase_code": "APS", "amount_ht": 6000}]},
                    headers=a["admin"]).json()
    client.post(f"/api/fee-contracts/{c['id']}/sign", json={}, headers=a["admin"])
    assert client.post(f"/api/fee-contracts/{c['id']}/billing-plan/from-phases", headers=a["admin"]).json()["created"] == 2

    def plan():
        return client.get(f"/api/projects/{p['id']}/fees", headers=a["admin"]).json()["contracts"][0]["billing"]

    loaded = [{"id": b["id"], "version": b["version"]} for b in plan()]  # les deux personnes ouvrent l'échéancier
    url = f"/api/fee-contracts/{c['id']}/billing-plan"
    first = {"base": loaded, "items": [{"phase_code": "ESQ", "label": "Esquisse (1re personne)", "amount_ht": 4000}]}
    assert client.put(url, json=first, headers=a["admin"]).status_code == 200
    second = {"base": loaded, "items": [{"phase_code": "APS", "label": "APS (2e personne)", "amount_ht": 6000}]}
    r = client.put(url, json=second, headers=a["manager"])
    assert r.status_code == 409 and "rien n'a été enregistré" in r.text
    assert [b["label"] for b in plan()] == ["Esquisse (1re personne)"]  # le travail de la 1re personne est intact
    # après rechargement, la 2e personne enregistre normalement
    fresh = [{"id": b["id"], "version": b["version"]} for b in plan()]
    assert client.put(url, json={**second, "base": fresh}, headers=a["manager"]).status_code == 200
    assert [b["label"] for b in plan()] == ["APS (2e personne)"]


# ------------------------------------------------------------------ INT-02
def test_int02_financial_settings_traced_before_after(client, agency):
    from app.db import SessionLocal
    from app.models import AuditLog

    h = agency["admin"]
    assert client.put("/api/fees/settings", json={"iban": "FR76 1111 2222 3333", "prefix": "FA"}, headers=h).status_code == 200
    assert client.put("/api/fees/settings", json={"iban": "FR76 9999 8888 7777"}, headers=h).status_code == 200
    assert client.put("/api/fees/settings", json={"payment_days": "trente"}, headers=h).status_code == 422
    assert client.put("/api/coordination/settings", json={"reminder_days": "x"}, headers=h).status_code == 422
    client.put("/api/settings/ai", json={"provider": "anthropic", "api_key": "sk-ant-TESTNOTREAL-123456789"}, headers=h)
    db = SessionLocal()
    rows = db.query(AuditLog).filter(AuditLog.agency_id == agency["agency_id"], AuditLog.entity == "settings").order_by(AuditLog.at).all()
    iban = [r.changes for r in rows if r.changes and "iban" in r.changes]
    assert iban[-1]["iban"] == {"avant": "FR76 1111 2222 3333", "apres": "FR76 9999 8888 7777"}
    ai = [r.changes for r in rows if r.changes and "api_key" in r.changes][-1]
    assert "api_key" in ai and ai["provider"]["apres"] == "anthropic"  # modification notée, valeur jamais écrite
    assert "TESTNOTREAL" not in str([r.changes for r in rows]) and "TESTNOTREAL" not in str([r.summary for r in rows])
    db.close()
    assert client.get("/api/history/integrity", headers=h).json().get("intact", True) is True


# ------------------------------------------------------------------ INT-03
def test_int03_restore_refuses_other_agency_and_rolls_back(client, monkeypatch):
    a, b = new_agency(("admin",)), new_agency(("admin",))
    client.post("/api/projects", json={"code": "A1", "name": "Projet de l'agence A"}, headers=a["admin"])
    client.post("/api/projects", json={"code": "B1", "name": "Projet de l'agence B"}, headers=b["admin"])

    def names(h):
        r = client.get("/api/projects", headers=h).json()
        return sorted(p["name"] for p in (r["items"] if isinstance(r, dict) else r))

    before_b = names(b["admin"])
    z = client.get(f"/api/backups/{client.post('/api/backups', headers=a['admin']).json()['name']}", headers=a["admin"]).content
    r = client.post("/api/restore?confirm=RESTAURER", files={"file": ("a.zip", z)}, headers=b["admin"])
    assert r.status_code == 422 and "autre agence" in r.json()["detail"] and "Aucune donnée n'a été modifiée" in r.json()["detail"]
    assert names(b["admin"]) == before_b and names(a["admin"]) == ["Projet de l'agence A"]
    # échec de base au milieu d'une restauration : tout est annulé
    from sqlalchemy.exc import IntegrityError

    from app.models import Project
    from app.services import backup as backup_svc

    def broken(db, agency_id, data):
        db.query(Project).filter(Project.agency_id == agency_id).delete(synchronize_session=False)
        db.flush()
        raise IntegrityError("INSERT …", {}, Exception("contrainte d'unicité"))

    monkeypatch.setattr(backup_svc, "restore_backup", broken)
    r = client.post("/api/restore?confirm=RESTAURER", files={"file": ("a.zip", z)}, headers=a["admin"])
    assert r.status_code == 409 and "annulée en entier" in r.json()["detail"]
    assert names(a["admin"]) == ["Projet de l'agence A"]
    monkeypatch.undo()
    # restauration légitime (même agence) : toujours possible
    assert client.post("/api/restore?confirm=RESTAURER", files={"file": ("a.zip", z)}, headers=a["admin"]).status_code == 200
    assert names(a["admin"]) == ["Projet de l'agence A"]


# ------------------------------------------------------------------ SEC-06
def test_sec06_oversized_request_refused_before_reading():
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from app.main import BodyLimit

    read = []
    app = FastAPI()
    app.add_middleware(BodyLimit, limit_mb=1)

    async def sink(request: Request):
        read.append(len(await request.body()))
        return {"ok": True}

    app.post("/api/documents/upload")(sink)
    app.post("/api/restore")(sink)
    big = b"0" * (1024 * 1024 + 1)
    with TestClient(app) as c:
        r = c.post("/api/documents/upload", content=big)
        assert r.status_code == 413 and "rien n'a été enregistré" in r.json()["detail"] and read == []
        assert c.post("/api/documents/upload", content=b"0" * 1000).status_code == 200 and read == [1000]
        assert c.post("/api/restore", content=big).status_code == 200  # sauvegarde complète : non limitée ici


# ------------------------------------------------------------------ SEC-07
def test_sec07_read_only_project_cannot_receive_imports(client, agency):
    h, hm = agency["admin"], agency["member"]
    p = client.post("/api/projects", json={"code": "RO-19", "name": "Opération en consultation"}, headers=h).json()
    r = client.put(f"/api/users/{agency['member_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=h)
    assert r.status_code == 200

    def ndocs():
        d = client.get("/api/documents", params={"project_id": p["id"]}, headers=h).json()
        return len(d["items"] if isinstance(d, dict) else d)

    n0 = ndocs()
    txt = ("cctp.txt", b"Article 1 - Generalites\nTexte sans exigence chiffree.")
    for url, extra in (("/api/cctp/import", {}), ("/api/dpgf/import", {})):
        r = client.post(url, files={"file": txt}, data={"project_id": p["id"], **extra}, headers=hm)
        assert r.status_code == 403, (url, r.status_code, r.text)
    r = client.post("/api/quotes/import", files=[("files", ("devis.txt", b"DEVIS n 12 Total HT 1000"))], data={"project_id": p["id"]}, headers=hm)
    assert r.status_code == 403
    assert client.post("/api/comparisons", json={"project_id": p["id"], "quote_ids": []}, headers=hm).status_code == 403
    assert client.post("/api/urbanisme/analyses", json={"project_id": p["id"], "query_type": "adresse", "query": "1 rue X"},
                       headers=hm).status_code == 403
    assert ndocs() == n0  # aucune pièce ajoutée à l'opération
    # le même collaborateur, avec l'accès en écriture, importe normalement
    client.put(f"/api/users/{agency['member_id']}", json={"permissions": {}}, headers=h)
    assert client.post("/api/cctp/import", files={"file": txt}, data={"project_id": p["id"]}, headers=hm).status_code == 201
