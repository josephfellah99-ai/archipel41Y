"""Mission d'audit : validation des saisies (constats B01, B08, B09, B14).

Une saisie invalide reçoit un 422 avec un message en français, jamais une erreur serveur ; une valeur déjà enregistrée
qui n'est pas un nombre fini ne rend plus aucun écran inutilisable."""
from decimal import Decimal

import pytest

JSON = {"content-type": "application/json"}


def _post_raw(client, url, body, headers):
    return client.post(url, content=body, headers={**headers, **JSON})


# ---------------------------------------------------------------- B01 : NaN, Infinity, montants hors bornes
@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e300", "1e20"])
def test_b01_lot_budget_non_fini_ou_hors_bornes_refuse(client, agency, project, literal):
    body = '{"project_id": "%s", "code": "01", "name": "Lot", "budget": %s}' % (project["id"], literal)
    r = _post_raw(client, "/api/lots", body, agency["admin"])
    assert r.status_code == 422, r.text
    assert "budget" in r.json()["detail"]
    # rien n'a été enregistré
    lots = client.get(f"/api/lots?project_id={project['id']}", headers=agency["admin"])
    assert lots.status_code == 200 and lots.json() == []


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "1e300", "1e15"])
def test_b01_ecriture_financiere_non_finie_refusee(client, agency, project, literal):
    body = ('{"project_id": "%s", "kind": "facture", "label": "x", "entry_date": "2026-01-01", "amount_ht": %s}'
            % (project["id"], literal))
    r = _post_raw(client, "/api/finance-entries", body, agency["admin"])
    assert r.status_code == 422, r.text
    assert "amount_ht" in r.json()["detail"]


def test_b01_message_en_francais(client, agency, project):
    body = '{"project_id": "%s", "code": "01", "name": "Lot", "budget": Infinity}' % project["id"]
    detail = _post_raw(client, "/api/lots", body, agency["admin"]).json()["detail"]
    assert "nombre fini" in detail
    body = '{"project_id": "%s", "code": "01", "name": "Lot", "budget": 1e20}' % project["id"]
    detail = _post_raw(client, "/api/lots", body, agency["admin"]).json()["detail"]
    assert "hors limites" in detail


def _quote(client, agency, project):
    q = client.post("/api/quotes", json={"project_id": project["id"], "company_name_raw": "Entreprise"}, headers=agency["admin"])
    assert q.status_code == 201, q.text
    return q.json()


def test_b01_lignes_de_devis_bornees_a_la_colonne(client, agency, project):
    """quantité Numeric(14,3), prix unitaire Numeric(14,4), total Numeric(14,2) : au-delà, PostgreSQL déborderait."""
    q = _quote(client, agency, project)
    for field, value in (("quantity", "1e11"), ("unit_price", "1e10"), ("total_ht", "1e12"), ("unit_price", "NaN")):
        r = client.put(f"/api/quotes/{q['id']}/lines", json={"lines": [{"designation": "x", "status": "inclus", field: value}]},
                       headers=agency["admin"])
        assert r.status_code == 422, (field, r.text)
    ok = client.put(f"/api/quotes/{q['id']}/lines", json={"lines": [{"designation": "x", "status": "inclus", "quantity": -2.5,
                                                                      "unit_price": 99999.5, "total_ht": -249998.75}]},
                    headers=agency["admin"])
    assert ok.status_code == 200, ok.text  # une moins-value reste possible


def test_b01_article_dpgf_borne_a_la_colonne(client, agency, project):
    for field, literal in (("quantity", "1e11"), ("estimated_unit_price", "1e10"), ("quantity", "NaN")):
        body = '{"project_id": "%s", "designation": "x", "%s": %s}' % (project["id"], field, literal)
        r = _post_raw(client, "/api/dpgf-items", body, agency["admin"])
        assert r.status_code == 422, (field, r.text)
    r = client.post("/api/dpgf-items", json={"project_id": project["id"], "designation": "x", "quantity": 12.5,
                                             "estimated_unit_price": 80}, headers=agency["admin"])
    assert r.status_code == 201, r.text


def test_b01_saisie_francaise_toujours_acceptee(client, agency, project):
    r = client.post("/api/lots", json={"project_id": project["id"], "code": "01", "name": "Lot", "budget": "1 250 000,50"},
                    headers=agency["admin"])
    assert r.status_code == 201, r.text
    assert r.json()["budget"] == 1250000.5


