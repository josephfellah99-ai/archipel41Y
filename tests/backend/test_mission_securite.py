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


# ---------------------------------------------------------------- S04 : adresse réelle derrière le proxy
def _seen_client(trusted, client_ip, xff):
    import asyncio

    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    seen = {}

    async def inner(scope, receive, send):
        seen["client"], seen["scheme"] = scope.get("client"), scope.get("scheme")

    mw = ProxyHeadersMiddleware(inner, trusted_hosts=trusted)
    scope = {"type": "http", "client": (client_ip, 50000), "scheme": "http",
             "headers": [(b"x-forwarded-for", xff.encode()), (b"x-forwarded-proto", b"https")]}
    asyncio.run(mw(scope, None, None))
    return seen


def test_s04_adresse_du_client_derriere_le_proxy_docker():
    import re

    from app.__main__ import uvicorn_options
    from app.config import ROOT_DIR, Settings

    # hors Docker (poste, serveur nu) : seul le proxy local est cru ; une adresse distante ne peut pas usurper l'en-tête
    opts = uvicorn_options(Settings())
    assert opts["proxy_headers"] is True and opts["forwarded_allow_ips"] == "127.0.0.1,::1"
    assert _seen_client(opts["forwarded_allow_ips"], "203.0.113.50", "198.51.100.1")["client"][0] == "203.0.113.50"
    # docker-compose : le conteneur Caddy (réseau privé de Docker) est cru → adresse réelle et schéma https
    compose = (ROOT_DIR / "docker-compose.yml").read_text(encoding="utf-8")
    m = re.search(r"ARCHIPEL_TRUSTED_PROXIES: \$\{ARCHIPEL_TRUSTED_PROXIES:-([^}]+)\}", compose)
    assert m, "docker-compose : ARCHIPEL_TRUSTED_PROXIES absent du service app"
    opts = uvicorn_options(Settings(trusted_proxies=m.group(1)))
    seen = _seen_client(opts["forwarded_allow_ips"], "172.18.0.4", "203.0.113.7")
    assert seen["client"][0] == "203.0.113.7" and seen["scheme"] == "https"
    # un client public qui joindrait directement l'application n'est pas cru
    assert _seen_client(opts["forwarded_allow_ips"], "203.0.113.50", "198.51.100.1")["client"][0] == "203.0.113.50"


def test_s04_table_des_echecs_purgee(client, monkeypatch):
    import time

    from app.routers import auth

    auth._FAILS.clear()
    old = time.time() - auth.WINDOW - 10
    for i in range(auth.PURGE_EVERY):
        auth._FAILS[f"vieux{i}@nulle-part.fr|x"] = [old]
    r = client.post("/api/auth/login", json={"email": "personne@nulle-part.fr", "password": "x"})
    assert r.status_code == 401
    assert len(auth._FAILS) <= 2  # les clés échues sont retirées ; restent celles du dernier essai
    auth._FAILS.clear()


