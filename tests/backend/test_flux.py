"""Flux de coordination — scénarios obligatoires A à E, de bout en bout, avec plusieurs utilisateurs et plusieurs opérations."""
import io
from datetime import date, datetime, timedelta

from conftest import new_agency
from PIL import Image
from reportlab.pdfgen import canvas


def pdf(lines):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for ln in lines:
        c.drawString(40, y, ln)
        y -= 16
    c.save()
    return buf.getvalue()


def png():
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (120, 120, 120)).save(buf, format="PNG")
    return buf.getvalue()


def up(client, h, pid, name, data):
    r = client.post("/api/documents/upload", files={"files": (name, data)}, data={"project_id": pid}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["documents"][0]


def notes(client, h, kind=None):
    items = client.get("/api/notifications", headers=h).json()["items"]
    return [n for n in items if not kind or n["kind"] == kind]


def setup_team(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    p = client.post("/api/projects", json={"code": "FX", "name": "Flux"}, headers=a["admin"]).json()
    other = client.post("/api/projects", json={"code": "FY", "name": "Autre opération"}, headers=a["admin"]).json()
    return a, p, other


# ------------------------------------------------------------------------------------------------ A : transmission documentaire
def test_scenario_a_transmission_documentaire(client):
    a, p, other = setup_team(client)
    plan = up(client, a["admin"], p["id"], "PLAN-RDC.pdf", pdf(["PLAN DU REZ-DE-CHAUSSEE", "Cartouche indice A", "Echelle 1/100"]))
    client.put(f"/api/documents/{plan['id']}", json={"revision": "A", "version": plan["version"]}, headers=a["admin"])
    t = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "Plan RDC pour vérification", "due_date": str(date.today() + timedelta(days=5)),
                                               "items": [{"document_id": plan["id"], "purpose": "verification"}],
                                               "recipients": [{"user_id": a["member_id"]}]}, headers=a["admin"])
    assert t.status_code == 201, t.text
    t = t.json()
    assert t["number"].startswith("BT-") and t["status"] == "emis" and t["items"][0]["revision"] == "A" and t["items"][0]["version_number"] == 1
    # une transmission ne mélange jamais les opérations
    foreign = up(client, a["admin"], other["id"], "Autre.pdf", pdf(["autre"]))
    bad = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "x", "items": [{"document_id": foreign["id"]}],
                                                 "recipients": [{"user_id": a["member_id"]}]}, headers=a["admin"])
    assert bad.status_code == 422
    # le collaborateur est notifié, une tâche de traitement lui est attribuée ; le document est « à vérifier » (pas validé)
    assert notes(client, a["member"], "transmission")
    tasks = client.get("/api/actions", params={"source_id": t["id"]}, headers=a["member"]).json()
    assert len(tasks) == 1 and tasks[0]["responsible_id"] == a["member_id"]
    assert client.get(f"/api/documents/{plan['id']}", headers=a["admin"]).json()["status"] == "a_verifier"
    rid = t["recipients"][0]["id"]
    # accusé de réception (≠ validation), puis demande de correction
    r = client.post(f"/api/transmittals/{t['id']}/recipients/{rid}/state", json={"state": "recu"}, headers=a["member"]).json()
    assert r["recipients"][0]["ack_at"] and r["recipients"][0]["state"] == "recu"
    assert client.post(f"/api/transmittals/{t['id']}/recipients/{rid}/state", json={"state": "precision"}, headers=a["member"]).status_code == 422
    client.post(f"/api/transmittals/{t['id']}/recipients/{rid}/state", json={"state": "precision", "comment": "Corriger le cartouche"}, headers=a["member"])
    d = client.get(f"/api/documents/{plan['id']}", headers=a["member"]).json()
    assert client.put(f"/api/documents/{plan['id']}", json={"status": "a_corriger", "version": d["version"]}, headers=a["member"]).status_code == 200
    assert notes(client, a["admin"], "transmission_reponse")
    # nouvelle version : indice B, ancienne version conservée, transmission antérieure signalée remplacée, destinataire informé
    r = client.post(f"/api/documents/{plan['id']}/versions", files={"file": ("PLAN-RDC.pdf", pdf(["PLAN DU REZ-DE-CHAUSSEE", "Cartouche indice B corrige", "Echelle 1/100"]))},
                    headers=a["admin"])
    assert r.status_code == 201, r.text
    circ = client.get(f"/api/documents/{plan['id']}/circulation", headers=a["admin"]).json()
    assert [v["validity"] for v in circ["versions"]] == ["remplacee", "en_vigueur"] and circ["versions"][1]["revision"] == "B"
    assert circ["versions"][1]["change_summary"] and circ["document"]["status"] == "corrige"
    assert circ["transmittals"][0]["obsolete"] is True
    assert client.get(f"/api/transmittals/{t['id']}", headers=a["admin"]).json()["items"][0]["validity"] == "remplacee"
    assert notes(client, a["member"], "nouvelle_version")
    assert client.get(f"/api/documents/{plan['id']}/download", params={"version": 1}, headers=a["member"]).status_code == 200
    cmp = client.get(f"/api/documents/{plan['id']}/compare", params={"a": 1, "b": 2}, headers=a["member"]).json()
    assert cmp["comparable"] and cmp["added"] >= 1
    # vérification, validation (réservée), diffusion
    client.post(f"/api/transmittals/{t['id']}/recipients/{rid}/state", json={"state": "termine", "comment": "Version B conforme"}, headers=a["member"])
    d = client.get(f"/api/documents/{plan['id']}", headers=a["member"]).json()
    assert client.put(f"/api/documents/{plan['id']}", json={"status": "valide", "version": d["version"]}, headers=a["member"]).status_code == 403
    assert client.put(f"/api/documents/{plan['id']}", json={"status": "valide", "version": d["version"]}, headers=a["manager"]).status_code == 200
    t2 = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "Diffusion plan RDC indice B", "items": [{"document_id": plan["id"], "purpose": "information"}],
                                                "recipients": [{"user_id": a["viewer_id"]}]}, headers=a["manager"]).json()
    assert client.get(f"/api/documents/{plan['id']}", headers=a["admin"]).json()["status"] == "diffuse"
    assert t2["items"][0]["version_number"] == 2 and t2["items"][0]["revision"] == "B"
    # tout le parcours est historisé
    hist = client.get("/api/history/activity", params={"entity_id": plan["id"], "limit": 100}, headers=a["admin"]).json()["items"]
    summaries = " | ".join(x["summary"] or "" for x in hist)
    assert "À vérifier" in summaries and "Validé" in summaries and "Diffusé" in summaries
    th = client.get(f"/api/transmittals/{t['id']}", headers=a["admin"]).json()["history"]
    assert any(x["action"] == "transmission_emise" for x in th) and any("Précision demandée" in (x["summary"] or "") for x in th)
    assert client.get(f"/api/transmittals/{t['id']}/pdf", headers=a["admin"]).headers["content-type"] == "application/pdf"
    assert client.get(f"/api/transmittals/{t['id']}", headers=a["member"]).json()["status"] == "repondu"