def test_b01_terrain_non_fini_refuse(client, agency):
    body = '{"code": "T-NF", "name": "Projet", "terrain": {"surface_m2": Infinity}}'
    r = _post_raw(client, "/api/projects", body, agency["admin"])
    assert r.status_code == 422, r.text


def test_b01_valeur_non_finie_deja_enregistree_ne_bloque_plus_les_ecrans(client, agency, project):
    """Une valeur Infinity enregistrée avant la correction : la liste des lots et la fiche projet restent lisibles,
    la valeur est présentée comme absente, elle n'est pas effacée en base, et le contrôle d'intégrité la signale."""
    from app.db import SessionLocal
    from app.models import Lot

    db = SessionLocal()
    # Valeur non finie déjà en base : SQLite garde Infinity ; PostgreSQL refuse l'infini dans un NUMERIC(14,2)
    # (« numeric field overflow ») mais accepte NaN, seule forme non finie possible chez lui.
    non_finie = Decimal("NaN") if db.bind.dialect.name == "postgresql" else Decimal("Infinity")
    lot = Lot(agency_id=agency["agency_id"], project_id=project["id"], code="99", name="Lot ancien", budget=non_finie)
    db.add(lot)
    db.commit()
    lot_id = lot.id
    db.close()

    r = client.get(f"/api/lots?project_id={project['id']}", headers=agency["admin"])
    assert r.status_code == 200, r.text
    assert [x["budget"] for x in r.json() if x["id"] == lot_id] == [None]
    r = client.get(f"/api/projects/{project['id']}/overview", headers=agency["admin"])
    assert r.status_code == 200, r.text
    r = client.get(f"/api/lots/{lot_id}", headers=agency["admin"])
    assert r.status_code == 200 and r.json()["budget"] is None

    db = SessionLocal()
    kept = db.get(Lot, lot_id).budget
    db.close()
    assert kept is not None and not Decimal(kept).is_finite()  # aucune donnée effacée

    integ = client.get("/api/system/integrity", headers=agency["admin"]).json()
    assert integ["non_finies"] >= 1
    assert {"table": "lots", "id": lot_id, "colonne": "budget"} in [
        {k: d[k] for k in ("table", "id", "colonne")} for d in integ["details"]["non_finies"]]


def test_b01_ttc_calcule_borne(client, agency, project):
    r = client.post("/api/finance-entries", json={"project_id": project["id"], "kind": "facture", "label": "x",
                                                  "entry_date": "2026-01-01", "amount_ht": 999_999_999_000, "vat_rate": 20},
                    headers=agency["admin"])
    assert r.status_code == 422 and "amount_ttc" in r.json()["detail"], r.text


# ---------------------------------------------------------------- B08 / B09 : corps libres, honoraires et temps
def test_b08_b09_facture_et_contrat_d_honoraires(client, agency, project):
    h, pid = agency["admin"], project["id"]
    line = [{"label": "Esquisse", "amount_ht": "1000"}]
    for body in ({"lines": [{"label": "Esquisse", "amount_ht": "NaN"}]}, {"lines": line, "vat_rate": 950},
                 {"lines": line, "vat_rate": "abc"}, {"lines": line, "vat_rate": "Infinity"}):
        r = client.post("/api/fee-invoices", json={"project_id": pid, **body}, headers=h)
        assert r.status_code == 422, (body, r.text[:300])
    # TVA saisie à la française : acceptée et appliquée (le calcul échouait)
    r = client.post("/api/fee-invoices", json={"project_id": pid, "lines": line, "vat_rate": "20,5"}, headers=h)
    assert r.status_code == 201, r.text[:300]
    assert r.json()["vat_rate"] == 20.5 and r.json()["amount_ttc"] == 1205.0
    for body in ({"rate_percent": 5000}, {"vat_rate": 300}, {"payment_days": "abc"}, {"payment_days": "1e400"}):
        r = client.post("/api/fee-contracts", json={"project_id": pid, "title": "Contrat", **body}, headers=h)
        assert r.status_code == 422, (body, r.text[:300])
    r = client.post("/api/fee-contracts", json={"project_id": pid, "title": "Contrat", "rate_percent": "11,5", "vat_rate": 20,
                                                "payment_days": 45}, headers=h)
    assert r.status_code == 201, r.text[:300]


