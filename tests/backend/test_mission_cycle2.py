"""Mission d'audit, cycle 2 : constats B26 à B40 (passe 2 du back end), B11, B16.

Chaque test échouait avant la correction du constat qu'il cite (données fictives uniquement)."""
from datetime import date, timedelta

import httpx

from conftest import new_agency


def _project(client, h, code, **kw):
    r = client.post("/api/projects", json={"code": code, "name": f"Projet {code}", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _mock_weather(monkeypatch):
    from app.services import weather

    def handler(request: httpx.Request):
        if "adresse" in request.url.host:
            return httpx.Response(200, json={"features": [{"geometry": {"coordinates": [-1.55, 47.21]},
                                                           "properties": {"label": "Testville", "citycode": "00000"}}]})
        today = date.today()
        n = 5
        return httpx.Response(200, json={"daily": {
            "time": [(today + timedelta(days=i)).isoformat() for i in range(n)], "weather_code": [1] * n,
            "temperature_2m_max": [12] * n, "temperature_2m_min": [6] * n, "precipitation_sum": [0] * n,
            "precipitation_probability_max": [5] * n, "wind_speed_10m_max": [15] * n, "wind_gusts_10m_max": [30] * n}})

    monkeypatch.setattr(weather, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


# ---------------------------------------------------------------- B26 : météo, coordonnées écrites par une lecture
def test_b26_meteo_lecteur_n_ecrit_pas_la_fiche_projet(client, monkeypatch):
    a = new_agency(("admin", "viewer"))
    p = _project(client, a["admin"], "B26-L", address="1 rue Fictive", city="Testville")
    _mock_weather(monkeypatch)
    r = client.get(f"/api/projects/{p['id']}/weather", headers=a["viewer"])
    assert r.status_code == 200, r.text
    assert r.json()["location"]["latitude"] == 47.21  # la météo est bien servie au lecteur
    after = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()
    assert after["latitude"] is None and after["version"] == p["version"]  # rien d'écrit par une simple lecture


def test_b26_meteo_enregistre_les_coordonnees_tracees(client, monkeypatch):
    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "B26-E", address="2 rue Fictive", city="Testville")
    _mock_weather(monkeypatch)
    assert client.get(f"/api/projects/{p['id']}/weather", headers=a["member"]).status_code == 200
    after = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()
    assert (after["latitude"], after["longitude"]) == (47.21, -1.55)
    # revue du cycle 2 (R05) : donnée dérivée, enregistrée sans changer la version (pas de faux conflit sur la fiche)
    assert after["version"] == p["version"]
    hist = client.get(f"/api/history/activity?entity_id={p['id']}", headers=a["admin"])
    assert hist.status_code == 200, hist.text
    assert any("latitude" in (e.get("changes") or {}) for e in hist.json()["items"]), hist.text[:500]  # journalisé


# ---------------------------------------------------------------- B27 : règlement d'un autre projet recopié dans l'analyse
def _analysis(agency_id, project_id):
    from app.db import SessionLocal
    from app.models import ParcelAnalysis

    db = SessionLocal()
    an = ParcelAnalysis(agency_id=agency_id, project_id=project_id, query_type="adresse", query="1 rue Fictive", results={})
    db.add(an)
    db.commit()
    aid = an.id
    db.close()
    return aid


def _reglement(client, h, project_id=None, marker="CLAUSEPLU"):
    data = {"category": "urbanisme", **({"project_id": project_id} if project_id else {})}
    up = client.post("/api/documents/upload", files={"files": ("Reglement_PLU.txt", f"Article UB 10 : hauteur maximale 9 m. {marker}".encode())},
                     data=data, headers=h)
    assert up.status_code in (200, 201), up.text
    return up.json()["documents"][0]["id"]


def test_b27_reglement_d_un_autre_projet_refuse(client):
    a = new_agency(("admin", "member"))
    secret = _project(client, a["admin"], "B27-C", confidential=True)  # le membre n'y a pas accès
    cible = _project(client, a["admin"], "B27-P", team=[{"user_id": a["member_id"]}])
    doc_autre = _reglement(client, a["admin"], secret["id"], "CLAUSESECRETE")
    aid = _analysis(a["agency_id"], cible["id"])
    r = client.post(f"/api/urbanisme/analyses/{aid}/plu", json={"document_id": doc_autre}, headers=a["admin"])
    assert r.status_code == 422, r.text[:300]
    assert "CLAUSESECRETE" not in client.get(f"/api/urbanisme/analyses/{aid}", headers=a["member"]).text
    # analyse sans projet (visible de toute l'agence) : un document de projet est refusé aussi
    aid0 = _analysis(a["agency_id"], None)
    assert client.post(f"/api/urbanisme/analyses/{aid0}/plu", json={"document_id": doc_autre}, headers=a["admin"]).status_code == 422
    # parcours prévus : document du même projet, ou document de l'agence sans projet
    for doc, an in ((_reglement(client, a["admin"], cible["id"]), aid), (_reglement(client, a["admin"]), aid), (_reglement(client, a["admin"]), aid0)):
        r = client.post(f"/api/urbanisme/analyses/{an}/plu", json={"document_id": doc}, headers=a["admin"])
        assert r.status_code == 200, r.text[:300]
        assert r.json()["rules"]["plu"]["document_id"] == doc


# ---------------------------------------------------------------- B28 : synchronisation — valeur mal formée, NaN, Infinity
def test_b28_synchronisation_rejette_le_changement_fautif_sans_annuler_le_lot(client):
    import uuid

    a = new_agency(("admin",))
    h = a["admin"]
    ok1, ok2 = str(uuid.uuid4()), str(uuid.uuid4())
    bad = {k: str(uuid.uuid4()) for k in ("date", "nan", "inf", "texte", "json")}
    changes = [
        {"entity": "clients", "id": ok1, "data": {"name": "Client fictif B28-1"}},
        {"entity": "projects", "id": bad["date"], "data": {"code": "B28-D", "name": "Date", "start_date": "pas une date"}},
        {"entity": "projects", "id": bad["nan"], "data": {"code": "B28-N", "name": "NaN", "budget_initial": float("nan")}},
        {"entity": "projects", "id": bad["inf"], "data": {"code": "B28-I", "name": "Infini", "surface_m2": float("inf")}},
        {"entity": "projects", "id": bad["texte"], "data": {"code": "B28-T", "name": "Texte", "budget_initial": "beaucoup"}},
        {"entity": "projects", "id": bad["json"], "data": {"code": "B28-J", "name": "Json", "terrain": {"zone": float("nan")}}},
        {"entity": "clients", "id": ok2, "data": {"name": "Client fictif B28-2"}},
    ]
    import json

    # NaN et Infinity tels qu'un poste peut les envoyer (json.dumps les écrit par défaut)
    r = client.post("/api/sync/push", content=json.dumps({"device_id": "poste-test", "changes": changes}),
                    headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 200, r.text[:500]
    st = {x["id"]: x for x in r.json()["results"]}
    assert st[ok1]["status"] == st[ok2]["status"] == "accepted"
    for k, oid in bad.items():
        assert st[oid]["status"] == "rejected" and st[oid]["reason"], (k, st[oid])
    names = {c["name"] for c in client.get("/api/clients", headers=h).json()}
    assert {"Client fictif B28-1", "Client fictif B28-2"} <= names
    codes = {p["code"] for p in client.get("/api/projects", headers=h).json()}
    assert not codes & {"B28-D", "B28-N", "B28-I", "B28-T", "B28-J"}
    # un changement valide d'une ligne existante passe toujours, et le lot suivant n'est pas gêné
    r = client.post("/api/sync/push", json={"device_id": "poste-test", "changes": [
        {"entity": "clients", "id": ok1, "base_version": 1, "data": {"name": "Client fictif B28-1 bis"}}]}, headers=h).json()
    assert r["results"][0]["status"] == "accepted", r


# ---------------------------------------------------------------- B29 : restauration — empreinte des fichiers, identifiants
def _backup(client, h):
    return client.get(f"/api/backups/{client.post('/api/backups', headers=h).json()['name']}", headers=h).content


def _rezip(data, change):
    import io
    import zipfile

    z = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for i in z.infolist():
            out.writestr(i, change(i.filename, z.read(i)))
    return buf.getvalue()


def test_b29_restauration_verifie_l_empreinte_des_fichiers(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B29-F")
    original = b"Compte rendu fictif B29 : contenu d'origine."
    up = client.post("/api/documents/upload", files={"files": ("CR_B29.txt", original)}, data={"project_id": p["id"]}, headers=h)
    doc = up.json()["documents"][0]
    data = _backup(client, h)
    tampered = _rezip(data, lambda name, c: b"Contenu substitue dans l'archive." if name.startswith("files/") else c)
    r = client.post("/api/restore?confirm=RESTAURER", files={"file": ("b.zip", tampered)}, headers=h)
    assert r.status_code == 200, r.text[:300]
    res = r.json()
    assert res["files"] == 0 and res["files_rejected"] == 1 and "empreinte" in res["notice"], res
    got = client.get(f"/api/documents/{doc['id']}/download", headers=h)
    assert got.status_code == 200 and got.content == original  # le fichier n'a pas été remplacé par un autre contenu
    # archive intacte : le fichier est restauré comme avant
    r = client.post("/api/restore?confirm=RESTAURER", files={"file": ("b.zip", data)}, headers=h)
    assert r.status_code == 200 and r.json()["files"] == 1 and not r.json().get("files_rejected"), r.text[:300]


def test_b29_restauration_refuse_un_identifiant_d_une_autre_agence_avant_toute_suppression(client):
    import json
    import uuid

    a, b = new_agency(("admin",)), new_agency(("admin",))
    pa = _project(client, a["admin"], "B29-A")
    _project(client, b["admin"], "B29-B")
    data = _backup(client, a["admin"])
    ghost = str(uuid.uuid4())  # agence d'origine absente de ce serveur : la restauration n'est pas refusée d'emblée

    def change(name, c):
        if name in ("manifest.json", "data/agency.json"):
            m = json.loads(c)
            m["agency_id" if name == "manifest.json" else "id"] = ghost
            if name == "manifest.json":
                m["sha256"] = {}  # contrôle d'empreinte des tables écarté ici : seul le conflit d'identifiant est en cause
            return json.dumps(m).encode()
        return c

    r = client.post("/api/restore?confirm=RESTAURER", files={"file": ("x.zip", _rezip(data, change))}, headers=b["admin"])
    assert r.status_code == 422, r.text[:300]
    assert "autre agence" in r.json()["detail"] and "Aucune donnée n'a été modifiée" in r.json()["detail"]
    assert [p["code"] for p in client.get("/api/projects", headers=b["admin"]).json()] == ["B29-B"]
    assert client.get(f"/api/projects/{pa['id']}", headers=a["admin"]).status_code == 200


# ---------------------------------------------------------------- B31 : couche d'annotations — géométries non validées
def test_b31_couche_d_annotations_geometries_validees(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B31")
    layer = client.post(f"/api/projects/{p['id']}/geo/annotations", headers=h).json()
    bad_geoms = [None, "Point", {"type": "Point"}, {"type": "Point", "coordinates": ["a", "b"]},
                 {"type": "Point", "coordinates": [1]}, {"type": "Cercle", "coordinates": [1, 2]},
                 {"type": "LineString", "coordinates": [[1, 2]]}, {"type": "Polygon", "coordinates": []},
                 {"type": "Polygon", "coordinates": [[[1, 2], [3, 4]]]}, {"type": "MultiPoint", "coordinates": [[1, True]]},
                 {"type": "GeometryCollection", "geometries": [{"type": "Point", "coordinates": "x"}]}]
    for g in bad_geoms:
        fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": g, "properties": {"label": "x"}}]}
        r = client.put(f"/api/geo/layers/{layer['id']}", json={"data": fc}, headers=h)
        assert r.status_code == 422, (g, r.status_code, r.text[:200])
    for fc in ({"type": "FeatureCollection", "features": "x"}, {"type": "FeatureCollection", "features": ["x"]},
               {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [1, 2]},
                                                           "properties": "texte"}]}):
        assert client.put(f"/api/geo/layers/{layer['id']}", json={"data": fc}, headers=h).status_code == 422, fc
    # géométries que dessine l'interface (Terrain.tsx) : point, ligne, polygone fermé
    ok = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-1.55, 47.21]}, "properties": {"label": "Repère"}},
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-1.55, 47.21], [-1.54, 47.22]]}, "properties": {}},
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-1.55, 47.21], [-1.54, 47.21], [-1.54, 47.22], [-1.55, 47.21]]]},
         "properties": {"label": "Emprise"}}]}
    r = client.put(f"/api/geo/layers/{layer['id']}", json={"data": ok}, headers=h)
    assert r.status_code == 200, r.text[:300]
    assert r.json()["bounds"] == [-1.55, 47.21, -1.54, 47.22]
    for fmt in ("kml", "geojson"):
        e = client.get(f"/api/projects/{p['id']}/geo/export?fmt={fmt}", headers=h)
        assert e.status_code == 200 and "Emprise" in e.text, fmt


