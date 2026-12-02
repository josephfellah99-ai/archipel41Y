"""ERP – lot 2 : honoraires et facturation de l'agence (contrat, ventilation, avenants sans écrasement, échéancier,
factures numérotées et immuables, avoirs, encaissements, coûts) et droits associés."""
from datetime import date, timedelta

from conftest import new_agency


def setup(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue de l Exemple, 41000 Blois"}, headers=a["admin"])
    moa = client.post("/api/clients", json={"name": "Commune de Test", "kind": "collectivite", "address": "Place de la Mairie", "city": "Testville"},
                      headers=a["admin"]).json()
    p = client.post("/api/projects", json={"code": "H1", "name": "École", "client_id": moa["id"],
                                           "team": [{"user_id": a["member_id"], "role": "Architecte"}]}, headers=a["admin"]).json()
    bet = client.post("/api/companies", json={"name": "BET Fluides", "category": "bet"}, headers=a["admin"]).json()
    party = client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "company", "org_id": bet["id"], "role": "bet_fluides", "share_percent": 20},
                        headers=a["admin"]).json()
    return a, p, party


def test_contrat_avenant_sans_ecrasement(client):
    a, p, party = setup(client)
    lines = [{"phase_code": "APS", "amount_ht": "10 000"}, {"phase_code": "PRO", "amount_ht": "20000"},
             {"phase_code": "PRO", "party_id": party["id"], "amount_ht": "5000"}, {"label": "Mission complémentaire OPC", "kind": "complementaire", "amount_ht": "3000,50"}]
    # un collaborateur sans le module Honoraires ne voit rien
    assert client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": lines}, headers=a["member"]).status_code == 403
    assert client.get(f"/api/projects/{p['id']}/fees", headers=a["member"]).status_code == 403
    c = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": "Contrat MOE", "mode": "pourcentage", "works_amount_ht": 400000,
                                                "rate_percent": "9,5", "lines": lines}, headers=a["manager"])
    assert c.status_code == 201, c.text
    c = c.json()
    assert c["initial_ht"] == 38000.5 and c["agence_actuel_ht"] == 33000.5 and c["client_id"]
    # phase inconnue, montant négatif : refusés
    assert client.put(f"/api/fee-contracts/{c['id']}", json={"lines": [{"phase_code": "ZZZ", "amount_ht": 1}]}, headers=a["manager"]).status_code == 422
    assert client.put(f"/api/fee-contracts/{c['id']}", json={"lines": [{"phase_code": "APS", "amount_ht": -5}]}, headers=a["manager"]).status_code == 422
    # signature : figée ; budgets de phase vides renseignés avec la part de l'agence
    s = client.post(f"/api/fee-contracts/{c['id']}/sign", json={"signed_at": "2026-02-01"}, headers=a["manager"]).json()
    assert s["status"] == "signe" and set(s["budgets_filled"]) == {"APS", "PRO"}
    pro = next(x for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"] if x["code"] == "PRO")
    assert float(pro["budget_ht"]) == 20000  # part agence uniquement
    r = client.put(f"/api/fee-contracts/{c['id']}", json={"lines": [{"phase_code": "APS", "amount_ht": 1}]}, headers=a["manager"])
    assert r.status_code == 409 and "avenant" in r.json()["detail"]
    assert client.put(f"/api/fee-contracts/{c['id']}", json={"rate_percent": 12}, headers=a["manager"]).status_code == 409
    assert client.put(f"/api/fee-contracts/{c['id']}", json={"reference": "MOE-2026-04"}, headers=a["manager"]).status_code == 200
    # avenant : variation ; l'initial n'est jamais modifié
    av = client.post(f"/api/fee-contracts/{c['id']}/amendments", json={"title": "Extension du préau", "reason": "Demande MOA",
                                                                      "lines": [{"phase_code": "PRO", "amount_ht": "4 500"}, {"phase_code": "APS", "amount_ht": "-500"}]},
                     headers=a["manager"]).json()
    assert av["number"] == 1 and float(av["amount_ht"]) == 4000
    f = client.get(f"/api/projects/{p['id']}/fees", headers=a["manager"]).json()
    assert f["contracts"][0]["actuel_ht"] == 38000.5  # avenant non signé : non compté
    assert client.post(f"/api/fee-amendments/{av['id']}/sign", json={}, headers=a["member"]).status_code == 403
    client.post(f"/api/fee-amendments/{av['id']}/sign", json={"signed_at": "2026-04-01"}, headers=a["manager"])
    f = client.get(f"/api/projects/{p['id']}/fees", headers=a["manager"]).json()
    k = f["contracts"][0]
    assert k["initial_ht"] == 38000.5 and k["avenants_ht"] == 4000 and k["actuel_ht"] == 42000.5
    pro_row = next(r for r in k["grid"] if r["phase_code"] == "PRO" and not r["party_id"])
    assert pro_row == pro_row | {"initial": 20000, "avenants": 4500, "actuel": 24500}
    assert client.put(f"/api/fee-amendments/{av['id']}", json={"title": "x"}, headers=a["manager"]).status_code == 409
    hist = client.get("/api/history/activity?limit=80", headers=a["admin"]).json()["items"]
    assert any("montant initial du contrat est conservé" in (h.get("summary") or "") for h in hist)


def test_facturation_avoir_encaissement(client):
    a, p, party = setup(client)
    c = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": "Contrat", "lines": [{"phase_code": "ESQ", "amount_ht": 4000},
                                                                                                    {"phase_code": "APS", "amount_ht": 6000}]}, headers=a["admin"]).json()
    # on ne facture pas un contrat non signé
    assert client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": c["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1}]},
                       headers=a["admin"]).status_code == 409
    client.post(f"/api/fee-contracts/{c['id']}/sign", json={}, headers=a["admin"])
    assert client.post(f"/api/fee-contracts/{c['id']}/billing-plan/from-phases", headers=a["admin"]).json()["created"] == 2
    plan = client.get(f"/api/projects/{p['id']}/fees", headers=a["admin"]).json()["contracts"][0]["billing"]
    esq_item = next(b for b in plan if b["phase_code"] == "ESQ")
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": c["id"],
                                                 "lines": [{"phase_code": "ESQ", "label": "Esquisse – 100 %", "amount_ht": "4 000", "billing_item_id": esq_item["id"]}]},
                      headers=a["admin"]).json()
    assert inv["status"] == "brouillon" and inv["number"] is None and inv["amount_ttc"] == 4800
    assert client.get(f"/api/fee-invoices/{inv['id']}/pdf", headers=a["admin"]).content[:4] == b"%PDF"
    # émission : gestion complète requise ; numéro continu ; PDF conservé dans les documents
    assert client.post(f"/api/fee-invoices/{inv['id']}/issue", json={}, headers=a["member"]).status_code == 403
    e = client.post(f"/api/fee-invoices/{inv['id']}/issue", json={}, headers=a["admin"]).json()
    y = date.today().year
    assert e["number"] == f"FA-{y}-0001" and e["status"] == "emise" and e["due_date"] == str(date.today() + timedelta(days=30))
    assert e["customer"]["name"] == "Commune de Test" and e["issuer"]["siret"] == "12345678900011" and e["document_id"]
    doc = client.get(f"/api/documents/{e['document_id']}", headers=a["admin"]).json()
    assert doc["folder"].endswith("Factures") and doc["name"] == f"FA-{y}-0001.pdf"
    assert client.get(f"/api/projects/{p['id']}/fees", headers=a["admin"]).json()["contracts"][0]["billing"][0]["invoice_id"] == inv["id"]
    # immuable
    assert client.put(f"/api/fee-invoices/{inv['id']}", json={"notes": "x"}, headers=a["admin"]).status_code == 409
    assert client.delete(f"/api/fee-invoices/{inv['id']}", headers=a["admin"]).status_code == 409
    # date antérieure à la dernière émission refusée (chronologie)
    i2 = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": c["id"], "lines": [{"phase_code": "APS", "amount_ht": 7000}]},
                     headers=a["admin"]).json()
    assert client.post(f"/api/fee-invoices/{i2['id']}/issue", json={"issue_date": str(date.today() - timedelta(days=3))}, headers=a["admin"]).status_code == 422
    e2 = client.post(f"/api/fee-invoices/{i2['id']}/issue", json={}, headers=a["admin"]).json()
    assert e2["number"] == f"FA-{y}-0002" and any("APS" in w for w in e2["warnings"])  # 7 000 > 6 000 contractuels : signalé
    # encaissement partiel puis solde ; dépassement refusé
    assert client.post(f"/api/fee-invoices/{inv['id']}/payments", json={"amount_ttc": 5000}, headers=a["admin"]).status_code == 422
    assert client.post(f"/api/fee-invoices/{inv['id']}/payments", json={"amount_ttc": "2 000"}, headers=a["admin"]).json()["status"] == "payee_partiellement"
    assert client.post(f"/api/fee-invoices/{inv['id']}/payments", json={"amount_ttc": 2800}, headers=a["admin"]).json()["status"] == "payee"
    # avoir total sur la 2e facture : motif obligatoire, numéro suivant, facture annulée
    assert client.post(f"/api/fee-invoices/{i2['id']}/credit", json={}, headers=a["admin"]).status_code == 422
    av = client.post(f"/api/fee-invoices/{i2['id']}/credit", json={"reason": "Erreur de montant"}, headers=a["admin"]).json()
    assert av["kind"] == "avoir" and av["amount_ht"] == -7000
    ea = client.post(f"/api/fee-invoices/{av['id']}/issue", json={}, headers=a["admin"]).json()
    assert ea["number"] == f"FA-{y}-0003"
    f = client.get(f"/api/projects/{p['id']}/fees", headers=a["admin"]).json()
    st = {i["number"]: i["status"] for i in f["invoices"]}
    assert st[f"FA-{y}-0002"] == "annulee" and st[f"FA-{y}-0001"] == "payee"
    s = f["summary"]
    assert s["actuel_ht"] == 10000 and s["facture_ht"] == 4000 and s["encaisse_ttc"] == 4800 and s["creances_ttc"] == 0 and s["reste_a_facturer_ht"] == 6000
    # échéance d'APS dépassée non facturée → retard de facturation signalé
    client.put(f"/api/fee-contracts/{c['id']}/billing-plan", json={"items": [{"phase_code": "APS", "label": "APS", "planned_date": str(date.today() - timedelta(days=10)), "amount_ht": 6000}]},
               headers=a["admin"])
    assert client.get(f"/api/projects/{p['id']}/fees", headers=a["admin"]).json()["summary"]["facturation_en_retard"]
    over = client.get("/api/fees/overview", headers=a["manager"]).json()
    assert over["totals"]["encaisse_ttc"] == 4800


