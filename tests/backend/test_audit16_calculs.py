"""Audit 1.6 — calculs et logique métier (montants au centime, arrondis, avoirs, encaissements, coûts, marges).

CAL-01  HT → TVA → TTC : arrondi au centime « demi supérieur » (comptable), taux 0 / 5,5 / 10 / 20 %, cas limites 0,005 ;
CAL-02  montant actuel = initial + avenants SIGNÉS uniquement (brouillon et annulé ignorés), variations négatives ;
CAL-03  avoir partiel : reste dû, statut « payée », créances et alerte d'impayé tiennent compte de l'avoir ;
CAL-04  coût interne : coût horaire EN VIGUEUR à la date de chaque saisie (changement de taux en cours de période) ;
CAL-05  donnée manquante ≠ zéro : sans coût horaire, le coût interne et la marge sont « inconnus », jamais 0 ;
CAL-06  saisies à la française : « 1 250,50 », « 1.250,50 », « 1250,5 » ; refus de « 12,3,4 » ;
CAL-07  charge : capacité au prorata des jours ouvrés, demi-journée d'absence, heures prévues réparties sur la phase.
"""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pytest

from conftest import new_agency


def ref_ttc(ht: str, rate: str) -> tuple[Decimal, Decimal]:
    ht_d = Decimal(ht).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    vat = (ht_d * Decimal(rate) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return vat, ht_d + vat


@pytest.mark.parametrize("ht,rate", [("0", "20"), ("0.01", "20"), ("0.025", "20"), ("10.005", "5.5"), ("99.99", "10"), ("1234567.89", "20"),
                                     ("0.1", "5.5"), ("33.33", "20"), ("1", "0"), ("2.675", "20")])
def test_cal01_tva_ttc_centime(ht, rate):
    import sys

    sys.path.insert(0, ".")
    from app.routers.fees import _totals

    t = _totals(Decimal(ht), Decimal(rate))
    vat, ttc = ref_ttc(ht, rate)
    assert t["vat_amount"] == vat and t["amount_ttc"] == ttc, (ht, rate, t)


def _signed_contract(client, a, p, lines):
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": "C", "lines": lines}, headers=a["admin"]).json()
    client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=a["admin"])
    return k


def setup(client):
    a = new_agency(("admin", "member"))
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue X"}, headers=a["admin"])
    cl = client.post("/api/clients", json={"name": "MOA"}, headers=a["admin"]).json()
    p = client.post("/api/projects", json={"code": "CAL", "name": "Calculs", "client_id": cl["id"],
                                           "team": [{"user_id": a["member_id"], "role": "x"}]}, headers=a["admin"]).json()
    return a, p


def test_cal02_avenants_signes_seulement(client):
    a, p = setup(client)
    k = _signed_contract(client, a, p, [{"phase_code": "ESQ", "amount_ht": "1000,10"}, {"phase_code": "PRO", "amount_ht": "2000"}])
    h = a["admin"]
    av1 = client.post(f"/api/fee-contracts/{k['id']}/amendments", json={"title": "+", "lines": [{"phase_code": "PRO", "amount_ht": "500,45"}]}, headers=h).json()
    av2 = client.post(f"/api/fee-contracts/{k['id']}/amendments", json={"title": "-", "lines": [{"phase_code": "ESQ", "amount_ht": "-200"}]}, headers=h).json()
    av3 = client.post(f"/api/fee-contracts/{k['id']}/amendments", json={"title": "annulé", "lines": [{"phase_code": "ESQ", "amount_ht": "9999"}]}, headers=h).json()
    client.post(f"/api/fee-contracts/{k['id']}/amendments", json={"title": "brouillon", "lines": [{"phase_code": "ESQ", "amount_ht": "7777"}]}, headers=h)
    client.post(f"/api/fee-amendments/{av1['id']}/sign", json={}, headers=h)
    client.post(f"/api/fee-amendments/{av2['id']}/sign", json={}, headers=h)
    client.post(f"/api/fee-amendments/{av3['id']}/cancel", json={}, headers=h)
    c = client.get(f"/api/projects/{p['id']}/fees", headers=h).json()["contracts"][0]
    assert c["initial_ht"] == 3000.10 and c["avenants_ht"] == 300.45 and c["actuel_ht"] == 3300.55
    grid = {r["phase_code"]: r for r in c["grid"]}
    assert grid["ESQ"]["actuel"] == 800.10 and grid["PRO"]["actuel"] == 2500.45


def test_cal03_avoir_partiel_et_encaissement(client):
    a, p = setup(client)
    h = a["admin"]
    k = _signed_contract(client, a, p, [{"phase_code": "ESQ", "amount_ht": 5000}])
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 5000}]}, headers=h).json()
    inv = client.post(f"/api/fee-invoices/{inv['id']}/issue", json={}, headers=h).json()
    assert inv["amount_ttc"] == 6000
    av = client.post(f"/api/fee-invoices/{inv['id']}/credit", json={"reason": "Remise commerciale", "amount_ht": 1000}, headers=h).json()
    av = client.post(f"/api/fee-invoices/{av['id']}/issue", json={}, headers=h).json()
    assert av["amount_ttc"] == -1200
    f = client.get(f"/api/projects/{p['id']}/fees", headers=h).json()
    orig = next(i for i in f["invoices"] if i["id"] == inv["id"])
    assert orig["remaining_ttc"] == 4800  # 6 000 − 1 200 d'avoir
    assert f["summary"]["creances_ttc"] == 4800 and f["summary"]["facture_ht"] == 4000
    # le client règle le net : la facture est soldée (et non « payée partiellement » indéfiniment)
    assert client.post(f"/api/fee-invoices/{inv['id']}/payments", json={"amount_ttc": 4800.01}, headers=h).status_code == 422
    r = client.post(f"/api/fee-invoices/{inv['id']}/payments", json={"amount_ttc": 4800}, headers=h).json()
    assert r["status"] == "payee" and r["remaining_ttc"] == 0
    s = client.get(f"/api/projects/{p['id']}/fees", headers=h).json()["summary"]
    assert s["creances_ttc"] == 0 and s["factures_en_retard"] == []
    # un avoir ne peut excéder le reste à créditer
    i2 = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"label": "x", "amount_ht": 100}]}, headers=h).json()
    i2 = client.post(f"/api/fee-invoices/{i2['id']}/issue", json={}, headers=h).json()
    a1 = client.post(f"/api/fee-invoices/{i2['id']}/credit", json={"reason": "r", "amount_ht": 60}, headers=h).json()
    client.post(f"/api/fee-invoices/{a1['id']}/issue", json={}, headers=h)
    assert client.post(f"/api/fee-invoices/{i2['id']}/credit", json={"reason": "r", "amount_ht": 50}, headers=h).status_code == 422