# ---------------------------------------------------------------- S05 : invité sans droit de téléchargement
def test_s05_invite_sans_telechargement_ne_recoit_pas_l_original(client, agency, project):
    h = agency["admin"]

    def up(name, content):
        r = client.post("/api/documents/upload", files={"files": (name, content)},
                        data={"project_id": project["id"], "category": "plan"}, headers=h)
        assert r.status_code == 201, r.text[:300]
        return r.json()["documents"][0]["id"]

    dwg = up("Plan_RDC_S05.dwg", b"AC1027 fichier DWG fictif" + b"\0" * 500)
    png = up("Vue_S05.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 64)
    svg = up("Logo_S05.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")

    def guest(can_download):
        inv = client.post("/api/invitations", json={"kind": "projet", "label": "Client", "project_ids": [project["id"]],
                                                     "modules": ["fiche", "documents"], "doc_categories": ["plan"],
                                                     "can_download": can_download}, headers=h).json()
        return {"Authorization": "Bearer " + client.post("/api/guest/redeem", json={"code": inv["code"]}).json()["token"]}

    g = guest(False)
    assert client.get(f"/api/guest/documents/{dwg}/file?download=true", headers=g).status_code == 403
    assert client.get(f"/api/guest/documents/{dwg}/file", headers=g).status_code == 403
    assert client.get(f"/api/guest/documents/{svg}/file", headers=g).status_code == 403
    r = client.get(f"/api/guest/documents/{png}/file", headers=g)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")  # l'aperçu d'une image reste possible
    g2 = guest(True)
    r = client.get(f"/api/guest/documents/{dwg}/file?download=true", headers=g2)
    assert r.status_code == 200 and r.content.startswith(b"AC1027")


# ---------------------------------------------------------------- S07 : limite de taille sans Content-Length
def _run_bodylimit(headers, chunks, path="/api/documents/upload"):
    import asyncio

    from app.main import BodyLimit

    reached = {}

    async def inner(scope, receive, send):
        n = 0
        while True:
            m = await receive()
            n += len(m.get("body", b""))
            if not m.get("more_body"):
                break
        reached["bytes"] = n
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = BodyLimit(inner, limit_mb=1)
    it = iter(chunks + [b""])
    sent = []

    async def receive():
        c = next(it)
        return {"type": "http.request", "body": c, "more_body": bool(c)}

    async def send(m):
        sent.append(m)

    asyncio.run(mw({"type": "http", "path": path, "headers": headers, "method": "POST"}, receive, send))
    return sent[0]["status"], reached.get("bytes")


def test_s07_envoi_chunked_compte_et_refuse():
    big = [b"x" * (1024 * 1024)] * 3
    assert _run_bodylimit([(b"content-length", str(3 * 1024 * 1024).encode())], big) == (413, None)
    assert _run_bodylimit([(b"transfer-encoding", b"chunked")], big) == (413, None)  # lecture arrêtée, jamais transmis
    small = [b"y" * 1000] * 3
    assert _run_bodylimit([(b"transfer-encoding", b"chunked")], small) == (200, 3000)


def test_s07_envoi_chunked_par_l_application(client, agency, monkeypatch):
    from app.main import BodyLimit

    # limite de l'application ramenée à 1 Mo pour l'essai : on retrouve l'instance installée dans la pile
    app = client.app
    if app.middleware_stack is None:
        app.middleware_stack = app.build_middleware_stack()
    node = app.middleware_stack
    while node is not None and not isinstance(node, BodyLimit):
        node = getattr(node, "app", None)
    assert node is not None
    monkeypatch.setattr(node, "limit", 1024 * 1024)

    def gen():
        for _ in range(3):
            yield b"z" * (1024 * 1024)

    r = client.post("/api/clients", content=gen(), headers={**agency["admin"], "Content-Type": "application/json"})
    assert r.status_code == 413, r.text[:200]
    ok = client.post("/api/clients", json={"name": "Client chunked S07", "kind": "entreprise"}, headers=agency["admin"])
    assert ok.status_code == 201


# ---------------------------------------------------------------- S08 : adresses de services de l'administrateur
def test_s08_services_de_l_administrateur_sans_requete_locale(client):
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    hits = []
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        a = new_agency(("admin",))
        h = a["admin"]
        for body in ({"base_url": f"http://127.0.0.1:{port}/interne"}, {"geocoder": "http://169.254.169.254/latest/"},
                     {"base_url": "http://localhost:8041/"}):
            r = client.put("/api/settings/weather", json=body, headers=h)
            assert r.status_code == 422, (body, r.text[:200])
        r = client.put("/api/settings/urbanisme", json={"apicarto": f"http://127.0.0.1:{port}/api"}, headers=h)
        assert r.status_code == 422
        # un serveur de l'intranet (réseau privé) reste admis pour un administrateur
        assert client.put("/api/settings/weather", json={"geocoder": "http://10.20.30.40/search/"}, headers=h).status_code == 200
        # une adresse locale déjà enregistrée (avant ce contrôle) n'est pas effacée, mais n'est jamais interrogée
        from app.db import SessionLocal
        from app.services import settings_store

        db = SessionLocal()
        settings_store.put(db, a["agency_id"], "weather", {"base_url": f"http://127.0.0.1:{port}/interne",
                                                           "geocoder": f"http://127.0.0.1:{port}/geo"})
        db.commit()
        db.close()
        t = client.post("/api/settings/weather/test", headers=h).json()
        assert [x["status"] for x in t["results"]] == ["adresse refusée", "adresse refusée"], t
        from app.services import weather

        try:
            weather.forecast(47.2, -1.55, f"http://127.0.0.1:{port}/interne")
            raise AssertionError("requête locale non refusée")
        except Exception as exc:  # noqa: BLE001
            assert type(exc).__name__ == "BlockedAddress"
        assert hits == []  # le serveur local n'a reçu aucune requête
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- S09 : rejeu anti-doublon après déconnexion
def test_s09_pas_de_rejeu_pour_une_session_fermee(client):
    import uuid

    a = new_agency(("member",))
    t = client.post("/api/auth/login", json={"email": a["member_email"], "password": PASSWORD}).json()["token"]
    h = {"Authorization": f"Bearer {t}", "X-Client-Id": str(uuid.uuid4())}
    r1 = client.post("/api/clients", json={"name": "Client rejeu S09"}, headers=h)
    assert r1.status_code == 201, r1.text[:200]
    # session ouverte : le rejeu fonctionne toujours (même réponse, rien n'est recréé)
    r2 = client.post("/api/clients", json={"name": "Client rejeu S09"}, headers=h)
    assert r2.status_code == 201 and r2.headers.get("x-idempotent-replay") == "1" and r2.json()["id"] == r1.json()["id"]
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    r3 = client.post("/api/clients", json={"name": "Autre contenu"}, headers=h)
    assert r3.status_code == 401 and r3.headers.get("x-idempotent-replay") is None


# ---------------------------------------------------------------- S10 : temps de réponse de la connexion
def test_s10_mot_de_passe_verifie_meme_pour_une_adresse_inconnue(client, monkeypatch):
    from app.routers import auth

    calls = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda pw, stored: calls.append(stored) or real(pw, stored))
    auth._FAILS.clear()
    r = client.post("/api/auth/login", json={"email": "inconnu.s10@nulle-part.fr", "password": "Faux#Mot2Passe"})
    assert r.status_code == 401
    assert len(calls) == 1 and calls[0].startswith("pbkdf2_sha256$")  # même calcul PBKDF2 qu'avec un compte existant
    auth._FAILS.clear()


