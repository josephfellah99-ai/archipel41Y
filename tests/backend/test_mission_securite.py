"""Mission d'audit : constats de l'audit sécurité (S02 à S11) et lacunes de tests (T01 à T04).

Chaque test échouait avant la correction du constat qu'il cite."""
from conftest import PASSWORD, new_agency


def _project(client, h, code, **kw):
    r = client.post("/api/projects", json={"code": code, "name": f"Projet {code}", **kw}, headers=h)
    assert r.status_code == 201, r.text[:300]
    return r.json()


# ---------------------------------------------------------------- S02 : recherche, tableau de bord, passages
def test_s02_modules_fermes_par_autorisation_fine(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "MOD-1", budget_initial=100000, team=[{"user_id": a["member_id"], "role": "x"}])
    r = client.post("/api/finance-entries", json={"project_id": p["id"], "kind": "marche", "label": "Marche SECRETFIN",
                                                  "reference": "M-SECRET", "entry_date": "2026-03-02", "amount_ht": 98765.43}, headers=h)
    assert r.status_code == 201, r.text[:300]
    up = client.post("/api/documents/upload", files={"files": ("Note SECRETDOC.txt", b"Clause SECRETDOC tres confidentielle sur les penalites")},
                     data={"project_id": p["id"]}, headers=h)
    assert up.status_code == 201, up.text[:300]
    q = client.post("/api/quotes", json={"project_id": p["id"], "company_name_raw": "SECRETDEVIS SARL", "declared_ht": 4321.5}, headers=h)
    assert q.status_code == 201, q.text[:300]
    r = client.put(f"/api/users/{a['member_id']}", json={"permissions": {"modules": {"finances": "none", "documents": "none",
                                                                                     "devis": "none"}}}, headers=h)
    assert r.status_code == 200, r.text[:300]
    m = a["member"]
    assert client.get("/api/finance-entries", headers=m).status_code == 403
    for term in ("SECRETFIN", "98 765,43", "SECRETDOC", "SECRETDEVIS", "4 321,50"):
        s = client.get("/api/search", params={"q": term}, headers=m)
        assert s.status_code == 200
        assert s.json()["results"] == [] and s.json()["passages"] == [], (term, s.text[:300])
    d = client.get("/api/dashboard", headers=m).json()
    assert d["budgets"] == [] and d["quotes"] == [] and not any(x.get("module") == "finances" for x in d["alerts"])
    assert d["modules"]["finances"] is False and d["modules"]["planning"] is True
    s = client.get("/api/dashboard/daily-summary", headers=m)
    assert s.status_code == 200 and "SECRET" not in s.text
    assert client.get("/api/documents/search", params={"q": "SECRETDOC"}, headers=m).status_code in (403, 404)
    # l'administrateur voit toujours tout
    assert any(x["kind"] == "finances" for x in client.get("/api/search", params={"q": "SECRETFIN"}, headers=h).json()["results"])
    assert client.get("/api/dashboard", headers=h).json()["budgets"]


# ---------------------------------------------------------------- S06 / B18 : fichiers de synchronisation
def test_s06_fichiers_de_synchronisation(client):
    import hashlib

    from app.config import get_settings

    a = new_agency(("admin", "member"))
    up = client.post("/api/documents/upload", files={"files": ("note.txt", b"contenu reserve")}, headers=a["admin"])
    did = up.json()["documents"][0]["id"]
    vid = client.get(f"/api/documents/{did}", headers=a["admin"]).json()["versions"][0]["id"]
    client.put(f"/api/users/{a['member_id']}", json={"permissions": {"modules": {"documents": "none"}}}, headers=a["admin"])
    assert client.get(f"/api/sync/files/{vid}", headers=a["member"]).status_code == 403
    junk = b"J" * 50000
    assert client.put(f"/api/sync/files/{vid}", content=junk, headers=a["member"]).status_code == 403
    r = client.put(f"/api/sync/files/{vid}", content=junk, headers=a["admin"])
    assert r.status_code == 422
    sha = hashlib.sha256(junk).hexdigest()
    assert not (get_settings().files_dir / a["agency_id"] / sha[:2] / sha).exists()  # contenu refusé jamais écrit
    # le bon contenu est accepté, et relu par le compte de synchronisation
    assert client.put(f"/api/sync/files/{vid}", content=b"contenu reserve", headers=a["admin"]).status_code == 200
    g = client.get(f"/api/sync/files/{vid}", headers=a["admin"])
    assert g.status_code == 200 and g.content == b"contenu reserve"


def test_s06_taille_plafonnee_pendant_la_lecture(client, monkeypatch):
    from app.config import get_settings

    a = new_agency(("admin",))
    up = client.post("/api/documents/upload", files={"files": ("n.txt", b"x" * 10)}, headers=a["admin"])
    vid = client.get(f"/api/documents/{up.json()['documents'][0]['id']}", headers=a["admin"]).json()["versions"][0]["id"]
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    r = client.put(f"/api/sync/files/{vid}", content=b"y" * (1024 * 1024 + 1), headers=a["admin"])
    assert r.status_code == 413, r.text[:200]


# ---------------------------------------------------------------- S03 : espace de démonstration après l'installation
def test_s03_demo_reservee_a_un_administrateur_apres_installation(client):
    a = new_agency(("admin", "manager"))  # une agence réelle existe : l'installation est faite
    assert client.post("/api/demo", json={"password": PASSWORD}).status_code == 401
    r = client.post("/api/demo", json={"password": PASSWORD}, headers=a["manager"])
    assert r.status_code == 403 and "administrateur" in r.json()["detail"]
    # un administrateur réel garde la fonction (201/200 à la première création, 409 si elle existe déjà)
    assert client.post("/api/demo", json={"password": PASSWORD}, headers=a["admin"]).status_code in (200, 409)
    # l'administrateur de l'agence FICTIVE ne peut pas, lui, recréer ou piloter cette création
    tok = client.post("/api/auth/login", json={"email": "demo@archipel41.demo", "password": PASSWORD})
    if tok.status_code == 200:
        hd = {"Authorization": "Bearer " + tok.json()["token"]}
        assert client.post("/api/demo", json={"password": PASSWORD}, headers=hd).status_code == 403
