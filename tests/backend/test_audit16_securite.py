"""Audit 1.6 — sécurité : balayages SYSTÉMATIQUES de toutes les routes de l'API (et non d'un échantillon).

SEC-01  sans authentification : aucune route (hors liste publique) ne répond 2xx ;
SEC-02  isolement entre agences : un administrateur de l'agence B essaie TOUTES les routes avec TOUS les identifiants de
        l'agence A (lecture et écriture) → aucune donnée de A n'apparaît, aucune donnée de A n'est modifiée ;
SEC-03  lecteur (viewer) de l'agence A : toutes les routes d'écriture avec tous les identifiants de A → rien n'est modifié ;
SEC-04  invité (code d'accès) : aucune route ERP (honoraires, temps, coûts, commercial, économie) n'est accessible ;
SEC-05  injection de balisage dans les PDF produits (noms contenant <, >, &) : aucune erreur, aucun balisage interprété ;
SEC-06  affectation de champs protégés (mass assignment) ignorée ou refusée ;
SEC-07  données malformées sur TOUTES les routes d'écriture (vide, types erronés, listes invalides, chaînes géantes) :
        jamais d'erreur serveur (5xx) — une saisie invalide doit recevoir un message clair (4xx).
"""
import re
import uuid

from conftest import api_routes, new_agency

MARK = "MARQUEUR-A-7c1e"
PUBLIC = {"/api/health", "/api/setup/status", "/api/setup", "/api/auth/login", "/api/guest/redeem", "/api/client-errors",
          "/api/version", "/api/meta/public"}
SKIP_MUTATING = re.compile(r"^/api/(auth/|setup|restore|demo|sync/|backups|guest/logout|client-errors)")


def _lenient(client):
    """Même application, mais une erreur serveur est rapportée (500) au lieu d'interrompre le balayage."""
    from fastapi.testclient import TestClient

    return TestClient(client.app, raise_server_exceptions=False)


def _routes(client):
    # audit 1.11 : parcours récursif des routeurs inclus (voir conftest.api_routes) ; l'ancienne lecture de app.routes
    # ne voyait que /api/health avec FastAPI 0.165, si bien que ces balayages passaient sans rien vérifier.
    out = api_routes(client.app)
    assert len(out) > 300, f"recensement des routes incomplet ({len(out)})"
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


# Routes protégées dont FastAPI valide les paramètres de requête AVANT la dépendance d'authentification (422 sans rien
# lire ni écrire) ; elles exigent ensuite le jeton d'invité. Vérifié : avec les paramètres, réponse 401.
AVANT_AUTH = {("/api/guest/comments", "GET"), ("/api/guest/documents/{doc_id}/page/{n}", "GET")}


def test_sec01_aucune_route_sans_authentification(client):
    leaks = []
    lc = _lenient(client)
    # /api/demo n'est public qu'à l'installation (aucune agence réelle) ; ensuite il exige un administrateur (S03)
    installe = client.get("/api/setup/status").json()["has_real_agency"]
    doc = str(uuid.uuid4())
    assert lc.get("/api/guest/comments", params={"entity": "projects", "entity_id": doc}).status_code == 401
    assert lc.get(f"/api/guest/documents/{doc}/page/1").status_code == 401
    for m, path in _routes(client):
        if path in PUBLIC or path.startswith("/api/share/") or path.startswith("/api/calendar/ics/") or path.startswith("/api/calendar/oauth/"):
            continue
        r = lc.request(m, _fill(path, str(uuid.uuid4())), json={})
        # mission T02 : toute autre réponse que 401/403 (un 422 de validation du corps, par exemple) signifiait qu'une
        # route sans authentification traitait la requête — /api/demo anonyme (S03) passait ainsi inaperçu
        if path == "/api/demo" and not installe:
            continue
        if r.status_code not in (401, 403) and (path, m) not in AVANT_AUTH:
            leaks.append(f"{m} {path} → {r.status_code}")
    assert not leaks, leaks


def test_sec02_isolement_entre_agences(client):
    a, ids = _dataset(client)
    before = _snapshot(a["agency_id"])
    b = new_agency(("admin",))
    hb = b["admin"]
    leaks, errors = [], []
    lc = _lenient(client)
    for m, path in _routes(client):
        if m != "GET" and SKIP_MUTATING.search(path):
            continue
        candidates = list(ids.values()) if "{" in path else [None]
        for v in candidates:
            url = _fill(path, v) if v else path
            r = lc.request(m, url, json={}, headers=hb)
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
    lc = _lenient(client)
    for m, path in _routes(client):
        if m == "GET" or SKIP_MUTATING.search(path) or path.startswith("/api/notifications") or path.endswith("/read"):
            continue
        for v in (list(ids.values()) if "{" in path else [None]):
            r = lc.request(m, _fill(path, v) if v else path, json={"project_id": ids["project"], "title": "x", "name": "x"}, headers=a["viewer"])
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
                                               "modules": ["fiche", "documents"], "valid_days": 2, "max_uses": 1}, headers=a["admin"])
    assert r.status_code in (200, 201), r.text
    code = r.json()["code"]
    g = client.post("/api/guest/redeem", json={"code": code})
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


