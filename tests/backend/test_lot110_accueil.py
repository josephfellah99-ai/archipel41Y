"""1.10 — étape 3 (accueil synthétique) et lot 4 (premier démarrage guidé), côté serveur.

Chaque étape de la liste de démarrage est cochée d'après les données réelles de l'agence, jamais à la main ; la liste
est réservée aux administrateurs, refusée par le serveur à toute autre personne (collaborateur, consultation, invité).
"""
import uuid
from datetime import date, timedelta

from conftest import PASSWORD, new_agency


def _steps(client, h):
    r = client.get("/api/demarrage", headers=h)
    assert r.status_code == 200, r.text
    return {s["id"]: s for s in r.json()["steps"]}


def test_nouvelle_agence_cinq_etapes_non_cochees_puis_cochees_par_les_actions(client):
    a = new_agency(("admin",))
    h = a["admin"]
    s = _steps(client, h)
    assert list(s) == ["identite", "collaborateur", "projet", "document", "sauvegarde"]
    assert not any(x["done"] for x in s.values())
    assert all(x["link"].startswith("/") for x in s.values())
    # on ne peut pas cocher à la main : le PUT ne connaît que « masque »
    r = client.put("/api/demarrage", json={"steps": {"projet": True}, "done": 5}, headers=h)
    assert r.status_code == 200 and r.json()["done"] == 0

    # 1. identité : nom + adresse ne suffisent pas, le n° de TVA est exigé
    assert client.put("/api/agency", json={"name": "Atelier Démarrage", "address": "3 quai des Essais, Lyon"}, headers=h).status_code == 200
    s = _steps(client, h)
    assert not s["identite"]["done"] and "TVA" in s["identite"]["detail"]
    assert client.put("/api/fees/settings", json={"vat_number": "FR00123456789"}, headers=h).status_code == 200
    assert _steps(client, h)["identite"]["done"]

    # 2. un collaborateur en plus de l'administrateur
    r = client.post("/api/users", json={"email": f"c{uuid.uuid4().hex[:6]}@demarrage.fr", "full_name": "Camille Essai", "role": "member",
                                        "password": PASSWORD}, headers=h)
    assert r.status_code == 201, r.text
    assert _steps(client, h)["collaborateur"]["done"]

    # 3. un premier projet
    p = client.post("/api/projects", json={"code": "DEM-1", "name": "Premier projet"}, headers=h).json()
    assert _steps(client, h)["projet"]["done"]

    # 4. un premier document
    r = client.post("/api/documents/upload", files=[("files", ("Programme.txt", b"Programme de l'operation."))], data={"project_id": p["id"]}, headers=h)
    assert r.status_code == 201, r.text
    assert _steps(client, h)["document"]["done"]

    # 5. une sauvegarde réellement réalisée
    assert not _steps(client, h)["sauvegarde"]["done"]
    r = client.post("/api/backups", headers=h)
    assert r.status_code in (200, 201), r.text
    s = _steps(client, h)
    assert s["sauvegarde"]["done"]
    assert all(x["done"] for x in s.values())
    assert client.get("/api/demarrage", headers=h).json()["done"] == 5


def test_masquage_memorise_apres_reconnexion(client):
    a = new_agency(("admin",))
    assert client.get("/api/demarrage", headers=a["admin"]).json()["masque"] is False
    assert client.put("/api/demarrage", json={"masque": True}, headers=a["admin"]).json()["masque"] is True
    r = client.post("/api/auth/login", json={"email": a["admin_email"], "password": PASSWORD})
    assert r.status_code == 200, r.text
    h2 = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/demarrage", headers=h2).json()["masque"] is True
    # et l'administrateur peut la réafficher
    assert client.put("/api/demarrage", json={"masque": False}, headers=h2).json()["masque"] is False


