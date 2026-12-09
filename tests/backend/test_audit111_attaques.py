"""Audit 1.11 — tests d'attaque reproductibles (compléments aux audits 1.6, 1.7 et 1.9).

ATK111-01  pièce jointe de courriel au nom piégé (« ../../ », « ..\\ », nom réservé Windows, caractère de contrôle) :
           le nom enregistré ne contient aucun séparateur et le fichier reste dans le dossier de stockage.
ATK111-02  changement de mot de passe : les AUTRES sessions du compte sont fermées, la session courante continue.
ATK111-03  jeton « média » : refusé dans l'en-tête Authorization, refusé en écriture ; un jeton de session complet
           n'est jamais accepté dans l'adresse (fuite par l'historique ou le Referer).
ATK111-04  adresses de services externes (météo, urbanisme, agendas, synchronisation) : seul l'administrateur peut les
           définir ou les tester — un compte ordinaire ne peut pas faire appeler une adresse interne par le serveur (SSRF).
ATK111-05  journal scellé : sur SQLite, même après suppression du déclencheur de protection, une entrée modifiée
           directement dans le fichier de base est signalée par la vérification d'intégrité.
"""
import uuid
from email.message import EmailMessage

import pytest

from conftest import PASSWORD


def _login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_atk111_01_piece_jointe_nom_piege(client, agency):
    from app.db import SessionLocal
    from app.models import Document, DocumentVersion
    from app.services import storage

    h = agency["admin"]
    p = client.post("/api/projects", json={"code": f"A1-{uuid.uuid4().hex[:5]}", "name": "Opération attaque"}, headers=h).json()
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "Expéditeur fictif <x@exemple.test>", "agence@exemple.test", "Pièces piégées"
    m.set_content("Message fictif de test.")
    noms = ["../../../../evil.txt", "..\\..\\Windows\\win.ini.txt", "CON.txt", "rapport\x00.txt", "/etc/passwd.txt"]
    for i, n in enumerate(noms):
        m.add_attachment(f"contenu fictif {i}".encode(), maintype="text", subtype="plain", filename=n)
    r = client.post("/api/documents/upload", files=[("files", ("piege.eml", bytes(m)))], data={"project_id": p["id"]}, headers=h)
    assert r.status_code == 201, r.text
    pieces = [d for d in r.json()["documents"] if d["extension"] != "eml"]
    assert pieces, "aucune pièce jointe extraite"
    base = storage.get_settings().files_dir.resolve()
    db = SessionLocal()
    try:
        for d in pieces:
            assert "/" not in d["name"] and "\\" not in d["name"] and "\x00" not in d["name"], d["name"]
            assert not d["name"].upper().startswith("CON."), d["name"]
            for v in db.query(DocumentVersion).filter(DocumentVersion.document_id == d["id"]):
                path = storage.path_for(v.storage_key)
                assert base in path.parents and path.exists()
        assert db.query(Document).filter(Document.name.like("%..%")).count() == 0
    finally:
        db.close()


def test_atk111_02_changement_de_mot_de_passe_ferme_les_autres_sessions(client, agency):
    email = agency["member_email"]
    s1, s2 = _login(client, email), _login(client, email)
    assert client.get("/api/auth/me", headers=s1).status_code == 200
    r = client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "Nouveau#Archipel41-x"}, headers=s2)
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=s1).status_code == 401      # autre poste : déconnecté
    assert client.get("/api/auth/me", headers=s2).status_code == 200      # poste courant : conservé


def test_atk111_03_jeton_media_limite(client, agency, project):
    h = _login(client, agency["admin_email"])
    media = client.post("/api/auth/media-token", headers=h).json()["token"]
    full = h["Authorization"][7:]
    # le jeton média n'ouvre pas l'API par l'en-tête
    assert client.get("/api/projects", headers={"Authorization": f"Bearer {media}"}).status_code == 401
    # ni en écriture par l'adresse
    r = client.post(f"/api/lots?token={media}", json={"project_id": project["id"], "code": "99", "name": "Intrus"})
    assert r.status_code == 401
    # un jeton de session complet n'est jamais accepté dans l'adresse
    assert client.get(f"/api/projects?token={full}").status_code == 401


@pytest.mark.parametrize("role", ["manager", "member", "viewer"])
def test_atk111_04_adresses_externes_reservees_a_l_administrateur(client, agency, role):
    h = agency[role]
    interne = "http://127.0.0.1:22/"
    essais = [
        ("PUT", "/api/settings/weather", {"base_url": interne, "geocoder": interne}),
        ("PUT", "/api/settings/urbanisme", {"apicarto": interne, "georisques": interne, "geocoder": interne}),
        ("POST", "/api/settings/weather/test", None),
        ("POST", "/api/settings/urbanisme/test", None),
        ("PUT", "/api/calendar/settings", {"public_base_url": interne}),
        ("POST", "/api/sync/configure", {"server_url": interne, "email": "x@exemple.test", "password": "x"}),
    ]
    for method, url, body in essais:
        r = client.request(method, url, json=body, headers=h)
        assert r.status_code == 403, (role, url, r.status_code, r.text[:200])


def test_atk111_05_journal_modifie_hors_application_detecte(client, agency, project):
    import sqlalchemy as sa

    from app.db import SessionLocal
    from app.models import AuditLog
    from app.services.journal import verify_chain

    for i in range(3):
        client.post("/api/lots", json={"project_id": project["id"], "code": f"5{i}", "name": f"Lot {i}"}, headers=agency["admin"])
    db = SessionLocal()
    try:
        if db.bind.dialect.name != "sqlite":
            pytest.skip("Sur PostgreSQL, le déclencheur ne peut être retiré que par le propriétaire de la base (testé dans test_security_access).")
        rows = (db.query(AuditLog).filter(AuditLog.agency_id == agency["agency_id"], AuditLog.hash.isnot(None))
                .order_by(AuditLog.at).all())
        target = rows[1].id
        triggers = [r[0] for r in db.execute(sa.text(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name='audit_logs'")).fetchall()]
        names = [r[0] for r in db.execute(sa.text(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='audit_logs'")).fetchall()]
        assert names, "aucun déclencheur de protection sur audit_logs"
        for n in names:
            db.execute(sa.text(f'DROP TRIGGER "{n}"'))
        db.execute(sa.text("UPDATE audit_logs SET summary='falsifié' WHERE id=:i"), {"i": target})
        db.commit()
        # vérification dans une session neuve, comme le fait chaque requête (la session du test garde les objets lus)
        with SessionLocal() as fresh:
            res = verify_chain(fresh, agency["agency_id"])
        assert not res["intact"]
        assert any(a["id"] == target and a["probleme"] == "contenu modifié après enregistrement" for a in res["anomalies"])
    finally:
        db.rollback()
        for sql in locals().get("triggers", []):  # remet la protection pour les tests suivants
            try:
                db.execute(sa.text(sql))
                db.commit()
            except Exception:  # déjà présent
                db.rollback()
        db.close()
