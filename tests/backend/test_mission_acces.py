"""Mission d'audit : contrôles d'accès (constats B02 à B07, B10, B13, B15, B18, B19 ; S01, S03, S05).

Chaque test échouait avant la correction du constat qu'il cite."""

from conftest import PASSWORD, new_agency


def _login(client, email, password=PASSWORD):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ---------------------------------------------------------------- B02 / S01 / T03 : son propre mot de passe
def test_b02_changer_son_mot_de_passe_par_la_fiche_est_refuse(client):
    for role in ("member", "admin"):
        a = new_agency((role,))
        email = a[role + "_email"]
        s1, s2 = _login(client, email), _login(client, email)
        uid = a[role + "_id"]
        r = client.put(f"/api/users/{uid}", json={"password": "Nouveau#Pass2026"}, headers=s1)
        assert r.status_code == 422, (role, r.text[:300])
        assert "mot de passe actuel" in r.json()["detail"]
        # rien n'a changé : autres sessions ouvertes, ancien mot de passe valable, nouveau refusé
        assert client.get("/api/auth/me", headers=s2).status_code == 200
        assert client.post("/api/auth/login", json={"email": email, "password": "Nouveau#Pass2026"}).status_code == 401
        _login(client, email)
        # la fiche reste modifiable sans mot de passe
        r = client.put(f"/api/users/{uid}", json={"job_title": "Architecte"}, headers=s1)
        assert r.status_code == 200, r.text


def test_b02_l_administrateur_reinitialise_toujours_le_mot_de_passe_d_un_autre(client):
    a = new_agency(("admin", "member"))
    s_member = _login(client, a["member_email"])
    r = client.put(f"/api/users/{a['member_id']}", json={"password": "Reinit#Pass2026"}, headers=a["admin"])
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=s_member).status_code == 401  # sessions fermées
    me = client.get("/api/auth/me", headers=_login(client, a["member_email"], "Reinit#Pass2026")).json()["user"]
    assert me["must_change_password"] is True


def test_b08_change_password_valeur_non_textuelle(client):
    a = new_agency(("member",))
    for body in ({"current_password": PASSWORD, "new_password": 12345678901234},
                 {"current_password": ["x"], "new_password": "Nouveau#Pass2026"},
                 {"current_password": PASSWORD}):
        r = client.post("/api/auth/change-password", json=body, headers=a["member"])
        assert r.status_code in (403, 422), (body, r.text[:300])
    # parcours normal intact : sessions des autres postes fermées
    s2 = _login(client, a["member_email"])
    r = client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "Nouveau#Pass2026"},
                    headers=a["member"])
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=s2).status_code == 401