# ------------------------------------------------------------------------------------------------ B : gestion d'une tâche
def test_scenario_b_tache(client):
    a, p, _ = setup_team(client)
    ev = client.post("/api/events", json={"title": "Réunion de chantier n°12", "kind": "reunion_chantier", "project_id": p["id"],
                                          "start": "2026-03-10T09:00:00", "end": "2026-03-10T10:00:00"}, headers=a["member"]).json()["event"]
    pt = client.post(f"/api/meetings/{ev['id']}/points", json={"text": "Reprendre les finitions de peinture du hall B"}, headers=a["member"]).json()
    conv = client.post(f"/api/meeting-points/{pt['id']}/convert", json={"to": "action", "responsible_id": a["manager_id"],
                                                                          "due_date": str(date.today() + timedelta(days=7))}, headers=a["member"])
    assert conv.status_code == 200, conv.text
    tid = conv.json()["action"]["id"]
    t = client.get(f"/api/actions/{tid}", headers=a["member"]).json()
    assert t["creator_id"] == a["member_id"] and t["responsible_id"] == a["manager_id"] and t["validator_id"] == a["member_id"]
    assert t["source_kind"] == "reunion" and "point 01" in t["source_label"]
    assert any(n["level"] == "action" for n in notes(client, a["manager"], "tache_attribuee"))
    r = client.post(f"/api/actions/{tid}/transition", json={"to": "en_cours"}, headers=a["manager"]).json()
    assert r["status"] == "en_cours"
    # un commentaire ne change jamais le statut
    client.post("/api/comments", json={"entity": "actions", "entity_id": tid, "body": "Peintre prévu jeudi"}, headers=a["manager"])
    assert client.get(f"/api/actions/{tid}", headers=a["manager"]).json()["status"] == "en_cours"
    assert client.post(f"/api/actions/{tid}/transition", json={"to": "bloquee"}, headers=a["manager"]).status_code == 422
    r = client.post(f"/api/actions/{tid}/transition", json={"to": "bloquee", "comment": "Teinte non validée par le MOA"}, headers=a["manager"]).json()
    assert r["status"] == "bloquee" and r["blocked_reason"]
    assert any(n["level"] == "urgent" for n in notes(client, a["member"], "tache_bloquee"))
    # nouvelle échéance : motif obligatoire, tracé
    t = client.get(f"/api/actions/{tid}", headers=a["manager"]).json()
    new_due = str(date.today() + timedelta(days=14))
    assert client.put(f"/api/actions/{tid}", json={"due_date": new_due, "version": t["version"]}, headers=a["manager"]).status_code == 422
    assert client.put(f"/api/actions/{tid}", json={"due_date": new_due, "reason": "attente teinte", "version": t["version"]}, headers=a["manager"]).status_code == 200
    assert notes(client, a["member"], "echeance_modifiee")
    client.post(f"/api/actions/{tid}/transition", json={"to": "en_cours"}, headers=a["manager"])
    r = client.post(f"/api/actions/{tid}/transition", json={"to": "terminee", "result": "Finitions reprises"}, headers=a["manager"]).json()
    assert r["status"] == "a_valider"  # déclarée terminée : le validateur (créateur) vérifie
    assert notes(client, a["member"], "tache_a_valider")
    assert client.post(f"/api/actions/{tid}/transition", json={"to": "accepter"}, headers=a["manager"]).status_code == 403
    r = client.post(f"/api/actions/{tid}/transition", json={"to": "accepter"}, headers=a["member"]).json()
    assert r["status"] == "terminee" and r["closed_at"] and r["closed_by"] == a["member_id"]
    pts = client.get(f"/api/meetings/{ev['id']}/points", headers=a["member"]).json()["points"]
    assert pts[0]["status"] == "resolu"  # point du compte rendu résolu par l'achèvement de la tâche
    hist = client.get(f"/api/actions/{tid}", headers=a["member"]).json()["history"]
    assert len(hist) >= 5
    # sous-tâches, dépendances, vues
    parent = client.post("/api/actions", json={"project_id": p["id"], "title": "Finaliser le DCE", "responsible_id": a["member_id"]}, headers=a["admin"]).json()
    s1 = client.post("/api/actions", json={"title": "Vérifier les plans", "parent_id": parent["id"], "responsible_id": a["member_id"]}, headers=a["admin"]).json()
    s2 = client.post("/api/actions", json={"title": "Transmettre aux entreprises", "parent_id": parent["id"], "depends_on": [s1["id"]]}, headers=a["admin"]).json()
    assert s2["status"] == "a_prendre" and s2["blocking"][0]["id"] == s1["id"] and s1["project_id"] == p["id"]
    w = client.post(f"/api/actions/{s2['id']}/transition", json={"to": "en_cours"}, headers=a["admin"]).json()
    assert w["warnings"]
    assert client.get(f"/api/actions/{parent['id']}", headers=a["admin"]).json()["subtasks"] == 2
    assert [x["id"] for x in client.get("/api/actions", params={"view": "sans_responsable"}, headers=a["admin"]).json()] == [s2["id"]]


