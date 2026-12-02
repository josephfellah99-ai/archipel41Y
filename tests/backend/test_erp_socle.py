"""ERP – lot 1 (socle) : phases de mission en table, catalogue de l'agence, intervenants, profils, nouveaux droits."""
from conftest import new_agency


def test_phases_catalogue_et_nouvelle_operation(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    meta = client.get("/api/mission/meta", headers=a["member"]).json()
    codes = [c["code"] for c in meta["catalog"]]
    # ordre de l'arborescence ARCHIPEL 41
    assert codes[:8] == ["DIAG", "ESQ", "APS", "APD", "PC", "PRO", "DCE", "ACT"] and codes.index("VISA") < codes.index("DET") < codes.index("AOR")
    p = client.post("/api/projects", json={"code": "E1", "name": "Opération ERP"}, headers=a["admin"]).json()
    ph = client.get(f"/api/projects/{p['id']}/phases", headers=a["member"]).json()["phases"]
    assert [x["code"] for x in ph] == codes
    assert next(x for x in ph if x["code"] == "PRO")["folder"] == "2-Conception/03_Livrables/05_PCG"   # PRO = PCG à l'agence
    assert not next(x for x in ph if x["code"] == "EXE")["enabled"]  # optionnelle
    # la liste historique est tenue à jour (versions antérieures)
    legacy = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()["phases"]
    assert [x["code"] for x in legacy] == codes
    # catalogue modifiable par l'administrateur seulement, sans toucher aux opérations existantes
    assert client.put("/api/mission/catalog", json={"items": [{"code": "ESQ", "label": "Esquisse"}]}, headers=a["manager"]).status_code == 403
    r = client.put("/api/mission/catalog", json={"items": [{"code": "esq", "label": "Esquisse"}, {"code": "MIS", "label": "Mission spécifique"},
                                                         {"code": "ESQ", "label": "doublon"}]}, headers=a["admin"])
    assert [c["code"] for c in r.json()["catalog"]] == ["ESQ", "MIS"]
    assert len(client.get(f"/api/projects/{p['id']}/phases", headers=a["member"]).json()["phases"]) == len(codes)
    p2 = client.post("/api/projects", json={"code": "E2", "name": "Après catalogue"}, headers=a["admin"]).json()
    assert [x["code"] for x in client.get(f"/api/projects/{p2['id']}/phases", headers=a["admin"]).json()["phases"]] == ["ESQ", "MIS"]


def test_phase_detail_affectation_validation(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    p = client.post("/api/projects", json={"code": "E3", "name": "Phase détaillée", "team": [{"user_id": a["manager_id"], "role": "Chef de projet"}]},
                    headers=a["admin"]).json()
    pro = next(x for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"] if x["code"] == "PRO")
    doc = client.post("/api/documents/upload", files={"files": ("PRO-plans.pdf", b"%PDF-1.4 vide")}, data={"project_id": p["id"]},
                      headers=a["admin"]).json()["documents"][0]
    r = client.put(f"/api/mission-phases/{pro['id']}", json={
        "responsible_id": a["manager_id"], "members": [{"user_id": a["member_id"], "planned_hours": "120,5"}],
        "start_date": "2026-03-01", "end_date": "2026-05-31", "budget_ht": "18 500", "planned_hours": 160, "status": "en_cours",
        "services": "Plans, CCTP, DPGF", "deliverables": [{"label": "Plans PRO", "document_ids": [doc["id"]]}], "version": pro["version"]},
        headers=a["manager"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["members"][0]["planned_hours"] == 120.5 and float(out["budget_ht"]) == 18500 and out["deliverables"][0]["documents"][0]["name"] == "PRO-plans.pdf"
    # un collaborateur affecté à une phase rejoint l'équipe du projet (source unique des affectations et des droits) et est prévenu
    team = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()["team"]
    assert a["member_id"] in [m["user_id"] for m in team]
    notes = client.get("/api/notifications", headers=a["member"]).json()["items"]
    assert any(n["kind"] == "phase_affectation" and n["level"] == "action" for n in notes)
    # dates incohérentes, document d'une autre opération : refusés
    assert client.put(f"/api/mission-phases/{pro['id']}", json={"start_date": "2026-06-01", "end_date": "2026-05-01"}, headers=a["manager"]).status_code == 422
    other = client.post("/api/projects", json={"code": "E4", "name": "Autre"}, headers=a["admin"]).json()
    odoc = client.post("/api/documents/upload", files={"files": ("x.pdf", b"%PDF-1.4")}, data={"project_id": other["id"]}, headers=a["admin"]).json()["documents"][0]
    assert client.put(f"/api/mission-phases/{pro['id']}", json={"deliverables": [{"label": "x", "document_ids": [odoc["id"]]}]},
                      headers=a["manager"]).status_code == 422
    # validation : réservée aux personnes habilitées ; livrable non remis → confirmation demandée ; tracée
    assert client.post(f"/api/mission-phases/{pro['id']}/validate", json={}, headers=a["member"]).status_code == 403
    r = client.post(f"/api/mission-phases/{pro['id']}/validate", json={}, headers=a["manager"])
    assert r.status_code == 409 and "Plans PRO" in r.json()["detail"]["message"]
    r = client.post(f"/api/mission-phases/{pro['id']}/validate", json={"force": True, "comment": "Validé en revue de projet"}, headers=a["manager"])
    assert r.status_code == 200 and r.json()["status"] == "validee" and r.json()["validated_by_name"] == "Manager Test"
    legacy = next(x for x in client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()["phases"] if x["code"] == "PRO")
    assert legacy["status"] == "terminee" and legacy["progress"] == 100
    # phase validée : le collaborateur ne peut plus en changer le budget ; réouverture motivée
    assert client.put(f"/api/mission-phases/{pro['id']}", json={"budget_ht": 1}, headers=a["member"]).status_code == 409
    assert client.post(f"/api/mission-phases/{pro['id']}/validate", json={"reopen": True}, headers=a["manager"]).status_code == 422
    assert client.post(f"/api/mission-phases/{pro['id']}/validate", json={"reopen": True, "comment": "Reprise après remarques MOA"},
                       headers=a["manager"]).json()["status"] == "en_cours"
    hist = client.get(f"/api/history/activity?limit=50", headers=a["admin"]).json()
    assert any("phase PRO validée" in (h.get("summary") or "") for h in hist["items"])


def test_ajout_ordre_et_reprise_liste_historique(client):
    a = new_agency(("admin",))
    # opération créée par une version antérieure : liste historique seulement
    p = client.post("/api/projects", json={"code": "E5", "name": "Ancienne", "phases": [
        {"code": "ESQ", "label": "Esquisse", "enabled": True, "status": "terminee", "progress": 100, "start": "2026-01-01"},
        {"code": "EXE/VISA", "label": "Études d'exécution / Visa", "enabled": True}]}, headers=a["admin"]).json()
    ph = client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"]
    assert [(x["code"], x["label"], x["status"]) for x in ph] == [("ESQ", "Esquisse", "terminee"), ("VISA", "Études d'exécution / Visa", "a_venir")]
    ph2 = client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"]
    assert [x["id"] for x in ph2] == [x["id"] for x in ph]  # aucun doublon à la relecture
    # une version antérieure modifie la liste : report sur les phases
    proj = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()
    legacy = proj["phases"]
    legacy[1]["status"] = "en_cours"
    legacy[1]["end"] = "2026-09-30"
    client.put(f"/api/projects/{p['id']}", json={"phases": legacy, "version": proj["version"]}, headers=a["admin"])
    visa = next(x for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"] if x["code"] == "VISA")
    assert visa["status"] == "en_cours" and visa["end_date"] == "2026-09-30"
    # ajout d'une phase du catalogue et d'une phase propre ; doublon refusé ; ordre modifiable
    assert client.post(f"/api/projects/{p['id']}/phases", json={"code": "DIAG"}, headers=a["admin"]).status_code == 201
    assert client.post(f"/api/projects/{p['id']}/phases", json={"code": "FAI"}, headers=a["admin"]).status_code == 422
    assert client.post(f"/api/projects/{p['id']}/phases", json={"code": "FAI", "label": "Étude de faisabilité"}, headers=a["admin"]).status_code == 201
    assert client.post(f"/api/projects/{p['id']}/phases", json={"code": "ESQ"}, headers=a["admin"]).status_code == 409
    ph = client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"]
    order = [ph[2]["id"], ph[3]["id"], ph[0]["id"], ph[1]["id"]]
    assert client.post(f"/api/projects/{p['id']}/phases/reorder", json={"ids": order[:2]}, headers=a["admin"]).status_code == 422
    assert client.post(f"/api/projects/{p['id']}/phases/reorder", json={"ids": order}, headers=a["admin"]).status_code == 200
    assert [x["code"] for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"]] == ["DIAG", "FAI", "ESQ", "VISA"]


def test_intervenants(client):
    a = new_agency(("admin", "member", "viewer"))
    moa = client.post("/api/clients", json={"name": "Commune de Test", "kind": "collectivite"}, headers=a["admin"]).json()
    bet = client.post("/api/companies", json={"name": "BET Structure Ouest", "category": "bet"}, headers=a["admin"]).json()
    archi = client.post("/api/companies", json={"name": "Atelier Associé", "category": "architecte"}, headers=a["admin"]).json()
    assert bet["category"] == "bet"
    p = client.post("/api/projects", json={"code": "E6", "name": "Groupe scolaire", "client_id": moa["id"]}, headers=a["admin"]).json()
    lst = client.get(f"/api/projects/{p['id']}/parties", headers=a["member"]).json()
    assert lst["parties"][0]["virtual"] and lst["parties"][0]["role"] == "moa" and lst["parties"][0]["name"] == "Commune de Test"
    m = client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "company", "org_id": archi["id"], "role": "mandataire",
                                                           "is_mandataire": True, "share_percent": "55"}, headers=a["member"])
    assert m.status_code == 201 and m.json()["name"] == "Atelier Associé" and m.json()["share_percent"] == 55
    b = client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "company", "org_id": bet["id"], "role": "bet_structure",
                                                           "is_mandataire": True, "share_percent": 50}, headers=a["member"]).json()
    rows = {x["name"]: x for x in client.get(f"/api/projects/{p['id']}/parties", headers=a["member"]).json()["parties"] if x.get("id")}
    assert rows["BET Structure Ouest"]["is_mandataire"] and not rows["Atelier Associé"]["is_mandataire"]  # un seul mandataire
    assert client.get(f"/api/projects/{p['id']}/parties", headers=a["member"]).json()["warnings"]  # 105 % signalés
    assert client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "libre", "role": "sps"}, headers=a["member"]).status_code == 422
    assert client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "libre", "name": "M. SPS", "role": "sps"}, headers=a["member"]).status_code == 201
    assert client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "company", "org_id": bet["id"], "role": "inconnu"}, headers=a["member"]).status_code == 422
    # isolation entre agences : une entreprise d'une autre agence est refusée
    b2 = new_agency(("admin",))
    foreign = client.post("/api/companies", json={"name": "Étrangère"}, headers=b2["admin"]).json()
    assert client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "company", "org_id": foreign["id"], "role": "bet_vrd"},
                       headers=a["member"]).status_code == 422
    assert client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "libre", "name": "x", "role": "sps"}, headers=a["viewer"]).status_code == 403
    assert client.delete(f"/api/project-parties/{b['id']}", headers=a["member"]).status_code == 200