def test_b31_export_kml_ignore_une_geometrie_deja_enregistree_mal_formee(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B31-K")
    layer = client.post(f"/api/projects/{p['id']}/geo/annotations", headers=h).json()
    from app.db import SessionLocal
    from app.models import GeoLayer

    with SessionLocal() as s:  # donnée enregistrée avant la correction
        l = s.get(GeoLayer, layer["id"])
        l.data = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": []}, "properties": {"label": "Ancien"}},
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-1.5, 47.2]}, "properties": {"label": "Valide"}}]}
        s.commit()
    e = client.get(f"/api/projects/{p['id']}/geo/export?fmt=kml", headers=h)
    assert e.status_code == 200 and "Valide" in e.text and "Ancien" not in e.text, e.text[:300]


# ---------------------------------------------------------------- B32 : disposition de l'accueil, élément non textuel
def test_b32_disposition_de_l_accueil_element_non_textuel(client):
    a = new_agency(("member",))
    h = a["member"]
    for bad in ([{"x": 1}], [["agenda"]], [1], "agenda", None):
        r = client.put("/api/me/accueil", json={"principal": bad}, headers=h)
        assert r.status_code == 422, (bad, r.status_code, r.text[:200])
    cur = client.get("/api/me/accueil", headers=h)
    assert cur.status_code == 200, cur.text
    blocs = cur.json()["principal"][:2]
    r = client.put("/api/me/accueil", json={"principal": blocs}, headers=h)
    assert r.status_code == 200 and r.json()["principal"] == blocs, r.text[:200]