def test_sec07_donnees_malformees_jamais_d_erreur_serveur(client):
    a, ids = _dataset(client)
    lc = _lenient(client)
    bodies = [{}, {"title": 123, "name": ["x"], "amount_ht": "abc", "hours": "x", "start": "nope", "end": 5, "project_id": ids["project"],
                   "lines": "x", "items": [1, 2], "recipients": "x", "date_from": "z", "date_to": None, "ids": "x", "decision": 3},
              {"project_id": ids["project"], "lines": [{"amount_ht": "1e400", "phase_code": 5}], "items": [{"document_id": 7}],
               "title": "x" * 20000, "label": "x" * 20000, "work_date": "2026-02-30", "valid_from": "31/12/2026", "minutes": -5},
              {"project_id": "nexiste-pas", "contract_id": "x", "document_id": "x", "user_id": "x", "org_id": "x", "org_kind": "company", "role": "moa"}]
    errors = []
    for m, path in _routes(client):
        if m == "GET" or SKIP_MUTATING.search(path):
            continue
        for v in (list(ids.values()) if "{" in path else [None]):
            for body in bodies:
                r = lc.request(m, _fill(path, v) if v else path, json=body, headers=a["admin"])
                if r.status_code >= 500:
                    errors.append(f"{m} {re.sub(r'[0-9a-f-]{36}', '{id}', _fill(path, v) if v else path)} ← {str(body)[:60]}")
    import os
    if os.environ.get("AUDIT_DUMP"):
        open(os.environ["AUDIT_DUMP"], "w").write("\n".join(sorted(set(errors))))
    assert not errors, sorted(set(errors))


def test_sec08_references_vers_une_autre_agence(client):
    """L'agence B crée SES objets en y glissant des identifiants de l'agence A (entreprise, lot, client, document,
    utilisateur…) : rien de A ne doit ensuite apparaître dans ce que B consulte."""
    a, ids = _dataset(client)
    b = new_agency(("admin",))
    hb = b["admin"]
    lc = _lenient(client)
    pb = client.post("/api/projects", json={"code": "B1", "name": "Projet B"}, headers=hb).json()
    ph = client.get(f"/api/projects/{pb['id']}/phases", headers=hb).json()["phases"][1]
    refs = {"company_id": ids["company"], "lot_id": ids["lot"], "client_id": ids["client"], "document_id": ids["document"],
            "responsible_id": ids["user"], "validator_id": ids["user"], "assignees": [ids["user"]], "document_ids": [ids["document"]],
            "org_id": ids["company"], "party_id": ids["party"], "contract_id": ids["contract"], "action_id": ids["action"],
            "owner_id": ids["user"], "user_id": ids["user"], "depends_on": [ids["action"]], "parent_id": ids["action"]}
    creates = [("/api/actions", {"project_id": pb["id"], "title": "T"}), ("/api/observations", {"project_id": pb["id"], "title": "O"}),
               (f"/api/projects/{pb['id']}/parties", {"org_kind": "company", "role": "bet_vrd"}),
               ("/api/fee-contracts", {"project_id": pb["id"], "lines": [{"phase_code": ph["code"], "amount_ht": 1, "party_id": ids["party"]}]}),
               ("/api/external-costs", {"project_id": pb["id"], "label": "C", "amount_ht": 1}),
               ("/api/opportunities", {"title": "Opp"}), ("/api/time-entries", {"project_id": pb["id"], "hours": 1}),
               ("/api/lots", {"project_id": pb["id"], "code": "9", "name": "L"}), ("/api/tasks", {"project_id": pb["id"], "name": "T", "start_date": "2026-01-01"}),
               ("/api/events", {"title": "E", "start": "2026-12-01T09:00:00Z", "end": "2026-12-01T10:00:00Z", "project_id": pb["id"]}),
               ("/api/finance-entries", {"project_id": pb["id"], "kind": "depense", "label": "F", "entry_date": "2026-01-01", "amount_ht": 1}),
               ("/api/transmittals", {"project_id": pb["id"], "subject": "S", "items": [{"document_id": ids["document"]}], "recipients": [{"user_id": ids["user"]}]})]
    stored = []
    for url, body in creates:
        for k, v in refs.items():  # une seule référence étrangère à la fois : aucune ne peut en masquer une autre
            r = lc.post(url, json={**body, k: v}, headers=hb)
            if r.status_code in (200, 201):
                stored.append((url, k))
    client.put(f"/api/mission-phases/{ph['id']}", json={"responsible_id": ids["user"], "members": [{"user_id": ids["user"]}],
                                                        "deliverables": [{"label": "x", "document_ids": [ids["document"]]}]}, headers=hb)
    leaks = []
    for m, path in _routes(client):
        if m != "GET" or "{" in path.replace("{pid}", "").replace("{project_id}", ""):
            continue
        url = _fill(path, pb["id"])
        for q in ("", f"?project_id={pb['id']}"):
            r = lc.get(url + q, headers=hb)
            if MARK in r.text or a["member_email"] in r.text:
                leaks.append(f"GET {path}{q}")
    for act in client.get(f"/api/actions?project_id={pb['id']}&view=toutes", headers=hb).json():
        r = lc.get(f"/api/actions/{act['id']}", headers=hb)
        if MARK in r.text:
            leaks.append("GET /api/actions/{id}")
    for o in client.get(f"/api/observations?project_id={pb['id']}", headers=hb).json():
        if MARK in lc.get(f"/api/observations/{o['id']}", headers=hb).text:
            leaks.append("GET /api/observations/{id}")
    assert not leaks, sorted(set(leaks))
    # aucune référence vers l'agence A ne doit avoir été ENREGISTRÉE dans les objets de B (contrôle d'intégrité)
    integ = client.get("/api/system/integrity", headers=hb).json()
    assert integ["autre_agence"] == 0, integ["details"].get("autre_agence")