# ------------------------------------------------------------------------------------------------ C : réserve de chantier
def test_scenario_c_reserve(client):
    a, p, _ = setup_team(client)
    co1 = client.post("/api/companies", json={"name": "Peinture Ouest"}, headers=a["admin"]).json()
    co2 = client.post("/api/companies", json={"name": "Autre Entreprise"}, headers=a["admin"]).json()
    plan = up(client, a["admin"], p["id"], "PLAN-N1.pdf", pdf(["PLAN NIVEAU 1"]))
    o = client.post("/api/observations", json={"project_id": p["id"], "title": "Éclat de peinture hall B", "description": "Éclat sur 20 cm",
                                               "building": "B", "level": "RDC", "room": "Hall", "anchor": {"document_id": plan["id"], "page": 1, "x": 0.4, "y": 0.6}},
                    headers=a["member"])
    assert o.status_code == 201, o.text
    o = o.json()
    assert o["kind"] == "observation" and o["status"] == "enregistree" and o["ref"] == "O-001" and o["anchor_state"]["version_number"] == 1
    ph = client.post(f"/api/observations/{o['id']}/photos", files={"files": ("constat.png", png())}, data={"caption": "Vue du hall"}, headers=a["member"])
    assert ph.status_code == 201 and ph.json()[0]["phase"] == "constat"
    # qualification en réserve : choix explicite et justifié, jamais automatique
    o = client.get(f"/api/observations/{o['id']}", headers=a["member"]).json()
    assert client.put(f"/api/observations/{o['id']}", json={"kind": "reserve", "version": o["version"]}, headers=a["member"]).status_code == 422
    o = client.put(f"/api/observations/{o['id']}", json={"kind": "reserve", "reason": "Défaut d'aspect contractuel", "version": o["version"]},
                   headers=a["member"]).json()
    assert o["kind"] == "reserve" and o["status"] == "qualifiee" and o["ref"] == "R-001"
    o = client.put(f"/api/observations/{o['id']}", json={"company_id": co1["id"], "due_date": str(date.today() + timedelta(days=10)), "version": o["version"],
                                                         "responsible_id": a["manager_id"]}, headers=a["member"]).json()
    assert o["status"] == "attribuee"
    other = client.post("/api/observations", json={"project_id": p["id"], "title": "Autre réserve", "company_id": co2["id"], "kind": "reserve"},
                        headers=a["member"]).json()
    sh = client.post("/api/observations/share", json={"project_id": p["id"], "company_id": co1["id"]}, headers=a["member"]).json()
    assert sh["notified"] == 1
    token = sh["token"]
    portal = client.get(f"/api/share/{token}").json()
    assert [x["ref"] for x in portal["observations"]] == ["R-001"]  # uniquement les réserves de cette entreprise
    assert other["id"] not in str(portal)
    # l'entreprise déclare la correction ; elle ne peut pas lever la réserve
    r = client.post(f"/api/share/{token}/observations/{o['id']}/declare", data={"comment": "Retouche faite"}, files={"files": ("apres.png", png())})
    assert r.status_code == 200 and r.json()["status"] == "correction_declaree"
    assert client.post(f"/api/share/{token}/observations/{other['id']}/declare", data={"comment": "x"}).status_code == 404
    assert notes(client, a["manager"], "reserve_declaree")
    assert client.post(f"/api/observations/{o['id']}/transition", json={"to": "levee"}, headers=a["member"]).status_code == 403
    # vérification : levée refusée → réouverte, sans effacer l'historique
    assert client.post(f"/api/observations/{o['id']}/transition", json={"to": "refuser_levee"}, headers=a["manager"]).status_code == 422
    r = client.post(f"/api/observations/{o['id']}/transition", json={"to": "refuser_levee", "comment": "Teinte différente"}, headers=a["manager"]).json()
    assert r["status"] == "rouverte" and r["verification_result"] == "refusee"
    client.post(f"/api/share/{token}/observations/{o['id']}/declare", data={"comment": "Reprise complète"})
    r = client.post(f"/api/observations/{o['id']}/transition", json={"to": "levee", "comment": "Conforme"}, headers=a["manager"]).json()
    assert r["status"] == "levee" and r["verified_by"] == a["manager_id"] and r["verified_at"] and r["verification_result"] == "acceptee"
    r = client.post(f"/api/observations/{o['id']}/transition", json={"to": "close"}, headers=a["manager"]).json()
    assert r["status"] == "close"
    kinds = [e["kind"] for e in r["events"]]
    for k in ("creation", "photos", "qualification", "attribution", "notification", "declaration", "verification", "cloture"):
        assert k in kinds, (k, kinds)
    assert len([e for e in r["events"] if e["kind"] == "declaration" and e["external"]]) == 2
    # le plan change : la localisation est signalée comme reposant sur une version antérieure
    client.post(f"/api/documents/{plan['id']}/versions", files={"file": ("PLAN-N1.pdf", pdf(["PLAN NIVEAU 1 indice B"]))}, headers=a["admin"])
    assert client.get(f"/api/observations/{o['id']}", headers=a["member"]).json()["anchor_state"]["outdated"] is True
    for scope in ("toutes", "non_levees", "levees"):
        x = client.get("/api/observations/export/pdf", params={"project_id": p["id"], "group": "entreprise", "scope": scope}, headers=a["member"])
        assert x.status_code == 200 and x.headers["content-type"] == "application/pdf"
    assert client.get("/api/observations/export/xlsx", params={"project_id": p["id"], "group": "lot"}, headers=a["member"]).status_code == 200


