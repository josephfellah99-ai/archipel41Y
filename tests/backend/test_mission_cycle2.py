"""Mission d'audit, cycle 2 : constats B26 à B40 (passe 2 du back end), B11, B16.

Chaque test échouait avant la correction du constat qu'il cite (données fictives uniquement)."""
from datetime import date, timedelta

import httpx

from conftest import new_agency


def _project(client, h, code, **kw):
    r = client.post("/api/projects", json={"code": code, "name": f"Projet {code}", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _mock_weather(monkeypatch):
    from app.services import weather

    def handler(request: httpx.Request):
        if "adresse" in request.url.host:
            return httpx.Response(200, json={"features": [{"geometry": {"coordinates": [-1.55, 47.21]},
                                                           "properties": {"label": "Testville", "citycode": "00000"}}]})
        today = date.today()
        n = 5
        return httpx.Response(200, json={"daily": {
            "time": [(today + timedelta(days=i)).isoformat() for i in range(n)], "weather_code": [1] * n,
            "temperature_2m_max": [12] * n, "temperature_2m_min": [6] * n, "precipitation_sum": [0] * n,
            "precipitation_probability_max": [5] * n, "wind_speed_10m_max": [15] * n, "wind_gusts_10m_max": [30] * n}})

    monkeypatch.setattr(weather, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


# ---------------------------------------------------------------- B26 : météo, coordonnées écrites par une lecture
def test_b26_meteo_lecteur_n_ecrit_pas_la_fiche_projet(client, monkeypatch):
    a = new_agency(("admin", "viewer"))
    p = _project(client, a["admin"], "B26-L", address="1 rue Fictive", city="Testville")
    _mock_weather(monkeypatch)
    r = client.get(f"/api/projects/{p['id']}/weather", headers=a["viewer"])
    assert r.status_code == 200, r.text
    assert r.json()["location"]["latitude"] == 47.21  # la météo est bien servie au lecteur
    after = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()
    assert after["latitude"] is None and after["version"] == p["version"]  # rien d'écrit par une simple lecture


def test_b26_meteo_enregistre_les_coordonnees_par_update_obj(client, monkeypatch):
    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "B26-E", address="2 rue Fictive", city="Testville")
    _mock_weather(monkeypatch)
    assert client.get(f"/api/projects/{p['id']}/weather", headers=a["member"]).status_code == 200
    after = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()
    assert (after["latitude"], after["longitude"]) == (47.21, -1.55)
    assert after["version"] == p["version"] + 1  # version incrémentée : les autres postes voient la modification
    hist = client.get(f"/api/history/activity?entity_id={p['id']}", headers=a["admin"])
    assert hist.status_code == 200, hist.text
    assert any("latitude" in (e.get("changes") or {}) for e in hist.json()["items"]), hist.text[:500]  # journalisé
