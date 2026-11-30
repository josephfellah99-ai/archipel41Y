"""Audit 1.6 — sécurité : balayages SYSTÉMATIQUES de toutes les routes de l'API (et non d'un échantillon).

SEC-01  sans authentification : aucune route (hors liste publique) ne répond 2xx ;
SEC-02  isolement entre agences : un administrateur de l'agence B essaie TOUTES les routes avec TOUS les identifiants de
        l'agence A (lecture et écriture) → aucune donnée de A n'apparaît, aucune donnée de A n'est modifiée ;
SEC-03  lecteur (viewer) de l'agence A : toutes les routes d'écriture avec tous les identifiants de A → rien n'est modifié ;
SEC-04  invité (code d'accès) : aucune route ERP (honoraires, temps, coûts, commercial, économie) n'est accessible ;
SEC-05  injection de balisage dans les PDF produits (noms contenant <, >, &) : aucune erreur, aucun balisage interprété ;
SEC-06  affectation de champs protégés (mass assignment) ignorée ou refusée.
"""
import re
import uuid

from conftest import new_agency

MARK = "MARQUEUR-A-7c1e"
PUBLIC = {"/api/health", "/api/setup/status", "/api/setup", "/api/auth/login", "/api/guest/login", "/api/client-errors",
          "/api/version", "/api/meta/public"}
SKIP_MUTATING = re.compile(r"^/api/(auth/|setup|restore|demo|sync/|backups|guest/logout|client-errors)")


def _routes(client):
    out = []
    for r in client.app.routes:
        path = getattr(r, "path", "")
        if not path.startswith("/api/"):
            continue
        for m in sorted(getattr(r, "methods", []) or []):
            if m in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                out.append((m, path))
    return out


def _fill(path: str, value: str) -> str:
    return re.sub(r"\{[^}]+\}", value, path)


def _dataset(client):
    """Agence A complète : chaque objet porte le marqueur dans son nom."""
    a = new_agency(("admin", "manager", "member", "viewer"))
    h = a["admin"]
    ids = {}
    cl = client.post("/api/clients", json={"name": f"Client {MARK}", "kind": "entreprise"}, headers=h).json()
    co = client.post("/api/companies", json={"name": f"Entreprise {MARK}", "category": "bet"}, headers=h).json()
    p = client.post("/api/projects", json={"code": "SEC", "name": f"Projet {MARK}", "client_id": cl["id"],
                                           "team": [{"user_id": a["member_id"], "role": "x"}]}, headers=h).json()
    ids.update(client=cl["id"], company=co["id"], project=p["id"])
    ph = client.get(f"/api/projects/{p['id']}/phases", headers=h).json()["phases"][0]
    ids["phase"] = ph["id"]
    ids["party"] = client.post(f"/api/projects/{p['id']}/parties", json={"org_kind": "company", "org_id": co["id"], "role": "bet_structure"}, headers=h).json()["id"]
    ids["lot"] = client.post("/api/lots", json={"project_id": p["id"], "code": "01", "name": f"Lot {MARK}"}, headers=h).json()["id"]
    doc = client.post("/api/documents/upload", files={"files": (f"Doc {MARK}.txt", f"contenu {MARK}".encode())}, data={"project_id": p["id"]}, headers=h).json()["documents"][0]
    ids["document"] = doc["id"]
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": f"Contrat {MARK}", "lines": [{"phase_code": ph["code"], "amount_ht": 1000}]}, headers=h).json()
    ids["contract"] = k["id"]
    client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h)
    ids["amendment"] = client.post(f"/api/fee-contracts/{k['id']}/amendments", json={"title": f"Av {MARK}", "lines": [{"phase_code": ph["code"], "amount_ht": 10}]}, headers=h).json()["id"]
    ids["invoice"] = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"label": f"L {MARK}", "amount_ht": 100}]}, headers=h).json()["id"]
    ids["time"] = client.post("/api/time-entries", json={"project_id": p["id"], "phase_code": ph["code"], "hours": 2, "comment": MARK}, headers=a["member"]).json()["id"]
    ids["rate"] = client.post("/api/cost-rates", json={"user_id": a["member_id"], "hourly_cost": 77.77, "notes": MARK}, headers=h).json()["id"]
    ids["cost"] = client.post("/api/external-costs", json={"project_id": p["id"], "label": f"Coût {MARK}", "amount_ht": 5}, headers=h).json()["id"]
    ids["opp"] = client.post("/api/opportunities", json={"title": f"Affaire {MARK}", "client_id": cl["id"]}, headers=h).json()["id"]
    ids["proposal"] = client.post(f"/api/opportunities/{ids['opp']}/proposals", json={"lines": [{"label": MARK, "amount_ht": 1}]}, headers=h).json()["id"]
    ids["action"] = client.post("/api/actions", json={"project_id": p["id"], "title": f"Tâche {MARK}", "responsible_id": a["member_id"]}, headers=h).json()["id"]
    ids["obs"] = client.post("/api/observations", json={"project_id": p["id"], "title": f"Constat {MARK}"}, headers=h).json()["id"]
    t = client.post("/api/transmittals", json={"project_id": p["id"], "subject": f"Envoi {MARK}", "items": [{"document_id": doc["id"]}],
                                               "recipients": [{"user_id": a["member_id"]}]}, headers=h).json()
    ids["transmittal"] = t["id"]
    ids["event"] = client.post("/api/events", json={"title": f"Réunion {MARK}", "start": "2026-12-01T09:00:00Z", "end": "2026-12-01T10:00:00Z",
                                                    "project_id": p["id"]}, headers=h).json()["event"]["id"]
    ids["comment"] = client.post("/api/comments", json={"entity": "projects", "entity_id": p["id"], "body": f"Commentaire {MARK}"}, headers=h).json()["id"]
    ids["absence"] = client.post("/api/absences", json={"start_date": "2026-12-10", "end_date": "2026-12-11"}, headers=a["member"]).json()["id"]
    ids["user"] = a["member_id"]
    return a, ids