# ------------------------------------------------------------------------------------------------ D : suivi d'un compte rendu
def test_scenario_d_compte_rendu(client):
    a, p, _ = setup_team(client)
    co1 = client.post("/api/companies", json={"name": "Maçonnerie Durand"}, headers=a["admin"]).json()
    ev1 = client.post("/api/events", json={"title": "CR n°11", "kind": "reunion_chantier", "project_id": p["id"], "start": "2026-03-03T09:00:00",
                                           "end": "2026-03-03T10:00:00", "minutes": "Maçonnerie Durand doit reprendre l'appui de la baie B12 avant le 15/03/2026.\nPoint météo favorable."},
                      headers=a["member"]).json()["event"]
    prop = client.post(f"/api/meetings/{ev1['id']}/extract", json={}, headers=a["member"]).json()["proposals"]
    assert len(prop) == 1 and prop[0]["due_date"] == "2026-03-15" and prop[0]["company_id"] == co1["id"]
    pts = [client.post(f"/api/meetings/{ev1['id']}/points", json={"text": t, "kind": k}, headers=a["member"]).json()
           for t, k in (("Reprendre l'appui de la baie B12", "action"), ("Fissure en pied de mur, façade nord", "observation"),
                        ("Choix des teintes à arrêter", "suivi"), ("Démarrage du lot 05 validé", "decision"))]
    client.post(f"/api/meeting-points/{pts[0]['id']}/convert", json={"to": "action", "responsible_id": a["member_id"], "company_id": co1["id"]}, headers=a["member"])
    client.post(f"/api/meeting-points/{pts[1]['id']}/convert", json={"to": "observation"}, headers=a["member"])
    assert client.post(f"/api/meeting-points/{pts[1]['id']}/convert", json={"to": "reserve"}, headers=a["member"]).status_code == 409
    ev2 = client.post("/api/events", json={"title": "CR n°12", "kind": "reunion_chantier", "project_id": p["id"], "start": "2026-03-10T09:00:00",
                                           "end": "2026-03-10T10:00:00"}, headers=a["member"]).json()["event"]
    r = client.post(f"/api/meetings/{ev2['id']}/carry-over", headers=a["member"]).json()
    assert r["carried"] == 3  # action, observation, point à suivre ; la décision n'est pas reportée
    assert client.post(f"/api/meetings/{ev2['id']}/carry-over", headers=a["member"]).json()["carried"] == 0  # jamais de doublon
    p2 = client.get(f"/api/meetings/{ev2['id']}/points", headers=a["member"]).json()["points"]
    assert all(x["carried"] and x["origin_id"] for x in p2)
    old = client.get(f"/api/meetings/{ev1['id']}/points", headers=a["member"]).json()["points"]
    assert {x["status"] for x in old} == {"reporte", "resolu"}  # historique conservé
    # l'action du point est terminée : le point est résolu et n'est plus reporté
    act = next(x for x in p2 if x.get("action"))["action"]
    client.post(f"/api/actions/{act['id']}/transition", json={"to": "terminee"}, headers=a["member"])
    ev3 = client.post("/api/events", json={"title": "CR n°13", "kind": "reunion_chantier", "project_id": p["id"], "start": "2026-03-17T09:00:00",
                                           "end": "2026-03-17T10:00:00"}, headers=a["member"]).json()["event"]
    r = client.post(f"/api/meetings/{ev3['id']}/carry-over", headers=a["member"]).json()
    assert r["carried"] == 2
    texts = [x["text"] for x in client.get(f"/api/meetings/{ev3['id']}/points", headers=a["member"]).json()["points"]]
    assert "Reprendre l'appui de la baie B12" not in texts