# ---------------------------------------------------------------- outils communs
def _project(client, h, code, **kw):
    r = client.post("/api/projects", json={"code": code, "name": f"Projet {code}", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _quote(client, h, pid, name, lines=()):
    r = client.post("/api/quotes", json={"project_id": pid, "company_name_raw": name}, headers=h)
    assert r.status_code == 201, r.text
    q = r.json()
    if lines:
        r = client.put(f"/api/quotes/{q['id']}/lines", json={"lines": [{"designation": d, "status": "inclus", "quantity": 1,
                                                                        "unit_price": p, "total_ht": p} for d, p in lines]}, headers=h)
        assert r.status_code == 200, r.text
    return q


# ---------------------------------------------------------------- B03 : comparaison rattachée à un autre projet
def test_b03_comparaison_refuse_les_devis_d_un_autre_projet(client):
    a = new_agency(("admin", "member", "viewer"))
    conf = _project(client, a["admin"], "CONF", confidential=True, team=[{"user_id": a["member_id"]}])
    pub = _project(client, a["admin"], "PUB")
    q_secret = _quote(client, a["admin"], conf["id"], "Entreprise secrète", [("Béton secret", 1000)])
    q_pub = _quote(client, a["admin"], pub["id"], "Entreprise publique", [("Béton", 900)])
    q_pub2 = _quote(client, a["admin"], pub["id"], "Autre entreprise", [("Béton", 950)])
    assert client.get(f"/api/quotes/{q_secret['id']}", headers=a["viewer"]).status_code in (403, 404)

    r = client.post("/api/comparisons", json={"project_id": pub["id"], "quote_ids": [q_secret["id"], q_pub["id"]]},
                    headers=a["member"])
    assert r.status_code == 422, r.text
    assert "projet" in r.json()["detail"]
    cmps = client.get(f"/api/comparisons?project_id={pub['id']}", headers=a["viewer"])
    assert "Béton secret" not in cmps.text
    # sans projet : 422 (et non 500)
    r = client.post("/api/comparisons", json={"quote_ids": [q_pub["id"], q_pub2["id"]]}, headers=a["member"])
    assert r.status_code == 422, r.text
    # un même devis répété ne compte qu'une fois : il en faut deux distincts
    r = client.post("/api/comparisons", json={"project_id": pub["id"], "quote_ids": [q_pub["id"], q_pub["id"]]}, headers=a["member"])
    assert r.status_code == 422, r.text
    # le cas normal reste possible
    r = client.post("/api/comparisons", json={"project_id": pub["id"], "quote_ids": [q_pub["id"], q_pub2["id"]]}, headers=a["member"])
    assert r.status_code == 201, r.text


# ---------------------------------------------------------------- B04 : consultation seule sur le projet
def test_b04_lecture_seule_sur_le_projet_interdit_de_modifier_un_devis(client):
    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "RO")
    q = _quote(client, a["admin"], p["id"], "Entreprise lecture", [("Ligne", 100)])
    r = client.put(f"/api/users/{a['member_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=a["admin"])
    assert r.status_code == 200, r.text
    m = a["member"]
    assert client.get(f"/api/quotes/{q['id']}", headers=m).status_code == 200
    calls = [
        ("put", f"/api/quotes/{q['id']}/lines", {"lines": [{"designation": "Réécrite", "status": "inclus"}]}),
        ("post", f"/api/quotes/{q['id']}/classify", {"doc_kind": "devis_signe"}),
        ("post", f"/api/quotes/{q['id']}/create-company", None),
        ("post", f"/api/quotes/{q['id']}/reextract", None),
    ]
    for method, url, body in calls:
        r = getattr(client, method)(url, json=body, headers=m) if body is not None else getattr(client, method)(url, headers=m)
        assert r.status_code == 403, (url, r.status_code, r.text[:300])
    after = client.get(f"/api/quotes/{q['id']}", headers=a["admin"]).json()
    assert [l["designation"] for l in after["lines"]] == ["Ligne"] and after["company_id"] is None
    # l'administrateur garde la main
    r = client.post(f"/api/quotes/{q['id']}/create-company", headers=a["admin"])
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- B12 : verrou optimiste de l'éditeur de lignes
def test_b12_lignes_de_devis_version_perimee_refusee(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "VL")
    q = _quote(client, a["admin"], p["id"], "Entreprise", [("Ligne", 100)])
    v = client.get(f"/api/quotes/{q['id']}", headers=a["admin"]).json()["version"]
    ok = client.put(f"/api/quotes/{q['id']}/lines", json={"version": v, "lines": [{"designation": "A", "status": "inclus"}]},
                    headers=a["admin"])
    assert ok.status_code == 200, ok.text[:300]
    late = client.put(f"/api/quotes/{q['id']}/lines", json={"version": v, "lines": [{"designation": "B", "status": "inclus"}]},
                      headers=a["admin"])
    assert late.status_code == 409, late.text[:300]
    assert [l["designation"] for l in client.get(f"/api/quotes/{q['id']}", headers=a["admin"]).json()["lines"]] == ["A"]


# ---------------------------------------------------------------- B05 : lien de partage après annulation
def _doc(client, h, pid, name, content=b"Contenu du plan de test"):
    r = client.post("/api/documents/upload", files={"files": (name, content)}, data={"project_id": pid} if pid else {}, headers=h)
    assert r.status_code in (200, 201), r.text[:300]
    return r.json()["documents"][0]["id"]


def _transmittal(client, h, pid, doc_ids, **kw):
    body = {"subject": "Envoi", "items": [{"document_id": d} for d in doc_ids],
            "recipients": [{"name": "Ext SARL", "email": "ext@example.invalid"}], **kw}
    if pid:
        body["project_id"] = pid
    r = client.post("/api/transmittals", json=body, headers=h)
    return r


def test_b05_transmission_annulee_ferme_tout_le_portail(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "SH")
    did = _doc(client, a["admin"], p["id"], "note.txt")
    t = _transmittal(client, a["admin"], p["id"], [did]).json()
    tok = t["links"][0]["token"]
    item = client.get(f"/api/share/{tok}").json()["transmittal"]["items"][0]["id"]
    assert client.get(f"/api/share/{tok}/documents/{item}").status_code == 200
    r = client.post(f"/api/transmittals/{t['id']}/close", json={"cancel": True}, headers=a["admin"])
    assert r.status_code == 200 and r.json()["status"] == "annule"
    assert client.get(f"/api/share/{tok}").status_code == 410
    assert client.get(f"/api/share/{tok}/documents/{item}").status_code == 410
    assert client.post(f"/api/share/{tok}/ack").status_code == 410
    r = client.post(f"/api/share/{tok}/respond", data={"state": "termine", "message": "ok"},
                    files={"files": ("x.txt", b"fichier depose apres annulation")})
    assert r.status_code == 410
    docs = client.get(f"/api/documents?project_id={p['id']}", headers=a["admin"]).json()
    assert all("x.txt" not in (d.get("name") or "") for d in (docs if isinstance(docs, list) else docs.get("items", [])))


def test_b05_document_mis_a_la_corbeille_n_est_plus_telechargeable(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "SH2")
    did = _doc(client, a["admin"], p["id"], "note.txt")
    t = _transmittal(client, a["admin"], p["id"], [did]).json()
    tok = t["links"][0]["token"]
    item = client.get(f"/api/share/{tok}").json()["transmittal"]["items"][0]["id"]
    assert client.delete(f"/api/documents/{did}", headers=a["admin"]).status_code == 200
    assert client.get(f"/api/share/{tok}/documents/{item}").status_code == 410


# ---------------------------------------------------------------- B06 / B19 : transmissions sans projet
def test_b06_transmission_sans_projet_reservee_a_ses_participants(client):
    a = new_agency(("admin", "member", "viewer"))
    conf = _project(client, a["admin"], "CF", confidential=True, team=[{"user_id": a["member_id"]}])
    pub = _project(client, a["admin"], "PB")
    d_conf = _doc(client, a["member"], conf["id"], "secret_conf.txt", b"Contenu confidentiel")
    d_pub = _doc(client, a["admin"], pub["id"], "plan_public.txt")
    # un document confidentiel ne peut pas sortir de son projet par une transmission hors projet
    r = _transmittal(client, a["member"], None, [d_conf], subject="Hors projet")
    assert r.status_code == 422, r.text[:300]
    # ni être joint à la transmission d'un autre projet
    r = _transmittal(client, a["member"], pub["id"], [d_conf], subject="Autre projet")
    assert r.status_code == 422, r.text[:300]
    # transmission hors projet d'un document non confidentiel : visible de l'émetteur et des administrateurs seulement
    r = _transmittal(client, a["member"], None, [d_pub], subject="Envoi hors projet")
    assert r.status_code == 201, r.text[:300]
    tid = r.json()["id"]
    assert tid in [x["id"] for x in client.get("/api/transmittals", headers=a["member"]).json()]
    assert tid in [x["id"] for x in client.get("/api/transmittals", headers=a["admin"]).json()]
    seen = client.get("/api/transmittals", headers=a["viewer"])
    assert seen.status_code == 200 and tid not in [x["id"] for x in seen.json()]
    assert client.get(f"/api/transmittals/{tid}", headers=a["viewer"]).status_code in (403, 404)
    # B19 : tableau de coordination
    ov = client.get("/api/coordination/overview", headers=a["viewer"])
    assert ov.status_code == 200 and "Envoi hors projet" not in ov.text


# ---------------------------------------------------------------- B11 : numérotation des transmissions
def test_b11_numero_de_transmission_jamais_redonne_apres_suppression_definitive(client):
    from app.db import SessionLocal
    from app.models import Transmittal

    a = new_agency(("admin",))
    p = _project(client, a["admin"], "NU")
    did = _doc(client, a["admin"], p["id"], "n.txt")
    t1 = _transmittal(client, a["admin"], p["id"], [did]).json()
    t2 = _transmittal(client, a["admin"], p["id"], [did]).json()
    db = SessionLocal()
    db.delete(db.get(Transmittal, t1["id"]))  # suppression définitive (purge)
    db.commit()
    db.close()
    t3 = _transmittal(client, a["admin"], p["id"], [did]).json()
    assert t3["number"] != t2["number"] and t3["number"].endswith("0003"), (t2["number"], t3["number"])


# ---------------------------------------------------------------- B10 : transitions de tâche et de réserve
def test_b10_transitions_controlent_le_projet_la_version_et_le_validateur(client):
    a = new_agency(("admin", "manager", "member", "viewer"))
    p = _project(client, a["admin"], "TR", team=[{"user_id": a["member_id"]}])
    act = client.post("/api/actions", json={"project_id": p["id"], "title": "Tâche", "responsible_id": a["member_id"],
                                            "validator_id": a["manager_id"]}, headers=a["member"]).json()
    obs = client.post("/api/observations", json={"project_id": p["id"], "title": "Fissure"}, headers=a["admin"]).json()
    # version périmée : refus explicite
    r = client.post(f"/api/actions/{act['id']}/transition", json={"to": "en_cours", "version": act["version"] + 5}, headers=a["member"])
    assert r.status_code == 409, r.text[:300]
    r = client.post(f"/api/actions/{act['id']}/transition", json={"to": "terminee", "version": act["version"]}, headers=a["member"])
    assert r.status_code == 200 and r.json()["status"] == "a_valider", r.text[:300]
    # le créateur, responsable lui-même, ne valide pas son propre résultat quand un validateur est désigné
    r = client.post(f"/api/actions/{act['id']}/transition", json={"to": "accepter"}, headers=a["member"])
    assert r.status_code == 403, r.text[:300]
    # consultation seule sur l'opération
    client.put(f"/api/users/{a['member_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=a["admin"])
    r = client.post(f"/api/actions/{act['id']}/transition", json={"to": "en_cours", "comment": "x"}, headers=a["member"])
    assert r.status_code == 403, r.text[:300]
    r = client.post(f"/api/observations/{obs['id']}/transition", json={"to": "rouverte", "comment": "x"}, headers=a["member"])
    assert r.status_code == 403, r.text[:300]
    # le validateur désigné accepte
    r = client.post(f"/api/actions/{act['id']}/transition", json={"to": "accepter"}, headers=a["manager"])
    assert r.status_code == 200 and r.json()["status"] == "terminee", r.text[:300]


# ---------------------------------------------------------------- B13 : liens de réserves d'une opération confidentielle
def test_b13_liens_de_reserves_respectent_le_projet(client):
    a = new_agency(("admin", "viewer"))
    conf = _project(client, a["admin"], "CR", confidential=True)
    assert client.get(f"/api/observations-links?project_id={conf['id']}", headers=a["viewer"]).status_code == 403
    assert client.get(f"/api/observations-links?project_id={conf['id']}", headers=a["admin"]).status_code == 200


# ---------------------------------------------------------------- B07 : commentaires internes et invité
def _guest(client, h, pid, **kw):
    r = client.post("/api/invitations", json={"kind": "projet", "label": "MOA", "project_ids": [pid], **kw}, headers=h)
    assert r.status_code == 201, r.text[:300]
    r = client.post("/api/guest/redeem", json={"code": r.json()["code"]})
    assert r.status_code == 200, r.text[:300]
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_b07_l_invite_ne_lit_que_les_echanges_qui_lui_sont_destines(client):
    a = new_agency(("admin",))
    p = _project(client, a["admin"], "GC")
    r = client.post("/api/comments", json={"entity": "projects", "entity_id": p["id"], "body": "Interne : marge négative"},
                    headers=a["admin"])
    assert r.status_code == 201 and r.json()["visibility"] == "interne"
    g = _guest(client, a["admin"], p["id"], modules=["documents"], can_comment=True)
    r = client.post("/api/guest/comments", json={"entity": "projects", "entity_id": p["id"], "body": "Question de l'invité"}, headers=g)
    assert r.status_code == 201, r.text[:300]
    # l'agence répond de façon visible par l'invité
    r = client.post("/api/comments", json={"entity": "projects", "entity_id": p["id"], "body": "Réponse de l'agence",
                                           "visibility": "externe"}, headers=a["admin"])
    assert r.status_code == 201, r.text[:300]
    r = client.get("/api/guest/comments", params={"entity": "projects", "entity_id": p["id"]}, headers=g)
    assert r.status_code == 200
    bodies = [c["body"] for c in r.json()]
    assert "Interne : marge négative" not in bodies
    assert bodies == ["Question de l'invité", "Réponse de l'agence"]
    # l'équipe voit tout
    team = client.get("/api/comments", params={"entity": "projects", "entity_id": p["id"]}, headers=a["admin"]).text
    assert "Interne : marge négative" in team and "Question de l'invité" in team


# ---------------------------------------------------------------- B15 : équipe d'un projet et autre agence
def test_b15_equipe_limitee_aux_comptes_de_l_agence(client):
    from app.db import SessionLocal
    from app.models import Project

    a, b = new_agency(("admin",)), new_agency(("admin",), name="Agence voisine")
    r = client.post("/api/projects", json={"code": "EQ", "name": "Projet", "team": [{"user_id": b["admin_id"]}]}, headers=a["admin"])
    assert r.status_code == 422, r.text[:300]
    p = _project(client, a["admin"], "EQ2", team=[{"user_id": a["admin_id"]}])
    # une équipe enregistrée avant le contrôle : le nom du compte de l'autre agence n'apparaît pas dans la fiche
    db = SessionLocal()
    db.get(Project, p["id"]).team = [{"user_id": a["admin_id"]}, {"user_id": b["admin_id"]}]
    db.commit()
    db.close()
    team = client.get(f"/api/projects/{p['id']}/overview", headers=a["admin"]).json()["team"]
    assert [m["id"] for m in team] == [a["admin_id"]]


# ---------------------------------------------------------------- passe 2 : planning — référence (baseline)
def test_p2_baseline_exige_l_ecriture_sur_le_projet(client):
    a = new_agency(("admin", "manager"))
    p = _project(client, a["admin"], "BASE-1", team=[{"user_id": a["manager_id"]}])
    t = client.post("/api/tasks", json={"project_id": p["id"], "name": "Gros œuvre", "start_date": "2026-03-02",
                                        "duration_days": 10}, headers=a["admin"])
    assert t.status_code == 201, t.text[:300]
    r = client.put(f"/api/users/{a['manager_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=a["admin"])
    assert r.status_code == 200, r.text[:300]
    # déjà refusé avant la passe 2 (update_obj contrôle chaque tâche) ; désormais refusé dès l'entrée de la route
    assert client.post(f"/api/projects/{p['id']}/baseline", headers=a["manager"]).status_code == 403
    task = client.get(f"/api/tasks/{t.json()['id']}", headers=a["admin"]).json()
    assert task.get("baseline_start") is None  # rien n'a été figé
    assert client.post("/api/projects/inexistant/baseline", headers=a["admin"]).status_code == 404  # « ok » avant
    autre = new_agency(("admin",))
    assert client.post(f"/api/projects/{p['id']}/baseline", headers=autre["admin"]).status_code == 404
    assert client.post(f"/api/projects/{p['id']}/baseline", headers=a["admin"]).status_code == 200
    assert client.get(f"/api/tasks/{t.json()['id']}", headers=a["admin"]).json()["baseline_start"] == "2026-03-02"


# ---------------------------------------------------------------- passe 2 : planning — décalage et dépendances circulaires
def test_p2_decalage_avec_dependances_circulaires(client):
    import time

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "CYC-1")
    ta = client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche A", "start_date": "2026-03-02", "duration_days": 2},
                     headers=h).json()
    tb = client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche B", "start_date": "2026-03-02", "duration_days": 2,
                                         "depends_on": [ta["id"]]}, headers=h).json()
    props = client.post(f"/api/projects/{p['id']}/schedule/propagate", headers=h).json()
    assert props, "une proposition de recalage était attendue"
    cur = client.get(f"/api/tasks/{ta['id']}", headers=h).json()
    r = client.put(f"/api/tasks/{ta['id']}", json={"depends_on": [tb["id"]], "version": cur["version"]}, headers=h)
    assert r.status_code == 200, r.text[:300]  # le cycle A → B → A est enregistré (saisie libre du planning)
    t0 = time.time()
    r = client.post(f"/api/proposals/{props[0]['id']}/accept", headers=h)
    assert time.time() - t0 < 20, "le décalage tournait en boucle sur le cycle"
    assert r.status_code == 409 and "circulaire" in r.json()["detail"], r.text[:300]