def _snapshot(agency_id):
    from app.db import SessionLocal
    from app.models import SYNC_MODELS

    db = SessionLocal()
    try:
        snap = {}
        for name, m in SYNC_MODELS.items():
            for o in db.query(m).filter(m.agency_id == agency_id):
                snap[(name, o.id)] = (o.version, o.deleted)
        return snap
    finally:
        db.close()


def test_sec01_aucune_route_sans_authentification(client):
    leaks = []
    for m, path in _routes(client):
        if path in PUBLIC or path.startswith("/api/share/") or path.startswith("/api/calendar/ics/") or path.startswith("/api/calendar/oauth/"):
            continue
        r = client.request(m, _fill(path, str(uuid.uuid4())), json={})
        if 200 <= r.status_code < 300:
            leaks.append(f"{m} {path} → {r.status_code}")
    assert not leaks, leaks


def test_sec02_isolement_entre_agences(client):
    a, ids = _dataset(client)
    before = _snapshot(a["agency_id"])
    b = new_agency(("admin",))
    hb = b["admin"]
    leaks, errors = [], []
    for m, path in _routes(client):
        if m != "GET" and SKIP_MUTATING.search(path):
            continue
        candidates = list(ids.values()) if "{" in path else [None]
        for v in candidates:
            url = _fill(path, v) if v else path
            r = client.request(m, url, json={}, headers=hb)
            if r.status_code >= 500:
                errors.append(f"{m} {url} → {r.status_code}")
            if MARK in r.text:
                leaks.append(f"{m} {path} → {r.status_code}")
    after = _snapshot(a["agency_id"])
    changed = [k for k in before if after.get(k) != before[k]]
    assert not leaks, sorted(set(leaks))
    assert not changed, changed
    assert not errors, sorted(set(errors))[:20]


def test_sec03_lecteur_ne_modifie_rien(client):
    a, ids = _dataset(client)
    before = _snapshot(a["agency_id"])
    errors = []
    for m, path in _routes(client):
        if m == "GET" or SKIP_MUTATING.search(path) or path.startswith("/api/notifications") or path.endswith("/read"):
            continue
        for v in (list(ids.values()) if "{" in path else [None]):
            r = client.request(m, _fill(path, v) if v else path, json={"project_id": ids["project"], "title": "x", "name": "x"}, headers=a["viewer"])
            if r.status_code >= 500:
                errors.append(f"{m} {path} → {r.status_code}")
    after = _snapshot(a["agency_id"])
    changed = [k for k in after if before.get(k) != after[k]]
    # seules des données propres au lecteur peuvent apparaître (préférences, lectures de notifications) : aucune donnée métier
    business = [k for k in changed if k[0] not in ("notifications", "users")]
    assert not business, business
    assert not errors, sorted(set(errors))[:20]


