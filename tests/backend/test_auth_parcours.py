"""Parcours réel « un administrateur crée un compte, la personne se connecte » (audit d'accès, 16/12/2026).

Chaque cas reproduit une cause possible des échecs de connexion signalés : casse et espaces dans l'adresse, onglet de
connexion, mot de passe réinitialisé, compte supprimé puis recréé, verrouillage après échecs, « Rester connecté ».
Comptes fictifs uniquement, dans une agence de test isolée.
"""
import uuid

import pytest

from conftest import PASSWORD, new_agency

PW = "Archi-Test-2026"   # mot de passe de test fictif (jamais un mot de passe réel)


def _mail(prefix="marie"):
    return f"{prefix}.{uuid.uuid4().hex[:6]}@agence-test.fr"


def _login(client, email, password=PW, mode="collaborateur", **extra):
    return client.post("/api/auth/login", json={"email": email, "password": password, "mode": mode, **extra})


def _create(client, admin, email, **extra):
    return client.post("/api/users", json={"email": email, "full_name": "Marie Test", "role": "member", "password": PW, **extra},
                       headers=admin)


@pytest.fixture
def adm():
    return new_agency(("admin",))


def test_created_collaborator_can_log_in(client, adm):
    email = _mail()
    assert _create(client, adm["admin"], email).status_code == 201
    r = _login(client, email)
    assert r.status_code == 200, r.text
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.status_code == 200 and me.json()["user"]["email"] == email


@pytest.mark.parametrize("variant", ["upper", "spaces", "mixed"])
def test_email_case_and_spaces_are_normalised_at_creation_and_login(client, adm, variant):
    base = _mail()
    typed = {"upper": base.upper(), "spaces": f"  {base} ", "mixed": base.title()}[variant]
    r = _create(client, adm["admin"], typed)
    assert r.status_code == 201, r.text
    assert r.json()["email"] == base                      # adresse enregistrée sous une forme unique
    for attempt in (base, base.upper(), f" {base}  "):
        assert _login(client, attempt).status_code == 200, attempt
    # la même adresse saisie autrement ne crée pas un second compte
    assert _create(client, adm["admin"], base.upper()).status_code == 409


def test_wrong_tab_gives_clear_message(client, adm):
    email = _mail()
    _create(client, adm["admin"], email)
    r = _login(client, email, mode="admin")
    assert r.status_code == 403 and "Collaborateur" in r.json()["detail"]
    # un administrateur peut aussi passer par l'onglet Collaborateur
    assert _login(client, adm["admin_email"], password=PASSWORD, mode="collaborateur").status_code == 200


def test_single_login_screen_role_comes_from_the_account(client, adm):
    """1.12 : l'écran de connexion n'a plus d'onglet de rôle ; sans « mode », chacun se connecte et le journal
    des connexions enregistre le rôle réel du compte."""
    from app.db import SessionLocal
    from app.models import ConnectionLog

    email = _mail()
    _create(client, adm["admin"], email)
    r1 = client.post("/api/auth/login", json={"email": email, "password": PW})
    r2 = client.post("/api/auth/login", json={"email": adm["admin_email"], "password": PASSWORD})
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    db = SessionLocal()
    try:
        kinds = {row.identity: row.kind for row in db.query(ConnectionLog).filter(ConnectionLog.success.is_(True),
                 ConnectionLog.identity.in_([email, adm["admin_email"]])).all()}
    finally:
        db.close()
    assert kinds[email] == "collaborateur" and kinds[adm["admin_email"]] == "admin", kinds


def test_password_reset_by_admin_then_login(client, adm):
    email = _mail()
    uid = _create(client, adm["admin"], email).json()["id"]
    new_pw = "Nouveau-Mdp-2026"
    r = client.put(f"/api/users/{uid}", json={"password": new_pw}, headers=adm["admin"])
    assert r.status_code == 200, r.text
    assert _login(client, email).status_code == 401              # l'ancien ne marche plus
    r = _login(client, email, password=new_pw)
    assert r.status_code == 200
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert me["user"]["must_change_password"] is True             # il devra choisir le sien


def test_deleted_then_recreated_account_logs_in(client, adm):
    email = _mail()
    uid = _create(client, adm["admin"], email).json()["id"]
    assert client.delete(f"/api/users/{uid}", headers=adm["admin"]).status_code == 200
    assert _login(client, email).status_code == 401
    assert _create(client, adm["admin"], email).status_code == 201
    assert _login(client, email).status_code == 200


def test_setup_email_is_normalised():
    """EmailStr garde la casse de la partie locale (« Direction@… ») : la création de l'agence passe par normalize_email,
    comme la création de compte, la connexion et l'outil de réinitialisation."""
    import inspect

    from app.routers import auth
    from app.schemas import SetupIn
    from app.security import normalize_email
    s = SetupIn(agency_name="[TEST] Agence", admin_email="  Direction@Agence-Test.FR ", admin_name="Test", admin_password=PW)
    assert normalize_email(s.admin_email) == "direction@agence-test.fr"
    for fn in (auth.setup, auth.login, auth.create_user):
        assert "normalize_email(" in inspect.getsource(fn), fn.__name__
    reset = (__import__("pathlib").Path(__file__).resolve().parents[2] / "scripts/install/reset_admin_password.py").read_text(encoding="utf-8")
    assert ".strip().lower()" in reset


def test_lockout_after_failures_is_explained(client, adm):
    email = _mail()
    _create(client, adm["admin"], email)
    for _ in range(5):
        assert _login(client, email, password="mauvais-mot-de-passe").status_code == 401
    r = _login(client, email)
    assert r.status_code == 429 and "minutes" in r.json()["detail"]
    from app.routers import auth
    auth._FAILS.clear()


def test_remember_me_session_lasts_30_days(client, adm):
    from datetime import timedelta

    from app.db import SessionLocal
    from app.models import UserSession
    from app.security import decode_token

    email = _mail()
    _create(client, adm["admin"], email)
    short = decode_token(_login(client, email).json()["token"])
    long = decode_token(_login(client, email, remember=True).json()["token"])
    assert long.get("rem") == 1 and not short.get("rem")
    assert timedelta(seconds=long["exp"] - long["iat"]) >= timedelta(days=29)
    assert timedelta(seconds=short["exp"] - short["iat"]) <= timedelta(hours=12)
    # inactivité de 5 h : la session courte est fermée, la session « Rester connecté » reste valide
    db = SessionLocal()
    for sid in (short["sid"], long["sid"]):
        s = db.get(UserSession, sid)
        s.last_seen_at = s.last_seen_at - timedelta(hours=5)
    db.commit()
    db.close()
    tok = lambda p: {"Authorization": "Bearer " + __import__("jwt").encode(p, __import__("app.config", fromlist=["x"]).get_settings().secret_key, algorithm="HS256")}
    assert client.get("/api/auth/me", headers=tok(short)).status_code == 401
    assert client.get("/api/auth/me", headers=tok(long)).status_code == 200
    # la déconnexion volontaire ferme aussi la session longue
    assert client.post("/api/auth/logout", headers=tok(long)).status_code == 200
    assert client.get("/api/auth/me", headers=tok(long)).status_code == 401
