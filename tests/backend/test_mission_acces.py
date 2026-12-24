"""Mission d'audit : contrôles d'accès (constats B02 à B07, B10, B13, B15, B18, B19 ; S01, S03, S05).

Chaque test échouait avant la correction du constat qu'il cite."""

from conftest import PASSWORD, new_agency


def _login(client, email, password=PASSWORD):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ---------------------------------------------------------------- B02 / S01 / T03 : son propre mot de passe
def test_b02_changer_son_mot_de_passe_par_la_fiche_est_refuse(client):
    for role in ("member", "admin"):
        a = new_agency((role,))
        email = a[role + "_email"]
        s1, s2 = _login(client, email), _login(client, email)
        uid = a[role + "_id"]
        r = client.put(f"/api/users/{uid}", json={"password": "Nouveau#Pass2026"}, headers=s1)
        assert r.status_code == 422, (role, r.text[:300])
        assert "mot de passe actuel" in r.json()["detail"]
        # rien n'a changé : autres sessions ouvertes, ancien mot de passe valable, nouveau refusé
        assert client.get("/api/auth/me", headers=s2).status_code == 200
        assert client.post("/api/auth/login", json={"email": email, "password": "Nouveau#Pass2026"}).status_code == 401
        _login(client, email)
        # la fiche reste modifiable sans mot de passe
        r = client.put(f"/api/users/{uid}", json={"job_title": "Architecte"}, headers=s1)
        assert r.status_code == 200, r.text


def test_b02_l_administrateur_reinitialise_toujours_le_mot_de_passe_d_un_autre(client):
    a = new_agency(("admin", "member"))
    s_member = _login(client, a["member_email"])
    r = client.put(f"/api/users/{a['member_id']}", json={"password": "Reinit#Pass2026"}, headers=a["admin"])
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=s_member).status_code == 401  # sessions fermées
    me = client.get("/api/auth/me", headers=_login(client, a["member_email"], "Reinit#Pass2026")).json()["user"]
    assert me["must_change_password"] is True


def test_b08_change_password_valeur_non_textuelle(client):
    a = new_agency(("member",))
    for body in ({"current_password": PASSWORD, "new_password": 12345678901234},
                 {"current_password": ["x"], "new_password": "Nouveau#Pass2026"},
                 {"current_password": PASSWORD}):
        r = client.post("/api/auth/change-password", json=body, headers=a["member"])
        assert r.status_code in (403, 422), (body, r.text[:300])
    # parcours normal intact : sessions des autres postes fermées
    s2 = _login(client, a["member_email"])
    r = client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "Nouveau#Pass2026"},
                    headers=a["member"])
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=s2).status_code == 401