# ---------------------------------------------------------------- B33 : nom du fichier d'export cartographique
def test_b33_export_cartographique_nom_de_fichier_encode(client):
    from urllib.parse import unquote

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, 'Œuvre "7"')
    for fmt in ("geojson", "kml"):
        r = client.get(f"/api/projects/{p['id']}/geo/export?fmt={fmt}", headers=h)
        assert r.status_code == 200, (fmt, r.status_code, r.text[:200])
        cd = r.headers["content-disposition"]
        assert cd.startswith("attachment; ") and cd.count('"') == 2, cd  # le guillemet du code ne coupe plus l'en-tête
        assert f'Œuvre _7_' in unquote(cd.split("filename*=UTF-8''")[1]) and cd.endswith(f".{fmt}"), cd


# ---------------------------------------------------------------- B38 : classement des lignes sans point de sauvegarde
def test_b38_erreur_de_base_dans_le_classement_n_empeche_pas_l_enregistrement(client, monkeypatch):
    from sqlalchemy import text

    from app.models import QuoteLine
    from app.services import classement_lots

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B38")
    q = client.post("/api/quotes", json={"project_id": p["id"], "company_name_raw": "Entreprise fictive B38"}, headers=h).json()

    def classement_en_echec(db, user, quote, **kw):
        for ln in db.query(QuoteLine).filter(QuoteLine.quote_id == quote.id):
            ln.lot_classification = {"statut": "partiel"}  # écriture partielle avant l'échec
        db.flush()
        db.execute(text("SELECT * FROM table_inexistante_b38"))  # erreur de base : PostgreSQL annule la transaction

    monkeypatch.setattr(classement_lots, "classer_devis", classement_en_echec)
    r = client.put(f"/api/quotes/{q['id']}/lines", json={"version": q["version"], "lines": [
        {"designation": "Béton de propreté", "status": "inclus", "quantity": 2, "unit_price": 100, "total_ht": 200}]}, headers=h)
    assert r.status_code == 200, r.text[:300]
    out = r.json()
    assert any("Classement des lignes par lot impossible" in w for w in (out.get("extraction") or {}).get("warnings", [])), out.get("extraction")
    monkeypatch.undo()
    got = client.get(f"/api/quotes/{q['id']}", headers=h).json()
    assert [ln["designation"] for ln in got["lines"]] == ["Béton de propreté"]  # les lignes sont enregistrées
    assert all((ln.get("lot_classification") or {}).get("statut") != "partiel" for ln in got["lines"])  # rien de partiel


# ---------------------------------------------------------------- B39 : pièce financière, ligne confirmée « sans lot »
def _piece_with_lines(agency_id, project_id, lignes):
    from app.db import SessionLocal
    from app.models import FinancePiece, FinancePieceLine

    with SessionLocal() as s:
        p = FinancePiece(agency_id=agency_id, project_id=project_id, kind="facture", reference="F-FICTIVE-B39",
                         company_name_raw="Entreprise fictive B39", mentions={}, lecture={}, entries=[])
        s.add(p)
        s.flush()
        ids = []
        for i, (des, ht, lot) in enumerate(lignes):
            ln = FinancePieceLine(agency_id=agency_id, piece_id=p.id, position=i, designation=des, quantity=1, unit="u",
                                  unit_price=ht, total_ht=ht, vat_rate=20, lot_id=lot)
            s.add(ln)
            s.flush()
            ids.append(ln.id)
        s.commit()
        return p.id, ids


