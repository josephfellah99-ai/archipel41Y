"""Audit 2026-11 — sécurité des sessions, liens directs, double authentification, accès aux fichiers synchronisés."""
from datetime import timedelta

from conftest import PASSWORD, new_agency


def login(client, email, password=PASSWORD, **extra):
    return client.post("/api/auth/login", json={"email": email, "password": password, **extra})


def bearer(r):
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_logout_closes_the_session(client):
    a = new_agency(("member",))
    h = bearer(login(client, a["member_email"]))
    assert client.get("/api/projects", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    r = client.get("/api/projects", headers=h)
    assert r.status_code == 401 and "Session fermée" in r.json()["detail"]


def test_password_change_closes_other_sessions_only(client):
    a = new_agency(("member",))
    h1, h2 = bearer(login(client, a["member_email"])), bearer(login(client, a["member_email"]))
    r = client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "Nouveau#Pass2026"}, headers=h1)
    assert r.status_code == 200
    assert client.get("/api/projects", headers=h1).status_code == 200  # session en cours conservée
    assert client.get("/api/projects", headers=h2).status_code == 401  # autre poste déconnecté


def test_admin_revokes_and_deactivation_closes_sessions(client):
    a = new_agency(("admin", "member"))
    h = bearer(login(client, a["member_email"]))
    sessions = client.get(f"/api/users/{a['member_id']}/sessions", headers=a["admin"]).json()
    assert any(s["revoked_at"] is None for s in sessions)
    assert client.get(f"/api/users/{a['member_id']}/sessions", headers=a["member"]).status_code == 403
    r = client.post(f"/api/users/{a['member_id']}/sessions/revoke", headers=a["admin"])
    assert r.status_code == 200 and r.json()["revoked"] >= 1
    assert client.get("/api/projects", headers=h).status_code == 401
    # désactivation : toute nouvelle session est aussi fermée
    h = bearer(login(client, a["member_email"]))
    me = client.get("/api/auth/me", headers=a["admin"]).json()
    u = next(x for x in client.get("/api/users", headers=a["admin"]).json() if x["id"] == a["member_id"])
    assert client.put(f"/api/users/{u['id']}", json={"active": False, "version": u["version"]}, headers=a["admin"]).status_code == 200
    assert client.get("/api/projects", headers=h).status_code == 401
    assert me["user"]["role"] == "admin"


def test_idle_session_expires(client):
    from app.db import SessionLocal
    from app.models import UserSession

    a = new_agency(("member",))
    h = bearer(login(client, a["member_email"]))
    db = SessionLocal()
    s = db.query(UserSession).filter(UserSession.user_id == a["member_id"]).order_by(UserSession.created_at.desc()).first()
    s.last_seen_at = s.last_seen_at - timedelta(hours=5)
    db.commit()
    db.close()
    r = client.get("/api/projects", headers=h)
    assert r.status_code == 401 and "inactivité" in r.json()["detail"]


def test_session_token_never_accepted_in_url_media_token_is(client, agency):
    tok = agency["admin"]["Authorization"].split()[1]
    assert client.get(f"/api/projects?token={tok}").status_code == 401  # jeton de session dans l'adresse : refusé
    media = client.post("/api/auth/media-token", headers=agency["admin"]).json()["token"]
    assert client.get(f"/api/projects?token={media}").status_code == 200  # lecture via jeton média court
    assert client.post(f"/api/projects?token={media}", json={"code": "X", "name": "X"}).status_code == 401  # jamais en écriture
    assert client.get("/api/projects", headers={"Authorization": f"Bearer {media}"}).status_code == 401  # pas un jeton de session


def test_media_token_dies_with_its_session(client):
    a = new_agency(("member",))
    h = bearer(login(client, a["member_email"]))
    media = client.post("/api/auth/media-token", headers=h).json()["token"]
    client.post("/api/auth/logout", headers=h)
    assert client.get(f"/api/projects?token={media}").status_code == 401


def test_totp_for_admin(client):
    from app.services import totp

    a = new_agency(("admin", "member"))
    h = bearer(login(client, a["admin_email"]))
    setup = client.post("/api/auth/totp/setup", headers=h).json()
    secret = setup["secret"]
    assert setup["uri"].startswith("otpauth://totp/")
    assert client.post("/api/auth/totp/enable", json={"code": "000000"}, headers=h).status_code == 422
    assert client.post("/api/auth/totp/enable", json={"code": totp.now_code(secret)}, headers=h).status_code == 200
    # le secret ne sort jamais de l'API
    users = client.get("/api/users", headers=h).json()
    assert all("totp_secret" not in u and "totp_enabled" not in u for u in users)
    assert client.get("/api/auth/me", headers=h).json()["user"]["totp_enabled"] is True
    r = login(client, a["admin_email"])
    assert r.status_code == 401 and r.json()["detail"]["code"] == "totp_requis"
    r = login(client, a["admin_email"], totp="123456" if totp.now_code(secret) != "123456" else "654321")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "totp_invalide"
    import time

    code = totp.now_code(secret, time.time() + 30)  # pas suivant (le pas courant a servi à l'activation)
    assert login(client, a["admin_email"], totp=code).status_code == 200
    assert login(client, a["admin_email"], totp=code).status_code == 401  # rejeu refusé
    # téléphone perdu : réinitialisation par un administrateur (tracée)
    assert client.post(f"/api/users/{a['admin_id']}/totp/reset", headers=a["member"]).status_code == 403
    a2 = new_agency(("admin",))
    assert client.post(f"/api/users/{a['admin_id']}/totp/reset", headers=a2["admin"]).status_code == 404  # autre agence
    assert client.post(f"/api/users/{a['admin_id']}/totp/reset", headers=a["admin"]).status_code == 200
    assert login(client, a["admin_email"]).status_code == 200


def test_sync_file_respects_confidential_projects(client):
    a = new_agency(("admin", "member"))
    p = client.post("/api/projects", json={"code": "C", "name": "Confidentiel", "confidential": True}, headers=a["admin"]).json()
    up = client.post("/api/documents/upload", files={"files": ("note.txt", b"secret")}, data={"project_id": p["id"]},
                     headers=a["admin"])
    assert up.status_code == 201, up.text
    from app.db import SessionLocal
    from app.models import DocumentVersion

    db = SessionLocal()
    vid = db.query(DocumentVersion).filter(DocumentVersion.agency_id == a["agency_id"]).first().id
    db.close()
    assert client.get(f"/api/sync/files/{vid}", headers=a["admin"]).status_code == 200
    # mission B18 / S06 : la route est réservée au compte de synchronisation (administrateur) → 403 avant même le projet
    assert client.get(f"/api/sync/files/{vid}", headers=a["member"]).status_code in (403, 404)