def test_couts_confidentiels_et_externes(client):
    a, p, party = setup(client)
    # coûts horaires : module « Coûts et rentabilité » fermé par défaut, même au gestionnaire
    assert client.post("/api/cost-rates", json={"user_id": a["member_id"], "hourly_cost": 45}, headers=a["manager"]).status_code == 403
    assert client.get("/api/cost-rates", headers=a["member"]).status_code == 403
    assert client.post("/api/cost-rates", json={"user_id": a["member_id"], "hourly_cost": "45,50", "valid_from": "2026-01-01"}, headers=a["admin"]).status_code == 201
    # ouverture nominative par l'administrateur
    client.put(f"/api/users/{a['manager_id']}", json={"permissions": {"modules": {"couts": "read"}}}, headers=a["admin"])
    assert client.get("/api/cost-rates", headers=a["manager"]).json()[0]["hourly_cost"] == 45.5
    x = client.post("/api/external-costs", json={"project_id": p["id"], "label": "Relevé géomètre", "amount_ht": "1 200", "phase_code": "DIAG"},
                    headers=a["manager"])
    assert x.status_code == 201 and float(x.json()["amount_ht"]) == 1200
    assert client.post("/api/external-costs", json={"project_id": p["id"], "label": "x", "amount_ht": 1, "kind": "inconnu"}, headers=a["manager"]).status_code == 422


