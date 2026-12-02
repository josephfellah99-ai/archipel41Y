"""ERP – lots 3 à 5 : temps passés (saisie, feuille hebdomadaire, validation), prévu / réel, charge, absences ;
tableau économique et alertes ; commercial (opportunité → proposition → opération en une fois)."""
from datetime import date, timedelta

from conftest import new_agency


def monday():
    d = date.today()
    return d - timedelta(days=d.weekday())


def setup(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    moa = client.post("/api/clients", json={"name": "SCI Exemple", "kind": "entreprise"}, headers=a["admin"]).json()
    p = client.post("/api/projects", json={"code": "T1", "name": "Bureaux", "client_id": moa["id"]}, headers=a["admin"]).json()
    pro = next(x for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"] if x["code"] == "PRO")
    client.put(f"/api/mission-phases/{pro['id']}", json={"responsible_id": a["manager_id"], "start_date": str(monday()),
                                                         "end_date": str(monday() + timedelta(days=27)),
                                                         "members": [{"user_id": a["member_id"], "planned_hours": 10}]}, headers=a["admin"])
    return a, p, pro


def test_temps_phase_validation_et_chaine(client):
    a, p, pro = setup(client)
    # 4 heures sur la phase PRO : alimentent aussitôt le réel de la phase
    r = client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "PRO", "hours": "4", "work_date": str(date.today()),
                                               "comment": "Plans d'étage"}, headers=a["member"])
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["minutes"] == 240 and e["status"] == "saisi" and e["user_id"] == a["member_id"]
    ph = next(x for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"] if x["code"] == "PRO")
    assert ph["spent_hours"] == 4 and ph["planned_hours_total"] == 10
    prod = client.get(f"/api/projects/{p['id']}/production", headers=a["member"]).json()
    row = next(x for x in prod["phases"] if x["code"] == "PRO")
    assert row["spent_hours"] == 4 and row["remaining_hours"] == 6 and row["consumed_pct"] == 40
    # contrôles : phase inexistante, > 24 h par jour, saisie pour autrui
    assert client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "ZZZ", "hours": 1}, headers=a["member"]).status_code == 422
    assert client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "PRO", "hours": "21", "work_date": str(date.today())},
                       headers=a["member"]).status_code == 422
    assert client.post("/api/time-entries", json={"user_id": a["manager_id"], "hours": 1}, headers=a["member"]).status_code == 403
    # depuis une tâche : opération et phase reprises de la tâche
    act = client.post("/api/actions", json={"project_id": p["id"], "title": "Carnet de détails", "phase_code": "PRO", "responsible_id": a["member_id"]},
                      headers=a["manager"]).json()
    e2 = client.post("/api/time-entries", json={"action_id": act["id"], "hours": "1:30"}, headers=a["member"]).json()
    assert e2["project_id"] == p["id"] and e2["phase_code"] == "PRO" and e2["minutes"] == 90
    # soumission → le responsable de phase est prévenu ; personne ne valide ses propres temps
    assert client.post("/api/time-entries/submit", json={"date_from": str(date.today()), "date_to": str(date.today())}, headers=a["member"]).json()["submitted"] == 2
    assert client.put(f"/api/time-entries/{e['id']}", json={"hours": 5}, headers=a["member"]).status_code == 409
    notes = client.get("/api/notifications", headers=a["manager"]).json()["items"]
    assert any(n["kind"] == "temps_a_valider" for n in notes)
    todo = client.get("/api/time-entries?to_validate=true", headers=a["manager"]).json()
    assert {x["id"] for x in todo} == {e["id"], e2["id"]}
    assert client.post("/api/time-entries/validate", json={"ids": [e["id"]], "decision": "valide"}, headers=a["member"]).status_code == 403
    assert client.post("/api/time-entries/validate", json={"ids": [e2["id"]], "decision": "refuse"}, headers=a["manager"]).status_code == 422
    client.post("/api/time-entries/validate", json={"ids": [e2["id"]], "decision": "refuse", "reason": "Imputer sur APD"}, headers=a["manager"])
    client.post("/api/time-entries/validate", json={"ids": [e["id"]], "decision": "valide"}, headers=a["manager"])
    row = next(x for x in client.get(f"/api/projects/{p['id']}/production", headers=a["member"]).json()["phases"] if x["code"] == "PRO")
    assert row["validated_hours"] == 4 and row["spent_hours"] == 4  # le temps refusé n'est pas compté
    # un temps refusé redevient modifiable
    assert client.put(f"/api/time-entries/{e2['id']}", json={"hours": 2}, headers=a["member"]).json()["status"] == "saisi"
    # collaborateur : ne voit pas les temps des autres
    assert client.get(f"/api/time-entries?user_id={a['manager_id']}", headers=a["member"]).status_code == 403
    assert client.get("/api/time-entries", headers=a["viewer"]).status_code == 200
    assert client.post("/api/time-entries", json={"hours": 1}, headers=a["viewer"]).status_code == 403