def test_demarrage_refuse_hors_administrateurs_et_aux_invites(client, agency):
    for role in ("manager", "member", "viewer"):
        assert client.get("/api/demarrage", headers=agency[role]).status_code == 403
        assert client.put("/api/demarrage", json={"masque": True}, headers=agency[role]).status_code == 403
    p = client.post("/api/projects", json={"code": f"G-{uuid.uuid4().hex[:4]}", "name": "Projet invité"}, headers=agency["admin"]).json()
    inv = client.post("/api/invitations", json={"kind": "projet", "label": "Invité démarrage", "project_ids": [p["id"]],
                                                "modules": ["fiche"], "valid_days": 1}, headers=agency["admin"]).json()
    g = client.post("/api/guest/redeem", json={"code": inv["code"]}).json()
    gh = {"Authorization": f"Bearer {g['token']}"}
    for method, url in (("get", "/api/demarrage"), ("put", "/api/demarrage"), ("get", "/api/me/accueil"), ("get", "/api/dashboard/synthese")):
        r = getattr(client, method)(url, headers=gh, **({"json": {"masque": True}} if method == "put" else {}))
        assert r.status_code in (401, 403), (url, r.status_code)


def test_synthese_taches_par_urgence_et_charge(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "SYN", "name": "Synthèse"}, headers=h).json()
    today = date.today()
    mk = lambda title, due, **kw: client.post("/api/actions", json={"project_id": p["id"], "title": title,  # noqa: E731
                                                                    "due_date": due.isoformat() if due else None, **kw}, headers=h)
    assert mk("En retard", today - timedelta(days=3), responsible_id=a["member_id"]).status_code == 201
    assert mk("Cette semaine", today + timedelta(days=2), responsible_id=a["member_id"]).status_code == 201
    assert mk("Plus tard", today + timedelta(days=30), responsible_id=a["admin_id"]).status_code == 201
    assert mk("Sans échéance", None).status_code == 201
    r = client.get("/api/dashboard/synthese", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["available"] and d["counts"]["ouvertes"] == 4 and d["counts"]["retard"] == 1 and d["counts"]["semaine"] == 1
    assert {g: d["urgences"][g]["n"] for g in d["urgences"]} == {"retard": 1, "semaine": 1, "plus_tard": 1, "sans_echeance": 1}
    assert d["urgences"]["retard"]["items"][0]["title"] == "En retard"
    load = {x["user_id"]: x for x in d["charge"]}
    assert load[a["member_id"]]["ouvertes"] == 2 and load[a["member_id"]]["retard"] == 1 and load[a["member_id"]]["semaine"] == 1
    assert load[a["admin_id"]]["ouvertes"] == 1 and d["sans_responsable"] == 1
    # une autre agence ne voit rien de ces tâches
    b = new_agency(("admin",))
    db_ = client.get("/api/dashboard/synthese", headers=b["admin"]).json()
    assert db_["counts"]["ouvertes"] == 0 and all(x["user_id"] not in load for x in db_["charge"])
    assert client.get(f"/api/dashboard/synthese?project_id={p['id']}", headers=b["admin"]).status_code == 404


def test_disposition_personnelle_validee_et_sans_fuite_des_preferences(client):
    a = new_agency(("admin", "member"))
    r = client.get("/api/me/accueil", headers=a["member"]).json()
    assert r["principal"] == r["defaut"] and "ics_token_hash" not in str(r) and "notifications" not in r
    assert client.put("/api/me/accueil", json={"principal": ["inconnu"]}, headers=a["member"]).status_code == 422
    assert client.put("/api/me/accueil", json={"principal": ["urgences", "urgences"]}, headers=a["member"]).status_code == 422
    r = client.put("/api/me/accueil", json={"principal": ["urgences", "economie"]}, headers=a["member"])
    assert r.status_code == 200 and r.json()["principal"] == ["urgences", "economie"]
    assert client.get("/api/me/accueil", headers=a["member"]).json()["principal"] == ["urgences", "economie"]
    # propre à chaque personne
    assert client.get("/api/me/accueil", headers=a["admin"]).json()["principal"] == r.json()["defaut"]