# ------------------------------------------------------------------------------------------------------------------------------
# SEC-09 — la synchronisation poste ↔ serveur ne doit jamais contourner les droits (constat de l'audit 1.6 : tout compte
# authentifié pouvait tirer l'ensemble des données de l'agence, empreintes de mots de passe comprises, et pousser des
# modifications arbitraires, y compris sur son propre compte).
def test_sec09_synchronisation_reservee_a_l_administrateur(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    for role in ("manager", "member", "viewer"):
        r = client.get("/api/sync/pull?since=0", headers=a[role])
        assert r.status_code == 403, (role, r.status_code, r.text[:200])
        assert "password_hash" not in r.text
        r = client.post("/api/sync/push", json={"device_id": "x", "changes": [
            {"entity": "users", "id": a[f"{role}_id"], "base_version": 1, "data": {"role": "admin"}}]}, headers=a[role])
        assert r.status_code == 403, (role, r.status_code)
    me = client.get("/api/auth/me", headers=a["member"]).json()
    assert (me.get("user") or me)["role"] == "member"
    # l'administrateur synchronise toujours ; les secrets de double authentification ne sortent jamais
    r = client.get("/api/sync/pull?since=0", headers=a["admin"])
    assert r.status_code == 200 and "totp_secret" not in r.text and "token_hash" not in r.text


def test_sec09b_pieces_emises_immuables_par_synchronisation(client):
    a = new_agency(("admin",))
    h = a["admin"]
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue X"}, headers=h)
    cl = client.post("/api/clients", json={"name": "MOA"}, headers=h).json()
    p = client.post("/api/projects", json={"code": "S9", "name": "S9", "client_id": cl["id"]}, headers=h).json()
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1000}]}, headers=h).json()
    k = client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h).json()
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1000}]}, headers=h).json()
    inv = client.post(f"/api/fee-invoices/{inv['id']}/issue", json={}, headers=h).json()
    from app.db import SessionLocal
    from app.models import FeeContractLine

    with SessionLocal() as s:
        ln = s.query(FeeContractLine).filter(FeeContractLine.contract_id == k["id"]).first()
        line = {"id": ln.id, "version": ln.version}
    r = client.post("/api/sync/push", json={"device_id": "x", "changes": [
        {"entity": "fee_invoices", "id": inv["id"], "base_version": inv["version"], "data": {"amount_ht": 1, "amount_ttc": 1.2}},
        {"entity": "fee_contracts", "id": k["id"], "base_version": k["version"], "data": {"vat_rate": 0, "title": "Autre"}},
        {"entity": "fee_contract_lines", "id": line["id"], "base_version": line["version"], "data": {"amount_ht": 1}},
        {"entity": "fee_contract_lines", "id": str(uuid.uuid4()), "data": {"contract_id": k["id"], "project_id": p["id"], "amount_ht": 99999}}]},
        headers=h).json()
    assert [x["status"] for x in r["results"]] == ["rejected"] * 4, r
    # transition prévue (contrat signé → soldé) : acceptée
    k2 = client.get(f"/api/projects/{p['id']}/fees", headers=h).json()["contracts"][0]
    ok = client.post("/api/sync/push", json={"device_id": "x", "changes": [
        {"entity": "fee_contracts", "id": k["id"], "base_version": k2["version"], "data": {"status": "solde"}}]}, headers=h).json()
    assert ok["results"][0]["status"] == "accepted", ok
    again = client.get(f"/api/projects/{p['id']}/fees", headers=h).json()
    assert next(i for i in again["invoices"] if i["id"] == inv["id"])["amount_ttc"] == 1200
