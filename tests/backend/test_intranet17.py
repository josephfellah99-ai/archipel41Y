"""1.7 — fiabilité et sécurité de l'intranet (sessions, accès, modifications simultanées, reprise après coupure).

INT-01  tentatives de connexion répétées : refus 429 après 5 échecs sur un compte, message explicite ;
INT-02  déconnexion : le jeton de la session fermée est refusé ensuite ;
INT-03  inactivité : une session inactive au-delà du délai est fermée (401) et tracée comme telle ;
INT-04  réinitialisation par un administrateur : sessions de la personne fermées ; à la reconnexion, seules les routes
        du compte répondent (403 « mot_de_passe_a_changer ») jusqu'au changement ; ensuite tout fonctionne ;
INT-05  compte créé avec un mot de passe fixé par l'administrateur : changement exigé ; comptes existants non bloqués ;
INT-06  un collaborateur ne peut ni réinitialiser le mot de passe d'un autre ni lever l'exigence pour lui-même ;
INT-07  modification simultanée d'un même élément par deux personnes : la seconde reçoit 409, rien n'est écrasé ;
INT-08  reprise après coupure réseau : une création renvoyée avec le même identifiant client ne crée pas de doublon ;
INT-09  en-têtes de sécurité présents sur l'API et sur l'interface.
"""
from datetime import timedelta

from conftest import PASSWORD, new_agency

NEW_PW = "Nouveau#Secret-2026"


def _login(client, email, pw=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": pw})


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_int01_tentatives_repetees(client):
    a = new_agency(("admin", "member"))
    codes = [_login(client, a["member_email"], "mauvais").status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429, codes
    r = _login(client, a["member_email"])  # même avec le bon mot de passe, la fenêtre de blocage s'applique
    assert r.status_code == 429 and "Réessayez" in r.json()["detail"]


def test_int02_deconnexion(client):
    a = new_agency(("admin",))
    tok = _login(client, a["admin_email"]).json()["token"]
    assert client.get("/api/projects", headers=_h(tok)).status_code == 200
    assert client.post("/api/auth/logout", headers=_h(tok)).status_code == 200
    assert client.get("/api/projects", headers=_h(tok)).status_code == 401


def test_int03_inactivite(client):
    a = new_agency(("admin",))
    tok = _login(client, a["admin_email"]).json()["token"]
    from app.db import SessionLocal
    from app.models import UserSession
    from app.security import decode_token

    sid = decode_token(tok)["sid"]
    with SessionLocal() as s:
        us = s.get(UserSession, sid)
        us.last_seen_at = us.last_seen_at - timedelta(hours=6)  # au-delà des 4 h d'inactivité par défaut
        s.commit()
    r = client.get("/api/projects", headers=_h(tok))
    assert r.status_code == 401 and "inactivité" in r.json()["detail"]
    with SessionLocal() as s:
        assert s.get(UserSession, sid).revoked_reason == "inactivite"


def _must_change_cycle(client, email, pw):
    tok = _login(client, email, pw).json()["token"]
    me = client.get("/api/auth/me", headers=_h(tok)).json()
    assert me["user"]["must_change_password"] is True
    r = client.get("/api/projects", headers=_h(tok))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mot_de_passe_a_changer"
    assert client.post("/api/projects", json={"code": "X", "name": "X"}, headers=_h(tok)).status_code == 403
    assert client.post("/api/auth/change-password", json={"current_password": pw, "new_password": NEW_PW}, headers=_h(tok)).status_code == 200
    me = client.get("/api/auth/me", headers=_h(tok)).json()
    assert me["user"]["must_change_password"] is False
    assert client.get("/api/projects", headers=_h(tok)).status_code == 200


def test_int04_reinitialisation_par_administrateur(client):
    a = new_agency(("admin", "member"))
    old = _login(client, a["member_email"]).json()["token"]
    tmp = "Provisoire#2026-xyz"
    assert client.put(f"/api/users/{a['member_id']}", json={"password": tmp}, headers=a["admin"]).status_code == 200
    assert client.get("/api/projects", headers=_h(old)).status_code == 401  # sessions ouvertes fermées
    _must_change_cycle(client, a["member_email"], tmp)
    # l'administrateur qui change SON propre mot de passe n'est pas bloqué (mission B02 : par la route prévue, qui demande
    # le mot de passe actuel ; la fiche Équipe le refuse désormais pour son propre compte)
    assert client.put(f"/api/users/{a['admin_id']}", json={"password": "Admin#Nouveau-2026"}, headers=a["admin"]).status_code == 422
    assert client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "Admin#Nouveau-2026"},
                       headers=a["admin"]).status_code == 200
    tok = _login(client, a["admin_email"], "Admin#Nouveau-2026").json()["token"]
    assert client.get("/api/projects", headers=_h(tok)).status_code == 200