def test_feuille_hebdomadaire_charge_absences(client):
    a, p, pro = setup(client)
    start = str(monday())
    r = client.put("/api/time-entries/week", json={"start": start, "rows": [
        {"project_id": p["id"], "phase_code": "PRO", "unit": "hours", "days": [2, 3.5, 0, 0, 1, 0, 0]},
        {"category": "interne", "unit": "hours", "days": [1, 0, 0, 0, 0, 0, 0]}]}, headers=a["member"])
    assert r.status_code == 200 and r.json()["changed"] == 4
    w = client.get(f"/api/time-entries/week?start={start}", headers=a["member"]).json()
    assert w["totals"][0] == 180 and w["totals"][1] == 210 and len(w["rows"]) == 2
    # modification : remplace sans dupliquer ; 0 supprime
    client.put("/api/time-entries/week", json={"start": start, "rows": [{"project_id": p["id"], "phase_code": "PRO", "unit": "hours", "days": [2, 0, 0, 0, 1, 0, 0]}]},
               headers=a["member"])
    w = client.get(f"/api/time-entries/week?start={start}", headers=a["member"]).json()
    assert w["totals"][1] == 0 and sum(w["totals"]) == 240
    # charge : 10 h prévues sur 4 semaines ; capacité 35 h/semaine moins absence validée
    client.put(f"/api/users/{a['member_id']}", json={"weekly_hours": 35}, headers=a["admin"])
    ab = client.post("/api/absences", json={"start_date": str(monday() + timedelta(days=7)), "end_date": str(monday() + timedelta(days=11)), "kind": "conges"},
                     headers=a["member"]).json()
    assert client.post(f"/api/absences/{ab['id']}/valider", headers=a["member"]).status_code == 403  # pas sur sa propre demande
    client.post(f"/api/absences/{ab['id']}/valider", headers=a["manager"])
    wl = client.get(f"/api/workload?date_from={start}&date_to={monday() + timedelta(days=27)}", headers=a["manager"]).json()
    me = next(u for u in wl["users"] if u["user_id"] == a["member_id"])
    assert me["absence_days"] == 5 and me["capacity_hours"] == 105 and me["planned_hours"] == 10 and me["spent_hours"] == 4  # 3 h PRO + 1 h interne (ligne non renvoyée : conservée)
    # un collaborateur ne voit que sa propre charge
    assert [u["user_id"] for u in client.get("/api/workload", headers=a["member"]).json()["users"]] == [a["member_id"]]


def test_tableau_economique_et_alertes(client):
    a, p, pro = setup(client)
    c = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": "Contrat", "lines": [{"phase_code": "PRO", "amount_ht": 1000}]},
                    headers=a["admin"]).json()
    client.post(f"/api/fee-contracts/{c['id']}/sign", json={}, headers=a["admin"])
    client.post("/api/cost-rates", json={"user_id": a["member_id"], "hourly_cost": 50, "valid_from": "2020-01-01"}, headers=a["admin"])
    client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": "PRO", "hours": 12, "work_date": str(date.today())}, headers=a["member"])
    client.post("/api/external-costs", json={"project_id": p["id"], "label": "Maquette", "amount_ht": 500, "phase_code": "PRO"}, headers=a["admin"])
    # accès : équipe de l'opération (le collaborateur affecté à PRO y figure) et personnes habilitées ; pas un lecteur hors équipe
    assert client.get(f"/api/projects/{p['id']}/economie", headers=a["viewer"]).status_code == 403
    e = client.get(f"/api/projects/{p['id']}/economie", headers=a["member"]).json()
    assert e["costs"]["internal"] == 600 and e["costs"]["external"] == 500 and e["hours"]["spent"] == 12
    rules = {x["rule"] for x in e["alerts"]}
    assert {"depassement_temps", "operation_deficitaire"} <= rules
    assert all(x["source"] for x in e["alerts"])
    # aucune donnée de coût horaire individuel exposée
    assert "hourly_cost" not in str(e)
    ov = client.get("/api/economie/overview", headers=a["admin"]).json()
    assert ov["totals"]["cout_interne"] == 600 and any(x["rule"] == "operation_deficitaire" for x in ov["alerts"])
    assert any(n["kind"] == "alertes_economiques" for n in client.get("/api/notifications", headers=a["admin"]).json()["items"])


