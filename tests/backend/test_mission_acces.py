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


# ---------------------------------------------------------------- outils communs
def _project(client, h, code, **kw):
    r = client.post("/api/projects", json={"code": code, "name": f"Projet {code}", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _quote(client, h, pid, name, lines=()):
    r = client.post("/api/quotes", json={"project_id": pid, "company_name_raw": name}, headers=h)
    assert r.status_code == 201, r.text
    q = r.json()
    if lines:
        r = client.put(f"/api/quotes/{q['id']}/lines", json={"lines": [{"designation": d, "status": "inclus", "quantity": 1,
                                                                        "unit_price": p, "total_ht": p} for d, p in lines]}, headers=h)
        assert r.status_code == 200, r.text
    return q


# ---------------------------------------------------------------- B03 : comparaison rattachée à un autre projet
def test_b03_comparaison_refuse_les_devis_d_un_autre_projet(client):
    a = new_agency(("admin", "member", "viewer"))
    conf = _project(client, a["admin"], "CONF", confidential=True, team=[{"user_id": a["member_id"]}])
    pub = _project(client, a["admin"], "PUB")
    q_secret = _quote(client, a["admin"], conf["id"], "Entreprise secrète", [("Béton secret", 1000)])
    q_pub = _quote(client, a["admin"], pub["id"], "Entreprise publique", [("Béton", 900)])
    q_pub2 = _quote(client, a["admin"], pub["id"], "Autre entreprise", [("Béton", 950)])
    assert client.get(f"/api/quotes/{q_secret['id']}", headers=a["viewer"]).status_code in (403, 404)

    r = client.post("/api/comparisons", json={"project_id": pub["id"], "quote_ids": [q_secret["id"], q_pub["id"]]},
                    headers=a["member"])
    assert r.status_code == 422, r.text
    assert "projet" in r.json()["detail"]
    cmps = client.get(f"/api/comparisons?project_id={pub['id']}", headers=a["viewer"])
    assert "Béton secret" not in cmps.text
    # sans projet : 422 (et non 500)
    r = client.post("/api/comparisons", json={"quote_ids": [q_pub["id"], q_pub2["id"]]}, headers=a["member"])
    assert r.status_code == 422, r.text
    # un même devis répété ne compte qu'une fois : il en faut deux distincts
    r = client.post("/api/comparisons", json={"project_id": pub["id"], "quote_ids": [q_pub["id"], q_pub["id"]]}, headers=a["member"])
    assert r.status_code == 422, r.text
    # le cas normal reste possible
    r = client.post("/api/comparisons", json={"project_id": pub["id"], "quote_ids": [q_pub["id"], q_pub2["id"]]}, headers=a["member"])
    assert r.status_code == 201, r.text


# ---------------------------------------------------------------- B04 : consultation seule sur le projet
def test_b04_lecture_seule_sur_le_projet_interdit_de_modifier_un_devis(client):
    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "RO")
    q = _quote(client, a["admin"], p["id"], "Entreprise lecture", [("Ligne", 100)])
    r = client.put(f"/api/users/{a['member_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=a["admin"])
    assert r.status_code == 200, r.text
    m = a["member"]
    assert client.get(f"/api/quotes/{q['id']}", headers=m).status_code == 200
    calls = [
        ("put", f"/api/quotes/{q['id']}/lines", {"lines": [{"designation": "Réécrite", "status": "inclus"}]}),
        ("post", f"/api/quotes/{q['id']}/classify", {"doc_kind": "devis_signe"}),
        ("post", f"/api/quotes/{q['id']}/create-company", None),
        ("post", f"/api/quotes/{q['id']}/reextract", None),
    ]
    for method, url, body in calls:
        r = getattr(client, method)(url, json=body, headers=m) if body is not None else getattr(client, method)(url, headers=m)
        assert r.status_code == 403, (url, r.status_code, r.text[:300])
    after = client.get(f"/api/quotes/{q['id']}", headers=a["admin"]).json()
    assert [l["designation"] for l in after["lines"]] == ["Ligne"] and after["company_id"] is None
    # l'administrateur garde la main
    r = client.post(f"/api/quotes/{q['id']}/create-company", headers=a["admin"])
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- B12 : verrou optimiste de l'éditeur de lignes
def test_b12_lignes_de_devis_version_perimee_refusee(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "VL")
    q = _quote(client, a["admin"], p["id"], "Entreprise", [("Ligne", 100)])
    v = client.get(f"/api/quotes/{q['id']}", headers=a["admin"]).json()["version"]
    ok = client.put(f"/api/quotes/{q['id']}/lines", json={"version": v, "lines": [{"designation": "A", "status": "inclus"}]},
                    headers=a["admin"])
    assert ok.status_code == 200, ok.text[:300]
    late = client.put(f"/api/quotes/{q['id']}/lines", json={"version": v, "lines": [{"designation": "B", "status": "inclus"}]},
                      headers=a["admin"])
    assert late.status_code == 409, late.text[:300]
    assert [l["designation"] for l in client.get(f"/api/quotes/{q['id']}", headers=a["admin"]).json()["lines"]] == ["A"]