def test_p2_refus_de_proposition_exige_l_ecriture_sur_le_projet(client):
    a = new_agency(("admin", "manager"))
    p = _project(client, a["admin"], "PROP-1", team=[{"user_id": a["manager_id"]}])
    ta = client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche A", "start_date": "2026-03-10", "duration_days": 3},
                     headers=a["admin"]).json()
    client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche B", "start_date": "2026-03-10", "duration_days": 2,
                                    "depends_on": [ta["id"]]}, headers=a["admin"])
    props = client.post(f"/api/projects/{p['id']}/schedule/propagate", headers=a["admin"]).json()
    client.put(f"/api/users/{a['manager_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=a["admin"])
    assert client.post(f"/api/proposals/{props[0]['id']}/reject", headers=a["manager"]).status_code == 403
    left = client.get("/api/proposals", params={"project_id": p["id"]}, headers=a["admin"]).json()
    assert [x["status"] for x in left] == ["en_attente"]


def test_p2_planning_et_tableau_de_bord_avec_un_cycle(client):
    """Une dépendance circulaire ne bloque plus le calcul du planning (GET /schedule, tableau de bord)."""
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "CYC-2")
    ta = client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche A", "start_date": "2026-03-02", "duration_days": 2},
                     headers=h).json()
    tb = client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche B", "start_date": "2026-03-05", "duration_days": 2,
                                         "depends_on": [ta["id"]]}, headers=h).json()
    cur = client.get(f"/api/tasks/{ta['id']}", headers=h).json()
    assert client.put(f"/api/tasks/{ta['id']}", json={"depends_on": [tb["id"]], "version": cur["version"]}, headers=h).status_code == 200
    s = client.get(f"/api/projects/{p['id']}/schedule", headers=h)
    assert s.status_code == 200 and s.json()["cycles"]
    assert client.get("/api/dashboard", headers=h).status_code == 200