def test_b39_ligne_rejetee_sans_lot_n_empeche_pas_l_enregistrement(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B39")
    l07 = client.post("/api/lots", json={"project_id": p["id"], "code": "07", "name": "Plomberie"}, headers=h).json()["id"]
    l08 = client.post("/api/lots", json={"project_id": p["id"], "code": "08", "name": "Chauffage"}, headers=h).json()["id"]
    pid, (ln_a, ln_b, ln_c, ln_d) = _piece_with_lines(a["agency_id"], p["id"], [
        ("Réseau cuivre", 100, l07), ("Radiateurs", 200, l08), ("Frais de déplacement", 50, None), ("Ligne à examiner", 30, None)])
    r = client.post(f"/api/analysis/pieces/lignes/{ln_c}/lot", json={"action": "rejeter", "note": "Hors lots du marché"}, headers=h)
    assert r.status_code == 200, r.text[:300]
    # une ligne SANS décision bloque toujours l'enregistrement, et elle seule est citée
    r = client.post(f"/api/analysis/pieces/{pid}/enregistrer", json={}, headers=h)
    assert r.status_code == 422 and r.json()["detail"]["lignes"] == [4], r.text[:300]
    r = client.post(f"/api/analysis/pieces/lignes/{ln_d}/lot", json={"action": "corriger", "lot_id": l08}, headers=h)
    assert r.status_code == 200, r.text[:300]
    piece = client.get(f"/api/analysis/pieces/{pid}", headers=h).json()
    v = piece["ventilation"]
    assert v["complete"] and v["non_ventile"] is None, v
    assert v["sans_lot"]["lignes"] == [2] and v["sans_lot"]["ht"] == "50.00", v
    assert piece["compteurs"]["lignes_a_valider"] == 0
    r = client.post(f"/api/analysis/pieces/{pid}/enregistrer", json={"version": piece["version"]}, headers=h)
    assert r.status_code == 200, r.text[:300]
    entries = r.json()["entries"]
    assert sorted((e["lot_id"] or "", e["amount_ht"]) for e in entries) == sorted([(l07, 100.0), (l08, 230.0), ("", 50.0)])
    assert sum(e["amount_ht"] for e in entries) == 380.0  # le montant de la pièce est repris en entier, rien n'est perdu
    sans = next(e for e in entries if e["lot_id"] is None)
    assert "sans lot" in sans["label"] and "lignes 3" in sans["notes"], sans


# ---------------------------------------------------------------- B40 : comparaison périmée par le reclassement des lignes
def test_b40_reclassement_d_une_ligne_rend_la_comparaison_perimee(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B40")
    l02 = client.post("/api/lots", json={"project_id": p["id"], "code": "02", "name": "Gros oeuvre"}, headers=h).json()["id"]
    l03 = client.post("/api/lots", json={"project_id": p["id"], "code": "03", "name": "Charpente"}, headers=h).json()["id"]
    qs = []
    for name, prix in (("Entreprise fictive A", 100), ("Entreprise fictive B", 120)):
        q = client.post("/api/quotes", json={"project_id": p["id"], "lot_id": l02, "company_name_raw": name}, headers=h).json()
        r = client.put(f"/api/quotes/{q['id']}/lines", json={"version": q["version"], "lines": [
            {"designation": "Béton de fondation", "status": "inclus", "quantity": 1, "unit_price": prix, "total_ht": prix},
            {"designation": "Fermettes bois", "status": "inclus", "quantity": 1, "unit_price": prix, "total_ht": prix}]}, headers=h)
        assert r.status_code == 200, r.text[:300]
        qs.append(r.json())
    r = client.post("/api/comparisons", json={"project_id": p["id"], "lot_id": l02, "quote_ids": [q["id"] for q in qs]}, headers=h)
    assert r.status_code == 201, r.text[:300]
    cmp = r.json()
    assert client.get(f"/api/comparisons/{cmp['id']}", headers=h).json()["stale"] == []
    # une personne rattache une ligne du devis A au lot 03 : la part du lot 02 comparée n'est plus la même
    ln = next(x for x in qs[0]["lines"] if x["designation"] == "Fermettes bois")
    r = client.post(f"/api/analysis/lignes/{ln['id']}/lot", json={"action": "corriger", "lot_id": l03}, headers=h)
    assert r.status_code == 200, r.text[:300]
    assert client.get(f"/api/quotes/{qs[0]['id']}", headers=h).json()["version"] == qs[0]["version"]  # version du devis inchangée
    stale = client.get(f"/api/comparisons/{cmp['id']}", headers=h).json()["stale"]
    assert stale and "Entreprise fictive A" in stale[0] and "lot" in stale[0], stale
    r = client.post(f"/api/comparisons/{cmp['id']}/validate", json={}, headers=h)
    assert r.status_code == 409, r.text[:300]
    # comparaison relancée : à jour, validable
    cmp2 = client.post("/api/comparisons", json={"project_id": p["id"], "lot_id": l02, "quote_ids": [q["id"] for q in qs]}, headers=h).json()
    assert client.get(f"/api/comparisons/{cmp2['id']}", headers=h).json()["stale"] == []
    assert client.post(f"/api/comparisons/{cmp2['id']}/validate", json={}, headers=h).status_code == 200


def test_b40_comparaison_anterieure_sans_empreinte_reste_lisible(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B40-A")
    qs = [client.post("/api/quotes", json={"project_id": p["id"], "company_name_raw": n}, headers=h).json() for n in ("X", "Y")]
    cmp = client.post("/api/comparisons", json={"project_id": p["id"], "quote_ids": [q["id"] for q in qs]}, headers=h).json()
    from app.db import SessionLocal
    from app.models import Comparison

    with SessionLocal() as s:  # comparaison enregistrée avant la correction : pas d'empreinte des lots des lignes
        c = s.get(Comparison, cmp["id"])
        c.result = {**c.result, "sources": [{k: v for k, v in src.items() if k != "lines_lots"} for src in c.result["sources"]]}
        s.commit()
    assert client.get(f"/api/comparisons/{cmp['id']}", headers=h).json()["stale"] == []


# ---------------------------------------------------------------- B16 : archives ZIP dépliées sans tout charger en mémoire
def _zip_compressible(n=6, mb=8):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(n):  # fichiers de plan fictifs, très compressibles (quelques Ko dans l'archive)
            zf.writestr(f"plans/Plan_fictif_{i + 1}.dwg", b"AC1027" + bytes([i]) * (mb * 1024 * 1024))
    return buf.getvalue()


def _peak_mb(fn):
    import gc
    import tracemalloc

    gc.collect()
    tracemalloc.start()
    try:
        out = fn()
        return out, tracemalloc.get_traced_memory()[1] / 1024 / 1024
    finally:
        tracemalloc.stop()


def _peaks(client, url, files_of):
    a = new_agency(("admin",))
    h = a["admin"]
    out = []
    for n in (1, 6):  # 1 puis 6 fichiers de 8 Mo dans une archive de quelques Ko
        p = _project(client, h, f"B16-{n}-{url[5:9]}")
        r, peak = _peak_mb(lambda: client.post(url, files=files_of(_zip_compressible(n=n)), data={"project_id": p["id"]}, headers=h))
        assert r.status_code == 201, r.text[:300]
        out.append((r, peak))
    return out


def test_b16_depliage_zip_documents_memoire_bornee(client):
    (_, one), (r, six) = _peaks(client, "/api/documents/upload", lambda raw: {"files": ("Plans.zip", raw)})
    assert sorted(d["name"] for d in r.json()["documents"]) == [f"Plan_fictif_{i}.dwg" for i in range(1, 7)]
    # le pic mémoire ne croît plus avec le nombre de fichiers de l'archive (tout en mémoire : + 40 Mo pour 5 fichiers)
    assert six < one + 12, f"pic mémoire : {one:.0f} Mo pour 1 fichier, {six:.0f} Mo pour 6"


def test_b16_depliage_zip_devis_memoire_bornee(client):
    (_, one), (r, six) = _peaks(client, "/api/quotes/import", lambda raw: [("files", ("Plans.zip", raw))])
    assert len(r.json()) == 6
    assert six < one + 12, f"pic mémoire : {one:.0f} Mo pour 1 fichier, {six:.0f} Mo pour 6"


def test_b16_archive_refusee_en_entier_sans_rien_enregistrer(client):
    import io
    import zipfile

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B16-R")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("CR_fictif.txt", "Compte rendu fictif.")
        zf.writestr("Faux.pdf", "pas un PDF")
    r = client.post("/api/documents/upload", files={"files": ("Lot.zip", buf.getvalue())}, data={"project_id": p["id"]}, headers=h)
    assert r.status_code == 422 and "Faux.pdf" in r.json()["detail"], r.text[:300]
    assert client.get(f"/api/documents?project_id={p['id']}", headers=h).json() == []  # le lot n'est jamais importé à moitié


# ---------------------------------------------------------------- B11 : numérotation en ligne sous deux requêtes simultanées
def _concurrent_numbers(make_number, insert, delay=0.6):
    """Deux transactions simultanées : la première calcule son numéro puis tarde à l'enregistrer ; la seconde démarre
    pendant ce délai. Sans verrou, elles obtiennent le même numéro."""
    import threading
    import time

    from app.db import SessionLocal

    out, errors = {}, []

    def run(tag, wait_before, wait_after):
        s = SessionLocal()
        try:
            time.sleep(wait_before)
            n = make_number(s)
            time.sleep(wait_after)
            insert(s, n)
            s.commit()
            out[tag] = n
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))
            s.rollback()
        finally:
            s.close()

    t1 = threading.Thread(target=run, args=("premiere", 0, delay))
    t2 = threading.Thread(target=run, args=("seconde", delay / 3, 0))
    t1.start(), t2.start()
    t1.join(30), t2.join(30)
    assert not errors, errors
    return out


def test_b11_numero_de_reserve_unique_sous_deux_requetes_simultanees(client):
    from app.models import Observation
    from app.services import coordination as co

    a = new_agency(("admin",))
    p = _project(client, a["admin"], "B11-O")
    out = _concurrent_numbers(
        lambda s: co.next_observation_number(s, a["agency_id"], p["id"]),
        lambda s, n: s.add(Observation(agency_id=a["agency_id"], project_id=p["id"], number=n, title=f"Réserve fictive {n}",
                                         observed_at=date.today())))
    assert sorted(out.values()) == [1, 2], out


def test_b11_numero_de_bordereau_unique_sous_deux_requetes_simultanees(client):
    from app.models import Transmittal
    from app.services import coordination as co

    a = new_agency(("admin",))
    p = _project(client, a["admin"], "B11-T")
    out = _concurrent_numbers(
        lambda s: co.next_transmittal_number(s, a["agency_id"]),
        lambda s, n: s.add(Transmittal(agency_id=a["agency_id"], project_id=p["id"], number=n, subject="Envoi fictif")))
    year = date.today().year
    assert sorted(out.values()) == [f"BT-{year}-0001", f"BT-{year}-0002"], out


# ---------------------------------------------------------------- B17 : filtres de la liste des documents et fiches liées
def _bulk_docs(agency_id, project_id, specs):
    """Documents fictifs insérés en bloc, du plus ancien au plus récent : specs = [(tags, linked)]."""
    import uuid
    from datetime import timedelta

    from sqlalchemy import insert

    from app.db import SessionLocal, utcnow
    from app.models import Document

    now = utcnow()
    rows = [{"id": str(uuid.uuid4()), "agency_id": agency_id, "project_id": project_id, "name": f"Doc fictif {i}.pdf",
             "category": "autre", "tags": tags, "linked": linked, "size": 1, "current_version": 1, "confidential": False,
             "text_status": "ok", "status": "travail", "related_ids": [], "classification": {},
             "created_at": now - timedelta(minutes=len(specs) - i), "updated_at": now - timedelta(minutes=len(specs) - i),
             "version": 1, "deleted": False, "dirty": False, "base_version": 0} for i, (tags, linked) in enumerate(specs)]
    with SessionLocal() as s:
        s.execute(insert(Document), rows)
        s.commit()
    return [r["id"] for r in rows]


def test_b17_filtres_de_la_liste_des_documents_avant_la_limite(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "B17-L")
    co = client.post("/api/companies", json={"name": "Entreprise fictive B17"}, headers=h).json()["id"]
    lot = client.post("/api/lots", json={"project_id": p["id"], "code": "09", "name": "Peinture"}, headers=h).json()["id"]
    # les documents cherchés sont les plus anciens : la limite (5) ne doit pas les écarter AVANT le filtre
    ids = _bulk_docs(a["agency_id"], p["id"], [(["plan"], {"company_id": co}), (["plan", "Façade é"], {"lot_id": lot})]
                     + [([], {})] * 8)
    for qs, want in ((f"tag=plan", ids[:2]), ("tag=Façade é", ids[1:2]), (f"company_id={co}", ids[:1]), (f"lot_id={lot}", ids[1:2])):
        r = client.get(f"/api/documents?project_id={p['id']}&limit=5&{qs}", headers=h)
        assert r.status_code == 200, r.text[:200]
        assert sorted(d["id"] for d in r.json()) == sorted(want), qs
    assert len(client.get(f"/api/documents?project_id={p['id']}&limit=5", headers=h).json()) == 5


def test_b17_fiches_client_et_entreprise_documents_lies(client):
    a = new_agency(("admin",))
    h = a["admin"]
    cl = client.post("/api/clients", json={"name": "Client fictif B17"}, headers=h).json()["id"]
    p = _project(client, h, "B17-F", client_id=cl)
    co = client.post("/api/companies", json={"name": "Entreprise fictive B17-F"}, headers=h).json()["id"]
    q = client.post("/api/quotes", json={"project_id": p["id"], "company_name_raw": "Entreprise fictive B17-F"}, headers=h).json()
    client.put(f"/api/quotes/{q['id']}", json={"company_id": co, "version": q["version"]}, headers=h)
    ids = _bulk_docs(a["agency_id"], p["id"], [([], {"client_id": cl}), ([], {"company_id": co}), ([], {"quote_id": q["id"]}),
                                               ([], {}), ([], {"client_id": "autre"})])
    from app.db import SessionLocal
    from app.models import Quote

    with SessionLocal() as s:  # devis lu depuis le document n° 3
        s.get(Quote, q["id"]).document_id = ids[2]
        s.commit()
    rc = client.get(f"/api/clients/{cl}/related", headers=h).json()
    assert [d["id"] for d in rc["documents"]] == [ids[0]]
    re_ = client.get(f"/api/companies/{co}/related", headers=h).json()
    assert sorted(d["id"] for d in re_["documents"]) == sorted([ids[1], ids[2]])


# ---------------------------------------------------------------- B33 bis : nom du PDF d'une facture d'honoraires
def _facture_emise(client, h, code):
    p = _project(client, h, code)
    client.put("/api/agency", json={"siret": "12345678900011", "address": "1 rue Fictive"}, headers=h)
    k = client.post("/api/fee-contracts", json={"project_id": p["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1000}]}, headers=h).json()
    client.post(f"/api/fee-contracts/{k['id']}/sign", json={}, headers=h)
    cl = client.post("/api/clients", json={"name": "MOA fictive"}, headers=h).json()
    client.put(f"/api/projects/{p['id']}", json={"client_id": cl["id"], "version": client.get(f"/api/projects/{p['id']}", headers=h).json()["version"]},
               headers=h)
    inv = client.post("/api/fee-invoices", json={"project_id": p["id"], "contract_id": k["id"], "lines": [{"phase_code": "ESQ", "amount_ht": 1000}]},
                      headers=h).json()
    r = client.post(f"/api/fee-invoices/{inv['id']}/issue", json={}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_b33bis_pdf_de_facture_nom_de_fichier_encode(client):
    from urllib.parse import unquote

    from app.db import SessionLocal
    from app.models import FeeInvoice

    a = new_agency(("admin",))
    h = a["admin"]
    assert client.put("/api/fees/settings", json={"prefix": "HŒ"}, headers=h).status_code == 200  # lettre acceptée par le contrôle
    inv = _facture_emise(client, h, "B33F")
    assert inv["number"].startswith("HŒ"), inv["number"]
    r = client.get(f"/api/fee-invoices/{inv['id']}/pdf", headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF", r.status_code
    cd = r.headers["content-disposition"]
    assert cd.startswith("attachment; ") and unquote(cd.split("filename*=UTF-8''")[1]) == f"{inv['number']}.pdf", cd
    # numéro venu d'ailleurs (poste hors ligne, ancienne version) avec un guillemet et une barre oblique : l'en-tête reste entier
    db = SessionLocal()
    db.get(FeeInvoice, inv["id"]).number = 'F"1/2'
    db.commit()
    db.close()
    cd = client.get(f"/api/fee-invoices/{inv['id']}/pdf", headers=h).headers["content-disposition"]
    assert cd.count('"') == 2 and unquote(cd.split("filename*=UTF-8''")[1]) == "F_1-2.pdf", cd


# ---------------------------------------------------------------- B30 : adresse IP du journal d'activité (décision : administrateurs seulement)
def test_b30_adresse_ip_du_journal_reservee_aux_administrateurs(client):
    a = new_agency(("admin", "member"))
    p = _project(client, a["member"], "B30")
    client.put(f"/api/projects/{p['id']}", json={"name": "Projet B30 modifié", "version": p["version"]}, headers=a["member"])
    adm = client.get(f"/api/history/activity?project_id={p['id']}", headers=a["admin"]).json()["items"]
    assert adm and all("ip" in e for e in adm) and any(e["ip"] for e in adm), adm  # l'administrateur garde l'adresse
    mem = client.get(f"/api/history/activity?project_id={p['id']}", headers=a["member"])
    assert mem.status_code == 200 and mem.json()["items"], mem.text
    assert all(e.get("ip") is None for e in mem.json()["items"]), mem.text[:400]  # adresse absente pour un non-administrateur
    assert {e["id"] for e in mem.json()["items"]} == {e["id"] for e in adm}
    # les autres routes qui lisent ce journal n'exposent pas l'adresse non plus
    for url in ("/api/team/activity/recent", f"/api/team/{a['admin_id']}", "/api/dashboard"):
        r = client.get(url, headers=a["member"])
        assert r.status_code in (200, 404), (url, r.status_code)
        assert '"ip"' not in r.text, url
    exp = client.get("/api/history/activity/export?fmt=csv", headers=a["member"])
    assert exp.status_code == 200 and "testclient" not in exp.content.decode("utf-8-sig")


# ---------------------------------------------------------------- B41 : rapport édité lisible par le seul module d'origine (décision)
def _perms(client, h, uid, modules):
    u = next(x for x in client.get("/api/users", headers=h).json() if x["id"] == uid)
    r = client.put(f"/api/users/{uid}", json={"permissions": {"modules": modules}, "version": u["version"]}, headers=h)
    assert r.status_code == 200, r.text[:300]


def _guest_headers(client, h, pid, **kw):
    r = client.post("/api/invitations", json={"kind": "projet", "label": "MOA fictive", "project_ids": [pid], **kw}, headers=h)
    assert r.status_code == 201, r.text[:300]
    r = client.post("/api/guest/redeem", json={"code": r.json()["code"]})
    assert r.status_code == 200, r.text[:300]
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_b41_rapport_financier_reserve_au_module_finances(client):
    a = new_agency(("admin", "member", "viewer"))
    h = a["admin"]
    p = _project(client, h, "B41")
    rep = client.post("/api/reports", json={"kind": "financier", "fmt": "csv", "project_id": p["id"]}, headers=h)
    assert rep.status_code == 201, rep.text[:300]
    rep = rep.json()
    did = rep["document_id"]
    plan = client.post("/api/documents/upload", data={"project_id": p["id"], "category": "plan"},
                       files={"files": ("plan_b41.txt", b"Plan fictif B41")}, headers=h)
    assert plan.status_code == 201, plan.text[:300]
    _perms(client, h, a["member_id"], {"finances": "none"})  # Documents ouvert, Finances fermé
    m = a["member"]
    docs = client.get(f"/api/documents?project_id={p['id']}", headers=m)
    assert docs.status_code == 200
    ids = {d["id"] for d in (docs.json()["items"] if isinstance(docs.json(), dict) else docs.json())}
    assert did not in ids and len(ids) == 1, ids  # le plan reste listé, le rapport financier non
    for url in (f"/api/documents/{did}", f"/api/documents/{did}/download", f"/api/documents/{did}/download?inline=true",
                f"/api/documents/{did}/text", f"/api/documents/{did}/view", f"/api/documents/{did}/history",
                f"/api/reports/{rep['id']}/download"):
        r = client.get(url, headers=m)
        assert r.status_code in (403, 404), (url, r.status_code)
    assert client.post("/api/documents/export", json={"ids": [did]}, headers=m).status_code in (403, 404)
    assert rep["id"] not in {r["id"] for r in client.get("/api/reports", headers=m).json()}  # « Rapports générés »
    hits = client.get("/api/documents/search?q=financier", headers=m).json()
    assert all(x["document_id"] != did for x in hits), hits
    found = client.get("/api/search", params={"q": "Rapport financier"}, headers=m).json()["results"]
    assert all(x["id"] != did for x in found), found  # recherche transversale
    # la personne qui a le module d'origine garde l'accès (lecteur : Finances en lecture)
    v = a["viewer"]
    assert did in {d["id"] for d in (lambda j: j["items"] if isinstance(j, dict) else j)(
        client.get(f"/api/documents?project_id={p['id']}", headers=v).json())}
    assert client.get(f"/api/documents/{did}/download", headers=v).status_code == 200
    # rapport supprimé de la liste : le document reste protégé (rien n'est effacé)
    assert client.get(f"/api/documents/{did}", headers=h).status_code == 200


def test_b41_telechargement_depuis_l_ecran_rapports_sans_le_module_documents(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "B41R")
    rep = client.post("/api/reports", json={"kind": "financier", "fmt": "csv", "project_id": p["id"]}, headers=h).json()
    assert rep["download_url"] == f"/api/reports/{rep['id']}/download"
    _perms(client, h, a["member_id"], {"documents": "none"})  # Rapports et Finances ouverts, Documents fermé
    m = a["member"]
    listed = {r["id"]: r for r in client.get("/api/reports", headers=m).json()}
    assert rep["id"] in listed
    r = client.get(listed[rep["id"]]["download_url"], headers=m)
    assert r.status_code == 200 and r.content, r.status_code
    assert client.get(f"/api/documents/{rep['document_id']}/download", headers=m).status_code == 403  # Documents fermé : inchangé
    # Rapports ouvert mais module d'origine fermé : refusé
    _perms(client, h, a["member_id"], {"documents": "none", "finances": "none"})
    assert client.get(f"/api/reports/{rep['id']}/download", headers=m).status_code == 403


def test_b41_synthese_existante_et_portail_invite(client):
    from app.db import SessionLocal
    from app.models import Report

    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "B41S")
    old = client.post("/api/reports", json={"kind": "synthese", "fmt": "csv", "project_id": p["id"]}, headers=h).json()
    db = SessionLocal()  # synthèse classée avant la correction : aucune trace des parties reprises
    r = db.get(Report, old["id"])
    r.params = {k: v for k, v in (r.params or {}).items() if k != "modules_inclus"}
    db.commit()
    db.close()
    _perms(client, h, a["member_id"], {"finances": "none"})
    m = a["member"]
    assert client.get(f"/api/documents/{old['document_id']}", headers=m).status_code == 403  # règle la plus sûre
    new = client.post("/api/reports", json={"kind": "synthese", "fmt": "csv", "project_id": p["id"]}, headers=m)
    assert new.status_code == 201, new.text[:300]
    new = new.json()  # éditée sans Finances : n'en reprend rien, lisible par qui n'a pas Finances
    assert client.get(f"/api/documents/{new['document_id']}", headers=m).status_code == 200
    assert {old["id"], new["id"]} & {x["id"] for x in client.get("/api/reports", headers=m).json()} == {new["id"]}
    # portail invité : catégorie « rapport » partagée, mais seul le rapport dont le module est partagé est visible
    fin = client.post("/api/reports", json={"kind": "financier", "fmt": "csv", "project_id": p["id"]}, headers=h).json()
    ch = client.post("/api/reports", json={"kind": "chantier", "fmt": "csv", "project_id": p["id"]}, headers=h).json()
    g = _guest_headers(client, h, p["id"], modules=["fiche", "documents"], doc_categories=["rapport"])
    seen = {d["id"] for d in client.get(f"/api/guest/projects/{p['id']}/documents", headers=g).json()}
    assert ch["document_id"] in seen and fin["document_id"] not in seen and old["document_id"] not in seen, seen
    r = client.get(f"/api/guest/documents/{fin['document_id']}/file", headers=g)
    assert r.status_code in (403, 404), r.status_code


def test_b41_tout_type_de_rapport_a_un_module_d_origine():
    from app.crud import report_modules
    from app.routers.reports import KINDS

    assert all(report_modules(k) for k in KINDS), [k for k in KINDS if not report_modules(k)]


# ---------------------------------------------------------------- S02 (suite) : noms des documents liés à une tâche
def test_s02_tache_ne_divulgue_pas_les_documents_sans_le_module_documents(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "S02A")
    d = client.post("/api/documents/upload", data={"project_id": p["id"]},
                    files={"files": ("Note_confidentielle_S02.txt", b"Texte fictif")}, headers=h)
    assert d.status_code == 201, d.text[:300]
    did = d.json()["documents"][0]["id"]
    act = client.post("/api/actions", json={"project_id": p["id"], "title": "Tâche S02", "document_ids": [did]}, headers=h)
    assert act.status_code == 201, act.text[:300]
    aid = act.json()["id"]
    assert [x["id"] for x in client.get(f"/api/actions/{aid}", headers=a["member"]).json()["documents"]] == [did]
    _perms(client, h, a["member_id"], {"documents": "none"})
    r = client.get(f"/api/actions/{aid}", headers=a["member"])
    assert r.status_code == 200 and r.json()["documents"] == [] and "Note_confidentielle_S02" not in r.text, r.text[:400]


# ---------------------------------------------------------------- B41 (suite) : facture d'honoraires classée dans les documents
def test_b41bis_facture_d_honoraires_reservee_au_module_honoraires(client):
    a = new_agency(("admin", "manager", "member"))
    h = a["admin"]
    inv = _facture_emise(client, h, "B41H")
    did = inv["document_id"]
    pid = inv["project_id"]
    fourn = client.post("/api/documents/upload", data={"project_id": pid, "category": "facture"},
                        files={"files": ("facture_fournisseur_fictive.txt", b"Facture fournisseur fictive")}, headers=h)
    assert fourn.status_code == 201, fourn.text[:300]
    fid = fourn.json()["documents"][0]["id"]
    m = a["member"]  # Documents ouvert, Honoraires fermé (réglage par défaut du rôle)
    lst = (lambda j: j["items"] if isinstance(j, dict) else j)(client.get(f"/api/documents?project_id={pid}", headers=m).json())
    ids = {d["id"] for d in lst}
    assert fid in ids and did not in ids, ids  # la facture d'un fournisseur reste visible, celle de l'agence non
    for url in (f"/api/documents/{did}", f"/api/documents/{did}/download", f"/api/documents/{did}/text", f"/api/documents/{did}/view"):
        assert client.get(url, headers=m).status_code in (403, 404), url
    assert client.post("/api/documents/export", json={"ids": [did]}, headers=m).status_code in (403, 404)
    found = client.get("/api/search", params={"q": inv["number"]}, headers=m).json()["results"]
    assert all(x["id"] != did for x in found), found
    hits = client.get("/api/documents/search", params={"q": "honoraires"}, headers=m).json()
    assert all(x["document_id"] != did for x in hits), hits
    # le module Honoraires ouvert (gestionnaire) garde l'accès
    assert client.get(f"/api/documents/{did}/download", headers=a["manager"]).status_code == 200
    # portail invité : la catégorie « facture » partagée ne montre pas la facture d'honoraires
    g = _guest_headers(client, h, pid, modules=["fiche", "documents"], doc_categories=["facture"])
    seen = {d["id"] for d in client.get(f"/api/guest/projects/{pid}/documents", headers=g).json()}
    assert fid in seen and did not in seen, seen
    assert client.get(f"/api/guest/documents/{did}/file", headers=g).status_code in (403, 404)


# ---------------------------------------------------------------- S02 (suite) : documents liés aux livrables d'une phase de mission
def test_s02_livrables_de_mission_sans_le_module_documents(client):
    a = new_agency(("admin", "manager"))
    h = a["admin"]
    p = _project(client, h, "S02M")
    pro = next(x for x in client.get(f"/api/projects/{p['id']}/phases", headers=h).json()["phases"] if x["code"] == "PRO")
    doc = client.post("/api/documents/upload", files={"files": ("Livrable_confidentiel_S02.txt", b"Texte fictif")}, data={"project_id": p["id"]},
                      headers=h).json()["documents"][0]
    r = client.put(f"/api/mission-phases/{pro['id']}", json={"deliverables": [{"label": "Plans PRO", "document_ids": [doc["id"]]}],
                                                             "version": pro["version"]}, headers=h)
    assert r.status_code == 200 and r.json()["deliverables"][0]["documents"][0]["name"] == "Livrable_confidentiel_S02.txt", r.text[:300]
    _perms(client, h, a["manager_id"], {"documents": "none"})
    m = a["manager"]
    lst = client.get(f"/api/projects/{p['id']}/phases", headers=m)
    assert lst.status_code == 200 and "Livrable_confidentiel_S02" not in lst.text, lst.text[:300]
    ph = next(x for x in lst.json()["phases"] if x["code"] == "PRO")
    assert ph["deliverables"][0]["label"] == "Plans PRO" and ph["deliverables"][0]["documents"] == []  # le livrable reste, sans nom
    r = client.put(f"/api/mission-phases/{pro['id']}", json={"services": "Plans", "version": ph["version"]}, headers=m)
    assert r.status_code == 200 and "Livrable_confidentiel_S02" not in r.text, r.text[:300]