def test_int05_creation_avec_changement_exige(client):
    a = new_agency(("admin",))
    r = client.post("/api/users", json={"email": "nouvelle.recrue@exemple.fr", "full_name": "Nouvelle Recrue", "role": "member",
                                        "password": "Initial#2026-abc", "must_change_password": True}, headers=a["admin"])
    assert r.status_code == 201, r.text
    _must_change_cycle(client, "nouvelle.recrue@exemple.fr", "Initial#2026-abc")
    # sans la demande explicite (API, comptes existants, démonstration) : aucun blocage
    client.post("/api/users", json={"email": "sans.exigence@exemple.fr", "full_name": "Sans Exigence", "role": "member",
                                    "password": "Initial#2026-abc"}, headers=a["admin"])
    tok = _login(client, "sans.exigence@exemple.fr", "Initial#2026-abc").json()["token"]
    assert client.get("/api/projects", headers=_h(tok)).status_code == 200


def test_int06_collaborateur_sans_pouvoir_sur_les_mots_de_passe(client):
    a = new_agency(("admin", "manager", "member"))
    r = client.put(f"/api/users/{a['manager_id']}", json={"password": "Pirate#2026-abc"}, headers=a["member"])
    assert r.status_code in (403, 404)
    assert _login(client, a["manager_email"], "Pirate#2026-abc").status_code == 401
    r = client.put(f"/api/users/{a['member_id']}", json={"must_change_password": False}, headers=a["member"])
    assert r.status_code == 422  # champ inconnu du formulaire : refusé, jamais appliqué


def test_int07_modification_simultanee(client):
    a = new_agency(("admin", "manager"))
    p = client.post("/api/projects", json={"code": "SIM", "name": "Initial"}, headers=a["admin"]).json()
    v = p["version"]
    r1 = client.put(f"/api/projects/{p['id']}", json={"name": "Par l'administrateur", "version": v}, headers=a["admin"])
    r2 = client.put(f"/api/projects/{p['id']}", json={"name": "Par la cheffe de projet", "version": v}, headers=a["manager"])
    assert r1.status_code == 200 and r2.status_code == 409
    assert client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()["name"] == "Par l'administrateur"


def test_int08_reprise_apres_coupure_sans_doublon(client):
    import uuid

    a = new_agency(("admin",))
    cid = str(uuid.uuid4())
    h = {**a["admin"], "X-Client-Id": cid}
    r1 = client.post("/api/clients", json={"name": "Client renvoyé après coupure"}, headers=h)
    r2 = client.post("/api/clients", json={"name": "Client renvoyé après coupure"}, headers=h)  # même requête rejouée
    assert r1.status_code == 201 and r2.status_code in (200, 201) and r1.json()["id"] == r2.json()["id"] == cid
    names = [c["name"] for c in client.get("/api/clients", headers=a["admin"]).json()]
    assert names.count("Client renvoyé après coupure") == 1