def test_b08_saisie_des_temps_illisible(client, agency, project):
    from datetime import date

    h = agency["member"]
    for hours in ("abc", "nan", "inf", "a:b", "1e400"):
        r = client.post("/api/time-entries", json={"project_id": project["id"], "phase_code": "PRO", "hours": hours,
                                                   "work_date": str(date.today())}, headers=h)
        assert r.status_code == 422, (hours, r.text[:300])
    r = client.post("/api/time-entries", json={"project_id": project["id"], "phase_code": "PRO", "minutes": "nan",
                                               "work_date": str(date.today())}, headers=h)
    assert r.status_code == 422, r.text[:300]
    r = client.put("/api/time-entries/week", json={"start": str(date.today()), "rows": [
        {"project_id": project["id"], "phase_code": "PRO", "unit": "hours", "days": ["abc", 0, 0, 0, 0, 0, 0]}]}, headers=h)
    assert r.status_code == 422, r.text[:300]


def test_b08_annotation_et_transmission_valeurs_mal_typees(client, agency, project):
    h = agency["admin"]
    r = client.post("/api/documents/upload", files={"files": ("note.txt", b"Contenu")}, data={"project_id": project["id"]}, headers=h)
    did = r.json()["documents"][0]["id"]
    for body in ({"version_number": "abc", "text": "x"}, {"page": "deux", "text": "x"}, {"page": 1.5, "text": "x"}, {"text": ["x"]}):
        r = client.post(f"/api/documents/{did}/annotations", json=body, headers=h)
        assert r.status_code == 422, (body, r.text[:300])
    base = {"project_id": project["id"], "subject": "Envoi", "items": [{"document_id": did}], "recipients": [{"name": "Ext"}]}
    for patch in ({"share_days": "trente"}, {"items": ["x"]}, {"recipients": "Ext"}, {"subject": {"a": 1}}):
        r = client.post("/api/transmittals", json={**base, **patch}, headers=h)
        assert r.status_code == 422, (patch, r.text[:300])
    r = client.put(f"/api/quotes/{_quote(client, agency, project)['id']}/lines", json={"lines": ["x"]}, headers=h)
    assert r.status_code == 422, r.text[:300]


# ---------------------------------------------------------------- B14 : paramètres de liste
def test_b14_parametres_de_liste_bornes(client, agency, project):
    h = agency["admin"]
    for url in ("/api/lots?limit=-1", "/api/lots?offset=-1", "/api/lots?limit=0", "/api/documents?limit=-1",
                "/api/documents?date_from=2026-13-45", "/api/documents?date_to=hier", "/api/notifications?limit=-5"):
        r = client.get(url, headers=h)
        assert r.status_code == 422, (url, r.status_code, r.text[:200])
    assert client.get("/api/documents?date_from=2026-01-01&date_to=2026-12-31", headers=h).status_code == 200
    assert client.get("/api/lots?limit=10&offset=0", headers=h).status_code == 200


# ---------------------------------------------------------------- météo simulée (démonstration) : résultat stable
def test_meteo_simulee_stable_d_une_creation_a_l_autre(client):
    """La météo simulée est tirée d'une graine : avec l'identifiant (UUID aléatoire), la même démonstration montrait
    tantôt des propositions, tantôt aucune. Deux projets de même code, créés séparément, ont la même prévision."""
    from conftest import new_agency
    from app.db import SessionLocal
    from app.services import settings_store

    prevs = []
    for nom in ("Agence météo une", "Agence météo deux"):
        a = new_agency(("admin",), name=nom)
        db = SessionLocal()
        settings_store.put(db, a["agency_id"], "weather", {"demo": True})
        db.commit()
        db.close()
        p = client.post("/api/projects", json={"code": "METEO-01", "name": "Projet météo"}, headers=a["admin"]).json()
        r = client.get(f"/api/projects/{p['id']}/weather", headers=a["admin"])
        assert r.status_code == 200, r.text[:300]
        assert r.json()["forecast"]["simulated"] is True
        prevs.append([(d["rain"], d["gust"], d["tmin"]) for d in r.json()["forecast"]["days"]])
    assert prevs[0] == prevs[1]