def test_commercial_jusqua_operation(client):
    a = new_agency(("admin", "manager", "member"))
    prospect = client.post("/api/clients", json={"name": "Mairie de Prospect", "kind": "collectivite", "status": "prospect"}, headers=a["admin"]).json()
    assert prospect["status"] == "prospect"
    assert client.get("/api/opportunities", headers=a["member"]).status_code == 403  # module fermé par défaut aux collaborateurs
    o = client.post("/api/opportunities", json={"client_id": prospect["id"], "title": "Extension de l'école", "source": "appel_offres",
                                               "estimated_works_ht": "1 200 000", "estimated_fees_ht": 110000, "probability": 40}, headers=a["manager"]).json()
    assert o["stage"] == "demande" and o["weighted_fees"] == 44000
    v1 = client.post(f"/api/opportunities/{o['id']}/proposals", json={"mode": "pourcentage", "rate_percent": "9,2", "works_amount_ht": 1200000,
                                                                     "lines": [{"phase_code": "ESQ", "amount_ht": 10000}, {"phase_code": "PRO", "amount_ht": 50000},
                                                                               {"phase_code": "DET", "amount_ht": 50400}]}, headers=a["manager"]).json()
    assert float(v1["total_ht"]) == 110400
    client.post(f"/api/fee-proposals/{v1['id']}/send", json={}, headers=a["manager"])
    assert client.put(f"/api/fee-proposals/{v1['id']}", json={"title": "x"}, headers=a["manager"]).status_code == 409
    v2 = client.post(f"/api/opportunities/{o['id']}/proposals", json={"lines": [{"phase_code": "ESQ", "amount_ht": 9000}, {"phase_code": "PRO", "amount_ht": 48000},
                                                                               {"phase_code": "DET", "amount_ht": 48000}]}, headers=a["manager"]).json()
    client.post(f"/api/fee-proposals/{v2['id']}/send", json={}, headers=a["manager"])
    lst = client.get("/api/opportunities", headers=a["manager"]).json()
    props = {x["version_number"]: x["status"] for x in lst["rows"][0]["proposals"]}
    assert props == {1: "remplacee", 2: "envoyee"} and lst["rows"][0]["stage"] == "offre"
    assert client.post(f"/api/opportunities/{o['id']}/convert", json={"code": "26-200"}, headers=a["manager"]).status_code == 409  # pas encore gagnée
    client.post(f"/api/fee-proposals/{v2['id']}/accept", json={}, headers=a["manager"])
    r = client.post(f"/api/opportunities/{o['id']}/convert", json={"code": "26-200"}, headers=a["manager"])
    assert r.status_code == 200, r.text
    pid = r.json()["project_id"]
    assert client.post(f"/api/opportunities/{o['id']}/convert", json={"code": "26-201"}, headers=a["manager"]).status_code == 409  # une seule fois
    proj = client.get(f"/api/projects/{pid}", headers=a["admin"]).json()
    assert proj["client_id"] == prospect["id"] and float(proj["budget_initial"]) == 1200000
    enabled = [x["code"] for x in client.get(f"/api/projects/{pid}/phases", headers=a["admin"]).json()["phases"] if x["enabled"]]
    assert enabled == ["ESQ", "PRO", "DET"]
    fees = client.get(f"/api/projects/{pid}/fees", headers=a["admin"]).json()
    k = fees["contracts"][0]
    assert k["status"] == "brouillon" and k["initial_ht"] == 105000 and k["opportunity_id"] == o["id"]
    assert next(c for c in client.get("/api/clients", headers=a["admin"]).json() if c["id"] == prospect["id"])["status"] == "client"
    # perdu : motif obligatoire
    o2 = client.post("/api/opportunities", json={"title": "Concours médiathèque", "source": "concours"}, headers=a["manager"]).json()
    assert client.put(f"/api/opportunities/{o2['id']}", json={"stage": "perdue"}, headers=a["manager"]).status_code == 422
    assert client.put(f"/api/opportunities/{o2['id']}", json={"stage": "perdue", "outcome_reason": "Classé 2e"}, headers=a["manager"]).status_code == 200