def test_cal04_cout_horaire_en_vigueur_a_la_date(client):
    a, p = setup(client)
    h = a["admin"]
    _signed_contract(client, a, p, [{"phase_code": "ESQ", "amount_ht": 10000}])
    d1, d2 = date.today() - timedelta(days=20), date.today() - timedelta(days=2)
    client.post("/api/cost-rates", json={"user_id": a["member_id"], "hourly_cost": 40, "valid_from": str(d1 - timedelta(days=5))}, headers=h)
    client.post("/api/cost-rates", json={"user_id": a["member_id"], "hourly_cost": 50, "valid_from": str(d2 - timedelta(days=1))}, headers=h)
    client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "ESQ", "hours": 10, "work_date": str(d1)}, headers=a["member"])
    client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "ESQ", "hours": "2,5", "work_date": str(d2)}, headers=a["member"])
    e = client.get(f"/api/projects/{p['id']}/economie", headers=h).json()
    assert e["costs"]["internal"] == 10 * 40 + 2.5 * 50  # 525 : chaque saisie au coût en vigueur à sa date
    assert e["hours"]["spent"] == 12.5 and e["hours"]["unpriced"] == 0


def test_cal05_donnee_manquante_jamais_zero(client):
    a, p = setup(client)
    h = a["admin"]
    _signed_contract(client, a, p, [{"phase_code": "ESQ", "amount_ht": 10000}])
    client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "ESQ", "hours": 8}, headers=a["member"])
    e = client.get(f"/api/projects/{p['id']}/economie", headers=h).json()
    # aucun coût horaire : le coût interne est inconnu (8 h non valorisées), la marge ne peut pas être calculée
    assert e["hours"]["unpriced"] == 8 and e["costs"]["internal"] is None and e["margin"]["forecast"] is None
    assert any("coût horaire" in n for n in e["notes"])
    # sans contrat : honoraires inconnus → pas de pourcentage de marge
    p2 = client.post("/api/projects", json={"code": "CAL2", "name": "Sans contrat"}, headers=h).json()
    e2 = client.get(f"/api/projects/{p2['id']}/economie", headers=h).json()
    assert e2["margin"]["rate_forecast_pct"] is None and e2["margin"]["forecast"] is None


@pytest.mark.parametrize("raw,expected", [("1 250,50", 1250.5), ("1.250,50", 1250.5), ("1250,5", 1250.5), ("1 250", 1250), ("12", 12), ("0,01", 0.01)])
def test_cal06_saisies_a_la_francaise(client, raw, expected):
    a, p = setup(client)
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": "ESQ", "amount_ht": raw}]}, headers=a["admin"])
    assert k.status_code == 201, k.text
    assert k.json()["initial_ht"] == expected


def test_cal06b_saisies_ambigues_refusees(client):
    a, p = setup(client)
    for raw in ("12,3,4", "1.2.3,4,5", "abc", "1e5x"):
        r = client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": "ESQ", "amount_ht": raw}]}, headers=a["admin"])
        assert r.status_code == 422, raw


def test_cal07_charge_prorata(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = client.post("/api/projects", json={"code": "CH", "name": "Charge"}, headers=h).json()
    mon = date.today() - timedelta(days=date.today().weekday())
    ph = next(x for x in client.get(f"/api/projects/{p['id']}/phases", headers=h).json()["phases"] if x["code"] == "ESQ")
    # phase de 10 jours ouvrés, 40 h prévues ; période = 1re semaine → 20 h
    client.put(f"/api/mission-phases/{ph['id']}", json={"start_date": str(mon), "end_date": str(mon + timedelta(days=11)),
                                                        "members": [{"user_id": a["member_id"], "planned_hours": 40}]}, headers=h)
    client.put(f"/api/users/{a['member_id']}", json={"weekly_hours": 35}, headers=h)
    ab = client.post("/api/absences", json={"start_date": str(mon + timedelta(days=2)), "end_date": str(mon + timedelta(days=2)), "half_day": True,
                                            "user_id": a["member_id"]}, headers=h).json()
    client.post(f"/api/absences/{ab['id']}/valider", headers=h)
    w = client.get(f"/api/workload?date_from={mon}&date_to={mon + timedelta(days=6)}", headers=h).json()
    me = next(u for u in w["users"] if u["user_id"] == a["member_id"])
    assert me["planned_hours"] == 20 and me["absence_days"] == 0.5 and me["capacity_hours"] == 31.5  # (5 − 0,5) × 7 h
