"""Mission d'audit, cycle 3 : constats de la relecture indépendante du cycle 2.

Chaque test échouait avant la correction du constat qu'il cite (données fictives uniquement)."""
import io
import zipfile
from datetime import date, datetime, timedelta, timezone

from conftest import new_agency


def _project(client, h, code, **kw):
    r = client.post("/api/projects", json={"code": code, "name": f"Projet {code}", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _perms(client, h, uid, modules):
    u = next(x for x in client.get("/api/users", headers=h).json() if x["id"] == uid)
    r = client.put(f"/api/users/{uid}", json={"permissions": {"modules": modules}, "version": u["version"]}, headers=h)
    assert r.status_code == 200, r.text[:300]


# ---------------------------------------------------------------- R01 : fiches client et entreprise, vues agrégées et modules fermés
def _fiches(client, h, agency_id):
    from app.db import SessionLocal
    from app.models import Document

    cl = client.post("/api/clients", json={"name": "Client fictif R01"}, headers=h).json()["id"]
    p = _project(client, h, "R01", client_id=cl)
    co = client.post("/api/companies", json={"name": "Entreprise fictive R01"}, headers=h).json()["id"]
    q = client.post("/api/quotes", json={"project_id": p["id"], "company_id": co, "company_name_raw": "Entreprise fictive R01",
                                         "reference": "DEVIS-SECRET-R01", "declared_ht": 123456.78}, headers=h)
    assert q.status_code == 201, q.text[:300]
    fe = client.post("/api/finance-entries", json={"project_id": p["id"], "company_id": co, "kind": "marche", "label": "Marché SECRET R01",
                                                  "amount_ht": 98765.43, "entry_date": "2026-03-02"}, headers=h)
    assert fe.status_code == 201, fe.text[:300]
    lot = client.post("/api/lots", json={"project_id": p["id"], "code": "02", "name": "Gros œuvre", "company_id": co}, headers=h)
    assert lot.status_code == 201, lot.text[:300]
    docs = []
    for name, linked in (("Courrier_client_R01.txt", {"client_id": cl}), ("Courrier_entreprise_R01.txt", {"company_id": co})):
        d = client.post("/api/documents/upload", data={"project_id": p["id"]}, files={"files": (name, b"Texte fictif")}, headers=h)
        assert d.status_code == 201, d.text[:300]
        docs.append(d.json()["documents"][0]["id"])
        with SessionLocal() as s:
            s.get(Document, docs[-1]).linked = linked
            s.commit()
    start = datetime.now(timezone.utc) + timedelta(days=2)
    ev = client.post("/api/events", json={"title": "Réunion secrète R01", "project_id": p["id"], "start": start.isoformat(),
                                          "end": (start + timedelta(hours=1)).isoformat()}, headers=h)
    assert ev.status_code == 201, ev.text[:300]
    return cl, co, p, docs


def test_r01_fiche_entreprise_et_client_suivent_les_modules(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    cl, co, p, docs = _fiches(client, h, a["agency_id"])
    m = a["member"]
    rel = client.get(f"/api/companies/{co}/related", headers=m).json()  # tous modules ouverts : tout est montré
    assert len(rel["quotes"]) == 1 and len(rel["markets"]) == 1 and len(rel["lots"]) == 1 and [d["id"] for d in rel["documents"]] == [docs[1]]
    rc = client.get(f"/api/clients/{cl}/related", headers=m).json()
    assert [d["id"] for d in rc["documents"]] == [docs[0]] and len(rc["events"]) == 1 and len(rc["projects"]) == 1
    _perms(client, h, a["member_id"], {"devis": "none", "finances": "none", "documents": "none", "agenda": "none"})
    r = client.get(f"/api/companies/{co}/related", headers=m)
    assert r.status_code == 200, r.text[:300]
    body = r.json()
    assert body["quotes"] == [] and body["markets"] == [] and body["documents"] == [], r.text[:400]
    for secret in ("DEVIS-SECRET-R01", "123456.78", "Marché SECRET R01", "98765.43", "Courrier_entreprise_R01"):
        assert secret not in r.text, secret
    assert len(body["lots"]) == 1 and [x["id"] for x in body["projects"]] == [p["id"]]  # lots et projets : module Projets, ouvert
    r = client.get(f"/api/clients/{cl}/related", headers=m)
    assert r.status_code == 200 and r.json()["documents"] == [] and r.json()["events"] == [], r.text[:400]
    assert "Réunion secrète R01" not in r.text and "Courrier_client_R01" not in r.text
    assert len(r.json()["projects"]) == 1
    # un seul module fermé : seule sa section disparaît
    _perms(client, h, a["member_id"], {"finances": "none"})
    body = client.get(f"/api/companies/{co}/related", headers=m).json()
    assert len(body["quotes"]) == 1 and body["markets"] == [] and len(body["documents"]) == 1


def test_r01_fiche_entreprise_rapport_d_un_module_ferme(client):
    """Documents ouverts, Finances fermé : un rapport financier lié à l'entreprise n'apparaît pas (règle B41)."""
    from app.db import SessionLocal
    from app.models import Document

    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "R01B")
    co = client.post("/api/companies", json={"name": "Entreprise fictive R01B"}, headers=h).json()["id"]
    rep = client.post("/api/reports", json={"kind": "financier", "fmt": "csv", "project_id": p["id"]}, headers=h).json()
    with SessionLocal() as s:
        s.get(Document, rep["document_id"]).linked = {"company_id": co}
        s.commit()
    assert [d["id"] for d in client.get(f"/api/companies/{co}/related", headers=a["member"]).json()["documents"]] == [rep["document_id"]]
    _perms(client, h, a["member_id"], {"finances": "none"})
    assert client.get(f"/api/companies/{co}/related", headers=a["member"]).json()["documents"] == []


def test_r01_fiche_projet_compteurs_des_modules_fermes(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    cl, co, p, docs = _fiches(client, h, a["agency_id"])
    m = a["member"]
    counts = client.get(f"/api/projects/{p['id']}/overview", headers=m).json()["counts"]
    assert counts["quotes"] == 1 and counts["documents"] == 2 and counts["events"] == 1
    _perms(client, h, a["member_id"], {"devis": "none", "documents": "none", "agenda": "none", "planning": "none"})
    r = client.get(f"/api/projects/{p['id']}/overview", headers=m)
    assert r.status_code == 200, r.text[:300]
    counts = r.json()["counts"]
    assert counts["quotes"] is None and counts["comparisons"] is None and counts["documents"] is None
    assert counts["events"] is None and counts["tasks"] is None and counts["incidents"] == 0  # Projets : ouvert
    assert r.json()["companies"] == ["Entreprise fictive R01"]  # attributaire du lot (module Projets), pas les devis


def test_r01_chantiers_sans_les_modules_planning_et_agenda(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "R01C", status="chantier")
    t = client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche secrète R01", "start_date": (date.today() - timedelta(days=10)).isoformat(),
                                        "duration_days": 2}, headers=h)
    assert t.status_code == 201, t.text[:300]
    row = next(x for x in client.get("/api/chantiers", headers=a["member"]).json() if x["id"] == p["id"])
    assert row["tasks"] == 1 and row["late_count"] == 1 and row["late"][0]["name"] == "Tâche secrète R01"
    _perms(client, h, a["member_id"], {"planning": "none"})
    r = client.get("/api/chantiers", headers=a["member"])
    assert r.status_code == 200 and "Tâche secrète R01" not in r.text, r.text[:300]
    row = next(x for x in r.json() if x["id"] == p["id"])
    assert row["tasks"] is None and row["late_count"] is None and row["late"] == [] and row["upcoming"] == []


def test_r01_controle_financier_sans_le_module_devis(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "R01F")
    q = client.post("/api/quotes", json={"project_id": p["id"], "company_name_raw": "Entreprise fictive R01F", "declared_ht": 77777.77},
                    headers=h).json()
    fe = client.post("/api/finance-entries", json={"project_id": p["id"], "kind": "marche", "label": "Marché R01F", "amount_ht": 70000,
                                                  "entry_date": "2026-03-02", "quote_id": q["id"]}, headers=h)
    assert fe.status_code == 201, fe.text[:300]
    codes = lambda: [x["code"] for x in client.get(f"/api/finances/control?project_id={p['id']}", headers=a["member"]).json()["alerts"]]  # noqa: E731
    assert "ecart_devis_marche" in codes()  # montant du devis retenu cité dans l'alerte
    _perms(client, h, a["member_id"], {"devis": "none"})
    r = client.get(f"/api/finances/control?project_id={p['id']}", headers=a["member"])
    assert r.status_code == 200, r.text[:300]
    assert "ecart_devis_marche" not in codes() and "777,77" not in r.text, r.text[:500]


def test_r01_commentaires_d_un_rapport_d_un_module_ferme(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "R01K")
    rep = client.post("/api/reports", json={"kind": "financier", "fmt": "csv", "project_id": p["id"]}, headers=h).json()
    c = client.post("/api/comments", json={"entity": "documents", "entity_id": rep["document_id"], "body": "Remarque secrète R01"}, headers=h)
    assert c.status_code == 201, c.text[:300]
    assert client.get(f"/api/comments?entity=documents&entity_id={rep['document_id']}", headers=a["member"]).status_code == 200
    _perms(client, h, a["member_id"], {"finances": "none"})
    r = client.get(f"/api/comments?entity=documents&entity_id={rep['document_id']}", headers=a["member"])
    assert r.status_code == 403 and "Remarque secrète R01" not in r.text, r.text[:300]


# ---------------------------------------------------------------- R02 : archive dont un fichier a une somme de contrôle fausse
def _zip_crc_faux() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("CR_valide_R02.txt", "Compte rendu fictif valide.")
        z.writestr("note_R02.txt", "Contenu de test " * 50)
    raw = bytearray(buf.getvalue())
    i = raw.find(b"Contenu de test")
    raw[i] = ord("X")  # données modifiées après coup : CRC-32 faux
    return bytes(raw)


def test_r02_zip_crc_faux_documents_refuse_sans_rien_enregistrer(app):
    from fastapi.testclient import TestClient

    a = new_agency(("admin",))
    h = a["admin"]
    with TestClient(app, raise_server_exceptions=False) as c:
        p = _project(c, h, "R02D")
        r = c.post("/api/documents/upload", files={"files": ("Lot_R02.zip", _zip_crc_faux())}, data={"project_id": p["id"]}, headers=h)
        assert r.status_code == 422, (r.status_code, r.text[:300])
        assert "Lot_R02.zip" in r.json()["detail"] and "Aucun fichier n'a été enregistré" in r.json()["detail"], r.text[:300]
        assert c.get(f"/api/documents?project_id={p['id']}", headers=h).json() == []


def test_r02_zip_crc_faux_devis_refuse_sans_rien_enregistrer(app):
    from fastapi.testclient import TestClient

    a = new_agency(("admin",))
    h = a["admin"]
    with TestClient(app, raise_server_exceptions=False) as c:
        p = _project(c, h, "R02Q")
        r = c.post("/api/quotes/import", files={"files": ("Devis_R02.zip", _zip_crc_faux())}, data={"project_id": p["id"]}, headers=h)
        assert r.status_code == 422, (r.status_code, r.text[:300])
        assert r.json()["detail"].startswith("Archive ZIP invalide"), r.text[:300]
        assert c.get(f"/api/quotes?project_id={p['id']}", headers=h).json() == []
        assert c.get(f"/api/documents?project_id={p['id']}", headers=h).json() == []


def _zip_chiffre(nested: bool = False) -> bytes:
    """Archive dont le fichier porte le drapeau « chiffré » (bit 0) : zipfile refuse de l'ouvrir sans mot de passe."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("note_R02C.txt", "Contenu fictif " * 20)
    raw = bytearray(buf.getvalue())
    raw[raw.find(b"PK\x03\x04") + 6] |= 1
    raw[raw.find(b"PK\x01\x02") + 8] |= 1
    if not nested:
        return bytes(raw)
    out = io.BytesIO()  # la même archive chiffrée, incluse dans une archive ordinaire
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("interne.zip", bytes(raw))
    return out.getvalue()


def test_r02_zip_chiffre_refuse_par_une_422_sans_rien_enregistrer(app):
    """Revue indépendante (phase 2) : un fichier chiffré (ou compressé par une méthode non gérée) levait RuntimeError
    (NotImplementedError) et répondait par une erreur 500, au premier niveau comme dans une archive incluse."""
    from fastapi.testclient import TestClient

    a = new_agency(("admin",))
    h = a["admin"]
    with TestClient(app, raise_server_exceptions=False) as c:
        p = _project(c, h, "R02C")
        for nested in (False, True):
            r = c.post("/api/documents/upload", files={"files": ("Lot_R02C.zip", _zip_chiffre(nested))}, data={"project_id": p["id"]}, headers=h)
            assert r.status_code == 422, (nested, r.status_code, r.text[:300])
            assert "mot de passe" in r.json()["detail"] and "Aucun fichier n'a été enregistré" in r.json()["detail"], r.text[:300]
            q = c.post("/api/quotes/import", files={"files": ("Devis_R02C.zip", _zip_chiffre(nested))}, data={"project_id": p["id"]}, headers=h)
            assert q.status_code == 422, (nested, q.status_code, q.text[:300])
            assert q.json()["detail"].startswith("Archive ZIP invalide") and "mot de passe" in q.json()["detail"], q.text[:300]
        assert c.get(f"/api/documents?project_id={p['id']}", headers=h).json() == []
        assert c.get(f"/api/quotes?project_id={p['id']}", headers=h).json() == []


# ---------------------------------------------------------------- R03 : cycle de dépendances sans lien avec la tâche décalée
def _cycle_tasks(agency_id, project_id):
    from app.db import SessionLocal
    from app.models import Task

    with SessionLocal() as s:
        ta = Task(agency_id=agency_id, project_id=project_id, name="A en cycle", start_date=date(2026, 3, 2), duration_days=2, version=1)
        tb = Task(agency_id=agency_id, project_id=project_id, name="B en cycle", start_date=date(2026, 3, 4), duration_days=2, version=1)
        tc = Task(agency_id=agency_id, project_id=project_id, name="C indépendante", start_date=date(2026, 3, 2), duration_days=3, version=1)
        td = Task(agency_id=agency_id, project_id=project_id, name="D après C", start_date=date(2026, 3, 5), duration_days=2, version=1)
        s.add_all([ta, tb, tc, td])
        s.flush()
        ta.depends_on, tb.depends_on, td.depends_on = [tb.id], [ta.id], [tc.id]  # cycle ancien, enregistré avant le contrôle B20
        s.commit()
        return ta.id, tb.id, tc.id, td.id


def _proposal(agency_id, project_id, task_id, to, source="meteo"):
    from app.db import SessionLocal
    from app.models import Proposal

    with SessionLocal() as s:
        p = Proposal(agency_id=agency_id, project_id=project_id, source=source, kind="decaler_tache", target_id=task_id,
                     payload={"from": "2026-03-02", "to": to}, reason="Météo défavorable (fictif).", status="en_attente", version=1)
        s.add(p)
        s.commit()
        return p.id


def test_r03_cycle_sans_lien_ne_bloque_pas_le_decalage(client):
    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R03")
    ta, tb, tc, td = _cycle_tasks(a["agency_id"], p["id"])
    # proposition météo acceptée pour la tâche C : son successeur D suit, le cycle A ↔ B n'est pas concerné
    r = client.post(f"/api/proposals/{_proposal(a['agency_id'], p['id'], tc, '2026-03-09')}/accept", headers=h)
    assert r.status_code == 200, r.text[:300]
    assert r.json()["moved_tasks"] == ["C indépendante", "D après C"]
    tasks = {t["id"]: t for t in client.get(f"/api/tasks?project_id={p['id']}", headers=h).json()}
    assert tasks[tc]["start_date"] == "2026-03-09" and tasks[td]["start_date"] == "2026-03-12"
    assert tasks[ta]["start_date"] == "2026-03-02" and tasks[tb]["start_date"] == "2026-03-04"  # le cycle n'a pas bougé
    # tâche prise dans le cycle : le décalage reste refusé, rien n'est modifié
    r = client.post(f"/api/proposals/{_proposal(a['agency_id'], p['id'], ta, '2026-03-20')}/accept", headers=h)
    # le message nomme la tâche où le cycle est détecté (A ou B selon l'ordre de lecture de la base)
    assert r.status_code == 409 and ("A en cycle" in r.json()["detail"] or "B en cycle" in r.json()["detail"]), r.text[:300]
    assert client.get(f"/api/tasks/{ta}", headers=h).json()["start_date"] == "2026-03-02"


def test_r03_successeur_atteignable_dans_un_cycle_refuse(client):
    from app.db import SessionLocal
    from app.models import Task

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R03B")
    ta, tb, tc, td = _cycle_tasks(a["agency_id"], p["id"])
    with SessionLocal() as s:  # A dépend aussi de D : le cycle A ↔ B devient atteignable depuis C (C → D → A)
        s.get(Task, ta).depends_on = [tb, td]
        s.commit()
    r = client.post(f"/api/proposals/{_proposal(a['agency_id'], p['id'], tc, '2026-03-09', source='planning')}/accept", headers=h)
    assert r.status_code == 409, r.text[:300]
    assert client.get(f"/api/tasks/{tc}", headers=h).json()["start_date"] == "2026-03-02"


# ---------------------------------------------------------------- R04 : couche d'annotations enregistrée avant B31
def test_r04_annotation_ajoutee_a_une_couche_ancienne_mal_formee(client):
    from app.db import SessionLocal
    from app.models import GeoLayer

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R04")
    layer = client.post(f"/api/projects/{p['id']}/geo/annotations", headers=h).json()
    old_bad = {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": []}, "properties": {"label": "Ancien"}}
    old_ok = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-1.5, 47.2]}, "properties": {"label": "Valide"}}
    with SessionLocal() as s:  # donnée enregistrée avant la correction B31
        l = s.get(GeoLayer, layer["id"])
        l.data = {"type": "FeatureCollection", "features": [old_bad, old_ok]}
        l.version += 1
        s.commit()
    cur = client.get(f"/api/projects/{p['id']}/geo/layers", headers=h).json()[0]
    new = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-1.56, 47.25]}, "properties": {"label": "Nouveau"}}
    # comme Terrain.tsx : toute la couche est renvoyée, avec le nouvel élément à la fin
    fc = {**cur["data"], "features": [*cur["data"]["features"], new]}
    r = client.put(f"/api/geo/layers/{layer['id']}", json={"data": fc, "version": cur["version"]}, headers=h)
    assert r.status_code == 200, r.text[:300]
    assert [f["properties"]["label"] for f in r.json()["data"]["features"]] == ["Ancien", "Valide", "Nouveau"]  # rien n'est perdu
    assert r.json()["bounds"] == [-1.56, 47.2, -1.5, 47.25]  # emprise calculée sur les géométries exploitables
    # un nouvel élément invalide reste refusé, de même qu'un élément ancien modifié en géométrie invalide
    cur = r.json()
    bad_new = {"type": "Feature", "geometry": {"type": "Point", "coordinates": ["x", 1]}, "properties": {"label": "Faux"}}
    r = client.put(f"/api/geo/layers/{layer['id']}", json={"data": {**cur["data"], "features": [*cur["data"]["features"], bad_new]},
                                                        "version": cur["version"]}, headers=h)
    assert r.status_code == 422 and "n° 4" in r.json()["detail"], r.text[:300]
    changed = {**old_bad, "properties": {"label": "Ancien modifié"}}
    r = client.put(f"/api/geo/layers/{layer['id']}", json={"data": {**cur["data"], "features": [changed, *cur["data"]["features"][1:]]},
                                                        "version": cur["version"]}, headers=h)
    assert r.status_code == 422 and "n° 1" in r.json()["detail"], r.text[:300]


# ---------------------------------------------------------------- R05 : coordonnées géocodées sans changer la version de la fiche
def test_r05_lecture_de_la_meteo_ne_provoque_pas_de_conflit(client, monkeypatch):
    from test_mission_cycle2 import _mock_weather

    a = new_agency(("admin", "member"))
    p = _project(client, a["admin"], "R05", address="5 rue Fictive", city="Testville")
    _mock_weather(monkeypatch)
    assert client.get(f"/api/projects/{p['id']}/weather", headers=a["member"]).status_code == 200
    after = client.get(f"/api/projects/{p['id']}", headers=a["admin"]).json()
    assert (after["latitude"], after["longitude"]) == (47.21, -1.55)  # coordonnées enregistrées (donnée dérivée)
    assert after["version"] == p["version"]
    # la fiche projet restée ouverte sur l'autre poste s'enregistre sans faux conflit
    r = client.put(f"/api/projects/{p['id']}", json={"name": "Projet R05 renommé", "version": p["version"]}, headers=a["admin"])
    assert r.status_code == 200, r.text[:300]
    assert (r.json()["latitude"], r.json()["longitude"]) == (47.21, -1.55)  # et sans effacer les coordonnées lues
    hist = client.get(f"/api/history/activity?entity_id={p['id']}", headers=a["admin"]).json()["items"]
    assert any("latitude" in (e.get("changes") or {}) for e in hist), hist  # journalisé
    from app.db import SessionLocal
    from app.models import ChangeLog

    with SessionLocal() as s:  # trace de synchronisation conservée
        logs = s.query(ChangeLog).filter(ChangeLog.entity_id == p["id"]).all()
        assert any("latitude" in (c.changes or {}) for c in logs)


# ---------------------------------------------------------------- R06 : génération d'un rapport sans le module Documents
def test_r06_generation_et_telechargement_sans_le_module_documents(client):
    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "R06")
    _perms(client, h, a["member_id"], {"documents": "none"})
    m = a["member"]
    rep = client.post("/api/reports", json={"kind": "chantier", "fmt": "csv", "project_id": p["id"]}, headers=m)
    assert rep.status_code == 201, rep.text[:300]
    rep = rep.json()
    r = client.get(rep["download_url"], headers=m)
    assert r.status_code == 200 and r.content
    assert client.get(f"/api/documents/{rep['document_id']}", headers=m).status_code == 403  # Documents fermé : inchangé


# ---------------------------------------------------------------- R07 : rapport sans type (NULL) — liste (SQL) et accès direct (Python) alignés
def test_r07_rapport_sans_type_meme_regle_en_liste_et_en_acces_direct():
    """La colonne reports.kind est déclarée NOT NULL (modèle et migration 0001) : une fiche sans type ne peut venir que d'une
    base modifiée à la main. La règle est vérifiée sur une base en mémoire dont la colonne accepte NULL, avec les fonctions
    mêmes de l'application : type inconnu → lisible seulement par une personne à qui aucun module n'est fermé."""
    from types import SimpleNamespace

    import pytest
    from fastapi import HTTPException
    from sqlalchemy import MetaData, create_engine, insert
    from sqlalchemy.orm import Session

    from app.crud import check_report_access, closed_modules, without_hidden_reports
    from app.db import utcnow
    from app.models import Document, FeeInvoice, Report

    md = MetaData()
    for model in (Report, Document, FeeInvoice):
        model.__table__.to_metadata(md)
    md.tables["reports"].c.kind.nullable = True
    eng = create_engine("sqlite://")
    md.create_all(eng)
    now = utcnow()
    base = {"agency_id": "ag-r07", "title": "Rapport fictif", "fmt": "csv", "params": {}, "created_at": now, "updated_at": now,
            "version": 1, "deleted": False, "dirty": False, "base_version": 0}
    member = SimpleNamespace(role="member", permissions={})  # Commercial, Honoraires, Coûts fermés par défaut
    admin = SimpleNamespace(role="admin", permissions={})
    assert closed_modules(member) and not closed_modules(admin)
    with Session(eng) as s:
        s.execute(insert(md.tables["reports"]), [{**base, "id": "r-null", "kind": None, "document_id": "d-null"},
                                                 {**base, "id": "r-chantier", "kind": "chantier", "document_id": "d-chantier"}])
        s.execute(insert(md.tables["documents"]), [{"id": d, "agency_id": "ag-r07", "name": d, "created_at": now, "updated_at": now,
                                                    "version": 1, "deleted": False, "dirty": False, "base_version": 0}
                                                   for d in ("d-null", "d-chantier")])
        s.commit()

        def listed(model, user):
            q = s.query(model.id).filter(model.agency_id == "ag-r07")
            return {i for (i,) in without_hidden_reports(s, q, model, "ag-r07", closed_modules(user))}

        assert listed(Report, admin) == {"r-null", "r-chantier"} and listed(Document, admin) == {"d-null", "d-chantier"}
        assert listed(Report, member) == {"r-chantier"}  # liste des rapports
        assert listed(Document, member) == {"d-chantier"}  # liste des documents (rapport classé)
        rep, doc = s.get(Report, "r-null"), s.get(Document, "d-null")
        for obj in (rep, doc):  # accès direct : même décision que la liste
            check_report_access(s, admin, obj)
            with pytest.raises(HTTPException) as exc:
                check_report_access(s, member, obj)
            assert exc.value.status_code == 403
        check_report_access(s, member, s.get(Report, "r-chantier"))


# ---------------------------------------------------------------- R08 : commentaires d'une tâche, d'une action, d'un rendez-vous ou d'un bordereau
def test_r08_commentaires_suivent_le_module_de_l_element(client):
    """Les commentaires passent par /api/comments (module Équipe) : sans contrôle propre, un membre sans Planning, Agenda
    ou Documents lisait et écrivait les commentaires d'une tâche, d'une action, d'un rendez-vous ou d'un bordereau."""
    a = new_agency(("admin", "member"))
    h, m = a["admin"], a["member"]
    p = _project(client, h, "R08")
    today = date.today()
    task = client.post("/api/tasks", json={"project_id": p["id"], "name": "Tâche R08", "start_date": today.isoformat(), "duration_days": 2},
                       headers=h).json()["id"]
    action = client.post("/api/actions", json={"project_id": p["id"], "title": "Action R08", "responsible_id": a["member_id"]}, headers=h).json()["id"]
    start = datetime.now(timezone.utc) + timedelta(days=2)
    event = client.post("/api/events", json={"title": "Rendez-vous R08", "project_id": p["id"], "start": start.isoformat(),
                                             "end": (start + timedelta(hours=1)).isoformat()}, headers=h).json()["event"]["id"]
    doc = client.post("/api/documents/upload", data={"project_id": p["id"]}, files={"files": ("Plan_R08.txt", b"Texte fictif")},
                      headers=h).json()["documents"][0]
    tr = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "Envoi R08", "items": [{"document_id": doc["id"]}],
                                               "recipients": [{"user_id": a["member_id"]}]}, headers=h)
    assert tr.status_code == 201, tr.text[:300]
    targets = {"tasks": (task, "planning"), "actions": (action, "planning"), "events": (event, "agenda"),
               "transmittals": (tr.json()["id"], "documents")}
    for entity, (eid, _) in targets.items():
        r = client.post("/api/comments", json={"entity": entity, "entity_id": eid, "body": f"Note secrète {entity} R08"}, headers=h)
        assert r.status_code == 201, (entity, r.text[:300])
        assert client.get(f"/api/comments?entity={entity}&entity_id={eid}", headers=m).status_code == 200, entity  # modules ouverts
    _perms(client, h, a["member_id"], {"planning": "none", "agenda": "none", "documents": "none"})
    for entity, (eid, module) in targets.items():
        r = client.get(f"/api/comments?entity={entity}&entity_id={eid}", headers=m)
        assert r.status_code == 403, (entity, module, r.status_code, r.text[:200])
        assert f"Note secrète {entity}" not in r.text
        w = client.post("/api/comments", json={"entity": entity, "entity_id": eid, "body": "Réponse R08"}, headers=m)
        assert w.status_code == 403, (entity, w.status_code)
    # un seul module fermé : seuls ses éléments sont refusés
    _perms(client, h, a["member_id"], {"agenda": "none"})
    assert client.get(f"/api/comments?entity=tasks&entity_id={task}", headers=m).status_code == 200
    assert client.get(f"/api/comments?entity=events&entity_id={event}", headers=m).status_code == 403


def test_r08_commentaires_d_une_reserve_d_un_point_ou_d_un_projet_suivent_le_module_projets(client):
    """Revue indépendante (phase 2) : /api/observations, /api/meeting-points et /api/projects/{id} relèvent du module
    Projets ; sans contrôle propre, un membre dont ce module est fermé lisait et écrivait leurs commentaires."""
    a = new_agency(("admin", "member"))
    h, m = a["admin"], a["member"]
    p = _project(client, h, "R08B")
    obs = client.post("/api/observations", json={"project_id": p["id"], "title": "Réserve R08B"}, headers=h)
    assert obs.status_code == 201, obs.text[:300]
    targets = {"observations": obs.json()["id"], "projects": p["id"]}
    for entity, eid in targets.items():
        r = client.post("/api/comments", json={"entity": entity, "entity_id": eid, "body": f"Note secrète {entity} R08B"}, headers=h)
        assert r.status_code == 201, (entity, r.text[:300])
        assert client.get(f"/api/comments?entity={entity}&entity_id={eid}", headers=m).status_code == 200, entity
    _perms(client, h, a["member_id"], {"projets": "none"})
    assert client.get("/api/observations", headers=m).status_code == 403  # la route du module elle-même
    for entity, eid in targets.items():
        r = client.get(f"/api/comments?entity={entity}&entity_id={eid}", headers=m)
        assert r.status_code == 403, (entity, r.status_code, r.text[:200])
        assert f"Note secrète {entity}" not in r.text
        w = client.post("/api/comments", json={"entity": entity, "entity_id": eid, "body": "Réponse R08B"}, headers=m)
        assert w.status_code == 403, (entity, w.status_code)


# ---------------------------------------------------------------- R09 : comptes rendus partagés aux invités qui ont la fiche
def test_r09_compte_rendu_partage_visible_de_l_invite_qui_a_la_fiche(client):
    """Décision du propriétaire (« Rouvrir comptes rendus ») : la règle B41 rendait les comptes rendus de réunion
    invisibles de tout invité (un invité n'a jamais le module Agenda), même partagés par l'agence. Un compte rendu
    partagé redevient visible de l'invité qui a la fiche du projet ; analyses de devis et rapports financiers restent
    réservés à l'agence, comme une synthèse qui reprend les devis ou les finances (règle B41, inchangée)."""
    import sys

    sys.path.insert(0, __import__("os").path.dirname(__file__))
    from test_mission_cycle2 import _guest_headers

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R09")
    start = datetime.now(timezone.utc) + timedelta(days=1)
    ev = client.post("/api/events", json={"title": "Réunion de chantier R09", "kind": "reunion_chantier", "project_id": p["id"],
                                          "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat()}, headers=h)
    assert ev.status_code == 201, ev.text[:300]
    rep = {}
    for kind in ("compte_rendu", "financier", "synthese", "chantier"):
        extra = {"event_id": ev.json()["event"]["id"], "fmt": "docx"} if kind == "compte_rendu" else {"fmt": "csv"}
        r = client.post("/api/reports", json={"kind": kind, "project_id": p["id"], **extra}, headers=h)
        assert r.status_code == 201, (kind, r.text[:300])
        rep[kind] = r.json()["document_id"]
    avec_fiche = _guest_headers(client, h, p["id"], modules=["fiche", "documents"], doc_categories=["rapport"], can_download=True)
    seen = {d["id"] for d in client.get(f"/api/guest/projects/{p['id']}/documents", headers=avec_fiche).json()}
    assert rep["compte_rendu"] in seen and rep["chantier"] in seen, seen
    assert rep["financier"] not in seen and rep["synthese"] not in seen, seen
    assert client.get(f"/api/guest/documents/{rep['compte_rendu']}/file", headers=avec_fiche).status_code == 200
    assert client.get(f"/api/guest/documents/{rep['financier']}/file", headers=avec_fiche).status_code in (403, 404)
    sans_fiche = _guest_headers(client, h, p["id"], modules=["documents"], doc_categories=["rapport"])
    seen = {d["id"] for d in client.get(f"/api/guest/projects/{p['id']}/documents", headers=sans_fiche).json()}
    assert rep["compte_rendu"] not in seen and rep["chantier"] not in seen, seen


# ---------------------------------------------------------------- R05 (suite) : la synchronisation apporte les coordonnées
def test_r05_poste_a_jour_recoit_les_coordonnees_enregistrees_sans_changement_de_version(client):
    """Le serveur enregistre les coordonnées géocodées sans changer la version de la fiche (pas de faux conflit).
    Un poste déjà synchronisé ignorait alors le changement (« même version ») : la fiche n'y avait jamais ses
    coordonnées. À version égale et sans modification locale en attente, les données du serveur s'appliquent ;
    une modification locale en attente reste, elle, protégée."""
    from app.db import SessionLocal
    from app.models import Project
    from app.services.sync import SyncClient, row_payload

    a = new_agency(("admin",))
    p = _project(client, a["admin"], "R05S", address="5 rue Fictive", city="Testville", budget_initial=1234.56)
    with SessionLocal() as db:
        obj = db.get(Project, p["id"])
        serveur = {**row_payload(obj), "latitude": 47.21, "longitude": -1.55}
        ch = {"entity": "projects", "id": obj.id, "version": obj.version, "data": serveur}
        obj.dirty, obj.base_version = False, obj.version  # poste à jour, rien en attente
        db.commit()
        sc = SyncClient(db, obj.agency_id)
        assert sc._apply(ch) == "applied"
        db.commit()
        obj = db.get(Project, p["id"])
        assert (obj.latitude, obj.longitude) == (47.21, -1.55) and obj.version == ch["version"] and not obj.dirty
        db.expire_all()  # relu de la base : dates et montants dans leur type, pas les valeurs brutes reçues
        assert sc._apply(ch) == "skipped"  # reçu une seconde fois : rien à faire (revue : faux écarts dates / décimaux)
        assert sc._apply({**ch, "data": {**serveur}}) == "skipped"
        obj.name, obj.dirty = "Renommé sur le poste, pas encore envoyé", True
        db.commit()
        ch2 = {**ch, "data": {**serveur, "latitude": 48.0}}
        sc._apply(ch2)
        db.commit()
        obj = db.get(Project, p["id"])
        assert obj.name == "Renommé sur le poste, pas encore envoyé" and obj.latitude == 47.21 and obj.dirty


# ---------------------------------------------------------------- R09 (suite) : un compte rendu ne nomme pas les pièces confidentielles
def test_r09_compte_rendu_ne_liste_pas_les_documents_confidentiels(client):
    """Revue indépendante : le compte rendu listait le nom de chaque document associé à la réunion, confidentiels
    compris ; partagé aux invités, il les leur révélait. Seuls les documents non confidentiels du projet de la réunion
    sont nommés ; les autres sont comptés."""
    from datetime import datetime, timedelta, timezone

    from app.db import SessionLocal
    from app.models import Event, User
    from app.routers.reports import blocks_cr

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R09C")
    ids = []
    for nom, conf in (("Plan_de_masse_R09.txt", "false"), ("Analyse_offres_confidentielle_R09.txt", "true")):
        r = client.post("/api/documents/upload", data={"project_id": p["id"], "confidential": conf},
                        files={"files": (nom, b"Texte fictif")}, headers=h)
        assert r.status_code == 201, r.text[:300]
        ids.append(r.json()["documents"][0]["id"])
    autre = _project(client, h, "R09D")  # pièce d'un autre projet, non confidentielle (revue indépendante n° 2)
    r = client.post("/api/documents/upload", data={"project_id": autre["id"]},
                    files={"files": ("Pièce_autre_projet_R09.txt", b"Texte fictif")}, headers=h)
    assert r.status_code == 201, r.text[:300]
    ids.append(r.json()["documents"][0]["id"])
    start = datetime.now(timezone.utc) + timedelta(days=1)
    ev = client.post("/api/events", json={"title": "Réunion R09C", "kind": "reunion_chantier", "project_id": p["id"],
                                          "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(),
                                          "document_ids": ids}, headers=h)
    assert ev.status_code == 201, ev.text[:300]
    with SessionLocal() as db:
        e = db.get(Event, ev.json()["event"]["id"])
        user = db.query(User).filter(User.agency_id == e.agency_id).first()
        texte = repr(blocks_cr(db, user, e))
    assert "Plan_de_masse_R09" in texte and "Analyse_offres_confidentielle_R09" not in texte, texte
    assert "Pièce_autre_projet_R09" not in texte, texte
    assert "2 documents non nommés" in texte, texte  # leur nombre est indiqué, sans leur nom


# ---------------------------------------------------------------- R10 : budget initial masqué pour les invités
def test_r10_rapports_partages_sans_budget_initial_pour_les_invites(client):
    """Décision du propriétaire (« Masquer pour invités ») : le rapport de chantier et la synthèse indiquent le
    « Budget initial », que la fiche du portail invité n'affiche pas. L'agence garde le rapport complet ; l'invité
    reçoit, à l'édition, une version sans ce montant. Un rapport édité avant cette règle n'a pas de version pour
    invités : il ne leur est plus montré (le rééditer le rend partageable)."""
    import io
    import zipfile

    import openpyxl

    from test_mission_cycle2 import _guest_headers

    from app.db import SessionLocal
    from app.models import Report
    from app.services.backup import create_backup

    a = new_agency(("admin", "member"))
    h = a["admin"]
    p = _project(client, h, "R10", budget_initial=987654.32)
    # synthèse partageable : éditée sans les modules Devis ni Finances (sinon réservée à l'agence, règle B41)
    _perms(client, h, a["member_id"], {"devis": "none", "finances": "none"})
    rep = {}
    for kind, fmt, qui in (("chantier", "xlsx", h), ("synthese", "xlsx", a["member"]), ("chantier", "pdf", h)):
        r = client.post("/api/reports", json={"kind": kind, "fmt": fmt, "project_id": p["id"]}, headers=qui)
        assert r.status_code == 201, r.text[:300]
        rep[(kind, fmt)] = r.json()
    def texte_xlsx(contenu):
        wb = openpyxl.load_workbook(io.BytesIO(contenu), read_only=True)
        return " ".join(str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c is not None)

    agence = texte_xlsx(client.get(rep[("chantier", "xlsx")]["download_url"], headers=h).content)
    assert "Budget initial" in agence and "987" in agence  # l'agence garde le rapport complet
    g = _guest_headers(client, h, p["id"], modules=["fiche", "documents"], doc_categories=["rapport"], can_download=True)
    seen = {d["id"] for d in client.get(f"/api/guest/projects/{p['id']}/documents", headers=g).json()}
    for key in (("chantier", "xlsx"), ("synthese", "xlsx")):
        did = rep[key]["document_id"]
        assert did in seen, key
        r = client.get(f"/api/guest/documents/{did}/file", headers=g)
        assert r.status_code == 200, (key, r.status_code)
        texte = texte_xlsx(r.content)
        assert "Budget initial" not in texte and "987" not in texte, (key, texte[:400])
        assert "Lots et entreprises" in texte or "Planning" in texte  # le reste du rapport est là
    pdf = rep[("chantier", "pdf")]["document_id"]
    assert client.get(f"/api/guest/documents/{pdf}/pages", headers=g).json()["pages"] >= 1
    assert client.get(f"/api/guest/documents/{pdf}/page/1", headers=g).status_code == 200

    def texte_pdf(contenu):
        import pypdfium2

        doc = pypdfium2.PdfDocument(contenu)
        return " ".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))

    # le PDF servi à l'invité est la version sans budget (témoin : le PDF de l'agence l'indique)
    assert "Budget initial" in texte_pdf(client.get(rep[("chantier", "pdf")]["download_url"], headers=h).content)
    texte = texte_pdf(client.get(f"/api/guest/documents/{pdf}/file", headers=g).content)
    assert "Budget initial" not in texte and "987" not in texte and "Planning" in texte, texte[:300]
    # la sauvegarde emporte la version pour invités
    with SessionLocal() as db:
        r = db.query(Report).filter(Report.document_id == rep[("chantier", "xlsx")]["document_id"]).one()
        sha = (r.params or {}).get("version_invites", {}).get("sha256")
        assert sha
        data, _ = create_backup(db, r.agency_id)
        assert any(n.endswith(f"/{sha}") for n in zipfile.ZipFile(io.BytesIO(data)).namelist())
        # rapport édité avant la règle : pas de version pour invités → plus montré aux invités
        r.params = {k: v for k, v in (r.params or {}).items() if k != "version_invites"}
        db.commit()
    ancien = rep[("chantier", "xlsx")]["document_id"]
    assert ancien not in {d["id"] for d in client.get(f"/api/guest/projects/{p['id']}/documents", headers=g).json()}
    assert client.get(f"/api/guest/documents/{ancien}/file", headers=g).status_code in (403, 404)


def test_r10_version_pour_invites_suit_le_document(client):
    """Revue de R10 : la version sans budget est cherchée par document (rapport déplacé dans un autre projet), un rapport
    qui a reçu une nouvelle version n'est plus montré aux invités, un document marqué dont la fiche du rapport manque
    (synchronisation en cours) non plus ; la suppression définitive efface aussi la version pour invités ; le fichier
    passe par la synchronisation (dépôt contrôlé par empreinte, relecture)."""
    import hashlib
    import io

    import openpyxl

    from test_mission_cycle2 import _guest_headers

    from app.db import SessionLocal
    from app.models import Report
    from app.services import storage

    def texte_xlsx(contenu):
        wb = openpyxl.load_workbook(io.BytesIO(contenu), read_only=True)
        return " ".join(str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c is not None)

    a = new_agency(("admin",))
    h = a["admin"]
    pa = _project(client, h, "R10A", budget_initial=555444.33)
    pb = _project(client, h, "R10B")
    reps = [client.post("/api/reports", json={"kind": "chantier", "fmt": "xlsx", "project_id": pa["id"]}, headers=h).json()
            for _ in range(3)]
    # 4e rapport au contenu distinct (avancement modifié) : sa version pour invités n'est partagée par aucun autre
    v = client.get(f"/api/projects/{pa['id']}", headers=h).json()["version"]
    assert client.put(f"/api/projects/{pa['id']}", json={"progress": 37, "version": v}, headers=h).status_code == 200
    reps.append(client.post("/api/reports", json={"kind": "chantier", "fmt": "xlsx", "project_id": pa["id"]}, headers=h).json())
    d_move, d_v2, d_nofiche, d_purge = (r["document_id"] for r in reps)
    # 1. rapport de A reclassé dans B, partagé avec un invité de B : servi sans budget
    v = client.get(f"/api/documents/{d_move}", headers=h).json()["version"]
    assert client.put(f"/api/documents/{d_move}", json={"project_id": pb["id"], "version": v}, headers=h).status_code == 200
    gb = _guest_headers(client, h, pb["id"], modules=["fiche", "documents"], doc_categories=["rapport"], can_download=True)
    assert d_move in {d["id"] for d in client.get(f"/api/guest/projects/{pb['id']}/documents", headers=gb).json()}
    texte = texte_xlsx(client.get(f"/api/guest/documents/{d_move}/file", headers=gb).content)
    assert "Budget initial" not in texte and "555" not in texte and "Planning" in texte
    # 2. nouvelle version déposée par l'agence : contenu inconnu, plus montré aux invités
    nouveau = client.get(reps[1]["download_url"], headers=h).content
    r = client.post(f"/api/documents/{d_v2}/versions", files={"file": ("rapport.xlsx", nouveau)}, headers=h)
    assert r.status_code == 201, r.text[:300]
    ga = _guest_headers(client, h, pa["id"], modules=["fiche", "documents"], doc_categories=["rapport"], can_download=True)
    seen = {d["id"] for d in client.get(f"/api/guest/projects/{pa['id']}/documents", headers=ga).json()}
    assert d_v2 not in seen and d_nofiche in seen
    assert client.get(f"/api/guest/documents/{d_v2}/file", headers=ga).status_code == 403
    # 3. document marqué arrivé sans la fiche de son rapport (synchronisation en cours) : pas montré aux invités
    with SessionLocal() as db:
        rp = db.query(Report).filter(Report.document_id == d_nofiche).one()
        db.delete(rp)
        db.commit()
    assert d_nofiche not in {d["id"] for d in client.get(f"/api/guest/projects/{pa['id']}/documents", headers=ga).json()}
    assert client.get(f"/api/guest/documents/{d_nofiche}/file", headers=ga).status_code == 403
    # 4. synchronisation : dépôt et relecture de la version pour invités, empreinte contrôlée
    rid = reps[3]["id"]
    with SessionLocal() as db:
        sha = db.get(Report, rid).params["version_invites"]["sha256"]
        agency = db.get(Report, rid).agency_id
    key = f"{agency}/{sha[:2]}/{sha}"
    contenu = storage.path_for(key).read_bytes()
    assert client.get(f"/api/sync/report-files/{rid}", headers=h).content == contenu
    assert client.put(f"/api/sync/report-files/{rid}", content=b"autre contenu", headers=h).status_code == 422
    storage.path_for(key).unlink()
    assert d_purge not in {d["id"] for d in client.get(f"/api/guest/projects/{pa['id']}/documents", headers=ga).json()}
    assert client.put(f"/api/sync/report-files/{rid}", content=contenu, headers=h).status_code == 200
    assert hashlib.sha256(storage.path_for(key).read_bytes()).hexdigest() == sha
    assert d_purge in {d["id"] for d in client.get(f"/api/guest/projects/{pa['id']}/documents", headers=ga).json()}
    # 5a. contenu partagé : le rapport 2 reçoit la version pour invités du 1 (même contenu, même empreinte : deux
    # éditions identiques le sont à l'octet près seulement dans la même seconde, l'horodatage du classeur changeant) ;
    # purger le 2 la laisse au 1 (vivant)
    with SessionLocal() as db:
        sha_1 = db.query(Report).filter(Report.document_id == d_move).one().params["version_invites"]["sha256"]
        r2 = db.query(Report).filter(Report.document_id == d_v2).one()
        r2.params = {**r2.params, "version_invites": {**r2.params["version_invites"], "sha256": sha_1}}
        db.commit()
    cle_1 = f"{agency}/{sha_1[:2]}/{sha_1}"

    def purger(did):
        assert client.delete(f"/api/documents/{did}", headers=h).status_code in (200, 204)
        r = client.post(f"/api/documents/{did}/purge", json={"confirm": "SUPPRIMER DÉFINITIVEMENT",
                                                            "reason": "Essai de suppression définitive R10"}, headers=h)
        assert r.status_code == 200, r.text[:300]

    purger(d_v2)
    assert storage.exists(cle_1)
    assert client.get(f"/api/guest/documents/{d_move}/file", headers=gb).status_code == 200
    # 5b. son dernier porteur purgé à son tour, il est effacé (un document déjà purgé ne protège plus rien)
    purger(d_move)
    assert not storage.exists(cle_1)
    # 5c. un dépôt par synchronisation pour un document purgé est refusé (contenu effacé jamais redéposé)
    with SessionLocal() as db:
        rid_1 = db.query(Report).filter(Report.document_id == d_move).one().id
    assert client.put(f"/api/sync/report-files/{rid_1}", content=b"x", headers=h).status_code == 410
    # 5. suppression définitive : la version pour invités est effacée avec le document
    purger(d_purge)
    assert not storage.exists(key)
    assert sha != sha_1  # le 4e rapport (avancement modifié) avait bien un contenu distinct


def test_r10_envoi_de_fichier_en_echec_repris_au_cycle_suivant(client):
    """Revue de R10 (synchronisation) : un envoi de fichier en échec après l'acceptation du lot n'annule plus le lot
    (pas de faux conflit au cycle suivant) ; le fichier reste en file et part au cycle suivant."""
    import json

    import httpx

    from app.db import SessionLocal
    from app.models import Report
    from app.services import settings_store
    from app.services.sync import SyncClient

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R10S")
    rid = client.post("/api/reports", json={"kind": "chantier", "fmt": "xlsx", "project_id": p["id"]}, headers=h).json()["id"]
    etat = {"echec": True, "puts": []}

    def serveur(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/sync/push":
            ch = json.loads(req.content)["changes"]
            return httpx.Response(200, json={"results": [{"id": c["id"], "status": "accepted", "version": c["base_version"] + 1}
                                                         for c in ch]})
        if req.url.path.startswith("/api/sync/report-files/"):
            etat["puts"].append(req.url.path)
            return httpx.Response(503 if etat["echec"] else 200, json={})
        return httpx.Response(200, json={"ok": True})

    with SessionLocal() as db:
        agency = db.get(Report, rid).agency_id
        settings_store.put(db, agency, "sync", {"server_url": "http://serveur.test", "token": "t", "device_id": "poste"})
        db.query(Report).filter(Report.id == rid).update({"dirty": True})
        db.commit()
        sc = SyncClient(db, agency, http=httpx.Client(transport=httpx.MockTransport(serveur)))
        st = sc.push()
        assert st["conflicts"] == 0 and st.get("files_pending", 0) >= 1 and not st.get("report_files")
        rep = db.get(Report, rid)
        db.refresh(rep)
        assert rep.dirty is False and rep.base_version == rep.version  # le lot accepté reste enregistré
        assert ["reports", rid] in settings_store.get(db, agency, "sync")["pending_files"]
        etat["echec"] = False
        st = SyncClient(db, agency, http=httpx.Client(transport=httpx.MockTransport(serveur))).push()
        assert st.get("report_files") == 1 and st.get("files_pending") == 0 and st["conflicts"] == 0
        assert settings_store.get(db, agency, "sync")["pending_files"] == []
    assert len(etat["puts"]) == 2


def test_r10_tirage_redemande_la_version_pour_invites_manquante(client):
    """Un fichier de version pour invités absent du poste (pas encore déposé sur le serveur, coupure) est redemandé à
    chaque tirage, et pas seulement quand la fiche du rapport vient d'arriver."""
    import httpx

    from app.db import SessionLocal
    from app.models import Report
    from app.services import settings_store, storage
    from app.services.sync import SyncClient

    a = new_agency(("admin",))
    p = _project(client, a["admin"], "R10T")
    rid = client.post("/api/reports", json={"kind": "chantier", "fmt": "xlsx", "project_id": p["id"]}, headers=a["admin"]).json()["id"]
    etat = {"disponible": False}
    with SessionLocal() as db:
        rep = db.get(Report, rid)
        key = storage.guest_report_key(rep.agency_id, rep.params)
        contenu = storage.path_for(key).read_bytes()
        storage.path_for(key).unlink()  # fiche reçue, fichier pas encore
        settings_store.put(db, rep.agency_id, "sync", {"server_url": "http://serveur.test", "token": "t", "device_id": "poste"})
        db.commit()

        def serveur(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/api/sync/pull":
                return httpx.Response(200, json={"changes": [], "cursor": 0, "more": False})
            if req.url.path == f"/api/sync/report-files/{rid}":
                return httpx.Response(200, content=contenu) if etat["disponible"] else httpx.Response(404, json={})
            return httpx.Response(404, json={})

        st = SyncClient(db, rep.agency_id, http=httpx.Client(transport=httpx.MockTransport(serveur))).pull()
        assert not st.get("report_files") and not storage.exists(key)
        etat["disponible"] = True
        st = SyncClient(db, rep.agency_id, http=httpx.Client(transport=httpx.MockTransport(serveur))).pull()
        assert st.get("report_files") == 1 and storage.path_for(key).read_bytes() == contenu


def test_r10_version_pour_invites_de_la_synthese_sans_partie_financiere(client):
    """Une synthèse éditée avec le module Finances reprend la synthèse budgétaire (budget initial compris) ; sa version
    pour invités n'en reprend rien."""
    import io

    import openpyxl

    from app.db import SessionLocal
    from app.models import Report
    from app.services import storage

    def texte_xlsx(contenu):
        wb = openpyxl.load_workbook(io.BytesIO(contenu), read_only=True)
        return " ".join(str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c is not None)

    a = new_agency(("admin",))
    p = _project(client, a["admin"], "R10F", budget_initial=333222.11)
    rep = client.post("/api/reports", json={"kind": "synthese", "fmt": "xlsx", "project_id": p["id"]}, headers=a["admin"]).json()
    agence = texte_xlsx(client.get(rep["download_url"], headers=a["admin"]).content)
    assert "Synthèse budgétaire" in agence and "333" in agence  # témoin : l'agence a la partie financière
    with SessionLocal() as db:
        r = db.get(Report, rep["id"])
        invites = texte_xlsx(storage.path_for(storage.guest_report_key(r.agency_id, r.params)).read_bytes())
    assert "Synthèse budgétaire" not in invites and "Budget initial" not in invites and "333" not in invites
    assert "Planning" in invites


def test_r10_liste_invite_document_marque_reclasse_et_taille_servie(client):
    """Liste du portail invité : un rapport marqué, reclassé hors « rapport » et sans fiche (synchronisation en cours)
    n'y figure pas ; la taille affichée d'un rapport est celle de la version servie à l'invité."""
    from test_mission_cycle2 import _guest_headers

    from app.db import SessionLocal
    from app.models import Report
    from app.services import storage

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R10L", budget_initial=111000.0)
    d_sans_fiche, d_ok = (client.post("/api/reports", json={"kind": "chantier", "fmt": "xlsx", "project_id": p["id"]},
                                      headers=h).json()["document_id"] for _ in range(2))
    with SessionLocal() as db:
        db.delete(db.query(Report).filter(Report.document_id == d_sans_fiche).one())
        r = db.query(Report).filter(Report.document_id == d_ok).one()
        taille_invites = storage.path_for(storage.guest_report_key(r.agency_id, r.params)).stat().st_size
        db.commit()
    v = client.get(f"/api/documents/{d_sans_fiche}", headers=h).json()["version"]
    assert client.put(f"/api/documents/{d_sans_fiche}", json={"category": "autre", "version": v}, headers=h).status_code == 200
    g = _guest_headers(client, h, p["id"], modules=["fiche", "documents"], doc_categories=["rapport", "autre"], can_download=True)
    liste = {d["id"]: d for d in client.get(f"/api/guest/projects/{p['id']}/documents", headers=g).json()}
    assert d_sans_fiche not in liste
    assert client.get(f"/api/guest/documents/{d_sans_fiche}/file", headers=g).status_code == 403
    assert liste[d_ok]["size"] == taille_invites != client.get(f"/api/documents/{d_ok}", headers=h).json()["size"]


# ---------------------------------------------------------------- R11 : bordereaux sans budget initial
def test_r11_bordereau_externe_sert_le_rapport_sans_budget(client):
    """Décision du propriétaire (« Bordereaux sans budget ») : un rapport de chantier ou une synthèse joint à un bordereau
    part chez un destinataire externe dans sa version sans budget initial ; un rapport sans version servable (édité avant
    la règle, autre version que la première) n'est ni joint à un bordereau externe ni téléchargé par son lien. Les
    destinataires internes (agence) gardent le rapport complet."""
    import io

    import openpyxl

    from app.db import SessionLocal
    from app.models import Report

    def texte_xlsx(contenu):
        wb = openpyxl.load_workbook(io.BytesIO(contenu), read_only=True)
        return " ".join(str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c is not None)

    a = new_agency(("admin",))
    h = a["admin"]
    p = _project(client, h, "R11", budget_initial=777666.55)
    rep = client.post("/api/reports", json={"kind": "chantier", "fmt": "xlsx", "project_id": p["id"]}, headers=h).json()
    externe = [{"name": "Entreprise fictive", "email": "contact@entreprise.invalid"}]
    t = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "Rapport de chantier",
                                               "items": [{"document_id": rep["document_id"]}], "recipients": externe}, headers=h)
    assert t.status_code == 201, t.text[:300]
    token, item = t.json()["links"][0]["token"], t.json()["items"][0]["id"]
    r = client.get(f"/api/share/{token}/documents/{item}")
    assert r.status_code == 200, r.text[:300]
    texte = texte_xlsx(r.content)
    assert "Budget initial" not in texte and "777" not in texte and "Planning" in texte
    # rapport édité avant la règle (pas de version sans budget) : refusé à la création d'un bordereau externe…
    ancien = client.post("/api/reports", json={"kind": "chantier", "fmt": "xlsx", "project_id": p["id"]}, headers=h).json()
    with SessionLocal() as db:
        r_ = db.get(Report, ancien["id"])
        r_.params = {k: v for k, v in (r_.params or {}).items() if k != "version_invites"}
        db.commit()
    r = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "Ancien rapport",
                                               "items": [{"document_id": ancien["document_id"]}], "recipients": externe}, headers=h)
    assert r.status_code == 422 and "réédit" in r.json()["detail"], r.text[:300]
    # … et au téléchargement d'un bordereau émis avant (version retirée après coup)
    with SessionLocal() as db:
        r_ = db.query(Report).filter(Report.document_id == rep["document_id"]).one()
        r_.params = {k: v for k, v in (r_.params or {}).items() if k != "version_invites"}
        db.commit()
    r = client.get(f"/api/share/{token}/documents/{item}")
    assert r.status_code == 409 and "budget" in r.json()["detail"], r.text[:300]
    # destinataire interne : le rapport complet, comme dans l'agence
    interne = [{"user_id": a["admin_id"]}]
    r = client.post("/api/transmittals", json={"project_id": p["id"], "subject": "Interne",
                                               "items": [{"document_id": ancien["document_id"]}], "recipients": interne}, headers=h)
    assert r.status_code == 201, r.text[:300]