# ------------------------------------------------------------------------------------------------ E : sécurité et accès externe
def test_scenario_e_acces_externe(client):
    a, p, _ = setup_team(client)
    co1 = client.post("/api/companies", json={"name": "Menuiseries Atlantique"}, headers=a["admin"]).json()
    doc = up(client, a["member"], p["id"], "CCTP-Lot05.pdf", pdf(["CCTP LOT 05 MENUISERIES"]))
    secret = up(client, a["member"], p["id"], "Note-interne.pdf", pdf(["NOTE INTERNE CONFIDENTIELLE"]))
    t = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "CCTP lot 05 pour exécution", "due_date": str(date.today() + timedelta(days=3)),
                                               "items": [{"document_id": doc["id"], "purpose": "execution"}],
                                               "recipients": [{"name": "J. Martin", "email": "j.martin@example.fr", "company_id": co1["id"], "organisation": "Menuiseries Atlantique"}]},
                    headers=a["member"]).json()
    assert t["kind"] == "externe" and len(t["links"]) == 1
    token = t["links"][0]["token"]
    assert "token_hash" not in str(t)
    client.post("/api/comments", json={"entity": "transmittals", "entity_id": t["id"], "body": "Attention au délai MOA (interne)"}, headers=a["member"])
    client.post("/api/comments", json={"entity": "transmittals", "entity_id": t["id"], "body": "Merci de confirmer les cotes", "visibility": "externe"},
                headers=a["member"])
    view = client.get(f"/api/share/{token}").json()
    assert view["transmittal"]["subject"] == "CCTP lot 05 pour exécution" and len(view["transmittal"]["items"]) == 1
    assert [c["body"] for c in view["comments"]] == ["Merci de confirmer les cotes"]  # jamais les commentaires internes
    assert "Note-interne" not in str(view) and "délai MOA" not in str(view)
    item = view["transmittal"]["items"][0]["id"]
    assert client.get(f"/api/share/{token}/documents/{item}").status_code == 200
    assert client.get(f"/api/share/{token}/documents/{secret['id']}").status_code == 404
    # le lien ne donne accès à rien d'autre dans l'application
    assert client.get("/api/projects", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.get(f"/api/projects?token={token}").status_code == 401
    # accusé de réception puis réponse avec document : l'agence est notifiée, le document reçu est « à vérifier »
    assert client.post(f"/api/share/{token}/ack").json()["ack_at"]
    r = client.post(f"/api/share/{token}/respond", data={"state": "corrige", "message": "Plans d'atelier joints"},
                    files={"files": ("Atelier-Lot05.pdf", pdf(["PLANS D'ATELIER LOT 05"]))})
    assert r.status_code == 200 and r.json()["received"]
    assert any("réponse de J. Martin" in n["title"] for n in notes(client, a["member"], "transmission_reponse"))
    recv = [d for d in client.get("/api/documents", params={"project_id": p["id"]}, headers=a["member"]).json() if d["name"].startswith("Atelier")]
    assert recv and recv[0]["status"] == "a_verifier" and recv[0]["linked"]["transmittal_id"] == t["id"]
    # révocation, renouvellement, expiration
    rid = t["recipients"][0]["id"]
    client.post(f"/api/transmittals/{t['id']}/recipients/{rid}/link", json={"action": "revoke"}, headers=a["member"])
    assert client.get(f"/api/share/{token}").status_code == 410
    new = client.post(f"/api/transmittals/{t['id']}/recipients/{rid}/link", json={"action": "renew", "days": 1}, headers=a["member"]).json()["links"][0]["token"]
    assert client.get(f"/api/share/{new}").status_code == 200 and client.get(f"/api/share/{token}").status_code == 410
    from app.db import SessionLocal
    from app.models import ShareLink
    from app.services.coordination import hash_token

    db = SessionLocal()
    link = db.query(ShareLink).filter(ShareLink.token_hash == hash_token(new)).first()
    link.expires_at = link.expires_at - timedelta(days=3)
    db.commit()
    db.close()
    assert client.get(f"/api/share/{new}").status_code == 410
    assert client.get("/api/share/jeton-inexistant").status_code == 404
    # traçabilité complète de la transmission
    hist = client.get(f"/api/transmittals/{t['id']}", headers=a["member"]).json()["history"]
    actions = {x["action"] for x in hist}
    for k in ("transmission_emise", "partage_cree", "consultation_externe", "accuse_reception", "reponse_externe", "partage_revoque"):
        assert k in actions, (k, actions)
    assert client.get(f"/api/transmittals/{t['id']}", headers=a["member"]).json()["recipients"][0]["share"]["state"] == "expire"
    # un collaborateur sans accès au projet ne voit pas le bordereau
    p2 = client.post("/api/projects", json={"code": "CONF", "name": "Confidentiel", "confidential": True}, headers=a["admin"]).json()
    d2 = up(client, a["admin"], p2["id"], "Conf.pdf", pdf(["CONF"]))
    t2 = client.post("/api/transmittals", json={"project_id": p2["id"], "subject": "Interne", "items": [{"document_id": d2["id"]}],
                                                "recipients": [{"user_id": a["manager_id"]}]}, headers=a["admin"]).json()
    assert client.get(f"/api/transmittals/{t2['id']}", headers=a["member"]).status_code in (403, 404)


def test_dashboard_reminders_and_settings(client):
    a, p, _ = setup_team(client)
    late = client.post("/api/actions", json={"project_id": p["id"], "title": "Relancer le BET", "responsible_id": a["member_id"],
                                             "due_date": str(date.today() - timedelta(days=2))}, headers=a["admin"]).json()
    client.post("/api/actions", json={"project_id": p["id"], "title": "Sans responsable"}, headers=a["admin"])
    ov = client.get("/api/coordination/overview", headers=a["member"]).json()
    assert late["id"] in [x["id"] for x in ov["taches_en_retard"]] and late["id"] in [x["id"] for x in ov["mes_taches"]]
    assert any(r["retard"] for r in ov["par_operation"]) and any(r["user"] for r in ov["par_collaborateur"])
    rappels = notes(client, a["member"], "rappel")
    assert len(rappels) == 1 and rappels[0]["level"] == "urgent" and "en retard" in rappels[0]["title"]
    notes(client, a["member"])
    assert len(notes(client, a["member"], "rappel")) == 1  # une seule notification groupée par jour
    lab = client.put("/api/coordination/settings", json={"task_statuses": {"a_faire": "À lancer"}, "obs_kinds_disabled": ["desordre"]},
                     headers=a["admin"]).json()
    assert lab["task_statuses"]["a_faire"] == "À lancer" and "desordre" not in lab["obs_kinds_enabled"]
    assert client.put("/api/coordination/settings", json={}, headers=a["member"]).status_code == 403
    assert "Bilan de la semaine" in client.get("/api/coordination/weekly", params={"project_id": p["id"]}, headers=a["member"]).json()["text"]


def test_notification_preferences(client):
    """« Actions seulement » coupe les informations, jamais les urgences ; un type désactivé n'est plus reçu."""
    a, p, _ = setup_team(client)
    r = client.put("/api/notifications/preferences", json={"only_actions": True, "groups": {"commentaires": False}}, headers=a["member"]).json()
    assert r["only_actions"] is True and not next(g for g in r["groups"] if g["id"] == "commentaires")["enabled"]
    before = len(notes(client, a["member"]))
    # attribution d'une tâche : « action requise » → reçue
    client.post("/api/actions", json={"project_id": p["id"], "title": "Relire le CCTP", "responsible_id": a["member_id"]}, headers=a["admin"])
    assert any(n["kind"] == "tache_attribuee" for n in notes(client, a["member"]))
    # commentaire mentionnant le collaborateur : type désactivé → non reçu
    client.post("/api/comments", json={"entity": "projects", "entity_id": p["id"], "body": "Point d'information"}, headers=a["admin"])
    assert not any(n["kind"] in ("commentaire", "mention") for n in notes(client, a["member"]))
    assert len(notes(client, a["member"])) >= before + 1
    back = client.put("/api/notifications/preferences", json={"only_actions": False, "groups": {"commentaires": True}}, headers=a["member"]).json()
    assert back["only_actions"] is False and all(g["enabled"] for g in back["groups"])