# ---------------------------------------------------------------- S11 : page de retour OAuth
def test_s11_page_de_retour_oauth_sans_script(client):
    r = client.get("/api/calendar/oauth/callback?error=access_denied")
    assert r.status_code == 400 and "annulée" in r.text
    assert "<script" not in r.text and 'http-equiv="refresh"' in r.text and "#/parametres?onglet=agendas" in r.text
    csp = r.headers["content-security-policy"]
    assert "sandbox" not in csp and "default-src 'none'" in csp and "script-src" not in csp


# ---------------------------------------------------------------- revue indépendante : rapports, scénarios, annotations
def test_revue_rapports_suivent_les_modules(client):
    import csv
    import io

    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "REP-1", team=[{"user_id": a["member_id"]}])
    q = client.post("/api/quotes", json={"project_id": p["id"], "company_name_raw": "ZQREVDEVQZ SARL"}, headers=h)
    assert q.status_code == 201
    client.put(f"/api/users/{a['member_id']}", json={"permissions": {"modules": {"finances": "none", "devis": "none",
                                                                                  "agenda": "none", "terrain": "none"}}}, headers=h)
    m = a["member"]
    for body in ({"kind": "financier", "project_id": p["id"]}, {"kind": "devis", "comparison_id": "x"},
                 {"kind": "analyse_generale", "project_id": p["id"]}, {"kind": "urbanisme", "analysis_id": "x"},
                 {"kind": "compte_rendu", "event_id": "x"}):
        r = client.post("/api/reports", json={**body, "fmt": "csv"}, headers=m)
        assert r.status_code == 403, (body, r.status_code, r.text[:200])
    # la synthèse reste disponible, sans les parties des modules fermés
    r = client.post("/api/reports", json={"kind": "synthese", "project_id": p["id"], "fmt": "csv"}, headers=m)
    assert r.status_code == 201, r.text[:300]
    body = client.get(r.json()["download_url"], headers=h).content.decode("utf-8-sig", "replace")
    assert "ZQREVDEVQZ" not in body
    r = client.post("/api/reports", json={"kind": "synthese", "project_id": p["id"], "fmt": "csv"}, headers=h)
    assert "ZQREVDEVQZ" in client.get(r.json()["download_url"], headers=h).content.decode("utf-8-sig", "replace")
    assert list(csv.reader(io.StringIO(body)))  # CSV lisible


def test_revue_scenario_toujours_rattache_a_un_projet(client):
    a = new_agency(("admin",))
    for url in ("/api/analysis/scenarios", "/api/analysis/scenarios/calculer"):
        r = client.post(url, json={"name": "Sans projet", "base": "moins_disant", "operations": []}, headers=a["admin"])
        assert r.status_code == 422 and "projet" in r.json()["detail"], (url, r.text[:200])


def test_revue_annotation_nan_refusee_et_module_documents():
    import pytest
    from fastapi import HTTPException

    from app.routers.analysis import _forme

    for g in ({"x": "nan", "y": 0.1, "w": 0.2, "h": 0.2}, {"x": 0.1, "y": float("nan"), "w": 0.2, "h": 0.2},
              {"x": 0.1, "y": 0.1, "w": "nan", "h": 0.2}):
        with pytest.raises(HTTPException) as e:
            _forme({"kind": "zone", "geometry": g})
        assert e.value.status_code == 422
    assert _forme({"kind": "zone", "geometry": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}})[1]["w"] == 0.2


def test_revue_annotations_d_un_document_module_documents_ferme(client):
    a = new_agency(("admin", "member"))
    up = client.post("/api/documents/upload", files={"files": ("note_rev.txt", b"texte")}, headers=a["admin"])
    did = up.json()["documents"][0]["id"]
    client.put(f"/api/users/{a['member_id']}", json={"permissions": {"modules": {"documents": "none"}}}, headers=a["admin"])
    assert client.get(f"/api/analysis/documents/{did}/annotations", headers=a["member"]).status_code == 403
    assert client.get(f"/api/analysis/documents/{did}/annotations", headers=a["admin"]).status_code == 200