def test_proposition_ia_depuis_contrat_et_synthese(client):
    """L'IA propose (avec ses sources) ; rien n'est créé ni signé sans action d'un utilisateur."""
    import io

    from reportlab.pdfgen import canvas

    a, p, party = setup(client)
    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    for i, l in enumerate(["CONTRAT DE MAITRISE D'OEUVRE", "Cout previsionnel des travaux : 400 000,00 EUR HT", "Taux de remuneration : 9,5 %",
                           "Esquisse (ESQ) 3 800,00 EUR", "Projet (PRO) : 11 400,00 EUR", "Montant total de la remuneration : 15 200,00 EUR HT"]):
        cv.drawString(40, 800 - 16 * i, l)
    cv.save()
    doc = client.post("/api/documents/upload", files={"files": ("Contrat MOE.pdf", buf.getvalue())}, data={"project_id": p["id"]},
                      headers=a["admin"]).json()["documents"][0]
    r = client.post("/api/fee-contracts/propose", json={"document_id": doc["id"]}, headers=a["manager"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert [(l["phase_code"], l["amount_ht"]) for l in out["lines"]] == [("ESQ", 3800.0), ("PRO", 11400.0)]
    assert out["total"]["value"] == 15200.0 and out["rate_percent"]["value"] == 9.5 and all(l["excerpt"] for l in out["lines"])
    assert client.get(f"/api/projects/{p['id']}/fees", headers=a["manager"]).json()["contracts"] == []  # rien de créé
    syn = client.get(f"/api/projects/{p['id']}/economie/synthese", headers=a["admin"]).json()
    assert "Synthèse économique" in syn["text"] and "à relire" in syn["text"] and "Source" in syn["text"]
