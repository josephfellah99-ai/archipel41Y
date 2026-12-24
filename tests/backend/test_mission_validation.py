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
    lot = Lot(agency_id=agency["agency_id"], project_id=project["id"], code="99", name="Lot ancien", budget=Decimal("Infinity"))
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