# ---------------------------------------------------------------- passe 2 : phases de mission
def test_p2_ordre_des_phases_exige_l_ecriture_sur_le_projet(client):
    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "PH-1", team=[{"user_id": a["member_id"]}])
    ph = client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"]
    order = [x["id"] for x in reversed(ph)]
    client.put(f"/api/users/{a['member_id']}", json={"permissions": {"projects": {p["id"]: "read"}}}, headers=a["admin"])
    assert client.post(f"/api/projects/{p['id']}/phases/reorder", json={"ids": order}, headers=a["member"]).status_code == 403
    after = [x["id"] for x in client.get(f"/api/projects/{p['id']}/phases", headers=a["admin"]).json()["phases"]]
    assert after == [x["id"] for x in ph]  # ordre inchangé
    assert client.post(f"/api/projects/{p['id']}/phases/reorder", json={"ids": "abc"}, headers=a["admin"]).status_code == 422
    assert client.post(f"/api/projects/{p['id']}/phases/reorder", json={"ids": order}, headers=a["admin"]).status_code == 200
    r = client.post(f"/api/mission-phases/{ph[0]['id']}/validate", json={"comment": {"x": 1}, "force": True}, headers=a["admin"])
    assert r.status_code == 422


# ---------------------------------------------------------------- passe 2 : analyse du règlement (urbanisme)
def test_p2_analyse_du_reglement_exige_le_module_documents(client):
    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "PLU-1", team=[{"user_id": a["member_id"]}])
    up = client.post("/api/documents/upload", files={"files": ("Reglement_PLU.txt", b"Article UB 10 : hauteur maximale 9 m. CLAUSEPLU")},
                     data={"project_id": p["id"], "category": "urbanisme"}, headers=a["admin"])
    doc = up.json()["documents"][0]["id"]
    from app.db import SessionLocal
    from app.models import ParcelAnalysis

    db = SessionLocal()
    an = ParcelAnalysis(agency_id=a["agency_id"], project_id=p["id"], query_type="adresse", query="1 rue de l'Essai", results={})
    db.add(an)
    db.commit()
    aid = an.id
    db.close()
    client.put(f"/api/users/{a['member_id']}", json={"permissions": {"modules": {"documents": "none", "terrain": "write"}}},
               headers=a["admin"])
    r = client.post(f"/api/urbanisme/analyses/{aid}/plu", json={"document_id": doc}, headers=a["member"])
    assert r.status_code == 403 and "CLAUSEPLU" not in r.text
    assert client.post(f"/api/urbanisme/analyses/{aid}/plu", json={"document_id": doc}, headers=a["admin"]).status_code == 200


# ---------------------------------------------------------------- passe 2 : commercial — taux d'une proposition
def test_p2_taux_de_proposition_borne(client):
    a = new_agency(("admin",))
    o = client.post("/api/opportunities", json={"title": "Opportunité taux"}, headers=a["admin"]).json()
    for bad in ("950", "-3", "NaN", "abc"):
        r = client.post(f"/api/opportunities/{o['id']}/proposals", json={"mode": "pourcentage", "rate_percent": bad,
                                                                         "lines": [{"label": "ESQ", "amount_ht": 1000}]}, headers=a["admin"])
        assert r.status_code == 422, (bad, r.status_code, r.text[:200])
    r = client.post(f"/api/opportunities/{o['id']}/proposals", json={"mode": "pourcentage", "rate_percent": "9,2",
                                                                     "lines": [{"label": "ESQ", "amount_ht": 1000}]}, headers=a["admin"])
    assert r.status_code == 201 and r.json()["rate_percent"] == 9.2