def test_sec04_invite_sans_acces_erp(client):
    a, ids = _dataset(client)
    r = client.post("/api/invitations", json={"kind": "projet", "label": "Invité", "guest_name": "M. Invité", "project_ids": [ids["project"]],
                                               "modules": ["projets", "documents"], "valid_days": 2, "max_uses": 1}, headers=a["admin"])
    assert r.status_code in (200, 201), r.text
    code = r.json()["code"]
    g = client.post("/api/guest/login", json={"code": code})
    assert g.status_code == 200, g.text
    hg = {"Authorization": f"Bearer {g.json()['token']}"}
    for url in (f"/api/projects/{ids['project']}/fees", f"/api/projects/{ids['project']}/economie", "/api/cost-rates", "/api/time-entries",
                "/api/opportunities", "/api/fees/overview", "/api/economie/overview", f"/api/projects/{ids['project']}/production", "/api/workload"):
        rr = client.get(url, headers=hg)
        assert rr.status_code in (401, 403, 404), (url, rr.status_code)
        assert MARK not in rr.text


def test_sec05_balisage_dans_les_pdf(client):
    a = new_agency(("admin",))
    h = a["admin"]
    cl = client.post("/api/clients", json={"name": "Client <b>gras</b> & Cie <script>x</script>"}, headers=h).json()
    p = client.post("/api/projects", json={"code": "X<1>", "name": "Projet <font size=40>énorme</font> & <para>", "client_id": cl["id"]}, headers=h).json()
    code = client.get(f"/api/projects/{p['id']}/phases", headers=h).json()["phases"][1]["code"]
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "title": "Contrat <i>x</i> & y", "lines": [{"phase_code": code, "amount_ht": 100}]}, headers=h).json()
    client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h)
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"label": "Étude <b>& </b> <unknown>", "amount_ht": 100}]}, headers=h).json()
    assert client.get(f"/api/fee-invoices/{inv['id']}/pdf", headers=h).content[:4] == b"%PDF"
    e = client.post(f"/api/fee-invoices/{inv['id']}/issue", json={"force": True}, headers=h)
    assert e.status_code == 200, e.text
    doc = client.post("/api/documents/upload", files={"files": ("a.txt", b"x")}, data={"project_id": p["id"]}, headers=h).json()["documents"][0]
    t = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "<b>Objet</b> & <br/>", "items": [{"document_id": doc["id"]}],
                                               "recipients": [{"name": "Dest <script>"}]}, headers=h).json()
    assert client.get(f"/api/transmittals/{t['id']}/pdf", headers=h).content[:4] == b"%PDF"
    o = client.post("/api/observations", json={"project_id": p["id"], "title": "Fissure <b>x</b> & y"}, headers=h).json()
    assert o["title"] == "Fissure <b>x</b> & y"  # conservé tel quel (affiché échappé par l'interface)
    assert client.get(f"/api/observations/export/pdf?project_id={p['id']}&group=lot&scope=toutes", headers=h).content[:4] == b"%PDF"


def test_sec06_champs_proteges(client):
    a = new_agency(("admin", "member"))
    p = client.post("/api/projects", json={"code": "M1", "name": "Mass"}, headers=a["admin"]).json()
    other = new_agency(("admin",))
    # l'agence d'un objet ne se change pas
    client.put(f"/api/projects/{p['id']}", json={"agency_id": other["agency_id"], "version": p["version"], "name": "Mass2"}, headers=a["admin"])
    assert client.get(f"/api/projects/{p['id']}", headers=a["admin"]).status_code == 200
    # un collaborateur ne s'attribue ni rôle ni autorisations
    client.put(f"/api/users/{a['member_id']}", json={"role": "admin", "permissions": {"modules": {"couts": "full"}}}, headers=a["member"])
    me = client.get("/api/auth/me", headers=a["member"]).json()
    assert me["user"]["role"] == "member" if "user" in me else me["role"] == "member"
    assert me["permissions"]["modules"]["couts"] == "none"
    # une facture émise ne change ni de numéro ni de statut par une simple modification
    code = client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"][1]["code"]
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": code, "amount_ht": 100}]}, headers=a["admin"]).json()
    client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=a["admin"])
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"label": "x", "amount_ht": 100}]}, headers=a["admin"]).json()
    client.put(f"/api/fee-invoices/{inv['id']}", json={"status": "payee", "number": "FA-1999-9999", "amount_ttc": 1}, headers=a["admin"])
    got = next(i for i in client.get(f"/api/projects/{p['id']}/fees", headers=a["admin"]).json()["invoices"] if i["id"] == inv["id"])
    assert got["status"] == "brouillon" and got["number"] is None and got["amount_ttc"] == 120
    # un temps saisi ne change pas d'auteur
    e = client.post("/api/time-entries", json={"hours": 1}, headers=a["member"]).json()
    client.put(f"/api/time-entries/{e['id']}", json={"user_id": a["admin_id"], "hours": 2}, headers=a["member"])
    assert next(x for x in client.get("/api/time-entries", headers=a["member"]).json() if x["id"] == e["id"])["user_id"] == a["member_id"]
