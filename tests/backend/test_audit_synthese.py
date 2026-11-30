"""Audit 2026-11 — vue d'ensemble d'une opération et recherche transversale (montants, pièces financières)."""
from conftest import new_agency


def test_operation_summary_and_search(client):
    a = new_agency(("admin", "viewer"))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "OP", "name": "Opération"}, headers=h).json()
    lot = client.post("/api/lots", json={"project_id": p["id"], "code": "02", "name": "Gros oeuvre"}, headers=h).json()
    m = client.post("/api/finance-entries", json={"project_id": p["id"], "lot_id": lot["id"], "kind": "marche", "label": "Marché GO",
                                                   "entry_date": "2026-02-01", "amount_ht": 50000}, headers=h).json()
    client.post("/api/finance-entries", json={"project_id": p["id"], "lot_id": lot["id"], "kind": "avenant", "label": "Avenant 1",
                                              "entry_date": "2026-03-01", "amount_ht": 2500, "parent_id": m["id"]}, headers=h)
    client.post("/api/finance-entries", json={"project_id": p["id"], "kind": "facture", "label": "Facture orpheline", "reference": "F-77",
                                              "entry_date": "2026-03-02", "amount_ht": 1234.56}, headers=h)
    s = client.get(f"/api/projects/{p['id']}/operation-summary", headers=h).json()
    row = next(r for r in s["lots"] if r["lot_id"] == lot["id"])
    assert row["contract_initial_ht"] == 50000 and row["avenants_ht"] == 2500
    assert any(x["kind"] == "non_rattachees" for x in s["actions"])
    # recherche transversale : référence et montant à la française
    r = client.get("/api/search", params={"q": "F-77"}, headers=h).json()
    assert any(x["kind"] == "finances" for x in r["results"])
    r = client.get("/api/search", params={"q": "1 234,56"}, headers=h).json()
    assert any(x["kind"] == "montant" for x in r["results"])
    # un lecteur sans accès au module Finances ne voit pas les montants
    u = next(x for x in client.get("/api/users", headers=h).json() if x["id"] == a["viewer_id"])
    client.put(f"/api/users/{u['id']}", json={"permissions": {"modules": {"finances": "none"}}, "version": u["version"]}, headers=h)
    s = client.get(f"/api/projects/{p['id']}/operation-summary", headers=a["viewer"]).json()
    assert s["visible"]["finances"] is False and s["alerts"] == [] and all(r["contract_initial_ht"] is None for r in s["lots"])