def test_int09_en_tetes_de_securite(client):
    a = new_agency(("admin",))
    api = client.get("/api/projects", headers=a["admin"])
    assert api.headers.get("x-content-type-options") == "nosniff" and api.headers.get("cache-control") == "no-store"
    assert "frame-ancestors" in (api.headers.get("content-security-policy") or "") or api.headers.get("x-frame-options")
    page = client.get("/")
    if page.status_code == 200 and "text/html" in page.headers.get("content-type", ""):
        assert "default-src 'self'" in page.headers.get("content-security-policy", "")


def test_int10_rejeu_sans_doublon_sur_toutes_les_creations(client):
    """Constat 1.7 : seules les routes génériques tenaient compte de X-Client-Id ; une tâche, un bordereau, une facture…
    renvoyés après une coupure étaient créés deux fois. Désormais toute création est rejouée sans être réexécutée."""
    import uuid

    a = new_agency(("admin", "member"))
    p = client.post("/api/projects", json={"code": "REJ", "name": "Rejeu"}, headers=a["admin"]).json()
    cid = str(uuid.uuid4())
    h = {**a["admin"], "X-Client-Id": cid}
    r1 = client.post("/api/actions", json={"project_id": p["id"], "title": "Tâche envoyée pendant une coupure"}, headers=h)
    r2 = client.post("/api/actions", json={"project_id": p["id"], "title": "Tâche envoyée pendant une coupure"}, headers=h)
    assert r1.status_code == 201 and r2.status_code == 201 and r1.json()["id"] == r2.json()["id"]
    assert r2.headers.get("x-idempotent-replay") == "1"
    titles = [x["title"] for x in client.get(f"/api/actions?project_id={p['id']}", headers=a["admin"]).json()]
    assert titles.count("Tâche envoyée pendant une coupure") == 1
    # la même clé utilisée par une AUTRE personne n'obtient pas la réponse de la première (clé liée à l'utilisateur)
    r3 = client.post("/api/actions", json={"project_id": p["id"], "title": "Autre"}, headers={**a["member"], "X-Client-Id": cid})
    assert r3.headers.get("x-idempotent-replay") is None
    # une création refusée n'est pas mémorisée : corrigée et renvoyée avec la même clé, elle aboutit
    cid2 = str(uuid.uuid4())
    bad = client.post("/api/actions", json={"project_id": p["id"]}, headers={**a["admin"], "X-Client-Id": cid2})
    assert bad.status_code == 422
    good = client.post("/api/actions", json={"project_id": p["id"], "title": "Corrigée"}, headers={**a["admin"], "X-Client-Id": cid2})
    assert good.status_code == 201


def test_int11_course_entre_deux_modifications_simultanees(client):
    """Constat 1.7 (REL-03, 10 modifications simultanées : 10 acceptées) : la version n'était comparée qu'en mémoire.
    Reproduction déterministe : deux sessions lisent le même projet (version v), la première enregistre, puis la seconde
    enregistre avec la version v qu'elle avait lue. Attendu : 409, la première modification n'est pas écrasée."""
    import pytest
    from fastapi import HTTPException

    from app.crud import update_obj
    from app.db import SessionLocal
    from app.models import Project, User

    a = new_agency(("admin", "manager"))
    p = client.post("/api/projects", json={"code": "RACE", "name": "Avant"}, headers=a["admin"]).json()
    s1, s2 = SessionLocal(), SessionLocal()
    try:
        o1, o2 = s1.get(Project, p["id"]), s2.get(Project, p["id"])  # les deux lisent la version v
        v = o1.version
        assert o2.version == v
        update_obj(s1, o1, {"name": "Première"}, s1.get(User, a["admin_id"]), v)
        s1.commit()
        with pytest.raises(HTTPException) as e:
            update_obj(s2, o2, {"name": "Seconde (doit être refusée)"}, s2.get(User, a["manager_id"]), v)
        assert e.value.status_code == 409
        s2.rollback()
    finally:
        s1.close(); s2.close()
    assert client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()["name"] == "Première"
