"""Audit 2026-11 — circuit financier : marché → avenant → situations → factures → avoirs → paiements, et alertes."""
from conftest import new_agency


def entry(client, h, pid, kind, label, amount, **kw):
    r = client.post("/api/finance-entries", json={"project_id": pid, "kind": kind, "label": label, "entry_date": kw.pop("date", "2026-03-01"),
                                                  "amount_ht": amount, **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_contract_chain_amounts_stay_distinct(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "FIN", "name": "Finances"}, headers=h).json()
    lot = client.post("/api/lots", json={"project_id": p["id"], "code": "02", "name": "Gros oeuvre"}, headers=h).json()
    co = client.post("/api/companies", json={"name": "Bati Test"}, headers=h).json()
    m = entry(client, h, p["id"], "marche", "Marché lot 02", 100000, lot_id=lot["id"], company_id=co["id"])
    entry(client, h, p["id"], "avenant", "Avenant n°1", 5000, parent_id=m["id"], lot_id=lot["id"], company_id=co["id"])
    entry(client, h, p["id"], "situation", "Situation 1", 40000, parent_id=m["id"], situation_number=1, progress_percent=40,
          lot_id=lot["id"], company_id=co["id"], reference="S1")
    entry(client, h, p["id"], "facture", "Facture 12", 20000, parent_id=m["id"], lot_id=lot["id"], company_id=co["id"], reference="F12")
    entry(client, h, p["id"], "avoir", "Avoir sur F12", -1000, parent_id=m["id"], lot_id=lot["id"], company_id=co["id"], reference="AV1")
    entry(client, h, p["id"], "paiement", "Règlement S1", 40000, vat_rate=20, parent_id=m["id"])
    ctl = client.get("/api/finances/control", params={"project_id": p["id"]}, headers=h).json()
    c = ctl["contracts"][0]
    assert c["initial_ht"] == 100000 and c["avenants_ht"] == 5000 and c["actualise_ht"] == 105000  # initial jamais écrasé
    assert c["demande_ht"] == 60000 and c["avoirs_ht"] == 1000 and c["net_demande_ht"] == 59000
    assert c["regle_ttc"] == 48000 and c["reste_a_payer_ttc"] == round(59000 * 1.2 - 48000, 2)
    assert c["disponible_ht"] == 46000
    assert not [x for x in ctl["alerts"] if x["level"] == "haute"], ctl["alerts"]
    # le montant du marché n'a pas été modifié par les pièces suivantes
    assert client.get(f"/api/finance-entries/{m['id']}", headers=h).json()["amount_ht"] == 100000


def test_financial_alerts(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "AL", "name": "Alertes"}, headers=h).json()
    l2 = client.post("/api/lots", json={"project_id": p["id"], "code": "02", "name": "GO"}, headers=h).json()
    l3 = client.post("/api/lots", json={"project_id": p["id"], "code": "03", "name": "Charpente"}, headers=h).json()
    c1 = client.post("/api/companies", json={"name": "Bati"}, headers=h).json()
    c2 = client.post("/api/companies", json={"name": "Autre"}, headers=h).json()
    m = entry(client, h, p["id"], "marche", "Marché GO", 10000, lot_id=l2["id"], company_id=c1["id"])
    entry(client, h, p["id"], "facture", "Facture 1", 8000, parent_id=m["id"], reference="F-1", company_id=c1["id"])
    entry(client, h, p["id"], "facture", "Facture 1 bis", 8000, parent_id=m["id"], reference="F 1", company_id=c1["id"])  # doublon
    entry(client, h, p["id"], "facture", "Facture sans marché", 500, lot_id=l2["id"], company_id=c1["id"])
    entry(client, h, p["id"], "facture", "Mauvais lot", 100, parent_id=m["id"], lot_id=l3["id"], company_id=c1["id"])
    entry(client, h, p["id"], "facture", "Mauvaise entreprise", 100, parent_id=m["id"], company_id=c2["id"])
    entry(client, h, p["id"], "avoir", "Avoir orphelin", 200)
    entry(client, h, p["id"], "situation", "Situation 2", 1, parent_id=m["id"], situation_number=2, progress_percent=30, date="2026-04-01")
    entry(client, h, p["id"], "situation", "Situation 3", 1, parent_id=m["id"], situation_number=3, progress_percent=20, date="2026-05-01")
    entry(client, h, p["id"], "facture", "TTC divergent", 100, vat_rate=20, amount_ttc=125, parent_id=m["id"], reference="F-9")
    codes = {x["code"] for x in client.get("/api/finances/control", params={"project_id": p["id"]}, headers=h).json()["alerts"]}
    for expected in ("depassement", "doublon", "sans_marche", "lot_different", "entreprise_differente", "avoir_non_rapproche",
                     "situation_incoherente", "ttc_incoherent"):
        assert expected in codes, (expected, codes)
    ctl = client.get("/api/finances/control", params={"project_id": p["id"]}, headers=h).json()
    sans = next(x for x in ctl["alerts"] if x["code"] == "sans_marche" and "Facture sans marché" in x["message"])
    assert sans["suggestion"]["parent_id"] == m["id"]  # rattachement proposé, jamais imposé
    # le TTC indiqué sur la pièce est conservé (jamais corrigé en silence)
    div = next(e for e in client.get("/api/finance-entries", params={"project_id": p["id"]}, headers=h).json() if e["label"] == "TTC divergent")
    assert div["amount_ttc"] == 125


def test_attachment_rules(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "RA", "name": "Rattachement"}, headers=h).json()
    p2 = client.post("/api/projects", json={"code": "RB", "name": "Autre"}, headers=h).json()
    m = entry(client, h, p["id"], "marche", "Marché", 1000)
    f = entry(client, h, p["id"], "facture", "Facture", 100)
    bad = {"project_id": p["id"], "kind": "facture", "label": "x", "entry_date": "2026-01-01", "amount_ht": 1}
    assert client.post("/api/finance-entries", json={**bad, "parent_id": f["id"]}, headers=h).status_code == 422  # pas une facture
    assert client.post("/api/finance-entries", json={**bad, "project_id": p2["id"], "parent_id": m["id"]}, headers=h).status_code == 422
    assert client.post("/api/finance-entries", json={**bad, "kind": "marche", "parent_id": m["id"]}, headers=h).status_code == 422
    other = new_agency(("admin",))
    p3 = client.post("/api/projects", json={"code": "Z", "name": "Z"}, headers=other["admin"]).json()
    assert client.post("/api/finance-entries", json={**bad, "project_id": p3["id"], "parent_id": m["id"]},
                       headers=other["admin"]).status_code == 422  # jamais de lien entre agences