def test_profils_et_droits(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    r = client.put(f"/api/users/{a['member_id']}", json={"position": "chef_projet", "skills": ["BIM", "Réhabilitation"], "weekly_hours": 35},
                   headers=a["admin"])
    assert r.status_code == 200 and r.json()["position"] == "chef_projet" and r.json()["skills"] == ["BIM", "Réhabilitation"]
    # la responsabilité ne donne aucun droit ; un collaborateur ne modifie pas sa propre fonction ni sa capacité
    me = client.get("/api/auth/me", headers=a["member"]).json()
    assert me["permissions"]["validate"] is False
    client.put(f"/api/users/{a['member_id']}", json={"position": "direction", "weekly_hours": 10, "skills": ["BIM"]}, headers=a["member"])
    u = next(x for x in client.get("/api/users", headers=a["admin"]).json() if x["id"] == a["member_id"])
    assert u["position"] == "chef_projet" and u["weekly_hours"] == 35 and u["skills"] == ["BIM"]
    # nouveaux modules : niveaux par défaut
    mods = me["permissions"]["modules"]
    assert mods["temps"] == "write" and mods["honoraires"] == "none" and mods["couts"] == "none" and mods["commercial"] == "none"
    mman = client.get("/api/auth/me", headers=a["manager"]).json()["permissions"]["modules"]
    assert mman["honoraires"] == "full" and mman["couts"] == "none"
    assert client.get("/api/auth/me", headers=a["admin"]).json()["permissions"]["modules"]["couts"] == "full"
